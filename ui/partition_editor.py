"""Editor manual de particiones, al estilo del instalador de ubiquity.

Los cambios (nueva tabla, crear, borrar, cambiar uso/formato) se acumulan en
un LayoutModel y NO tocan el disco hasta pulsar «Instalar». Además se puede:
  * autoparticionar un disco (se anota en el modelo, igual que lo demás),
  * abrir KDE Partition Manager: escribe en el disco, así que antes se
    descartan los cambios pendientes y al cerrarlo se relee todo.
"""

import copy
import shutil

from PySide6.QtCore import Qt, QProcess, Signal, QRectF, QSize
from PySide6.QtGui import QAction, QColor, QPainter, QPainterPath, QPixmap, QPen, QFont
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QFormLayout,
    QComboBox, QDialog, QSpinBox, QCheckBox, QTableWidget, QTableWidgetItem,
    QHeaderView, QSizePolicy, QToolButton, QMenu, QMessageBox, QFrame, QInputDialog,
    QDialogButtonBox, QAbstractItemView,
)

from ui import fs_info, icons
from utils.partition_model import (
    LayoutModel, ModelError, FS_USES, MOUNTS, EFI_MOUNT, MIB, fs_of, normalize_mount,
)
from utils.system_utils import SystemDetector
from ui.combo import SafeComboBox as QComboBox  # popup dentro de la ventana (ver ui/combo.py)

PALETTE = ["#4f8fd6", "#c98a2b", "#8b5fc9", "#3fae6a", "#d6586a",
           "#2fb5b5", "#b9b13c", "#c7728f"]
FREE_COLOR = "#46564d"


def human_mib(mib):
    if mib >= 1024 * 1024:
        return f"{mib / 1024 / 1024:.2f} TiB"
    if mib >= 1024:
        return f"{mib / 1024:.2f} GiB"
    return f"{mib} MiB"


def human_bytes(b):
    return human_mib(max(1, round(b / MIB)))


def _swatch(color, size=12):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, size, size, 3, 3)
    p.end()
    return pm


