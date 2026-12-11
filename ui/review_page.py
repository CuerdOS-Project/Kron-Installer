"""Resumen de todas las elecciones antes de instalar."""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from ui import icons, styles
from ui.title_widget import make_page_title

# Color del icono segun el tipo de cambio en disco / estado
_KIND_COLOR = {
    "wipe": "#ff8a8a",
    "delete": "#ff8a8a",
    "resize": "#f2c46d",
    "create": "#8fe3a8",
    "use": "#9fb7a7",
}


def _icon_label(name, size, color, object_name=None, box=None):
    lbl = QLabel()
    if object_name:
        lbl.setObjectName(object_name)
    if box:
        lbl.setFixedSize(box, box)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setPixmap(icons.pixmap(name, size, color, lbl.devicePixelRatioF()))
    return lbl


def _natural_key(text):
    """Orden numérico: /dev/sda2 antes que /dev/sda10."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text)]


class ReviewPage(QWidget):
    def __init__(self):
        super().__init__()
        self.config = None
        self._content = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(*styles.margins(32, 24, 32, 12))
        lay.setSpacing(0)

        self.titl = QLabel()
        self.titl.setObjectName("title")
        lay.addWidget(make_page_title(self.titl, "review"))
        lay.addSpacing(12)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("reviewScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)

    def translate_ui(self):
        self.titl.setText(self.tr("Revisa antes de instalar"))
        if self.config:
            self.show_config(self.config)

    # ------------------------------------------------------------------
    # Datos
    # ------------------------------------------------------------------
    def _partition_lines(self, c):
        """Devuelve [(tipo, texto)] con los cambios que se harán en los discos."""
        lines = []
        for ch in c.get("CHANGES", []):
            op = ch["op"]
            if op == "new_table":
                lines.append(("wipe", self.tr("Nueva tabla en {disk}: se borra todo el disco").format(disk=ch["disk"])))
            elif op == "delete":
                lines.append(("delete", self.tr("Eliminar {dev}").format(dev=ch["dev"])))
            elif op == "resize":
                lines.append(("resize", self.tr("Reducir {dev} de {old} MiB a {new} MiB").format(
                    dev=ch["dev"], old=ch["old_mib"], new=ch["size_mib"])))
            elif op == "create":
                lines.append(("create", self.tr("Crear {dev} ({size} MiB)").format(dev=ch["dev"], size=ch["size_mib"])))
        if c.get("AUTOPART_DISK"):
            lines.append(("wipe", self.tr("Nueva tabla en {disk}: se borra todo el disco").format(disk=c["AUTOPART_DISK"])))
        for p in sorted(c.get("PARTITIONS", []), key=lambda p: _natural_key(p["dev"])):
            fmt = p["format"] == "1"
            action = self.tr("formatear") if fmt else self.tr("conservar datos")
            lines.append(("create" if fmt else "use",
                          f"{p['dev']}  →  {p['point']}  ({p['fs']}, {action})"))
        return lines

    def _mode(self, config):
        if config.get("DUALBOOT") == "1":
            return ("columns", self.tr("Equilibrado, junto a otro sistema"),
                    self.tr("CuerdOS convivirá con tu sistema actual en el mismo disco."))
        if config.get("AUTOPART_DISK"):
            return ("zap", self.tr("Instalación rápida"),
                    self.tr("Se prepara el disco elegido de forma automática."))
        return ("sliders", self.tr("Manual"),
                self.tr("Se usará el esquema de particiones que has definido."))

    # ------------------------------------------------------------------
    # Piezas de interfaz
    # ------------------------------------------------------------------
    def _chip(self, on, yes, no):
        chip = QLabel(yes if on else no)
        chip.setObjectName("chipOn" if on else "chipOff")
        chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        return chip

    def _card(self, icon_name, title, rows):
        """rows: [(clave, valor | ('chip', bool))]"""
        card = QFrame()
        card.setObjectName("reviewCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(_icon_label(icon_name, 18, icons.TITLE_COLOR, "reviewCardIcon", 32))
        t = QLabel(title)
        t.setObjectName("reviewCardTitle")
        head.addWidget(t, 1)
        v.addLayout(head)
        v.addSpacing(8)

        for i, (key, value) in enumerate(rows):
            if i:
                sep = QFrame()
                sep.setObjectName("reviewSep")
                sep.setFixedHeight(1)
                v.addWidget(sep)
            row = QHBoxLayout()
            row.setContentsMargins(0, 5, 0, 5)
            row.setSpacing(12)
            k = QLabel(key)
            k.setMinimumHeight(24)
            k.setObjectName("reviewKey")
            row.addWidget(k)
            row.addStretch(1)
            if isinstance(value, tuple) and value[0] == "chip":
                row.addWidget(self._chip(value[1], self._yes, self._no))
            else:
                val = QLabel(str(value or "—"))
                val.setObjectName("reviewValue")
                val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                val.setWordWrap(True)
                val.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
                row.addWidget(val, 2)
            v.addLayout(row)
        v.addStretch(1)
        return card

    def _hero(self, icon_name, title, subtitle):
        hero = QFrame()
        hero.setObjectName("reviewHero")
        h = QHBoxLayout(hero)
        h.setContentsMargins(20, 16, 20, 16)
        h.setSpacing(16)
        h.addWidget(_icon_label(icon_name, 26, "#dff5e4", "reviewHeroIcon", 52))
        col = QVBoxLayout()
        col.setSpacing(2)
        cap = QLabel(self.tr("Tipo de instalación"))
        cap.setObjectName("reviewHeroCaption")
        ttl = QLabel(title)
        ttl.setObjectName("reviewHeroTitle")
        sub = QLabel(subtitle)
        sub.setObjectName("reviewHeroSub")
        sub.setWordWrap(True)
        col.addWidget(cap)
        col.addWidget(ttl)
        col.addWidget(sub)
        h.addLayout(col, 1)
        return hero

    def _changes_card(self, lines):
        card = QFrame()
        card.setObjectName("reviewCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(_icon_label("drive-harddisk", 18, icons.TITLE_COLOR, "reviewCardIcon", 32))
        t = QLabel(self.tr("Cambios en los discos"))
        t.setObjectName("reviewCardTitle")
        head.addWidget(t, 1)
        v.addLayout(head)
        v.addSpacing(8)

        icon_for = {"wipe": "alert-triangle", "delete": "trash", "resize": "shrink",
                    "create": "plus-circle", "use": "check-circle"}
        if not lines:
            lines = [("use", self.tr("No se modificarán los discos."))]
        for i, (kind, text) in enumerate(lines):
            if i:
                sep = QFrame()
                sep.setObjectName("reviewSep")
                sep.setFixedHeight(1)
                v.addWidget(sep)
            row = QHBoxLayout()
            row.setContentsMargins(0, 7, 0, 7)
            row.setSpacing(12)
            row.addWidget(_icon_label(icon_for[kind], 16, _KIND_COLOR[kind], None, 20))
            lbl = QLabel(text)
            lbl.setObjectName("reviewChange")
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(lbl, 1)
            v.addLayout(row)
        return card

    def _note(self):
        note = QFrame()
        note.setObjectName("reviewNote")
        h = QHBoxLayout(note)
        h.setContentsMargins(16, 12, 16, 12)
        h.setSpacing(12)
        h.addWidget(_icon_label("shield-lock", 20, icons.TITLE_COLOR, None, 24))
        lbl = QLabel(self.tr("Nada se escribe en el disco hasta que pulses Instalar."))
        lbl.setObjectName("reviewNoteText")
        lbl.setWordWrap(True)
        h.addWidget(lbl, 1)
        return note

    # ------------------------------------------------------------------
    def show_config(self, config):
        self.config = config
        self._yes, self._no = self.tr("Sí"), self.tr("No")
        flag = lambda k: ("chip", config.get(k) == "1")

        icon_name, mode, mode_desc = self._mode(config)

        cards = [
            self._card("preferences-desktop-locale", self.tr("Sistema"), [
                (self.tr("Idioma"), config.get("LOCALE")),
                (self.tr("Teclado"), config.get("KEYMAP")),
                (self.tr("Zona horaria"), config.get("TIMEZONE")),
            ]),
            self._card("system-users", self.tr("Equipo y usuario"), [
                (self.tr("Nombre del equipo"), config.get("HOSTNAME")),
                (self.tr("Usuario"), config.get("USERLOGIN")),
            ]),
            self._card("network-server", self.tr("Software"), [
                (self.tr("Repositorio"), config.get("MIRROR")),
                (self.tr("Controlador NVIDIA"), flag("NVIDIA")),
                (self.tr("Microcódigo Intel"), flag("INTEL")),
            ]),
            self._card("power", self.tr("Arranque y seguridad"), [
                (self.tr("Cargador de arranque en"), config.get("BOOTLOADER")),
                (self.tr("Cifrado LUKS"), flag("LUKS")),
            ]),
        ]

        content = QWidget()
        content.setObjectName("reviewContent")
        col = QVBoxLayout(content)
        col.setContentsMargins(0, 0, 10, 8)
        col.setSpacing(14)
        col.addWidget(self._hero(icon_name, mode, mode_desc))

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        for i, c in enumerate(cards):
            grid.addWidget(c, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        col.addLayout(grid)

        col.addWidget(self._changes_card(self._partition_lines(config)))
        col.addWidget(self._note())
        col.addStretch(1)

        old = self.scroll.takeWidget()
        self.scroll.setWidget(content)
        if old is not None:
            old.deleteLater()
        self.scroll.verticalScrollBar().setValue(0)
