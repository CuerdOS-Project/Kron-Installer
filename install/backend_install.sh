#!/bin/bash
# Lógica de instalación del backend (Kron Installer)

# --- 1. CONFIGURACIÓN DEL ENTORNO ---

CONF_FILE="/tmp/.kron-installer.conf"
# El conf contiene contraseñas en claro: el trap EXIT lo borra SIEMPRE (éxito o die())
# y cierra el contenedor LUKS si sigue abierto.
trap 'rm -f "$CONF_FILE"; if [ -e "$ROOT_MAPPER_DEV" ]; then cryptsetup close "$ROOT_MAPPER" 2>/dev/null || :; fi' EXIT

# --- Estado LUKS (se rellena durante la instalación) ---
USE_LUKS=0
ROOT_MAPPER="kron-root"
ROOT_MAPPER_DEV="/dev/mapper/kron-root"
ROOT_LUKS_UUID=""
TARGETDIR="/mnt/target"
LOG="/tmp/installation.log"
TARGET_FSTAB=$(mktemp -t vinstall-fstab-XXXXXXXX) || exit 1

# stdout (1) y stderr (2) van al LOG para depuración detallada;
# fd3 conserva el stdout original: por ahí Python lee los mensajes de estado ">>>".
exec 3>&1
exec > >(tee -a "$LOG") 2>&1

# Comunica una fase o un error a la UI (Python)
log_ui() {
    echo ">>> $1" >&3
}

# Error fatal: avisa a la UI, intenta desmontar y sale
die() {
    log_ui "ERROR: $1"
    echo "FATAL ERROR: $1" >&2
    umount -R "$TARGETDIR" >/dev/null 2>&1
    exit 1
}

# ¿El live arrancó en UEFI? (EFI_SYSTEM vacío = BIOS) y de cuántos bits es el
# firmware: hay equipos de 64 bits con UEFI de 32 bits (p. ej. tablets Atom).
if [ -d /sys/firmware/efi ]; then
    EFI_SYSTEM=1
    EFI_FW_BITS=$(cat /sys/firmware/efi/fw_platform_size 2>/dev/null || echo 64)
fi

# --- 2. FUNCIONES DE UTILIDAD ---

# Lee opciones del archivo generado por Python
get_option() {
    grep -E "^${1} .*" "$CONF_FILE" | sed -e "s|^${1} ||"
}

# Número de pasada de fsck (6.º campo de fstab) según el filesystem.
# $1 = fstype, $2 = valor para los que sí usan fsck (1 para /, 2 para el resto)
fsck_passno() {
    case "$1" in
        f2fs|btrfs|xfs) echo 0 ;;
        *)              echo "$2" ;;
    esac
}

# Añade una línea al fstab del sistema destino. Los argumentos son los campos
# de fstab: $1=UUID $2=punto de montaje $3=fstype $4=opciones $5=pasada de fsck
add_fstab_entry() {
    echo "UUID=$1 $2 $3 $4 0 $5" >>"$TARGET_FSTAB"
}

# --- 3. FUNCIONES CORE DE INSTALACIÓN ---

# Crea sistemas de archivos y monta particiones
create_filesystems() {
    local mnts dev mntpt fstype mkfs uuid sep_home=0 sep_log=0 sep_pkg=0

    # Igual con @log y @pkg: una partición propia sustituye al subvolumen.
    if awk '$1=="MOUNTPOINT" && ($5=="/var" || $5=="/var/log") {f=1} END {exit !f}' "$CONF_FILE"; then
        sep_log=1
    fi
    if awk '$1=="MOUNTPOINT" && ($5=="/var" || $5=="/var/cache" || $5=="/var/cache/xbps") {f=1} END {exit !f}' "$CONF_FILE"; then
        sep_pkg=1
    fi

    # ¿Hay una partición /home aparte? Entonces btrfs no debe crear @home
    # (si no, /home quedaría montado dos veces en el fstab).
    if awk '$1=="MOUNTPOINT" && $5=="/home" {f=1} END {exit !f}' "$CONF_FILE"; then
        sep_home=1
    fi

    # Leer líneas MOUNTPOINT del config (ordenadas por punto de montaje)
    mnts=$(grep -E '^MOUNTPOINT .*' "$CONF_FILE" | sort -k 5)

    set -- ${mnts}
    while [ $# -ne 0 ]; do
        dev=$2; fstype=$3; mntpt="$5"; mkfs=$6
        shift 6

        echo "Procesando $dev ($fstype) para $mntpt..."

        # Configurar SWAP
        if [ "$fstype" = "swap" ]; then
            swapoff "$dev" >/dev/null 2>&1
            if [ "$mkfs" -eq 1 ]; then
                echo "Formatting Swap on $dev..."
                mkswap "$dev" || die "Error creating swap on $dev"
            fi
            swapon "$dev" || die "Error activating swap on $dev"
            uuid=$(blkid -o value -s UUID "$dev")
            add_fstab_entry "$uuid" none swap defaults 0
            continue
        fi

        # --- Cifrado LUKS2 de la raíz (LUKS=1 en el conf) ---
        # El contenedor se crea ANTES del mkfs para que el filesystem nazca
        # ya dentro del mapper: formateo, montaje, fstab y UUIDs operan
        # después sobre /dev/mapper/kron-root sin ningún cambio adicional.
        if [ "$USE_LUKS" = "1" ] && [ "$mntpt" = "/" ]; then
            local luks_pass
            luks_pass="$(get_option LUKSPASSWORD)"
            if [ -z "$luks_pass" ]; then
                die "LUKSPASSWORD missing in $CONF_FILE"
            fi
            echo "Encrypting $dev (LUKS2, argon2id)..."
            wipefs -a "$dev" 2>/dev/null || die "Error wiping old signatures on $dev"
            printf '%s' "$luks_pass" | \
                cryptsetup luksFormat --type luks2 --pbkdf argon2id --batch-mode "$dev" - \
                || die "Error creating LUKS2 container on $dev"
            printf '%s' "$luks_pass" | \
                cryptsetup open --type luks2 "$dev" "$ROOT_MAPPER" - \
                || die "Error opening LUKS2 container $dev"
            ROOT_LUKS_UUID=$(blkid -s UUID -o value "$dev")
            dev="$ROOT_MAPPER_DEV"
            echo "Root will live inside $dev"
        fi

        # Formatear particiones (Si mkfs=1)
        if [ "$mkfs" -eq 1 ]; then
            echo "Formatting $dev as $fstype..."
            case "$fstype" in
                btrfs) MKFS="mkfs.btrfs"; MKFS_FLAGS="-f"; modprobe btrfs ;;
                ext2) MKFS="mke2fs"; MKFS_FLAGS="-F"; modprobe ext2 ;;
                ext3) MKFS="mke2fs"; MKFS_FLAGS="-F -j"; modprobe ext3 ;;
                ext4) MKFS="mke2fs"; MKFS_FLAGS="-F -t ext4"; modprobe ext4 ;;
                f2fs) MKFS="mkfs.f2fs"; MKFS_FLAGS="-f"; modprobe f2fs ;;
                vfat) MKFS="mkfs.vfat"; MKFS_FLAGS="-F32"; modprobe vfat ;;
                xfs) MKFS="mkfs.xfs"; MKFS_FLAGS="-f -i sparse=0"; modprobe xfs ;;
                *) die "File system $fstype not supported" ;;
            esac

            $MKFS $MKFS_FLAGS "$dev" || die "Error formatting $dev ($fstype)"
        fi

        # Montar Root (/) primero
        if [ "$mntpt" = "/" ]; then
            mkdir -p "$TARGETDIR"

            if [ "$fstype" = "btrfs" ]; then
                echo "Creating BTRFS subvolumes..."

                # Montaje temporal sin subvol
                mount "$dev" "$TARGETDIR" || die "Error when mounting temporary BTRFS"

                # Subvolúmenes estándar
                btrfs subvolume create "$TARGETDIR/@" || die "Error creating @"
                if [ "$sep_home" -eq 0 ]; then
                    btrfs subvolume create "$TARGETDIR/@home" || die "Error creating @home"
                fi
                if [ "$sep_log" -eq 0 ]; then
                    btrfs subvolume create "$TARGETDIR/@log" || die "Error creating @log"
                fi
                if [ "$sep_pkg" -eq 0 ]; then
                    btrfs subvolume create "$TARGETDIR/@pkg" || die "Error creating @pkg"
                fi

                umount "$TARGETDIR" || die "Error unmounting temporary BTRFS"

                # Montaje definitivo del root
                mount -o subvol=@ "$dev" "$TARGETDIR" || die "Error mounting subvol @"

                mkdir -p "$TARGETDIR/home"
                mkdir -p "$TARGETDIR/var/log"
                mkdir -p "$TARGETDIR/var/cache/xbps"

                if [ "$sep_home" -eq 0 ]; then
                    mount -o subvol=@home "$dev" "$TARGETDIR/home" || die "Error mounting subvol @home"
                fi
                if [ "$sep_log" -eq 0 ]; then
                    mount -o subvol=@log "$dev" "$TARGETDIR/var/log" || die "Error mounting subvol @log"
                fi
                if [ "$sep_pkg" -eq 0 ]; then
                    mount -o subvol=@pkg "$dev" "$TARGETDIR/var/cache/xbps" || die "Error mounting subvol @pkg"
                fi

                uuid=$(blkid -o value -s UUID "$dev")
                add_fstab_entry "$uuid" / btrfs defaults,subvol=@ 0
                if [ "$sep_home" -eq 0 ]; then
                    add_fstab_entry "$uuid" /home btrfs defaults,subvol=@home 0
                fi
                if [ "$sep_log" -eq 0 ]; then
                    add_fstab_entry "$uuid" /var/log btrfs defaults,subvol=@log 0
                fi
                if [ "$sep_pkg" -eq 0 ]; then
                    add_fstab_entry "$uuid" /var/cache/xbps btrfs defaults,subvol=@pkg 0
                fi

                continue
            fi

            mount -t "$fstype" "$dev" "$TARGETDIR" || die "Error mounting root on $dev"

            uuid=$(blkid -o value -s UUID "$dev")
            add_fstab_entry "$uuid" "$mntpt" "$fstype" defaults "$(fsck_passno "$fstype" 1)"
        fi
    done

    # Montar el resto de particiones (que no son root ni swap)
    set -- ${mnts}
    while [ $# -ne 0 ]; do
        dev=$2; fstype=$3; mntpt="$5"
        shift 6
        [ "$mntpt" = "/" ] || [ "$fstype" = "swap" ] && continue

        mkdir -p "${TARGETDIR}${mntpt}"
        mount -t "$fstype" "$dev" "${TARGETDIR}${mntpt}" || die "Error mounting $mntpt on $dev"

        uuid=$(blkid -o value -s UUID "$dev")
        add_fstab_entry "$uuid" "$mntpt" "$fstype" defaults "$(fsck_passno "$fstype" 2)"
    done
}

