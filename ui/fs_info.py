from PySide6.QtCore import QCoreApplication, QT_TRANSLATE_NOOP

_RECOMMENDED = ("btrfs", "ext4")
_NAMES = {"btrfs": "Btrfs", "ext4": "Ext4", "xfs": "XFS", "f2fs": "F2FS", "ext3": "Ext3", "ext2": "Ext2"}

_QUICK = {
    "btrfs": QT_TRANSLATE_NOOP("FsInfo", "Guarda puntos de restauración (snapshots) antes de actualizar y comprime los datos para ahorrar espacio."),
    "ext4": QT_TRANSLATE_NOOP("FsInfo", "El clásico: estable y sencillo. Buena opción para casi todo el mundo."),
    "xfs": QT_TRANSLATE_NOOP("FsInfo", "Para archivos muy grandes (vídeos, máquinas virtuales, imágenes de disco). Una vez creado, no se puede reducir de tamaño."),
}

_USE = {
    "ext4": QT_TRANSLATE_NOOP("FsInfo", "Uso general, estable y compatible. Sirve para / y /home."),
    "btrfs": QT_TRANSLATE_NOOP("FsInfo", "Para / o /home si quieres snapshots y funciones avanzadas."),
    "xfs": QT_TRANSLATE_NOOP("FsInfo", "Para datos pesados o máquinas virtuales. Solo puede crecer, no encoger."),
    "f2fs": QT_TRANSLATE_NOOP("FsInfo", "Pensado para memorias flash: SSD y eMMC."),
    "ext3": QT_TRANSLATE_NOOP("FsInfo", "Solo por compatibilidad con sistemas antiguos."),
    "ext2": QT_TRANSLATE_NOOP("FsInfo", "Solo para compatibilidad o arranque muy sencillo. No tiene journaling."),
    "swap": QT_TRANSLATE_NOOP("FsInfo", "Espacio de respaldo en disco cuando se llena la RAM. También sirve para hibernar."),
    "efi": QT_TRANSLATE_NOOP("FsInfo", "Obligatoria en equipos modernos (UEFI) para guardar el gestor de arranque. Se monta en /boot/efi."),
    "biosboot": QT_TRANSLATE_NOOP("FsInfo", "Partición pequeña (unos MB) que solo hace falta al arrancar en modo BIOS/Legacy con tabla GPT."),
    "": QT_TRANSLATE_NOOP("FsInfo", "Deja la partición como está: sin formatear ni montar."),
}


def _t(text):
    return QCoreApplication.translate("FsInfo", text) if text else ""


def label(fs, upper=False):
    name = _NAMES.get(fs, fs)
    name = name.upper() if upper else name
    if fs in _RECOMMENDED:
        recommended = QCoreApplication.translate("FsInfo", "Recomendado")
        return f"{name} ({recommended})"
    return name


def quick_description(fs):
    return _t(_QUICK.get(fs, ""))


def use_description(use):
    return _t(_USE.get(use, ""))
