"""Modelo de particionado en memoria para el editor manual (estilo ubiquity).

Este módulo no toca ningún disco: describe el estado actual (leído de lsblk),
acumula los cambios que pide el usuario (nueva tabla, crear, borrar, usar como…)
y los convierte en:

  * ``partitions_config()``  → lista PARTITIONS que ya entiende el backend,
  * ``plan()``               → plan JSON que aplica ``install/apply_layout.py``
                               (como root, justo antes de instalar),
  * ``changes()``            → resumen legible para la pantalla de confirmación.

Los errores y avisos NO llevan texto: son códigos con parámetros
(``ModelError`` / ``Issue``) y la interfaz los traduce con ``self.tr``.

Unidades: todo el modelo trabaja en MiB enteros. El inicio de cada partición
nueva se alinea a 1 MiB y se reserva 1 MiB al final del disco (copia de la
GPT).
"""

import copy
import re
from dataclasses import dataclass, field

MIB = 1024 * 1024
START_MIB = 1          # primer MiB reservado (MBR / tabla GPT)
END_RESERVE_MIB = 1    # último MiB reservado (copia de la GPT)
MAX_MBR_PRIMARY = 4
MAX_GPT = 128

# Valores de "Utilizada como" (Part.use). "" = sin uso / no tocar.
FS_USES = ("ext4", "btrfs", "xfs", "f2fs", "ext3", "ext2")
ROLE_USES = ("swap", "efi", "biosboot")
ALL_USES = FS_USES + ROLE_USES
# Puntos de montaje sugeridos; el usuario puede escribir además una ruta propia.
MOUNTS = ("/", "/home", "/var", "/var/log", "/var/cache", "/tmp",
          "/opt", "/srv", "/usr/local", "/data")
EFI_MOUNT = "/boot/efi"
# Deben vivir en la raíz (arranque, initramfs) o son virtuales. /boot incluido:
# Limine no lee un /boot separado en ext4/btrfs.
_BLOCKED_TREES = ("/boot", "/etc", "/bin", "/sbin", "/lib", "/lib32", "/lib64",
                  "/dev", "/proc", "/sys", "/run")


def normalize_mount(path):
    """Quita espacios exteriores y barras repetidas o finales."""
    path = re.sub(r"/+", "/", (path or "").strip())
    return path.rstrip("/") or path


def valid_mount(path):
    """¿Se puede montar una partición en ``path``?"""
    if path == "/":
        return True
    # Sin espacios ni metacaracteres: el backend separa los campos por espacios.
    if not re.fullmatch(r"(/[A-Za-z0-9._-]+)+", path):
        return False
    if path == "/usr" or any(s in (".", "..") for s in path.split("/")):
        return False
    return not any(path == t or path.startswith(t + "/") for t in _BLOCKED_TREES)


def _always_format(mount):
    """La raíz y los datos del sistema no pueden reutilizar contenido antiguo."""
    return mount in ("/", "/tmp", "/var") or mount.startswith("/var/")

# Tamaño de la ESP que crea el particionado automático (MiB): los drivers y el
# initramfs de NVIDIA ocupan más espacio en /boot. Única fuente de esta regla.
ESP_DEFAULT_MIB = 1024
ESP_NVIDIA_MIB = 2048


def esp_mib(nvidia=False):
    return ESP_NVIDIA_MIB if nvidia else ESP_DEFAULT_MIB


# Tamaños mínimos (MiB)
EFI_MIN_MIB = 256
EFI_RECOMMENDED_MIB = 512
ROOT_MIN_MIB = 8 * 1024
BIOSBOOT_MAX_MIB = 16            # el backend ignora EF02 mayores de 16 MiB

# Tipos de partición
GPT_TYPE = {
    "linux": "0fc63daf-8483-4772-8e79-3d69d8477de4",
    "swap": "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f",
    "efi": "c12a7328-f81f-11d2-ba4b-00a0c93ec93b",
    "biosboot": "21686148-6449-6e6f-744e-656564454649",
}
GPT_SGDISK = {"linux": "8300", "swap": "8200", "efi": "ef00", "biosboot": "ef02"}
MBR_TYPE = {"linux": "83", "swap": "82", "efi": "ef"}
MBR_EXTENDED = {"0x5", "0xf", "0x85", "5", "f", "85"}


class ModelError(Exception):
    """Operación rechazada. ``code`` identifica el motivo; ``params`` los datos."""

    def __init__(self, code, **params):
        super().__init__(code)
        self.code = code
        self.params = params