# Estima el tamaño del rootfs live para calcular el progreso de copia.
# Usa df como alternativa si du devuelve una medida insuficiente.
# Si ambas fallan, devuelve 0 y desactiva el progreso porcentual.
estimate_rootfs_bytes() {
    local MIN_ROOTFS_BYTES="${KRON_MIN_ROOTFS_BYTES:-300000000}"
    local b

    b=$(du -sx --apparent-size --block-size=1 / 2>/dev/null | awk '{print $1}')
    case "$b" in ''|*[!0-9]*) b=0 ;; esac

    if [ "$b" -lt "$MIN_ROOTFS_BYTES" ]; then
        b=$(df -B1 --output=used / 2>/dev/null | tail -n 1 | tr -dc '0-9')
        case "$b" in ''|*[!0-9]*) b=0 ;; esac
    fi

    if [ "$b" -lt "$MIN_ROOTFS_BYTES" ]; then
        echo 0
    else
        echo "$b"
    fi
}

# Copiar sistema base desde el Live ISO (Local Source)
copy_rootfs() {
    echo "Copying system files..."

    # Progreso de copia mediante checkpoints de tar.
    TOTAL_BYTES=$(estimate_rootfs_bytes)

    local -a CKPT_ARGS=()
    if [ "$TOTAL_BYTES" -gt 0 ]; then
        CKPT_EVERY=4000
        # Cada record son 10240 bytes; limitar el progreso al 99 %
        # evita completar la barra antes de terminar la extracción.
        CKPT_ARGS=(
            --checkpoint="$CKPT_EVERY"
            --checkpoint-action="exec=P=\$(( TAR_CHECKPOINT * 10240 * 100 / $TOTAL_BYTES )); [ \"\$P\" -gt 99 ] && P=99; (echo \">>> COPY \$P\" >&3) 2>/dev/null || :"
        )
    else
        echo "WARNING: could not estimate rootfs size; COPY progress disabled" >&2
    fi

    # Conservar los errores de ambos procesos para diagnosticar fallos.
    local TAR_CREATE_ERR TAR_EXTRACT_ERR
    TAR_CREATE_ERR=$(mktemp -t kron-tar-create-XXXXXXXX)
    TAR_EXTRACT_ERR=$(mktemp -t kron-tar-extract-XXXXXXXX)

    # Usamos tar tal cual el original para preservar atributos extendidos
    tar --create --one-file-system --xattrs \
        --exclude='tmp/.kron-installer.conf' \
        -f - "${CKPT_ARGS[@]}" / 2>"$TAR_CREATE_ERR" | \
        tar --extract --xattrs --xattrs-include='*' --preserve-permissions -f - -C "$TARGETDIR" 2>"$TAR_EXTRACT_ERR"

    # Comprobar ambos procesos: PIPESTATUS debe capturarse inmediatamente.
    local -a rv=("${PIPESTATUS[@]}")
    if [ "${rv[1]}" -ne 0 ]; then
        echo "tar (extract) failed with rc=${rv[1]}; last errors:" >&2
        tail -n 8 "$TAR_EXTRACT_ERR" >&2
        die "Error copying rootfs file system (extract rc=${rv[1]})"
    fi
    if [ "${rv[0]}" -ge 2 ]; then
        echo "tar (create) failed with rc=${rv[0]}; last errors:" >&2
        tail -n 8 "$TAR_CREATE_ERR" >&2
        die "Error copying rootfs file system (create rc=${rv[0]})"
    fi
    if [ "${rv[0]}" -ne 0 ]; then
        echo "NOTE: tar (create) rc=1: some files changed while reading (live system); continuing" >&2
    fi
    rm -f "$TAR_CREATE_ERR" "$TAR_EXTRACT_ERR"

    # Limpieza post-copia live
    rm -f "$TARGETDIR/etc/motd" \
        "$TARGETDIR/etc/issue" \
        "$TARGETDIR/usr/sbin/void-installer" \
        "$TARGETDIR/etc/polkit-1/rules.d/void-live.rules" \
        "$TARGETDIR/tmp/.kron-installer.conf"

    # Eliminar usuario live del target
    chroot "$TARGETDIR" userdel -r cuerdos >/dev/null 2>&1

    # Auto-login y restos heredados del live: el custom.conf de GDM escrito
    # por fixlogin.sh/hook de dracut apuntaba a 'cuerdos', que se acaba de
    # borrar. El auto-login definitivo, si se pidió, lo escribe set_autologin().
    disable_gdm_autologin
    rm -f "$TARGETDIR/etc/default/live.conf" \
        "$TARGETDIR/etc/sudoers.d/99-void-live"
    # Revertir auto-login de consola del live (agetty --noclear -a <usuario live>)
    if [ -f "$TARGETDIR/etc/sv/agetty-tty1/conf" ]; then
        sed -i -E 's/GETTY_ARGS="(--noclear) -a [^"]*"/GETTY_ARGS="\1"/' \
            "$TARGETDIR/etc/sv/agetty-tty1/conf"
    fi

    # Aseguramos que el sistema instalado no tenga 'pam_rootok' activado
    for file in "$TARGETDIR/etc/pam.d/su" "$TARGETDIR/etc/pam.d/login"; do
        if [ -f "$file" ]; then
            sed -i 's/^auth\s\+sufficient\s\+pam_rootok\.so/#auth sufficient pam_rootok.so/' "$file"
        fi
    done
}

