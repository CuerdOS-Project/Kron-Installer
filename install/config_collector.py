import re
from utils import alongside

from PySide6.QtWidgets import QMessageBox
from PySide6.QtCore import QObject

from utils.system_utils import SystemDetector
from utils.partition_model import LayoutModel, ModelError


class InstallerConfigCollector(QObject):
    def __init__(self, parent, paginas, system_data):
        super().__init__(parent)
        self.parent = parent
        self.paginas = paginas
        self.system_data = system_data
        
    def collect_data(self):
        data = {}
        try:
            # --- 1. Idiomas ---
            pag_idiomas = self.paginas["idiomas"]

            data["LOCALE"] = pag_idiomas.idioma_combo.currentData()
            tz_region = pag_idiomas.region_combo.currentData() or pag_idiomas.region_combo.currentText()
            tz_city = pag_idiomas.ciudad_combo.currentText()
            data["TIMEZONE"] = f"{tz_region}/{tz_city}"
            data["KEYMAP"] = pag_idiomas.teclado_combo.currentData()

            # --- 2. Usuarios ---
            pag_usuarios = self.paginas["usuarios"]

            # Validar que las contraseñas coincidan antes de continuar
            if not pag_usuarios.validate_passwords():
                QMessageBox.warning(
                    self.parent,
                    self.tr("Error en contraseñas"),
                    self.tr("Las contraseñas no coinciden o están vacías. Por favor, verifica los campos de contraseña."),
                )
                return None

            data["HOSTNAME"] = pag_usuarios.nombre_equipo.text().strip()
            data["USERLOGIN"] = pag_usuarios.user_name.text().strip()
            data["USERNAME"] = pag_usuarios.username_name.text()
            data["USERPASSWORD"] = pag_usuarios.user_pass.text()
            data["ROOTPASSWORD"] = pag_usuarios.root_pass.text()
            data["USERGROUPS"] = "wheel,audio,video,users,network,optical,cdrom"
            data["DISPLAYMANAGER"] = self.system_data.get("display_manager", "")
            data["AUTOLOGIN"] = "1" if pag_usuarios.autologin_check.isChecked() else "0"

            # Validación campos obligatorios
            required_fields = {
                "HOSTNAME" : self.tr("Nombre del equipo (hostname)"),
                "USERLOGIN": self.tr("Usuario (login)"),
                "USERNAME": self.tr("Nombre completo"),
                "USERPASSWORD": self.tr("Contraseña del usuario"),
                "ROOTPASSWORD": self.tr("Contraseña de root"),
            }
            missing = [label for key, label in required_fields.items() if not data[key]]
            if missing:
                QMessageBox.warning(
                    self.parent,
                    self.tr("Faltan datos"),
                    self.tr("Debes completar los siguientes campos:\n\n- ")
                    + "\n- ".join(missing),
                )
                return None

            # Validación de campos mal introducidos
            hostname = data["HOSTNAME"]
            userlogin = data["USERLOGIN"]
            user_pass = data["USERPASSWORD"]
            root_pass = data["ROOTPASSWORD"]

            hostname_re = re.compile(r'^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$')
            user_re = re.compile(r'^[a-z_][a-z0-9_-]*$')

            if hostname.lower() != hostname or not hostname_re.match(hostname):
                QMessageBox.warning(
                    self.parent,
                    self.tr("Hostname inválido"),
                    self.tr(
                        "El nombre del equipo solo puede contener letras minusculas,\n"
                        "numeros y guiones, y no puede empezar ni terminar con un guion."
                    ),
                )
                return None

            if userlogin.lower() != userlogin or not user_re.match(userlogin):
                QMessageBox.warning(
                    self.parent,
                    self.tr("Usuario inválido"),
                    self.tr(
                        "El nombre de usuario solo puede contener letras minusculas,\n"
                        "numeros, guiones y guiones bajos, y no puede contener espacios."
                    ),
                )
                return None

            # useradd -c (nombre completo) rechaza ':' y los caracteres de control
            fullname = data["USERNAME"]
            if ":" in fullname or any(ord(c) < 32 for c in fullname):
                QMessageBox.warning(
                    self.parent,
                    self.tr("Nombre inválido"),
                    self.tr("El nombre completo no puede contener el carácter ':'."),
                )
                return None

            for key, label, pwd in [
                ("USERPASSWORD", self.tr("Contraseña del usuario"), user_pass),
                ("ROOTPASSWORD", self.tr("Contraseña de root"), root_pass),
            ]:
                if pwd.strip() != pwd:
                    QMessageBox.warning(
                        self.parent,
                        self.tr("Contraseña inválida"),
                        self.tr("{label} no puede empezar ni terminar con espacios.").format(label = label),
                    )
                    return None

                if len(pwd) < 4:
                    QMessageBox.warning(
                        self.parent,
                        self.tr("Contraseña demasiado corta"),
                        self.tr("{label} debe tener al menos 4 caracteres.").format(label = label),
                    )
                    return None

            # --- 3. Repo y software ---
            pag_mirrors = self.paginas["mirrors"]

            mirror_key = pag_mirrors.mirror_combo.currentData() or "Local"
            data["MIRROR"] = mirror_key
            # ISO local es deliberadamente la opción predeterminada: no se descarga
            # ni se instala nada desde repositorios durante esta instalación.
            data["UPDATE"] = "0" if mirror_key == "Local" else ("1" if self.system_data.get("net", True) else "0")
            data["NVIDIA"] = "1" if pag_mirrors.chk_nvidia.isChecked() else "0"
            data["INTEL"] = "1" if pag_mirrors.chk_intel.isChecked() else "0"
            # Instalación completa: instala los paquetes de install/packages-full.txt
            data["FULLINSTALL"] = "1" if (pag_mirrors.is_full() and data["UPDATE"] == "1") else "0"

            # --- 4. Discos ---
            pag_discos = self.paginas["discos"]

            # --- Cifrado LUKS2 (opcional, casilla en la página de discos) ---
            data["LUKS"] = "1" if pag_discos.luks_check.isChecked() else "0"
            if data["LUKS"] == "1":
                ok, msg = pag_discos.validate_luks()
                if not ok:
                    QMessageBox.warning(
                        self.parent, self.tr("Error en el cifrado"), msg
                    )
                    return None
                data["LUKSPASSWORD"] = pag_discos.luks_pass.text()
            else:
                data["LUKSPASSWORD"] = ""
            # --- Instalación rápida: el disco se particiona solo (EFI + raíz) ---
            # El particionado real lo hace el hilo de instalación, DESPUÉS de la
            # confirmación; aquí solo se calcula el plan.
            if pag_discos.is_alongside():
                page = pag_discos.along
                if not page.ready:
                    QMessageBox.warning(
                        self.parent, self.tr("Error"),
                        self.tr("Analiza primero la partición que quieres reducir."))
                    return None
                disk, part = page.selection()
                (data["PARTITIONS"], data["LAYOUT"], data["CHANGES"]) = alongside.build(
                    disk, part, page.divider.keep, pag_discos.quick_fs())
                data["BOOTLOADER"] = disk.path
                data["DUALBOOT"] = "1"
                return data

            if pag_discos.is_quick():
                disk = pag_discos.quick_disk()
                if not disk:
                    QMessageBox.warning(
                        self.parent, self.tr("Error"),
                        self.tr("Selecciona el disco donde instalar."),
                    )
                    return None
                # Mismo particionado que el botón «Autoparticionar» del editor:
                # un modelo nuevo (no toca el del editor manual) con ESP + raíz,
                # que luego aplica install/apply_layout.py como en el modo manual.
                editor = pag_discos.editor
                model = LayoutModel(efi=SystemDetector.detect_efi(), demo=editor.model.demo)
                model.load(SystemDetector.lsblk_layout())
                try:
                    if disk not in model.disks:
                        raise ModelError("no_such_disk", disk=disk)
                    model.autopart(disk, pag_discos.quick_fs(),
                                   nvidia=SystemDetector.has_nvidia())
                except ModelError as e:
                    QMessageBox.warning(
                        self.parent, self.tr("No se puede particionar"),
                        editor.text_for(e.code, e.params))
                    return None
                data["PARTITIONS"] = model.partitions_config()
                data["LAYOUT"] = model.plan()
                data["CHANGES"] = model.changes()
                data["AUTOPART_DISK"] = disk     # solo marca el modo «rápida» (pantalla de revisión)
                data["BOOTLOADER"] = disk
                return data

            # --- Modo manual: el editor (estilo ubiquity) ya tiene el esquema ---
            # Los cambios de tabla se aplican al instalar (install/apply_layout.py);
            # aquí solo se valida y se traduce al formato PARTITIONS del backend.
            editor = pag_discos.editor
            editor.set_luks(data["LUKS"] == "1")
            errors = editor.error_texts()
            if errors:
                QMessageBox.warning(
                    self.parent,
                    self.tr("Particionado incompleto"),
                    self.tr("Corrige lo siguiente antes de instalar:\n\n- ")
                    + "\n- ".join(errors),
                )
                return None

            data["PARTITIONS"] = editor.model.partitions_config()
            data["LAYOUT"] = editor.model.plan()          # {} si no hay que tocar tablas
            data["CHANGES"] = editor.model.changes()      # para la pantalla de confirmación
            data["BOOTLOADER"] = editor.bootloader()

            return data

        except Exception as e:
            QMessageBox.critical(self.parent, self.tr("Error"), self.tr("Error procesando datos: ") + str(e))
            return None