@dataclass
class Issue:
    code: str
    severity: str            # "error" | "warning"
    params: dict = field(default_factory=dict)


def partition_path(disk, number):
    """/dev/sda -> /dev/sda1 ; /dev/nvme0n1 -> /dev/nvme0n1p1."""
    return f"{disk}{'p' if disk[-1:].isdigit() else ''}{number}"


def fs_of(use):
    """Sistema de archivos que resulta de un 'Utilizada como'."""
    return {"efi": "vfat", "swap": "swap", "biosboot": "", "": ""}.get(use, use)


def role_of(use):
    return {"swap": "swap", "efi": "efi", "biosboot": "biosboot"}.get(use, "linux")


@dataclass
class Part:
    pid: int
    number: int
    start: int                 # MiB
    end: int                   # MiB (exclusivo)
    new: bool = False
    orig_fs: str = ""
    label: str = ""
    mounted: str = ""          # punto de montaje REAL ahora mismo ("" = libre)
    ptype: str = ""
    size_bytes: int = 0
    extended: bool = False
    logical: bool = False
    use: str = ""
    mount: str = ""
    fmt: bool = False

    @property
    def size_mib(self):
        return self.end - self.start


@dataclass
class Disk:
    path: str
    model: str
    size_bytes: int
    table: str = ""            # "gpt" | "dos" | "" (sin tabla)
    parts: list = field(default_factory=list)
    removed: list = field(default_factory=list)   # particiones existentes borradas
    new_table: bool = False
    table_kind: str = ""       # tipo efectivo tras los cambios
    busy: bool = False         # algún volumen montado (p.ej. el USB live)

    @property
    def total_mib(self):
        return self.size_bytes // MIB

    @property
    def usable_end(self):
        return self.total_mib - END_RESERVE_MIB


def _mounted_in(node):
    """Primer punto de montaje real (no swap) en un nodo lsblk o sus hijos."""
    mps = node.get("mountpoints")
    if mps is None:
        mps = [node.get("mountpoint")]
    for mp in mps or []:
        if mp and mp != "[SWAP]":
            return mp
    for ch in node.get("children", []) or []:
        mp = _mounted_in(ch)
        if mp:
            return mp
    return ""