# Montar sistemas virtuales para chroot
mount_filesystems() {
    for f in sys proc dev; do
        mkdir -p "$TARGETDIR/$f"
        mount --rbind "/$f" "$TARGETDIR/$f"
    done
}

# Desmontar todo al finalizar
umount_filesystems() {
    # Desactivar swap
    local mnts="$(grep -E '^MOUNTPOINT .* swap .*$' "$CONF_FILE" | sort -r -k 5)"
    set -- ${mnts}
    while [ $# -ne 0 ]; do
        local dev=$2; local fstype=$3
        shift 6
        if [ "$fstype" = "swap" ]; then
            swapoff "$dev"
        fi
    done
    # Desmontar recursivamente target
    umount -R "$TARGETDIR"

    # Cerrar el contenedor LUKS de la raíz
    if [ "$USE_LUKS" = "1" ] && [ -e "$ROOT_MAPPER_DEV" ]; then
        cryptsetup close "$ROOT_MAPPER" || echo "WARNING: could not close LUKS container" >&2
    fi
}

# --- 4. FUNCIONES DE CONFIGURACIÓN DEL SISTEMA ---

set_hostname() {
    local hostname="$(get_option HOSTNAME)"
    echo "${hostname:-void}" > "$TARGETDIR/etc/hostname"
}

set_timezone() {
    local TIMEZONE="$(get_option TIMEZONE)"
    ln -sf "/usr/share/zoneinfo/${TIMEZONE}" "${TARGETDIR}/etc/localtime"
}

set_locale() {
    local LOCALE="$(get_option LOCALE)"
    : "${LOCALE:=C.UTF-8}"
    sed -i -e "s|LANG=.*|LANG=$LOCALE|g" "$TARGETDIR/etc/locale.conf"
    sed -e "/${LOCALE}/s/^\#//" -i "$TARGETDIR/etc/default/libc-locales"
    chroot "$TARGETDIR" xbps-reconfigure -f glibc-locales
}

# KDE Plasma toma el idioma de la sesión de ~/.config/plasma-localerc, no de
# /etc/locale.conf. Se deja en /etc/skel (igual que kxkbrc) para que el usuario
# creado después lo reciba, y apply_plasma_language_to_user() cubre el caso en
# que /home ya existía (useradd -m NO copia skel a un home existente).
# En LANGUAGE va primero el idioma exacto (es_ES, pt_BR, ca_ES@valencia...) y
# luego el genérico (es, pt, ca@valencia).
# Rellena PLASMA_LOCALE y PLASMA_LANGUAGE; devuelve 1 si no hay nada que configurar.
compute_plasma_language() {
    PLASMA_LOCALE="$(get_option LOCALE)"
    PLASMA_LANGUAGE=""
    case "$PLASMA_LOCALE" in ""|C|C.*|POSIX) return 1 ;; esac
    if [[ ! "$PLASMA_LOCALE" =~ ^[A-Za-z]{2,3}(_[A-Za-z0-9]+)?(\.[A-Za-z0-9-]+)?(@[A-Za-z0-9]+)?$ ]]; then
        echo "WARNING: unexpected locale '$PLASMA_LOCALE'; Plasma language not configured" >&2
        return 1
    fi
    local base="${PLASMA_LOCALE%%[.@]*}" mod=""
    [[ "$PLASMA_LOCALE" == *@* ]] && mod="@${PLASMA_LOCALE##*@}"
    PLASMA_LANGUAGE="${base}${mod}"
    [ "${base%%_*}${mod}" != "$PLASMA_LANGUAGE" ] && PLASMA_LANGUAGE="${PLASMA_LANGUAGE}:${base%%_*}${mod}"
    return 0
}

# Escribe un plasma-localerc nuevo en $1
write_plasma_localerc() {
    cat > "$1" <<EOF
[Formats]
LANG=$PLASMA_LOCALE

[Translations]
LANGUAGE=$PLASMA_LANGUAGE
EOF
}

# Pone key=value dentro de [section] del ini $1, conservando el resto de claves
ini_set_key() {
    local file="$1" section="$2" key="$3" value="$4" tmp
    tmp="$(mktemp)" || return 1
    awk -v sec="$section" -v key="$key" -v val="$value" '
        function flush() { if (insec && !done) { print key "=" val; done = 1 } }
        /^\[.*\]$/ { flush(); insec = ($0 == "[" sec "]"); if (insec) found = 1 }
        insec && index($0, key "=") == 1 { if (!done) { print key "=" val; done = 1 } next }
        { print }
        END { flush(); if (!found) { print ""; print "[" sec "]"; print key "=" val } }
    ' "$file" > "$tmp" && cat "$tmp" > "$file"
    rm -f "$tmp"
}

set_plasma_language() {
    compute_plasma_language || return 0
    install -d "$TARGETDIR/etc/skel/.config"
    write_plasma_localerc "$TARGETDIR/etc/skel/.config/plasma-localerc"
    chmod 0644 "$TARGETDIR/etc/skel/.config/plasma-localerc"
}

# Aplica el idioma directamente al home del usuario final. Necesario cuando se
# conserva un /home existente: ahí useradd no copia skel y el usuario quedaría
# con el idioma antiguo (o en inglés). Si ya hay un plasma-localerc se actualizan
# solo las claves de idioma, respetando el resto de su configuración.
apply_plasma_language_to_user() {
    local user="$1" home conf
    [ -n "$user" ] || return 0
    compute_plasma_language || return 0
    home="$(chroot "$TARGETDIR" getent passwd "$user" | cut -d: -f6)"
    [ -n "$home" ] || return 0
    conf="$TARGETDIR$home/.config/plasma-localerc"

    if [ -f "$conf" ]; then
        ini_set_key "$conf" Formats LANG "$PLASMA_LOCALE"
        ini_set_key "$conf" Translations LANGUAGE "$PLASMA_LANGUAGE"
    else
        install -d "$TARGETDIR$home/.config"
        write_plasma_localerc "$conf"
        chmod 0644 "$conf"
    fi
    # Propiedad al usuario (rutas relativas al chroot); no tocar el resto del home
    chroot "$TARGETDIR" chown "$user:" "$home/.config" "$home/.config/plasma-localerc" 2>/dev/null || :
}

# Pone KEYMAP=$2 en el fichero $1 (sustituye la línea existente o la añade al final)
set_console_keymap() {
    if grep -Eq '^[[:space:]]*KEYMAP[[:space:]]*=' "$1"; then
        sed -i -E "s|^[[:space:]]*KEYMAP[[:space:]]*=.*$|KEYMAP=$2|" "$1"
    else
        printf '\nKEYMAP=%s\n' "$2" >> "$1"
    fi
}