class UsageBar(QWidget):
    """Barra horizontal con el reparto del disco (particiones + espacio libre)."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(16)
        self._segs = []          # [(fracción, color)]

    def set_segments(self, segs):
        self._segs = segs
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor("#3a4a42"), 1))
        p.setBrush(QColor("#232926"))
        p.drawRoundedRect(rect, 6, 6)
        if not self._segs:
            return
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(rect, 6, 6)
        p.setClipPath(clip)
        x = rect.left()
        total = sum(f for f, _c in self._segs) or 1
        for frac, color in self._segs:
            w = rect.width() * frac / total
            p.fillRect(QRectF(x, rect.top(), w, rect.height()), QColor(color))
            x += w
        p.restore()


class PartitionDialog(QDialog):
    """Diálogo «Crear partición» / «Cambiar partición»."""

    def __init__(self, parent, model, disk, part=None, region=None):
        super().__init__(parent)
        self.model, self.disk, self.part, self.region = model, disk, part, region
        creating = part is None
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setWindowTitle(self.tr("Crear partición") if creating
                            else self.tr("Cambiar partición"))

        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(14)

        self.size_spin = QSpinBox()
        self.size_hint = QLabel()
        self.at_end = QComboBox()
        if creating:
            maxmib = region[1] - region[0]
            self.size_spin.setRange(1, maxmib)
            self.size_spin.setSingleStep(1024)
            self.size_spin.setSuffix(" MiB")
            self.size_spin.setValue(min(maxmib, 20 * 1024))
            btn_max = QPushButton(self.tr("Máximo"))
            btn_max.setObjectName("actionButton")
            btn_max.clicked.connect(lambda: self.size_spin.setValue(maxmib))
            row = QHBoxLayout()
            row.addWidget(self.size_spin, 1)
            row.addWidget(btn_max)
            form.addRow(self.tr("Tamaño:"), row)
            form.addRow("", self.size_hint)
            self.size_spin.valueChanged.connect(self._size_changed)
            self._size_changed()
            self.at_end.addItem(self.tr("Principio de este espacio"), False)
            self.at_end.addItem(self.tr("Final de este espacio"), True)
            form.addRow(self.tr("Ubicación:"), self.at_end)
        else:
            dev = model.dev(disk, part)
            info = QLabel(f"{dev}  ·  {human_mib(part.size_mib)}")
            form.addRow(self.tr("Partición:"), info)

        self.use = QComboBox()
        kind = disk.table_kind or model.default_table()
        for val, text in self._use_choices(kind):
            self.use.addItem(text, val)
        self.mount = QComboBox()
        for m in MOUNTS:
            self.mount.addItem(m, m)
        self.mount.setEditable(True)
        self.mount.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.mount.lineEdit().setPlaceholderText(self.tr("Elige o escribe una ruta"))
        form.addRow(self.tr("Utilizada como:"), self.use)
        self.use_desc = QLabel()
        self.use_desc.setObjectName("hintLabel")
        self.use_desc.setWordWrap(True)
        form.addRow("", self.use_desc)
        form.addRow(self.tr("Punto de montaje:"), self.mount)

        self.fmt = QCheckBox(self.tr("Dar formato a la partición"))
        if not creating:
            form.addRow("", self.fmt)

        self.msg = QLabel()
        self.msg.setObjectName("warnLabel")
        self.msg.setWordWrap(True)

        self.buttons = QDialogButtonBox()
        self.btn_ok = QPushButton(self.tr("Aceptar"))
        self.btn_ok.setObjectName("installButton")
        self.btn_cancel = QPushButton(self.tr("Cancelar"))
        self.btn_cancel.setObjectName("actionButton")
        self.buttons.addButton(self.btn_ok, QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton(self.btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        lay.addLayout(form)
        lay.addWidget(self.msg)
        lay.addWidget(self.buttons)

        if part is not None:
            self._preselect(part)
        self.use.currentIndexChanged.connect(self._use_changed)
        self.mount.currentTextChanged.connect(self._use_changed)
        self._use_changed()

    def _use_choices(self, kind):
        out = [(fs, fs_info.label(fs)) for fs in ("ext4", "btrfs", "xfs", "f2fs", "ext3", "ext2")] + [
               ("swap", self.tr("Swap (intercambio)")),
               ("efi", self.tr("Partición del sistema EFI (FAT32)"))]
        if kind == "gpt":
            out.append(("biosboot", self.tr("Arranque BIOS (BIOS boot, solo GPT)")))
        out.append(("", self.tr("No utilizar")))
        return out

    def _preselect(self, part):
        i = self.use.findData(part.use)
        self.use.setCurrentIndex(i if i >= 0 else self.use.count() - 1)
        if part.use in FS_USES and part.mount:
            self.mount.setCurrentText(part.mount)
        self._fmt_pref = part.fmt

    def _fit_use_desc(self):
        # La descripcion ocupa varias lineas segun el idioma: reservar altura
        # suficiente para que el texto no se recorte.
        fm = self.use_desc.fontMetrics()
        w = max(self.use_desc.width(), 280)
        rect = fm.boundingRect(0, 0, w, 4000, Qt.TextFlag.TextWordWrap, self.use_desc.text())
        self.use_desc.setMinimumHeight(rect.height() + 6)
        self.use_desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        self.adjustSize()

    def _size_changed(self):
        self.size_hint.setText("≈ " + human_mib(self.size_spin.value()))

    def _use_changed(self, *_):
        use = self.use.currentData()
        self.use_desc.setText(fs_info.use_description(use))
        self._fit_use_desc()
        self.mount.setEnabled(use in FS_USES)
        if use == "efi":
            self.mount.setEnabled(False)
        if self.part is not None:
            tmp = copy.copy(self.part)
            tmp.use = use
            tmp.mount = normalize_mount(self.mount.currentText()) if use in FS_USES else ""
            forced = self.model.needs_format(tmp) if use not in ("", "biosboot") else False
            if use in ("", "biosboot"):
                self.fmt.setChecked(False)
                self.fmt.setEnabled(False)
            elif forced:
                self.fmt.setChecked(True)
                self.fmt.setEnabled(False)
            else:
                self.fmt.setEnabled(True)
                self.fmt.setChecked(getattr(self, "_fmt_pref", False))

    def values(self):
        use = self.use.currentData()
        mount = normalize_mount(self.mount.currentText()) if use in FS_USES else ""
        return {
            "use": use, "mount": mount, "fmt": self.fmt.isChecked(),
            "size": self.size_spin.value() if self.part is None else None,
            "at_end": bool(self.at_end.currentData()) if self.part is None else False,
        }


class NewTableDialog(QDialog):
    def __init__(self, parent, disk_path, default):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Nueva tabla de particiones"))
        self.setModal(True)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        warn = QLabel(self.tr(
            "Se creará una tabla de particiones vacía en {disk}. Se perderán "
            "todas las particiones actuales de ese disco cuando inicies la "
            "instalación (hasta entonces puedes pulsar «Revertir»)."
        ).format(disk=disk_path))
        warn.setWordWrap(True)
        warn.setObjectName("warnLabel")
        self.kind = QComboBox()
        self.kind.addItem(self.tr("GPT (recomendada; obligatoria en UEFI)"), "gpt")
        self.kind.addItem(self.tr("MBR / msdos (BIOS antigua, hasta 4 primarias)"), "dos")
        self.kind.setCurrentIndex(0 if default == "gpt" else 1)
        form = QFormLayout()
        form.addRow(self.tr("Tipo de tabla:"), self.kind)
        buttons = QDialogButtonBox()
        ok = QPushButton(self.tr("Crear tabla"))
        ok.setObjectName("warnButton")
        cancel = QPushButton(self.tr("Cancelar"))
        cancel.setObjectName("actionButton")
        buttons.addButton(ok, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(cancel, QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(warn)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def value(self):
        return self.kind.currentData()


class AutoPartDialog(QDialog):
    def __init__(self, parent, model, demo):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Particionado automático"))
        self.setModal(True)
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        info = QLabel(self.tr(
            "Se borrará el disco elegido y se crearán dos particiones: EFI "
            "(1 GiB; 2 GiB con GPU NVIDIA) y raíz (el resto). Podrás "
            "ajustarlo después. No se modifica nada hasta que inicies la instalación."
        ))
        info.setWordWrap(True)
        self.disk = QComboBox()
        for d in model.disks.values():
            busy = d.busy and not demo
            self.disk.addItem(
                f"{d.path} — {d.model} ({human_bytes(d.size_bytes)})"
                + (" " + self.tr("(en uso)") if busy else ""), d.path)
            if busy:
                self.disk.model().item(self.disk.count() - 1).setEnabled(False)
        free = [i for i in range(self.disk.count()) if self.disk.model().item(i).isEnabled()]
        self.disk.setCurrentIndex(free[0] if free else -1)
        self.fs = QComboBox()
        for v in ("btrfs", "ext4", "xfs"):
            self.fs.addItem(fs_info.label(v, upper=True), v)
        self.fs_desc = QLabel()
        self.fs_desc.setObjectName("hintLabel")
        self.fs_desc.setWordWrap(True)
        self.fs.currentIndexChanged.connect(
            lambda: self.fs_desc.setText(fs_info.quick_description(self.fs.currentData())))
        self.fs_desc.setText(fs_info.quick_description(self.fs.currentData()))
        form = QFormLayout()
        form.addRow(self.tr("Disco:"), self.disk)
        form.addRow(self.tr("Sistema de archivos:"), self.fs)
        form.addRow("", self.fs_desc)
        warn = QLabel(self.tr("ATENCIÓN: se borrará TODO el contenido de ese disco."))
        warn.setObjectName("warnLabel")
        buttons = QDialogButtonBox()
        self.ok = QPushButton(self.tr("Particionar"))
        self.ok.setObjectName("warnButton")
        self.ok.setEnabled(bool(free))
        cancel = QPushButton(self.tr("Cancelar"))
        cancel.setObjectName("actionButton")
        buttons.addButton(self.ok, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(cancel, QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(info)
        lay.addLayout(form)
        lay.addWidget(warn)
        lay.addWidget(buttons)


class PartitionEditor(QWidget):
    changed = Signal()

    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.model = LayoutModel(efi=SystemDetector.detect_efi(), demo=demo)
        self._rows = []            # [(kind, disk_path, payload)] por fila de tabla
        self._boot_manual = False
        self._tool = None          # QProcess externo en marcha
        self._build()
        self.reload()

    # ----------------------------------------------------------------- UI

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # --- barra + leyenda ---
        bar_card = QFrame()
        bar_card.setObjectName("formCard")
        bl = QVBoxLayout(bar_card)
        bl.setContentsMargins(16, 12, 16, 12)
        bl.setSpacing(8)
        self.bar_title = QLabel()
        self.bar_title.setObjectName("subtitle")
        self.bar = UsageBar()
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        bl.addWidget(self.bar_title)
        bl.addWidget(self.bar)
        bl.addWidget(self.legend)
        root.addWidget(bar_card)

        # --- tabla ---
        self.table = QTableWidget(0, 6)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setMinimumHeight(170)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3, 4, 5):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(False)
        root.addWidget(self.table, 1)

        # --- botones de edición y herramientas (iconos) ---
        edit = QHBoxLayout()
        edit.setSpacing(6)

        def icon_btn(name):
            btn = QToolButton()
            btn.setObjectName("iconButton")
            btn.setIcon(icons.icon(name, "#d7efe0", 32))
            btn.setIconSize(QSize(20, 20))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            return btn

        self.btn_add = icon_btn("plus-circle")
        self.btn_del = icon_btn("trash")
        self.btn_chg = icon_btn("sliders")
        self.btn_table = icon_btn("table-new")
        self.btn_revert = icon_btn("refresh")
        self.btn_tools = icon_btn("tools")
        self.btn_tools.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.tools_menu = QMenu(self.btn_tools)
        self.btn_auto = QAction(icons.icon("zap", "#e6f1ea", 32), "", self.tools_menu)
        self.btn_kde = QAction(icons.icon("tools", "#e6f1ea", 32), "", self.tools_menu)
        self.tools_menu.addAction(self.btn_auto)
        self.tools_menu.addAction(self.btn_kde)
        self.btn_tools.setMenu(self.tools_menu)
        edit.addWidget(self.btn_add)
        edit.addWidget(self.btn_del)
        edit.addWidget(self.btn_chg)
        edit.addStretch(1)
        edit.addWidget(self.btn_table)
        edit.addWidget(self.btn_revert)
        edit.addWidget(self.btn_tools)
        root.addLayout(edit)

        # --- cargador de arranque ---
        boot = QHBoxLayout()
        boot.setSpacing(10)
        self.lbl_boot = QLabel()
        self.boot_combo = QComboBox()
        self.boot_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        boot.addWidget(self.lbl_boot)
        boot.addWidget(self.boot_combo, 1)
        root.addLayout(boot)

        # --- estado ---
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(self.status)

        self.btn_add.clicked.connect(self._on_add)
        self.btn_del.clicked.connect(self._on_delete)
        self.btn_chg.clicked.connect(self._on_change)
        self.btn_table.clicked.connect(self._on_new_table)
        self.btn_revert.clicked.connect(self._on_revert)
        self.btn_auto.triggered.connect(self._on_autopart)
        self.btn_kde.triggered.connect(self._on_kde)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.itemChanged.connect(self._item_toggled)
        self.table.itemDoubleClicked.connect(lambda *_: self._on_activate())
        self.boot_combo.activated.connect(self._boot_picked)

        self.retranslate()

    def retranslate(self):
        self.btn_tools.setToolTip(self.tr("Herramientas:").rstrip(":： "))
        self.btn_auto.setText(self.tr("Particionado automático…"))
        self.btn_kde.setText(self.tr("KDE Partition Manager"))
        self.btn_kde.setToolTip(self.tr(
            "Abre KDE Partition Manager. Escribe en el disco al instante "
            "(se descartan los cambios pendientes) y al cerrarlo se relee todo."))
        self.btn_auto.setToolTip(self.tr(
            "Anota un esquema EFI + raíz en un disco entero (no escribe hasta instalar)."))
        self.btn_add.setToolTip(self.tr("Crear una partición en el espacio libre seleccionado"))
        self.btn_del.setToolTip(self.tr("Eliminar la partición seleccionada"))
        self.btn_chg.setToolTip(self.tr("Cambiar"))
        self.btn_table.setToolTip(self.tr("Nueva tabla de particiones"))
        self.btn_revert.setToolTip(self.tr("Revertir") + "\n"
                                   + self.tr("Descarta los cambios pendientes y vuelve a leer los discos"))
        self.lbl_boot.setText(self.tr("Dispositivo donde instalar el cargador de arranque:"))
        self.table.setHorizontalHeaderLabels([
            self.tr("Dispositivo"), self.tr("Tipo"), self.tr("Punto de montaje"),
            self.tr("Tamaño"), self.tr("Sistema"), self.tr("Formato")])
        if self.model.disks:
            self.refresh()

    # ------------------------------------------------------------ datos

    def reload(self):
        """Relee los discos reales y descarta los cambios pendientes."""
        self.model.load(SystemDetector.lsblk_layout())
        self._boot_manual = False
        self._fill_boot_combo()
        self.refresh()

    def set_luks(self, on):
        self.model.luks = bool(on)
        self._update_status()

    def bootloader(self):
        return self.boot_combo.currentData()

    def _fill_boot_combo(self):
        cur = self.boot_combo.currentData()
        self.boot_combo.blockSignals(True)
        self.boot_combo.clear()
        for d in self.model.disks.values():
            self.boot_combo.addItem(
                f"{d.path} — {d.model} ({human_bytes(d.size_bytes)})", d.path)
        i = self.boot_combo.findData(cur)
        self.boot_combo.setCurrentIndex(i if i >= 0 else (0 if self.boot_combo.count() else -1))
        self.boot_combo.blockSignals(False)

    def _boot_picked(self, *_):
        self._boot_manual = True
        self._update_status()

    def _sync_boot(self):
        """Mientras el usuario no elija otro, el cargador va al disco de la EFI."""
        if self._boot_manual:
            return
        ed, _ = self.model.esp()
        if ed is not None:
            i = self.boot_combo.findData(ed.path)
            if i >= 0:
                self.boot_combo.setCurrentIndex(i)

    # ---------------------------------------------------------- pintado

    def _selected(self):
        r = self.table.currentRow()
        if 0 <= r < len(self._rows):
            return self._rows[r]
        return None

    def refresh(self):
        keep = self._selected()
        keep_key = (keep[0], keep[1], keep[2] if keep[0] != "part" else keep[2].pid) if keep else None
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self._rows = []
        bold = QFont()
        bold.setBold(True)

        def add_row(kind, disk, payload, cols, *, fmt_state=None, color=None, head=False):
            r = self.table.rowCount()
            self.table.insertRow(r)
            self._rows.append((kind, disk.path, payload))
            for c, text in enumerate(cols):
                it = QTableWidgetItem(text)
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if head:
                    it.setFont(bold)
                if c == 0 and color:
                    it.setIcon(_swatch(color))
                if c == 5 and fmt_state is not None:
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                                | Qt.ItemFlag.ItemIsUserCheckable)
                    it.setCheckState(Qt.CheckState.Checked if fmt_state else Qt.CheckState.Unchecked)
                self.table.setItem(r, c, it)
            return r

        for d in self.model.disks.values():
            kind = {"gpt": "GPT", "dos": "MBR", "": "—"}[d.table_kind or ""]
            if d.new_table:
                kind += " " + self.tr("(nueva)")
            busy = d.busy and not self.demo
            add_row("disk", d, None,
                    [d.path, kind, "", human_bytes(d.size_bytes),
                     d.model + (" · " + self.tr("en uso") if busy else ""), ""],
                    head=True)
            idx = 0
            for kind_, payload in self.model.rows(d):
                if kind_ == "free":
                    add_row("free", d, payload,
                            ["    " + self.tr("Espacio libre"), "", "",
                             human_mib(payload[1] - payload[0]), "", ""],
                            color=FREE_COLOR)
                    continue
                p = payload
                color = PALETTE[idx % len(PALETTE)]
                idx += 1
                use_txt = self._use_text(p)
                size_txt = human_mib(p.size_mib) if p.new else human_bytes(p.size_bytes)
                system = self.tr("(nueva)") if p.new else (p.label or p.orig_fs)
                if p.mounted:
                    system += (" · " if system else "") + self.tr("montada en {mp}").format(mp=p.mounted)
                fmt_state = None
                if p.use and p.use != "biosboot":
                    fmt_state = bool(p.fmt or self.model.needs_format(p))
                row = add_row("part", d, p,
                              ["    " + self.model.dev(d, p), use_txt, p.mount if p.use != "swap" else "",
                               size_txt, system, ""],
                              fmt_state=fmt_state, color=color)
                if fmt_state is not None and self.model.needs_format(p):
                    # formato obligatorio (nueva, otro sistema de archivos o raíz)
                    it = self.table.item(row, 5)
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        self.table.blockSignals(False)

        # restaurar selección
        target = 0 if self._rows else -1
        if keep_key:
            for i, (k, dp, pl) in enumerate(self._rows):
                key = (k, dp, pl if k != "part" else pl.pid)
                if key == keep_key:
                    target = i
                    break
        if target >= 0:
            self.table.selectRow(target)
        self._selection_changed()
        self._sync_boot()
        self._update_status()
        self.changed.emit()

    def _use_text(self, p):
        if p.use == "":
            if p.extended:
                return self.tr("extendida")
            return p.orig_fs if not p.new else self.tr("sin usar")
        return {
            "efi": "EFI", "swap": "swap", "biosboot": "BIOS boot",
        }.get(p.use, p.use)

    def _selection_changed(self):
        sel = self._selected()
        kind = sel[0] if sel else None
        self.btn_add.setEnabled(kind == "free")
        part = sel[2] if kind == "part" else None
        self.btn_del.setEnabled(part is not None)
        self.btn_chg.setEnabled(part is not None and not part.extended)
        self.btn_table.setEnabled(sel is not None or len(self.model.disks) == 1)
        # barra + leyenda del disco seleccionado
        path = sel[1] if sel else (next(iter(self.model.disks), None))
        self._paint_bar(self.model.disks.get(path))

    def _paint_bar(self, d):
        if d is None:
            self.bar.set_segments([])
            self.legend.setText("")
            self.bar_title.setText("")
            return
        self.bar_title.setText(f"{d.path} — {d.model}")
        segs, legend, cursor, idx = [], [], 1, 0
        total = max(1, d.total_mib)
        # el primer MiB cuenta como hueco reservado, no se dibuja
        free_txt = self.tr("Libre")
        for kind_, payload in self.model.rows(d):
            if kind_ == "free":
                segs.append((payload[1] - payload[0], FREE_COLOR))
                legend.append(f'<span style="color:{FREE_COLOR}">●</span> {free_txt} '
                              f'<span style="color:#7f9688">{human_mib(payload[1] - payload[0])}</span>')
            else:
                color = PALETTE[idx % len(PALETTE)]
                idx += 1
                segs.append((payload.size_mib, color))
                legend.append(f'<span style="color:{color}">●</span> {self.model.dev(d, payload).split("/")[-1]} '
                              f'<span style="color:#7f9688">{human_mib(payload.size_mib)}</span>')
        self.bar.set_segments(segs or [(1, FREE_COLOR)])
        self.legend.setText("&nbsp;&nbsp;&nbsp;".join(legend))

    # ---------------------------------------------------------- mensajes

    def text_for(self, code, p):
        m = {
            "no_table_space": lambda: self.tr("No hay espacio libre."),
            "mbr_max_primary": lambda: self.tr("Una tabla MBR admite como máximo 4 particiones primarias. Crea una tabla GPT o usa KDE Partition Manager."),
            "gpt_max": lambda: self.tr("Se alcanzó el máximo de particiones de la tabla."),
            "size_range": lambda: self.tr("El tamaño debe estar entre 1 MiB y {max} MiB.").format(**p),
            "no_such_space": lambda: self.tr("Ese espacio libre ya no existe. Vuelve a seleccionarlo."),
            "mount_required": lambda: self.tr("Elige o escribe un punto de montaje para ese sistema de archivos."),
            "mount_invalid": lambda: self.tr("{mount} no se puede usar como punto de montaje.").format(**p),
            "mount_dup": lambda: self.tr("{mount} ya está asignado a {dev}.").format(**p),
            "biosboot_mbr": lambda: self.tr("La partición BIOS boot solo existe en tablas GPT."),
            "biosboot_size": lambda: self.tr("La partición BIOS boot no puede superar {max} MiB (ideal: 1 MiB).").format(**p),
            "biosboot_has_fs": lambda: self.tr("Esa partición contiene un sistema de archivos ({fs}); BIOS boot debe estar vacía.").format(**p),
            "extended_locked": lambda: self.tr("Una partición extendida no se puede usar directamente."),
            "extended_has_logical": lambda: self.tr("Elimina primero las particiones lógicas (usa KDE Partition Manager)."),
            "logical_locked": lambda: self.tr("Las particiones lógicas de MBR se borran con KDE Partition Manager."),
            "unsupported_use": lambda: self.tr("Uso no soportado: {use}.").format(**p),
            "busy": lambda: self.tr("{dev} está montada en {mount}; no se puede modificar. Desmóntala antes.").format(**p),
            "disk_busy": lambda: self.tr("{disk} tiene volúmenes montados (¿es el USB de instalación?). Desmóntalos antes.").format(**p),
            "no_such_disk": lambda: self.tr("No se encuentra el disco {disk}.").format(**p),
            "disk_too_small": lambda: self.tr("El disco es demasiado pequeño para el particionado automático."),
            # validación
            "no_root": lambda: self.tr("Falta una partición raíz (/)."),
            "root_small": lambda: self.tr("La raíz (/) es demasiado pequeña: mínimo {min} GiB.").format(**p),
            "no_efi": lambda: self.tr("Falta una partición EFI (/boot/efi), también en equipos BIOS (la necesita Limine)."),
            "efi_small": lambda: self.tr("La partición EFI es demasiado pequeña (mínimo {min} MiB): guarda los kernels.").format(**p),
            "efi_smallish": lambda: self.tr("La partición EFI es justa; se recomiendan {rec} MiB o más.").format(**p),
            "uefi_needs_gpt": lambda: self.tr("En un equipo UEFI el disco {disk} debe tener tabla GPT (usa «Nueva tabla de particiones»).").format(**p),
            "bios_gpt_needs_ef02": lambda: self.tr("{disk} es GPT en modo BIOS: crea una partición «BIOS boot» de 1 MiB.").format(**p),
            "luks_home_swap": lambda: self.tr("Con el cifrado LUKS solo se admiten la raíz y EFI ({dev}): déjala sin usar.").format(**p),
            "busy_used": lambda: self.tr("{dev} está montada en {mount}. Desmóntala antes de continuar.").format(**p),
            "needs_format": lambda: self.tr("{dev} debe formatearse para el uso elegido.").format(**p),
            "no_bootloader": lambda: self.tr("Elige el dispositivo donde instalar el cargador de arranque."),
            "boot_not_esp_disk": lambda: self.tr("El cargador no va en el mismo disco que la EFI ({disk}); en BIOS no arrancaría.").format(**p),
        }
        f = m.get(code)
        return f() if f else code

    def issue_text(self, issue):
        return self.text_for(issue.code, issue.params)

    def _update_status(self):
        if not self.model.disks:
            self.status.setText('<span style="color:#e0b862">' + self.tr("No se ha detectado ningún disco.") + '</span>')
            return
        issues = self.model.validate(self.bootloader())
        if not issues:
            self.status.setText('<span style="color:#7bcf93">✔ ' + self.tr("El esquema de particiones es válido.") + '</span>')
            return
        lines = []
        for i in issues:
            color = "#e0b862" if i.severity == "warning" else "#e08a62"
            lines.append(f'<span style="color:{color}">• {self.issue_text(i)}</span>')
        self.status.setText("<br>".join(lines))

    def has_errors(self):
        return any(i.severity == "error" for i in self.model.validate(self.bootloader()))

    def error_texts(self):
        return [self.issue_text(i) for i in self.model.validate(self.bootloader())
                if i.severity == "error"]

    def _fail(self, e):
        QMessageBox.warning(self, self.tr("No se puede hacer eso"), self.text_for(e.code, e.params))

    # ------------------------------------------------------------ acciones

    def _on_activate(self):
        sel = self._selected()
        if not sel:
            return
        if sel[0] == "free":
            self._on_add()
        elif sel[0] == "part":
            self._on_change()

    def _on_add(self):
        sel = self._selected()
        if not sel or sel[0] != "free":
            return
        disk = self.model.disk(sel[1])
        dlg = PartitionDialog(self, self.model, disk, region=sel[2])
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        v = dlg.values()
        try:
            self.model.create(disk.path, sel[2], v["size"], v["use"], v["mount"], v["at_end"])
        except ModelError as e:
            self._fail(e)
        self.refresh()

    def _on_delete(self):
        sel = self._selected()
        if not sel or sel[0] != "part":
            return
        try:
            self.model.delete(sel[1], sel[2].pid)
        except ModelError as e:
            self._fail(e)
        self.refresh()

    def _on_change(self):
        sel = self._selected()
        if not sel or sel[0] != "part" or sel[2].extended:
            return
        disk, part = self.model.disk(sel[1]), sel[2]
        try:
            self.model._check_free(disk, part)
        except ModelError as e:
            self._fail(e)
            return
        dlg = PartitionDialog(self, self.model, disk, part=part)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        v = dlg.values()
        try:
            self.model.edit(disk.path, part.pid, v["use"], v["mount"], v["fmt"])
        except ModelError as e:
            self._fail(e)
        self.refresh()

    def _item_toggled(self, item):
        if item.column() != 5:
            return
        r = item.row()
        if not (0 <= r < len(self._rows)) or self._rows[r][0] != "part":
            return
        _k, dp, p = self._rows[r]
        if self.model.needs_format(p):
            return
        try:
            self.model.edit(dp, p.pid, p.use, p.mount, item.checkState() == Qt.CheckState.Checked)
        except ModelError as e:
            self._fail(e)
        self.refresh()

    def _target_disk(self):
        sel = self._selected()
        if sel:
            return sel[1]
        if len(self.model.disks) == 1:
            return next(iter(self.model.disks))
        return None

    def _on_new_table(self):
        path = self._target_disk()
        if not path:
            return
        dlg = NewTableDialog(self, path, self.model.default_table())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.model.new_table(path, dlg.value())
        except ModelError as e:
            self._fail(e)
        self.refresh()

    def _on_revert(self):
        self.reload()

    def _on_autopart(self):
        dlg = AutoPartDialog(self, self.model, self.demo)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        path = dlg.disk.currentData()
        if not path:
            return
        try:
            self.model.autopart(path, dlg.fs.currentData(), nvidia=SystemDetector.has_nvidia())
        except ModelError as e:
            self._fail(e)
        self._boot_manual = False
        self.refresh()

    # --------------------------------------------------- herramientas externas

    def _confirm_discard(self):
        if not self.model.is_dirty():
            return True
        r = QMessageBox.question(
            self, self.tr("Cambios pendientes"),
            self.tr("Estas herramientas escriben en el disco al momento. Los "
                    "cambios pendientes del editor se descartarán. ¿Continuar?"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _pick_disk(self):
        path = self._target_disk()
        if path or not self.model.disks:
            return path
        items = [f"{d.path} — {d.model}" for d in self.model.disks.values()]
        item, ok = QInputDialog.getItem(self, self.tr("Elegir disco"),
                                        self.tr("Disco:"), items, 0, False)
        return item.split(" — ")[0] if ok else None

    def _on_kde(self):
        if self.demo:
            QMessageBox.information(self, self.tr("Modo demo"), self.tr(
                "Simulación: en una instalación real se abriría el gestor de particiones."))
            return
        exe = shutil.which("partitionmanager")
        if exe is None:
            QMessageBox.warning(self, "KDE Partition Manager", self.tr(
                "KDE Partition Manager (partitionmanager) no está instalado."))
            return
        if not self._confirm_discard():
            return
        self._run_tool(exe, [], "KDE Partition Manager")

    def _run_tool(self, program, args, name):
        proc = QProcess(self)
        proc.finished.connect(lambda *_: self._tool_done())
        proc.errorOccurred.connect(lambda err: self._tool_error(name, err))
        self._tool = proc
        self.setEnabled(False)
        self.status.setText('<span style="color:#e0b862">' + self.tr("Esperando a que cierres {tool}…").format(tool=name) + '</span>')
        proc.start(program, args)

    def _tool_error(self, name, err):
        if err == QProcess.ProcessError.FailedToStart:
            self.setEnabled(True)
            self._tool = None
            QMessageBox.warning(self, name, self.tr("No se pudo abrir {tool}.").format(tool=name))
            self.refresh()

    def _tool_done(self):
        self._tool = None
        self.setEnabled(True)
        self.reload()