class LayoutModel:
    def __init__(self, efi=True, demo=False):
        self.efi = efi              # el firmware es UEFI
        self.demo = demo            # en demo no se bloquea nada por "montado"
        self.disks = {}
        self._snapshot = None
        self._snapshot_state = None
        self._next_pid = 1
        self.luks = False

    # ------------------------------------------------------------------ carga

    def default_table(self):
        return "gpt" if self.efi else "dos"

    def load(self, lsblk_json, exclude=()):
        """Carga el estado real desde la salida JSON de ``lsblk -b -J``."""
        self.disks = {}
        self._next_pid = 1
        for node in lsblk_json.get("blockdevices", []):
            if node.get("type") != "disk":
                continue
            name = node.get("name", "")
            size = int(node.get("size") or 0)
            if name.startswith(("zram", "ram")) or size <= 0:
                continue
            path = node.get("path") or f"/dev/{name}"
            if path in exclude:
                continue
            pttype = (node.get("pttype") or "").lower()
            disk = Disk(
                path=path,
                model=(node.get("model") or "").strip() or "Disk",
                size_bytes=size,
                table=pttype if pttype in ("gpt", "dos") else "",
                busy=bool(_mounted_in(node)),
            )
            disk.table_kind = disk.table
            for ch in node.get("children", []) or []:
                if ch.get("type") != "part":
                    continue
                start_b = int(ch.get("start") or 0) * 512
                size_b = int(ch.get("size") or 0)
                number = ch.get("partn")
                if number is None:
                    m = re.search(r"(\d+)$", ch.get("name", ""))
                    number = int(m.group(1)) if m else 0
                ptype = (ch.get("parttype") or "").lower()
                part = Part(
                    pid=self._take_pid(),
                    number=int(number),
                    start=start_b // MIB,
                    end=-(-(start_b + size_b) // MIB),
                    orig_fs=(ch.get("fstype") or "").lower(),
                    label=(ch.get("label") or ch.get("partlabel") or "") or "",
                    mounted=_mounted_in(ch),
                    ptype=ptype,
                    size_bytes=size_b,
                    extended=(disk.table == "dos" and ptype in MBR_EXTENDED),
                    logical=(disk.table == "dos" and int(number) >= 5),
                )
                disk.parts.append(part)
            disk.parts.sort(key=lambda p: (p.start, p.number))
            self.disks[path] = disk
        self._take_snapshot()

    def _take_pid(self):
        pid = self._next_pid
        self._next_pid += 1
        return pid

    def _take_snapshot(self):
        self._snapshot = copy.deepcopy(self.disks)
        self._snapshot_state = self._state()

    def _state(self):
        out = []
        for path in sorted(self.disks):
            d = self.disks[path]
            out.append((
                path, d.new_table, d.table_kind,
                tuple(sorted(p.number for p in d.removed)),
                tuple(sorted(
                    (p.number, p.start, p.end, p.new, p.use, p.mount, p.fmt)
                    for p in d.parts)),
            ))
        return out

    def is_dirty(self):
        return self._state() != self._snapshot_state

    def revert(self):
        self.disks = copy.deepcopy(self._snapshot)

    # --------------------------------------------------------------- consultas

    def disk(self, path):
        return self.disks[path]

    def find(self, dev):
        for d in self.disks.values():
            for p in d.parts:
                if partition_path(d.path, p.number) == dev:
                    return d, p
        return None, None

    def dev(self, disk, part):
        return partition_path(disk.path, part.number)

    def free_regions(self, disk):
        """Huecos libres [(inicio, fin)) en MiB, alineados y de ≥ 1 MiB."""
        regions, cursor = [], START_MIB
        for p in sorted(disk.parts, key=lambda p: (p.start, p.number)):
            if p.start - cursor >= 1:
                regions.append((cursor, p.start))
            cursor = max(cursor, p.end)
        if disk.usable_end - cursor >= 1:
            regions.append((cursor, disk.usable_end))
        return regions

    def rows(self, disk):
        """Particiones y huecos ordenados por posición: [("part", p) | ("free", (a, b))]."""
        items = [("part", p, p.start) for p in disk.parts]
        items += [("free", r, r[0]) for r in self.free_regions(disk)]
        items.sort(key=lambda it: (it[2], 0 if it[0] == "part" else 1))
        return [(k, v) for k, v, _ in items]

    # ----------------------------------------------------------- comprobaciones

    def _check_free(self, disk, part=None):
        """No se tocan volúmenes montados (salvo en demo)."""
        if self.demo:
            return
        if part is not None and part.mounted:
            raise ModelError("busy", dev=self.dev(disk, part), mount=part.mounted)
        if part is None and disk.busy:
            raise ModelError("disk_busy", disk=disk.path)

    def _next_number(self, disk):
        used = {p.number for p in disk.parts}
        limit = MAX_GPT if (disk.table_kind or self.default_table()) == "gpt" else MAX_MBR_PRIMARY
        for n in range(1, limit + 1):
            if n not in used:
                return n
        if limit == MAX_MBR_PRIMARY:
            raise ModelError("mbr_max_primary")
        raise ModelError("gpt_max")

    def _check_use(self, disk, part, use, mount):
        """Valida un 'Utilizada como' para una partición (nueva o existente)."""
        kind = disk.table_kind or self.default_table()
        if use and use not in ALL_USES:
            raise ModelError("unsupported_use", use=use)
        if use in FS_USES:
            if not mount:
                raise ModelError("mount_required")
            if not valid_mount(mount):
                raise ModelError("mount_invalid", mount=mount)
        if use == "biosboot":
            if kind != "gpt":
                raise ModelError("biosboot_mbr")
            if part.size_mib > BIOSBOOT_MAX_MIB:
                raise ModelError("biosboot_size", max=BIOSBOOT_MAX_MIB)
            if not part.new and part.orig_fs:
                raise ModelError("biosboot_has_fs", fs=part.orig_fs)
        if part.extended and use:
            raise ModelError("extended_locked")
        # duplicados (un mismo punto de montaje / una sola EFI)
        want = EFI_MOUNT if use == "efi" else (mount if use in FS_USES else "")
        if want:
            for d in self.disks.values():
                for p in d.parts:
                    if p is part:
                        continue
                    other = EFI_MOUNT if p.use == "efi" else (p.mount if p.use in FS_USES else "")
                    if other == want:
                        raise ModelError("mount_dup", mount=want, dev=self.dev(d, p))

    def needs_format(self, part):
        if part.new:
            return True
        if part.use == "":
            return False
        if part.use in FS_USES and _always_format(part.mount):
            return True
        return fs_of(part.use) != part.orig_fs

    # --------------------------------------------------------------- operaciones

    def new_table(self, disk_path, kind=None):
        """Vacía el disco y deja una tabla nueva ('gpt' o 'dos')."""
        d = self.disks[disk_path]
        self._check_free(d)
        kind = kind or self.default_table()
        for p in d.parts:
            if not p.new:
                d.removed.append(p)
        d.parts = []
        d.new_table = True
        d.table_kind = kind

    def create(self, disk_path, region, size_mib, use="", mount="", at_end=False):
        """Crea una partición en un hueco libre ``region``. Devuelve la Part."""
        mount = normalize_mount(mount)
        d = self.disks[disk_path]
        if region not in self.free_regions(d):
            raise ModelError("no_such_space")
        rs, re_ = region
        if size_mib < 1 or size_mib > re_ - rs:
            raise ModelError("size_range", max=re_ - rs)
        if not d.table_kind:
            self.new_table(disk_path, self.default_table())   # disco sin tabla
        else:
            self._check_free(d)
        start = (re_ - size_mib) if at_end else rs
        part = Part(pid=self._take_pid(), number=self._next_number(d),
                    start=start, end=start + size_mib, new=True)
        self._check_use(d, part, use, mount)
        self._apply_use(part, use, mount, True)
        d.parts.append(part)
        d.parts.sort(key=lambda p: (p.start, p.number))
        return part

    def delete(self, disk_path, pid):
        d = self.disks[disk_path]
        part = next((p for p in d.parts if p.pid == pid), None)
        if part is None:
            return
        if part.extended and any(p.logical for p in d.parts):
            raise ModelError("extended_has_logical")
        if part.logical:
            raise ModelError("logical_locked")
        self._check_free(d, part)
        d.parts.remove(part)
        if not part.new:
            d.removed.append(part)

    def edit(self, disk_path, pid, use, mount="", fmt=None):
        """Cambia 'Utilizada como' / punto de montaje / formato de una partición."""
        mount = normalize_mount(mount)
        d = self.disks[disk_path]
        part = next(p for p in d.parts if p.pid == pid)
        self._check_free(d, part)
        self._check_use(d, part, use, mount)
        self._apply_use(part, use, mount, fmt)

    def _apply_use(self, part, use, mount, fmt):
        part.use = use
        part.mount = EFI_MOUNT if use == "efi" else (mount if use in FS_USES else "")
        if use in ("", "biosboot"):
            part.fmt = False
        elif self.needs_format(part):
            part.fmt = True                  # nueva, otro sistema de archivos o raíz
        else:
            part.fmt = bool(fmt)

    def autopart(self, disk_path, fs="btrfs", nvidia=False):
        """Disco entero: ESP (1 GiB, 2 GiB con NVIDIA) + raíz. Lo usan el editor y la instalación rápida."""
        d = self.disks[disk_path]
        self.new_table(disk_path, self.default_table())
        esp = esp_mib(nvidia)
        free = self.free_regions(d)
        if not free or free[0][1] - free[0][0] <= esp:
            raise ModelError("disk_too_small")
        self.create(disk_path, free[0], esp, "efi")
        free = self.free_regions(d)
        self.create(disk_path, free[0], free[0][1] - free[0][0], fs, "/")

    @staticmethod
    def _is_biosboot(p):
        """¿Es (o será) una partición BIOS boot válida para Limine?"""
        if p.use == "biosboot":
            return True
        return (p.use == "" and not p.new and p.ptype == GPT_TYPE["biosboot"]
                and p.size_mib <= BIOSBOOT_MAX_MIB and not p.orig_fs)

    # --------------------------------------------------------------- resultado

    def used_parts(self):
        """[(Disk, Part)] de las particiones con un uso asignado."""
        return [(d, p) for d in self.disks.values() for p in d.parts if p.use]

    def esp(self):
        for d, p in self.used_parts():
            if p.use == "efi":
                return d, p
        return None, None

    def root(self):
        for d, p in self.used_parts():
            if p.use in FS_USES and p.mount == "/":
                return d, p
        return None, None

    def partitions_config(self):
        """Lista PARTITIONS del backend: dev, point, fs, format."""
        out = []
        for d, p in self.used_parts():
            if p.use == "biosboot":
                continue
            fmt = "1" if (p.fmt or self.needs_format(p)) else "0"
            if p.use == "swap":
                out.append({"dev": self.dev(d, p), "point": "none", "fs": "swap", "format": fmt})
            elif p.use == "efi":
                out.append({"dev": self.dev(d, p), "point": EFI_MOUNT, "fs": "vfat", "format": fmt})
            else:
                out.append({"dev": self.dev(d, p), "point": p.mount, "fs": p.use, "format": fmt})
        return out

    def plan(self):
        """Plan JSON para install/apply_layout.py ({} si no hay que tocar tablas)."""
        disks = []
        for d in self.disks.values():
            creates = [p for p in d.parts if p.new]
            retype = []
            kind = d.table_kind
            for p in d.parts:
                if p.new or p.use not in ("efi", "biosboot"):
                    continue
                if kind == "gpt":
                    want = GPT_TYPE[role_of(p.use)]
                else:
                    want = "0x" + MBR_TYPE[role_of(p.use)] if p.use == "efi" else ""
                if want and p.ptype != want:
                    retype.append({"number": p.number, "role": role_of(p.use)})
            deletes = [] if d.new_table else sorted(p.number for p in d.removed)
            if not (d.new_table or creates or deletes or retype):
                continue
            disks.append({
                "disk": d.path,
                "table": kind,
                "new_table": d.new_table,
                "delete": deletes,
                "create": [
                    {"number": p.number, "start_mib": p.start, "size_mib": p.size_mib,
                     "role": role_of(p.use) if p.use else "linux"}
                    for p in sorted(creates, key=lambda p: p.number)
                ],
                "retype": retype,
            })
        return {"version": 1, "disks": disks} if disks else {}

    def changes(self):
        """Resumen de lo que se hará: lista de dicts (op, dev/disk, ...)."""
        out = []
        for d in self.disks.values():
            if d.new_table:
                out.append({"op": "new_table", "disk": d.path, "kind": d.table_kind})
            else:
                for p in sorted(d.removed, key=lambda p: p.number):
                    out.append({"op": "delete", "dev": self.dev(d, p), "size_mib": p.size_mib})
            for p in d.parts:
                if p.new:
                    out.append({"op": "create", "dev": self.dev(d, p), "size_mib": p.size_mib,
                                "use": p.use, "mount": p.mount})
        for d, p in self.used_parts():
            if not p.new and (p.fmt or self.needs_format(p)):
                out.append({"op": "format", "dev": self.dev(d, p), "use": p.use,
                            "mount": p.mount, "size_mib": p.size_mib})
        return out

    # -------------------------------------------------------------- validación

    def validate(self, bootloader=None):
        """Devuelve [Issue] con todo lo que impide (error) o desaconseja (warning) instalar."""
        issues = []
        rd, rp = self.root()
        ed, ep = self.esp()
        if rp is None:
            issues.append(Issue("no_root", "error"))
        elif rp.size_mib < ROOT_MIN_MIB:
            issues.append(Issue("root_small", "error", {"min": ROOT_MIN_MIB // 1024}))
        if ep is None:
            issues.append(Issue("no_efi", "error"))
        else:
            if ep.size_mib < EFI_MIN_MIB:
                issues.append(Issue("efi_small", "error", {"min": EFI_MIN_MIB}))
            elif ep.size_mib < EFI_RECOMMENDED_MIB:
                issues.append(Issue("efi_smallish", "warning", {"rec": EFI_RECOMMENDED_MIB}))
            if self.efi and (ed.table_kind or ed.table) != "gpt":
                issues.append(Issue("uefi_needs_gpt", "error", {"disk": ed.path}))
        if self.luks:
            for d, p in self.used_parts():
                if p.use == "swap" or (p.use in FS_USES and p.mount != "/"):
                    issues.append(Issue("luks_home_swap", "error", {"dev": self.dev(d, p)}))
        for d, p in self.used_parts():
            if p.use and not p.new and not self.demo and p.mounted:
                issues.append(Issue("busy_used", "error", {"dev": self.dev(d, p), "mount": p.mounted}))
            if p.use not in ("", "biosboot") and not p.new and self.needs_format(p) and not p.fmt:
                issues.append(Issue("needs_format", "error", {"dev": self.dev(d, p)}))
        # BIOS + GPT: Limine necesita una partición BIOS boot (EF02)
        if not self.efi and bootloader in self.disks:
            bd = self.disks[bootloader]
            if (bd.table_kind or bd.table) == "gpt" and not any(
                    self._is_biosboot(p) for p in bd.parts):
                issues.append(Issue("bios_gpt_needs_ef02", "error", {"disk": bd.path}))
        if bootloader is None or bootloader not in self.disks:
            issues.append(Issue("no_bootloader", "error"))
        elif ed is not None and ed.path != bootloader:
            issues.append(Issue("boot_not_esp_disk", "warning", {"disk": ed.path}))
        return issues