set_keymap() {
    local KEYMAP="$(get_option KEYMAP)"
    [ -n "$KEYMAP" ] || return 0

    # El identificador procede de un nombre de archivo detectado en la ISO.
    if [[ ! "$KEYMAP" =~ ^[A-Za-z0-9][A-Za-z0-9+._-]*$ ]]; then
        die "Invalid keyboard map: $KEYMAP"
    fi

    # Void Linux aplica el teclado de consola leyendo KEYMAP desde /etc/rc.conf
    install -d "$TARGETDIR/etc"
    touch "$TARGETDIR/etc/rc.conf"
    set_console_keymap "$TARGETDIR/etc/rc.conf" "$KEYMAP"

    # Actualizar vconsole.conf solo si la imagen ya lo usa; no crearlo en Void.
    if [ -f "$TARGETDIR/etc/vconsole.conf" ]; then
        set_console_keymap "$TARGETDIR/etc/vconsole.conf" "$KEYMAP"
    fi

    # Xorg/Wayland no interpretan directamente los nombres de mapas de consola.
    local XKB_LAYOUT="$KEYMAP"
    local XKB_VARIANT=""
    case "$KEYMAP" in
        jp106|jp-OADG109A) XKB_LAYOUT="jp" ;;
        kr106|kr) XKB_LAYOUT="kr" ;;
        la-latin1) XKB_LAYOUT="latam" ;;
        es-olpc) XKB_LAYOUT="es"; XKB_VARIANT="olpc" ;;
        es-winkeys) XKB_LAYOUT="es"; XKB_VARIANT="winkeys" ;;
        latam-winkeys) XKB_LAYOUT="latam"; XKB_VARIANT="winkeys" ;;
        fr-afnor) XKB_LAYOUT="fr"; XKB_VARIANT="afnor" ;;
        fr-bepo) XKB_LAYOUT="fr"; XKB_VARIANT="bepo" ;;
        de-mobii) XKB_LAYOUT="de"; XKB_VARIANT="mobii" ;;
        pt-olpc) XKB_LAYOUT="pt"; XKB_VARIANT="olpc" ;;
        jp-winkeys) XKB_LAYOUT="jp"; XKB_VARIANT="winkeys" ;;
        kr-hangul) XKB_LAYOUT="kr"; XKB_VARIANT="hangul" ;;
        kr-winkeys) XKB_LAYOUT="kr"; XKB_VARIANT="winkeys" ;;
        us-winkeys) XKB_LAYOUT="us"; XKB_VARIANT="winkeys" ;;
        uk-winkeys) XKB_LAYOUT="gb"; XKB_VARIANT="winkeys" ;;
        de-winkeys) XKB_LAYOUT="de"; XKB_VARIANT="winkeys" ;;
        fr-winkeys) XKB_LAYOUT="fr"; XKB_VARIANT="winkeys" ;;
        it-winkeys) XKB_LAYOUT="it"; XKB_VARIANT="winkeys" ;;
        pt-winkeys) XKB_LAYOUT="pt"; XKB_VARIANT="winkeys" ;;
        tr-winkeys) XKB_LAYOUT="tr"; XKB_VARIANT="winkeys" ;;
        *-*|*_*) XKB_LAYOUT="${KEYMAP%%[-_]*}" ;;
    esac
    # Los usan set_desktop_configs() y apply_desktop_to_user()
    KRON_XKB_LAYOUT="$XKB_LAYOUT"
    KRON_XKB_VARIANT="$XKB_VARIANT"

    # Xorg
    install -d "$TARGETDIR/etc/X11/xorg.conf.d"
    cat > "$TARGETDIR/etc/X11/xorg.conf.d/00-keyboard.conf" <<EOF
Section "InputClass"
    Identifier "system-keyboard"
    MatchIsKeyboard "on"
    Option "XkbLayout" "$XKB_LAYOUT"
    Option "XkbVariant" "$XKB_VARIANT"
EndSection
EOF

    # Wayland - variables para compositores basados en libxkbcommon/wlroots
    install -d "$TARGETDIR/etc/profile.d" "$TARGETDIR/etc/environment.d"
    cat > "$TARGETDIR/etc/profile.d/kron-keyboard.sh" <<EOF
# Keyboard defaults for Wayland compositors using libxkbcommon/wlroots.
export XKB_DEFAULT_MODEL="pc105"
export XKB_DEFAULT_LAYOUT="$XKB_LAYOUT"
export XKB_DEFAULT_VARIANT="$XKB_VARIANT"
export XKB_DEFAULT_OPTIONS=""
EOF
    chmod 0644 "$TARGETDIR/etc/profile.d/kron-keyboard.sh"

    cat > "$TARGETDIR/etc/environment.d/90-kron-keyboard.conf" <<EOF
XKB_DEFAULT_MODEL=pc105
XKB_DEFAULT_LAYOUT=$XKB_LAYOUT
XKB_DEFAULT_VARIANT=$XKB_VARIANT
XKB_DEFAULT_OPTIONS=
EOF
    chmod 0644 "$TARGETDIR/etc/environment.d/90-kron-keyboard.conf"

    # Display managers pueden iniciar el compositor sin pasar por profile.d
    touch "$TARGETDIR/etc/environment"
    for env_key in XKB_DEFAULT_MODEL XKB_DEFAULT_LAYOUT XKB_DEFAULT_VARIANT XKB_DEFAULT_OPTIONS; do
        case "$env_key" in
            XKB_DEFAULT_MODEL) env_value="pc105" ;;
            XKB_DEFAULT_LAYOUT) env_value="$XKB_LAYOUT" ;;
            XKB_DEFAULT_VARIANT) env_value="$XKB_VARIANT" ;;
            XKB_DEFAULT_OPTIONS) env_value="" ;;
        esac
        if grep -Eq "^[[:space:]]*${env_key}[[:space:]]*=" "$TARGETDIR/etc/environment"; then
            sed -i -E "s|^[[:space:]]*${env_key}[[:space:]]*=.*$|${env_key}=${env_value}|" "$TARGETDIR/etc/environment"
        else
            printf '%s=%s\n' "$env_key" "$env_value" >> "$TARGETDIR/etc/environment"
        fi
    done

    # GNOME/Mutter: valor por defecto a nivel de sistema vía dconf.
    # Es un default, no un lock: el usuario puede cambiarlo y se respeta.
    install -d "$TARGETDIR/etc/dconf/db/local.d" "$TARGETDIR/etc/dconf/profile"

    local xkb_source="$XKB_LAYOUT"
    [ -n "$XKB_VARIANT" ] && xkb_source="${XKB_LAYOUT}+${XKB_VARIANT}"

    cat > "$TARGETDIR/etc/dconf/db/local.d/00-kron-keyboard" <<EOF
[org/gnome/desktop/input-sources]
sources=[('xkb', '${xkb_source}')]
EOF
    chmod 0644 "$TARGETDIR/etc/dconf/db/local.d/00-kron-keyboard"

    # Perfil que hace que dconf lea la base de datos "local"
    local dconf_profile="$TARGETDIR/etc/dconf/profile/user"
    if [ ! -f "$dconf_profile" ]; then
        printf 'user-db:user\nsystem-db:local\n' > "$dconf_profile"
    elif ! grep -qx 'system-db:local' "$dconf_profile"; then
        printf 'system-db:local\n' >> "$dconf_profile"
    fi
    chmod 0644 "$dconf_profile"

    if [ -x "$TARGETDIR/usr/bin/dconf" ]; then
        chroot "$TARGETDIR" dconf update \
            || echo "WARNING: dconf update falló; GNOME usará el teclado por defecto" >&2
    fi

    # KDE Plasma - kxkbrc en skel para nuevos usuarios
    install -d "$TARGETDIR/etc/skel/.config"
    cat > "$TARGETDIR/etc/skel/.config/kxkbrc" <<EOF
[Layout]
DisplayNames=
LayoutList=$XKB_LAYOUT
Options=
ResetOldOptions=true
SwitchMode=Global
Use=true
VariantList=$XKB_VARIANT
EOF
    chmod 0644 "$TARGETDIR/etc/skel/.config/kxkbrc"
}

# Pone KEY=VALUE en un fichero de variables (environment de labwc)
env_set_key() {
    if grep -q "^$2=" "$1" 2>/dev/null; then
        sed -i "s|^$2=.*|$2=$3|" "$1"
    else
        printf '%s=%s\n' "$2" "$3" >> "$1"
    fi
}

# Idioma y teclado de LXQt y teclado de labwc dentro del directorio $1
# (equivalente a ~/.config o /etc/xdg). Conserva las demás claves.
write_desktop_config() {
    local base="$1" file

    if [ -x "$TARGETDIR/usr/bin/lxqt-session" ]; then
        file="$base/lxqt/session.conf"
        install -d "$base/lxqt"
        touch "$file"
        if compute_plasma_language; then
            ini_set_key "$file" Environment LANG "$PLASMA_LOCALE"
            ini_set_key "$file" Environment LANGUAGE "$PLASMA_LANGUAGE"
        fi
        if [ -n "${KRON_XKB_LAYOUT:-}" ]; then
            ini_set_key "$file" Keyboard layout "$KRON_XKB_LAYOUT"
            ini_set_key "$file" Keyboard variant "$KRON_XKB_VARIANT"
        fi
        chmod 0644 "$file"
    fi

    if [ -x "$TARGETDIR/usr/bin/labwc" ] && [ -n "${KRON_XKB_LAYOUT:-}" ]; then
        file="$base/labwc/environment"
        install -d "$base/labwc"
        touch "$file"
        env_set_key "$file" XKB_DEFAULT_LAYOUT "$KRON_XKB_LAYOUT"
        env_set_key "$file" XKB_DEFAULT_VARIANT "$KRON_XKB_VARIANT"
        chmod 0644 "$file"
    fi
}

set_desktop_configs() {
    write_desktop_config "$TARGETDIR/etc/xdg"
    write_desktop_config "$TARGETDIR/etc/skel/.config"

    # Openbox ejecuta el autostart del sistema además del del usuario
    if [ -x "$TARGETDIR/usr/bin/openbox" ] && [ -n "${KRON_XKB_LAYOUT:-}" ]; then
        local auto="$TARGETDIR/etc/xdg/openbox/autostart"
        install -d "${auto%/*}"
        touch "$auto"
        sed -i '/# kron-keyboard$/d' "$auto"
        printf "setxkbmap -layout '%s' -variant '%s' # kron-keyboard\n" \
            "$KRON_XKB_LAYOUT" "$KRON_XKB_VARIANT" >> "$auto"
    fi
}

# Cubre un /home conservado, donde useradd no copia skel
apply_desktop_to_user() {
    local user="$1" home dir
    home="$(chroot "$TARGETDIR" getent passwd "$user" | cut -d: -f6)"
    [ -n "$home" ] || return 0
    write_desktop_config "$TARGETDIR$home/.config"
    for dir in .config .config/lxqt .config/labwc; do
        [ -e "$TARGETDIR$home/$dir" ] || continue
        chroot "$TARGETDIR" chown "$user:" "$home/$dir"
    done
    for dir in .config/lxqt/session.conf .config/labwc/environment; do
        [ -e "$TARGETDIR$home/$dir" ] || continue
        chroot "$TARGETDIR" chown "$user:" "$home/$dir"
    done
}

set_rootpassword() {
    echo "root:$(get_option ROOTPASSWORD)" | chroot "$TARGETDIR" chpasswd -c SHA512 \
        || die "Error setting root password"
}

set_useraccount() {
    local USERLOGIN="$(get_option USERLOGIN)"
    local USERGROUPS
    USERGROUPS="$(get_option USERGROUPS)"
    if [ -n "$USERLOGIN" ]; then
        chroot "$TARGETDIR" useradd -m -G "$USERGROUPS" \
            -c "$(get_option USERNAME)" "$USERLOGIN" \
            || die "Error creating user $USERLOGIN"
        echo "$USERLOGIN:$(get_option USERPASSWORD)" | \
            chroot "$TARGETDIR" chpasswd -c SHA512 \
            || die "Error setting password for $USERLOGIN"

        # Idioma de Plasma para el usuario final (cubre también un /home existente)
        apply_plasma_language_to_user "$USERLOGIN"
        apply_desktop_to_user "$USERLOGIN"

        # Sudoers
        if [ -d "$TARGETDIR/etc/sudoers.d" ]; then
            if [[ "$USERGROUPS" != *"wheel"* ]]; then
                echo "$USERLOGIN ALL=(ALL:ALL) ALL" > "$TARGETDIR/etc/sudoers.d/$USERLOGIN"
            else
                echo "%wheel ALL=(ALL:ALL) ALL" > "$TARGETDIR/etc/sudoers.d/wheel"
            fi
        fi
    fi
}

# Configura el estado inicial de ReGreet.
set_regreet_state() {
    local userlogin
    local session

    userlogin="$(get_option USERLOGIN)"

    if [ -d "$TARGETDIR/etc/greetd" ]; then
        install -d "$TARGETDIR/var/lib/regreet"

        if [ -x "$TARGETDIR/usr/bin/xfwl4" ]; then
            session="Xfce (Wayland D-Bus session)"
        else
            session="Sway (D-Bus session)"
        fi

        cat > "$TARGETDIR/var/lib/regreet/state.toml" <<EOF
last_user = "$userlogin"

[user_to_last_sess]
$userlogin = "$session"
EOF

        chroot "$TARGETDIR" chown _greeter:_greeter \
            /var/lib/regreet /var/lib/regreet/state.toml \
            || die "Error setting ReGreet state ownership"

        chmod 755 "$TARGETDIR/var/lib/regreet"
        chmod 644 "$TARGETDIR/var/lib/regreet/state.toml"

        # Eliminar la sesión inicial heredada del Live.
        if [ -f "$TARGETDIR/etc/greetd/config.toml" ]; then
            local greetd_config="$TARGETDIR/etc/greetd/config.toml"
            local tmp_config="$greetd_config.tmp"

            awk '
                /^[[:space:]]*\[[[:space:]]*initial_session[[:space:]]*\]/ {
                    skip = 1
                    next
                }
                skip && /^[[:space:]]*\[/ {
                    skip = 0
                }
                !skip {
                    print
                }
            ' "$greetd_config" > "$tmp_config"

            chmod --reference="$greetd_config" "$tmp_config"
            mv "$tmp_config" "$greetd_config"
        fi
    fi
}

# Desactiva el inicio de sesión automático de GDM heredado de la imagen live.
# En el live, fixlogin.sh (build del ISO) y el hook de dracut
# display-manager-autologin.sh escriben AutomaticLoginEnable=true y
# AutomaticLogin=<usuario live> en /etc/gdm/custom.conf. Tras copiar el rootfs
# y borrar el usuario live, ese fichero apuntaría a un usuario inexistente.
disable_gdm_autologin() {
    local conf
    for conf in "$TARGETDIR/etc/gdm/custom.conf" "$TARGETDIR/etc/gdm3/custom.conf"; do
        [ -f "$conf" ] || continue
        sed -i -e '/^AutomaticLoginEnable=/d' -e '/^AutomaticLogin=/d' "$conf"
        # Sin ninguna clave restante el fichero no aporta nada: eliminarlo
        grep -qsE '^[[:space:]]*[A-Za-z][A-Za-z0-9]*=' "$conf" || rm -f "$conf"
    done
}

# Sesiones que el auto-login de SDDM/LightDM sabe elegir, por prioridad:
# labwc, KDE Plasma (Wayland), GNOME y Xfce. greetd tiene su propio lanzador.
AUTOLOGIN_SESSIONS="labwc plasma plasmawayland gnome-wayland gnome xfce-wayland xfce"

# Sesión del auto-login del live; vale en el sistema instalado (mismo rootfs).
LIVE_AUTOLOGIN_SESSION=""

# Quita la sección [$2] de un fichero INI ($1).
strip_ini_section() {
    local tmp
    [ -f "$1" ] && tmp="$(mktemp)" || return 0
    awk -v sec="$2" '
        /^[ \t]*\[/ { skip = ($0 ~ "^[ \t]*\\[" sec "\\][ \t]*$") }
        !skip
    ' "$1" > "$tmp" && cat "$tmp" > "$1"
    rm -f "$tmp"
}

# Borra el auto-login heredado del live (usuario ya eliminado) en SDDM y
# LightDM, recordando su sesión. Hay que limpiar también /etc/sddm.conf y
# lightdm.conf: tienen más prioridad que los .conf.d y anularían el nuestro.
clear_live_autologin() {
    local conf session
    for conf in "$TARGETDIR/etc/sddm.conf" "$TARGETDIR"/etc/sddm.conf.d/*.conf \
                "$TARGETDIR"/usr/lib/sddm/sddm.conf.d/*.conf; do
        [ -f "$conf" ] || continue
        session="$(awk '/^[ \t]*\[/ { al = ($0 ~ /^[ \t]*\[Autologin\][ \t]*$/) }
                        al && /^[ \t]*Session[ \t]*=/ { sub(/^[^=]*=[ \t]*/, ""); print; exit }' "$conf")"
        LIVE_AUTOLOGIN_SESSION="${LIVE_AUTOLOGIN_SESSION:-$session}"
        strip_ini_section "$conf" "Autologin"
    done
    for conf in "$TARGETDIR/etc/lightdm/lightdm.conf" "$TARGETDIR"/etc/lightdm/lightdm.conf.d/*.conf \
                "$TARGETDIR"/usr/share/lightdm/lightdm.conf.d/*.conf; do
        [ -f "$conf" ] || continue
        session="$(sed -nE 's/^[[:space:]]*autologin-session[[:space:]]*=[[:space:]]*//p' "$conf" | head -n1)"
        LIVE_AUTOLOGIN_SESSION="${LIVE_AUTOLOGIN_SESSION:-$session}"
        sed -i -E '/^[[:space:]]*autologin-(user|user-timeout|session|guest)[[:space:]]*=/d' "$conf"
    done
}

# Nombre (sin .desktop) de la sesión instalada que usará el auto-login: la del
# live y, si no está, la primera de AUTOLOGIN_SESSIONS. Vacío si no hay ninguna.
pick_autologin_session() {
    local name dir
    for name in "${LIVE_AUTOLOGIN_SESSION%.desktop}" $AUTOLOGIN_SESSIONS; do
        [ -n "$name" ] || continue
        for dir in wayland-sessions xsessions; do
            [ -f "$TARGETDIR/usr/share/$dir/$name.desktop" ] && { echo "$name"; return 0; }
        done
    done
}

# El PAM de lightdm-autologin puede exigir pertenecer a un grupo concreto.
lightdm_autologin_group() {
    local grp
    grp="$(sed -nE 's/.*pam_succeed_if\.so.*ingroup[[:space:]]+([A-Za-z0-9_-]+).*/\1/p' \
        "$TARGETDIR/etc/pam.d/lightdm-autologin" 2>/dev/null | head -n1)"
    [ -n "$grp" ] || return 0
    chroot "$TARGETDIR" getent group "$grp" >/dev/null 2>&1 \
        || chroot "$TARGETDIR" groupadd -r "$grp" >/dev/null 2>&1
    chroot "$TARGETDIR" usermod -aG "$grp" "$1" >/dev/null 2>&1 || :
}

# Configura el inicio de sesión automático en el display manager soportado.
set_autologin() {
    local enabled="$(get_option AUTOLOGIN)"
    local manager="$(get_option DISPLAYMANAGER)"
    local userlogin="$(get_option USERLOGIN)"

    # Estado por defecto: sin auto-login. Borra el auto-login heredado del
    # live para que GDM, SDDM y LightDM no intenten entrar con el usuario ya eliminado.
    disable_gdm_autologin
    clear_live_autologin

    # Solo se activa si lo hubo pedido Y existe el usuario creado.
    if [ "$enabled" != "1" ] || [ -z "$userlogin" ]; then
        return 0
    fi
    local session
    session="$(pick_autologin_session)"

    case "$manager" in
        sddm)
            install -d "$TARGETDIR/etc/sddm.conf.d"
            cat > "$TARGETDIR/etc/sddm.conf.d/10-kron-autologin.conf" <<EOF
[Autologin]
User=$userlogin
${session:+Session=$session.desktop}
Relogin=false
EOF
            ;;
        lightdm)
            install -d "$TARGETDIR/etc/lightdm/lightdm.conf.d"
            cat > "$TARGETDIR/etc/lightdm/lightdm.conf.d/50-kron-autologin.conf" <<EOF
[Seat:*]
autologin-user=$userlogin
autologin-user-timeout=0
${session:+autologin-session=$session}
EOF
            lightdm_autologin_group "$userlogin"
            ;;
        gdm)
            local target_gdm_config
            if [ -d "$TARGETDIR/etc/gdm" ]; then
                install -d "$TARGETDIR/etc/gdm"
                target_gdm_config="$TARGETDIR/etc/gdm/custom.conf"
            else
                install -d "$TARGETDIR/etc/gdm3"
                target_gdm_config="$TARGETDIR/etc/gdm3/custom.conf"
            fi
            if [ ! -f "$target_gdm_config" ]; then
                printf '%s\n' "[daemon]" > "$target_gdm_config"
            elif ! grep -q '^\[daemon\]' "$target_gdm_config"; then
                printf '\n%s\n' "[daemon]" >> "$target_gdm_config"
            fi
            if grep -q '^AutomaticLoginEnable=' "$target_gdm_config"; then
                sed -i "s/^AutomaticLoginEnable=.*/AutomaticLoginEnable=true/" "$target_gdm_config"
            else
                sed -i '/^\[daemon\]/a AutomaticLoginEnable=true' "$target_gdm_config"
            fi
            if grep -q '^AutomaticLogin=' "$target_gdm_config"; then
                sed -i "s/^AutomaticLogin=.*/AutomaticLogin=$userlogin/" "$target_gdm_config"
            else
                sed -i "/^AutomaticLoginEnable=/a AutomaticLogin=$userlogin" "$target_gdm_config"
            fi
            ;;
        greetd)
            local greetd_config="$TARGETDIR/etc/greetd/config.toml"
            local launch_script="/usr/bin/launch-sway.sh"

            if [ -x "$TARGETDIR/usr/bin/xfwl4" ]; then
                launch_script="/usr/bin/launch-xfce.sh"
            fi

            if [ -f "$greetd_config" ]; then
                cat >> "$greetd_config" <<EOF

[initial_session]
command = "$launch_script"
user = "$userlogin"
EOF
            fi
            ;;
        *)
            echo "Autologin no configurado: no se detectó un display manager compatible."
            ;;
    esac
}

declare -A MIRRORS

# Formato: ["nombre-logico"]="URL"
MIRRORS["Default"]="https://repo-default.voidlinux.org/"
MIRRORS["Finland"]="https://repo-fi.voidlinux.org/"
MIRRORS["Germany"]="https://repo-de.voidlinux.org/"
MIRRORS["Global"]="https://repo-fastly.voidlinux.org/"
MIRRORS["USA"]="https://mirrors.summithq.com/voidlinux/"

set_mirror() {
    local MIRROR_KEY="$(get_option MIRROR)"
    local MIRROR_URL=${MIRRORS[$MIRROR_KEY]}

    # Solo configurar mirror si no es ISO local
    if [[ "$MIRROR_KEY" != "Default" ]] && [[ -n "$MIRROR_URL" ]]; then
        echo "Configuring mirror..."
        log_ui "MIRROR"

        if ! chroot "$TARGETDIR" xmirror -s "$MIRROR_URL"; then
            die "Error configuring mirror $MIRROR_KEY ($MIRROR_URL)"
        fi
        echo "Mirror configured: $MIRROR_KEY ($MIRROR_URL)"
    fi
}

update_system() {
    echo "Downloading system updates..."
    log_ui "UPDATE_DOWNLOAD"

    # Primera fase: descargar al caché, sin instalar todavía.
    if ! chroot "$TARGETDIR" xbps-install -Suy -d; then
        die "Error downloading system updates"
    fi

    echo "Installing downloaded updates..."
    log_ui "UPDATE_INSTALL"
    if ! chroot "$TARGETDIR" xbps-install -uy; then
        die "Error installing system updates"
    fi
    echo "System updated"
}

# Devuelve el paquete de driver NVIDIA que corresponde a una línea de lspci.
# Se usa el nombre en clave del chip (GP106, TU117...) y no el número comercial,
# porque este no identifica la arquitectura (una GTX 750 es Maxwell y una
# GTX 780 es Kepler, aunque ambas caerían en "700").
#   GF*                  Fermi (GTX 400/500)           -> nvidia390
#   GK*                  Kepler (GTX 600/700)          -> nvidia470
#   GM*, GP*, GV*        Maxwell, Pascal, Volta        -> nvidia580
#   TU*, GA*, AD*, GB*, GH*  Turing (GTX 16/RTX 20) y posteriores -> nvidia
#   "Device"             id ausente en pci.ids: GPU más nueva que la ISO -> nvidia
#   Resto (Tesla: G80, G9x, GT2xx y anteriores) -> ninguno, se usa nouveau
nvidia_driver_for_line() {
    local chip
    chip=$(echo "$1" | sed -nE 's/.*NVIDIA Corporation ([A-Za-z0-9]+).*/\1/p')

    case "$chip" in
        GF*)                         echo "nvidia390" ;;
        GK*)                         echo "nvidia470" ;;
        GM*|GP*|GV*)                 echo "nvidia580" ;;
        TU*|GA*|AD*|GB*|GH*|Device)  echo "nvidia" ;;
        *)                           echo "" ;;
    esac
}

get_nvidia_driver() {
    # Solo la GPU (no el dispositivo de audio HDMI de la tarjeta), la primera
    local info
    info=$(lspci | grep -iE 'VGA|3D controller|Display controller' | grep -i -m1 nvidia)

    if [ -n "$info" ]; then
        nvidia_driver_for_line "$info"
    fi
}

install_nvidia_driver() {
    local driver
    driver=$(get_nvidia_driver)

    if [ -n "$driver" ]; then
        echo "Installing NVIDIA driver: $driver..."
        log_ui "NVIDIA"
        chroot "$TARGETDIR" xbps-install -Sy "$driver" || die "Error installing driver $driver"
        echo "NVIDIA driver successfully installed"
    else
        echo "No compatible NVIDIA driver detected, nouveau/nvk will be used"
    fi
}

install_intel_microcodes() {
    echo "Installing Intel microcode..."
    log_ui "INTEL"
    chroot "$TARGETDIR" xbps-install -Sy intel-ucode || die "Failure when installing Intel microcode"
    echo "Intel microcodes installed correctly"
}

# Instalación completa: instala los paquetes declarados en packages-full.txt
# (junto a este script). Formato: nombres de xbps separados por espacios o
# saltos de línea; '#' comenta hasta fin de línea.
PACKAGES_FILE="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/packages-full.txt"

read_full_packages() {
    [ -r "$PACKAGES_FILE" ] || return 0
    sed -e 's/#.*$//' "$PACKAGES_FILE" | tr -s '[:space:]' '\n' | grep -E '^[A-Za-z0-9._+-]+$' | awk '!seen[$0]++'
}

install_full_packages() {
    local pkgs=() pkg
    while IFS= read -r pkg; do
        [ -n "$pkg" ] && pkgs+=("$pkg")
    done < <(read_full_packages)

    if [ "${#pkgs[@]}" -eq 0 ]; then
        echo "Full install: no packages declared in $PACKAGES_FILE, skipping"
        return 0
    fi

    echo "Installing full-install packages (${#pkgs[@]}): ${pkgs[*]}"
    log_ui "PACKAGES"
    if chroot "$TARGETDIR" xbps-install -Sy "${pkgs[@]}"; then
        echo "Full-install packages installed correctly"
        return 0
    fi

    # Un nombre mal escrito no debe tumbar toda la instalación: reintentar uno a uno
    echo "WARNING: bulk install failed, retrying package by package..."
    local failed=()
    for pkg in "${pkgs[@]}"; do
        chroot "$TARGETDIR" xbps-install -Sy "$pkg" || failed+=("$pkg")
    done
    if [ "${#failed[@]}" -gt 0 ]; then
        echo "WARNING: could not install: ${failed[*]}"
    fi
}

install_extra_software() {
    local update=$(get_option UPDATE)
    local nvidia=$(get_option NVIDIA)
    local intel=$(get_option INTEL)
    local full=$(get_option FULLINSTALL)

    if [ "$update" = "1" ]; then
        update_system

        if [ "$nvidia" = "1" ]; then
            install_nvidia_driver
        fi

        if [ "$intel" = "1" ]; then
            install_intel_microcodes
        fi

        if [ "$full" = "1" ]; then
            install_full_packages
        fi
    else
        echo "Offline installer: the system will not be updated"
    fi
}

# Detectar el ESP montado en el sistema destino (o cadena vacía).
find_esp() {
    findmnt -rno TARGET "$TARGETDIR/boot/efi" 2>/dev/null || true
}

# UUID y fstype del sistema de archivos raíz, leyendo el config generado
# por Python (líneas "MOUNTPOINT <dev> <fstype> <size> <mntpt> <mkfs>").
get_root_info() {
    local line uuid_dev
    line="$(grep -E '^MOUNTPOINT .* / ' "$CONF_FILE" | head -n1)"
    ROOT_DEV=$(echo "$line" | awk '{print $2}')
    ROOT_FSTYPE=$(echo "$line" | awk '{print $3}')
    uuid_dev="$ROOT_DEV"
    if [ "$USE_LUKS" = "1" ] && [ -e "$ROOT_MAPPER_DEV" ]; then
        # UUID del filesystem DENTRO del contenedor: es el que el kernel
        # monta como root tras el desbloqueo del initramfs.
        uuid_dev="$ROOT_MAPPER_DEV"
    fi
    ROOT_UUID=$(blkid -s UUID -o value "$uuid_dev" 2>/dev/null)
    [ -n "$ROOT_UUID" ] || die "Could not determine UUID of root partition $ROOT_DEV"
}

# Devuelve el nodo de dispositivo de la partición N del disco $1
# (/dev/sda + 2 -> /dev/sda2; /dev/nvme0n1 + 2 -> /dev/nvme0n1p2).
part_node() {
    local dev="$1" n="$2" node
    node="$(lsblk -lnpo NAME,PARTN "$dev" 2>/dev/null | awk -v n="$n" '$2==n {print $1; exit}')"
    if [ -z "$node" ]; then
        case "$dev" in
            *[0-9]) node="${dev}p${n}" ;;
            *)      node="${dev}${n}" ;;
        esac
    fi
    echo "$node"
}

# Imprime la primera partición EF02 válida para Limine
# sin filesystem reconocible y de tamaño suficiente.
# Vacío si no hay ninguna.
find_bios_boot_part() {
    local dev="$1" n node size fs
    local max_bytes=$((16 * 1024 * 1024))   # una BIOS boot real mide ~1 MiB
    local min_bytes=$((32 * 1024))          # Limine necesita >= 32 KiB

    for n in $(sgdisk -p "$dev" 2>/dev/null | \
        awk '{for (i=2; i<=NF; i++) if (toupper($i)=="EF02") {print $1; break}}'); do
        node="$(part_node "$dev" "$n")"
        [ -b "$node" ] || continue

        size="$(blockdev --getsize64 "$node" 2>/dev/null || echo 0)"
        if [ "$size" -lt "$min_bytes" ] || [ "$size" -gt "$max_bytes" ]; then
            echo "NOTE: se ignora $node (tipo EF02, tamaño $size bytes): no parece una partición BIOS boot." >&2
            continue
        fi

        fs="$(blkid -p -o value -s TYPE "$node" 2>/dev/null)"
        if [ -n "$fs" ]; then
            echo "NOTE: se ignora $node (tipo EF02 pero contiene un filesystem '$fs')." >&2
            continue
        fi

        echo "$n"
        return 0
    done
}

# Fallo del arranque BIOS. En UEFI es solo un respaldo opcional: avisa ($1) y
# deja continuar, porque el arranque UEFI ya está listo. En BIOS puro es
# obligatorio: aborta con el error $2.
bios_boot_failed() {
    if [ -n "$EFI_SYSTEM" ]; then
        echo "WARNING: $1" >&2
    else
        die "$2"
    fi
}

# Arranque dual: añade Windows al menú y registra CuerdOS en el firmware, que
# de lo contrario seguiría arrancando directamente el otro sistema.
setup_dualboot() {
    local esp="$1" loader="$2" part guid tmp node disk num
    tmp="$(mktemp -d)" || return 0
    for part in $(lsblk -lnpo NAME,FSTYPE | awk '$2=="vfat" {print $1}'); do
        mount -o ro "$part" "$tmp" 2>/dev/null || continue
        if [ -f "$tmp/EFI/Microsoft/Boot/bootmgfw.efi" ]; then
            guid="$(blkid -s PARTUUID -o value "$part")"
            printf '\n/Windows\n    protocol: efi\n    path: guid(%s):/EFI/Microsoft/Boot/bootmgfw.efi\n' \
                "$guid" >> "$esp/limine.conf"
            umount "$tmp"
            break
        fi
        umount "$tmp"
    done
    rmdir "$tmp"

    node="$(findmnt -rno SOURCE "$esp")"
    disk="/dev/$(lsblk -no PKNAME "$node" | head -n1)"
    num="$(lsblk -no PARTN "$node" | head -n1)"
    efibootmgr --create --disk "$disk" --part "$num" --label CuerdOS \
        --loader "\\EFI\\BOOT\\$loader" \
        || echo "WARNING: efibootmgr failed; choose CuerdOS in the firmware boot menu" >&2
}

# Instalar Limine: binarios EFI/BIOS desde el instalador; kernels, initramfs
# y limine.conf los gestiona el hook de kernel del sistema (40-limine-sync),
# el mismo que se ejecuta después en cada actualización de kernel.
set_bootloader() {
    local dev="$(get_option BOOTLOADER)" kernel kver ESP_MNT pattern efi_binary
    local stage2_part=""
    local hook="/etc/kernel.d/post-install/40-limine-sync"

    if [ "$dev" = "none" ] || [ -z "$dev" ]; then return; fi

    # UUID/fstype de la partición raíz (desde el config + blkid)
    get_root_info

    # Kernel de CuerdOS (con fallback a cualquier vmlinuz si no hay match de marca)
    for pattern in 'vmlinuz-*cuerdos*' 'vmlinuz-*'; do
        kernel="$(find "$TARGETDIR/boot" -maxdepth 1 -type f \
            -name "$pattern" | sort -V | tail -n1)"
        [ -n "$kernel" ] && break
    done
    if [ -z "$kernel" ]; then
        die "Could not find CuerdOS kernel"
    fi
    kver="$(basename "$kernel")"
    kver="${kver#vmlinuz-}"

    if [ ! -f "$TARGETDIR/boot/initramfs-${kver}.img" ]; then
        die "Could not find initramfs for vmlinuz-${kver}"
    fi

    # Regenerar el initramfs SIEMPRE en el chroot.
    local -a dracut_args=(--force --quiet)
    if [ "$USE_LUKS" = "1" ]; then
        dracut_args+=(--add crypt)
    fi
    echo "Regenerating initramfs (dracut)..."
    chroot "$TARGETDIR" dracut "${dracut_args[@]}" \
        "/boot/initramfs-${kver}.img" "${kver}" \
        || die "Error regenerating initramfs"

    # Limine solo lee FAT32/ISO9660: el ESP es obligatorio como partición
    # de arranque (kernels, initramfs y limine.conf viven ahí).
    ESP_MNT="$(find_esp)"
    if [ -z "$ESP_MNT" ]; then
        die "Limine requiere una partición EFI (FAT32) montada en /boot/efi"
    fi

    # Parámetros de kernel persistentes: los lee limine-update en cada
    # regeneración (también en futuras actualizaciones de kernel).
    install -d "$TARGETDIR/etc/default"
    if [ "$USE_LUKS" = "1" ]; then
        printf 'EXTRA_CMDLINE="quiet splash rd.luks.uuid=%s"\n' \
            "$ROOT_LUKS_UUID" > "$TARGETDIR/etc/default/limine"
    else
        printf 'EXTRA_CMDLINE="quiet splash"\n' > "$TARGETDIR/etc/default/limine"
    fi
    chmod 644 "$TARGETDIR/etc/default/limine"

    # Binario EFI (ruta de arranque por defecto en UEFI). Un firmware de 32 bits
    # solo busca BOOTIA32.EFI; en cualquier otro caso se usa BOOTX64.EFI.
    efi_binary=BOOTX64.EFI
    if [ "$EFI_FW_BITS" = "32" ]; then
        efi_binary=BOOTIA32.EFI
    fi
    install -d "$ESP_MNT/EFI/BOOT"
    install -m 644 "$TARGETDIR/usr/share/limine/$efi_binary" \
        "$ESP_MNT/EFI/BOOT/$efi_binary" || die "Error installing Limine EFI binary"

    # Stage 3 para arranque BIOS: sin este fichero en una partición FAT,
    # el stage 2 de la MBR muere con "Stage 3 file not found".
    install -m 644 "$TARGETDIR/usr/share/limine/limine-bios.sys" \
        "$ESP_MNT/limine-bios.sys" || die "Error copying limine-bios.sys to ESP"

    # Kernels, initramfs, splash y limine.conf: el mismo hook que usa el sistema
    # instalado. ROOT_UUID se pasa explícitamente porque dentro del chroot
    # findmnt no resuelve de forma fiable el UUID (sobre todo con LUKS).
    [ -x "$TARGETDIR$hook" ] || die "Kernel hook not found or not executable: $hook"
    chroot "$TARGETDIR" env ROOT_UUID="$ROOT_UUID" "$hook" \
        || die "Error running Limine kernel hook ($hook)"
    [ -s "$ESP_MNT/limine.conf" ] || die "Limine kernel hook did not generate limine.conf"

    # --- Stage 1/2 para arranque BIOS (híbrido: también bajo UEFI) ---
    if [ "$(blkid -s PTTYPE -o value "$dev" 2>/dev/null)" = "gpt" ]; then
        # GPT: Limine exige una partición BIOS boot (EF02) vacía para stage 2
        stage2_part="$(find_bios_boot_part "$dev")"
        if [ -n "$stage2_part" ]; then
            chroot "$TARGETDIR" limine bios-install "$dev" "$stage2_part" \
                || bios_boot_failed \
                    "falló limine bios-install en $dev (partición $stage2_part): sin arranque BIOS de respaldo." \
                    "Error installing Limine BIOS stage 2 on $dev partition $stage2_part"
        else
            bios_boot_failed \
                "GPT sin partición BIOS boot (EF02) válida: no habrá arranque BIOS de respaldo." \
                "GPT en modo BIOS requiere una partición BIOS boot (EF02) vacía de al menos 32KiB"
        fi
    else
        chroot "$TARGETDIR" limine bios-install "$dev" \
            || bios_boot_failed \
                "falló limine bios-install en $dev: sin arranque BIOS de respaldo." \
                "Error installing Limine BIOS on $dev"
    fi

    [ "$(get_option DUALBOOT)" = "1" ] && setup_dualboot "$ESP_MNT" "$efi_binary"

    echo "Limine installed successfully"
}

# --- 5. ORQUESTACIÓN PRINCIPAL ---

# Validaciones previas
if [ "$(id -u)" != "0" ]; then
    echo "This script must be run as root." >&2
    exit 1
fi

if [ ! -f "$CONF_FILE" ]; then
    die "$CONF_FILE was not found. The Python frontend must generate it first."
fi

log_ui "INIT"
echo "Log started at $LOG"

# Cifrado opcional de la raíz (LUKS2): validar prerrequisitos cuanto antes
# para no llegar a mitad de instalación con un fallo evitable.
if [ "$(get_option LUKS)" = "1" ]; then
    USE_LUKS=1
    command -v cryptsetup >/dev/null 2>&1 \
        || die "LUKS requested but cryptsetup is not installed in the live ISO"
fi

# dracut es obligatorio siempre: el initramfs se regenera en todas las
# instalaciones para que incluya los drivers del disco del equipo destino.
command -v dracut >/dev/null 2>&1 \
    || die "dracut is not installed in the live ISO (required to regenerate the initramfs)"

# Paso 1: Discos
log_ui "CREATE_FS"
create_filesystems

# Paso 2: Instalación Base
log_ui "COPY"
copy_rootfs

# Paso 3: Configuración
log_ui "REGIONAL_CONFIG"
mount_filesystems
install -Dm644 "$TARGET_FSTAB" "$TARGETDIR/etc/fstab"
if awk '$2=="/tmp" {f=1} END {exit !f}' "$TARGET_FSTAB"; then
    chmod 1777 "$TARGETDIR/tmp"
else
    echo "tmpfs /tmp tmpfs defaults,nosuid,nodev 0 0" >> "$TARGETDIR/etc/fstab"
fi
touch "$TARGETDIR/etc/cuerdos-release"

if [ "$USE_LUKS" = "1" ]; then
    # Desbloqueo en el arranque: crypttab apunta al UUID crudo del contenedor
    echo "kron-root UUID=$ROOT_LUKS_UUID none luks" > "$TARGETDIR/etc/crypttab"
    chmod 600 "$TARGETDIR/etc/crypttab"
fi

set_keymap
set_locale
set_plasma_language
set_desktop_configs
set_timezone
set_hostname

# Mirrors y drivers propietarios
set_mirror
install_extra_software

log_ui "USER_CONFIG"
set_rootpassword
set_useraccount
set_regreet_state
set_autologin

# Paso 4: Bootloader (Limine)
log_ui "BOOTLOADER"
set_bootloader

# Paso 5: Finalizar
chroot "$TARGETDIR" xbps-remove -Ooy kron-installer >/dev/null 2>&1

log_ui "FINISH"
sync
umount_filesystems
rm -f "$TARGET_FSTAB"
rm -f "$CONF_FILE"

log_ui "DONE"

exit 0
