from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QFormLayout, QComboBox, QFrame, QCheckBox, QLineEdit,
    QToolButton, QTableWidget, QTableWidgetItem, QHeaderView, QSizePolicy,
    QButtonGroup, QStackedWidget, QScrollArea,
)
from PySide6.QtCore import Qt
from ui import styles

from utils.system_utils import SystemDetector
from utils.partition_model import esp_mib
from ui.title_widget import make_page_title
from ui import fs_info
from utils import alongside
from ui.partition_editor import PartitionEditor
from ui.alongside_page import AlongsidePage
from ui.combo import SafeComboBox as QComboBox  # popup dentro de la ventana (ver ui/combo.py)


class _CenteredColumn(QWidget):
    """Columna vertical centrada horizontalmente con ancho máximo fijo."""

    def __init__(self, max_w=640):
        super().__init__()
        self._max_w = max_w
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 4, 0, 4)
        self.lay.setSpacing(10)

    def resizeEvent(self, e):
        m = max(0, (self.width() - self._max_w) // 2)
        cm = self.lay.contentsMargins()
        if cm.left() != m:
            self.lay.setContentsMargins(m, 4, m, 4)
        super().resizeEvent(e)


class DisksPage(QWidget):
    def __init__(self, sys_data, demo=False):
        super().__init__()
        self.sys_data = sys_data
        self.demo = demo
        self.setup_ui(sys_data)
        self.translate_ui()

    def setup_ui(self, sys_data):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*styles.margins(32, 24, 32, 12))
        main_layout.setSpacing(0)

        # Titulo de pagina
        self.titl = QLabel()
        self.titl.setObjectName("title")
        main_layout.addWidget(make_page_title(self.titl, "drive-harddisk"))
        main_layout.addSpacing(8)

        self.page_help = QLabel()
        self.page_help.setObjectName("hintLabel")
        self.page_help.setWordWrap(True)
        main_layout.addWidget(self.page_help)
        main_layout.addSpacing(10)

        # Selector de modo: instalación rápida (automática) o manual
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.btn_mode_quick = QPushButton()
        self.btn_mode_manual = QPushButton()
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        for idx, btn in enumerate((self.btn_mode_quick, self.btn_mode_manual)):
            btn.setObjectName("modeButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(220)
            self._mode_group.addButton(btn, idx)
            mode_row.addWidget(btn)
        self.btn_mode_along = QPushButton()
        self.btn_mode_along.setObjectName("modeButton")
        self.btn_mode_along.setCheckable(True)
        self.btn_mode_along.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode_group.addButton(self.btn_mode_along, 2)
        mode_row.addWidget(self.btn_mode_along)
        mode_row.insertStretch(0, 1)
        mode_row.addStretch(1)
        main_layout.addLayout(mode_row)
        main_layout.addSpacing(10)

        # Página de instalación rápida (se crea antes porque cargar_discos
        # rellena también su selector de disco)
        quick_page = self._build_quick_page()

        # ===== PÁGINA MANUAL: editor de particiones (estilo ubiquity) =====
        # El scroll evita que se aplaste la tabla en ventanas bajas.
        self.editor = PartitionEditor(demo=self.demo)
        manual_page = QScrollArea()
        manual_page.setWidgetResizable(True)
        manual_page.setFrameShape(QFrame.Shape.NoFrame)
        manual_page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setMinimumHeight(560)
        right_col = QVBoxLayout(inner)
        right_col.setContentsMargins(0, 0, 8, 0)
        right_col.setSpacing(10)
        right_col.addWidget(self.editor, 1)
        manual_page.setWidget(inner)

        # --- Card: Cifrado de disco (LUKS2, opcional) ---
        # Esta tarjeta es compartida: vive en la columna derecha del modo
        # manual o de la instalación rápida (ver _set_mode).
        self.luks_card = QFrame()
        self.luks_card.setObjectName("formCard")
        lk_layout = QVBoxLayout(self.luks_card)
        lk_layout.setContentsMargins(20, 16, 20, 16)
        lk_layout.setSpacing(10)

        self.luks_check = QCheckBox()
        self.help_luks = self._make_help_btn()
        luks_head = QHBoxLayout()
        luks_head.setSpacing(6)
        luks_head.addWidget(self.luks_check)
        luks_head.addWidget(self.help_luks)
        luks_head.addStretch()
        lk_layout.addLayout(luks_head)

        # Las casillas de la frase solo se ven con el cifrado activado
        self.luks_fields = QWidget()
        self.luks_fields.setObjectName("comboHelpWrap")   # fondo transparente (ver QSS)
        luks_form = QFormLayout(self.luks_fields)
        luks_form.setContentsMargins(0, 0, 0, 0)
        luks_form.setVerticalSpacing(8)
        self.lbl_luks_pass = QLabel()
        self.luks_pass = QLineEdit()
        self.luks_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.lbl_luks_pass2 = QLabel()
        self.luks_pass2 = QLineEdit()
        self.luks_pass2.setEchoMode(QLineEdit.EchoMode.Password)
        luks_form.addRow(self.lbl_luks_pass, self.luks_pass)
        luks_form.addRow(self.lbl_luks_pass2, self.luks_pass2)
        lk_layout.addWidget(self.luks_fields)
        self.luks_fields.setVisible(False)

        self.luks_check.toggled.connect(self._apply_luks_policy)

        right_col.addWidget(self.luks_card)
        self.manual_right = right_col
        self._luks_layout = right_col

        self.mode_stack = QStackedWidget()
        self.mode_stack.addWidget(quick_page)    # 0: rápida
        self.mode_stack.addWidget(manual_page)   # 1: manual
        self.along = AlongsidePage(self.editor.model, demo=self.demo)
        self.mode_stack.addWidget(self.along)    # 2: equilibrado
        main_layout.addWidget(self.mode_stack, 1)

        self._mode_group.idClicked.connect(self._set_mode)
        self.luks_check.toggled.connect(self._update_quick_summary)
        self.quick_fs_combo.currentIndexChanged.connect(self._update_quick_summary)
        self.quick_disk_combo.currentIndexChanged.connect(self._update_quick_summary)
        self.btn_mode_quick.setChecked(True)
        self._set_mode(0)


    # --- Instalación rápida ---

    def _build_quick_page(self):
        # Columna única centrada (ancho máximo) dentro de un scroll por si la
        # ventana es baja. La tarjeta LUKS compartida se inserta en esta columna.
        page = QScrollArea()
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        col = _CenteredColumn(640)
        page.setWidget(col)
        left = col.lay

        card = QFrame()
        card.setObjectName("formCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        self.quick_disk_label = QLabel()
        self.quick_disk_label.setObjectName("subtitle")
        self.quick_disk_combo = QComboBox()
        self.quick_disk_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        fs_row = QHBoxLayout()
        fs_row.setSpacing(10)
        self.quick_fs_label = QLabel()
        self.quick_fs_combo = QComboBox()
        for fs in ("btrfs", "ext4", "xfs"):
            self.quick_fs_combo.addItem("", fs)
        self.quick_fs_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        fs_row.addWidget(self.quick_fs_label)
        fs_row.addWidget(self.quick_fs_combo)
        self.quick_fs_desc = QLabel()
        self.quick_fs_desc.setObjectName("hintLabel")
        self.quick_fs_desc.setWordWrap(True)
        self.quick_warn = QLabel()
        self.quick_warn.setObjectName("warnLabel")
        self.quick_warn.setWordWrap(True)
        lay.addWidget(self.quick_disk_label)
        lay.addWidget(self.quick_disk_combo)
        lay.addLayout(fs_row)
        lay.addWidget(self.quick_fs_desc)
        lay.addWidget(self.quick_warn)
        left.addWidget(card)

        table_card = QFrame()
        table_card.setObjectName("formCard")
        table_card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(20, 14, 20, 14)
        tl.setSpacing(8)
        self.quick_table_title = QLabel()
        self.quick_table_title.setObjectName("subtitle")
        self.quick_table = QTableWidget(2, 3)
        self.quick_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self.quick_table.verticalHeader().setVisible(False)
        self.quick_table.setAlternatingRowColors(True)
        self.quick_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.quick_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.quick_table.setFixedHeight(100)
        tl.addWidget(self.quick_table_title)
        tl.addWidget(self.quick_table)
        left.addWidget(table_card)
        left.addStretch()
        self.quick_right = left        # slot de la tarjeta LUKS: índice 2
        return page

    def _set_mode(self, idx):
        quick = idx == 0
        self.mode_stack.setCurrentIndex(idx)
        if idx == 2:
            # El cifrado no se ofrece en este modo
            self.luks_check.setChecked(False)
            self.editor.reload()       # estado real, sin cambios pendientes
            self.along.reload()
        else:
            new = self.quick_right if quick else self.manual_right
            if new is not self._luks_layout:
                self._luks_layout.removeWidget(self.luks_card)
                new.insertWidget(2 if quick else 1, self.luks_card)
                self._luks_layout = new
                self.luks_card.show()
        self._update_page_help()
        self._update_quick_summary()

    def is_alongside(self):
        return self.mode_stack.currentIndex() == 2

    def is_quick(self):
        return self.mode_stack.currentIndex() == 0

    def quick_disk(self):
        """Disco elegido para la instalación rápida (None si no hay ninguno libre)."""
        return self.quick_disk_combo.currentData()

    def quick_fs(self):
        return self.quick_fs_combo.currentData()

    def _update_page_help(self):
        if self.is_alongside():
            self.page_help.setText(self.tr(
                "CuerdOS se instalará junto a tu sistema actual, reduciendo una de sus particiones."))
        elif self.is_quick():
            self.page_help.setText(self.tr(
                "Elige el disco y CuerdOS creará automáticamente las particiones "
                "(EFI y raíz). Opcionalmente puedes cifrar el sistema con LUKS."
            ))
        else:
            self.page_help.setText(self.tr(
                "Crea, borra y asigna las particiones como prefieras: nada se escribe en el "
                "disco hasta que inicies la instalación. También puedes usar el particionado "
                "automático o KDE Partition Manager."
            ))

    def _update_quick_summary(self, *_):
        fs = self.quick_fs_combo.currentData().upper()
        self.quick_fs_desc.setText(fs_info.quick_description(self.quick_fs_combo.currentData()))
        if self.luks_check.isChecked():
            fs += " (LUKS2)"
        esp_size = f"{esp_mib(SystemDetector.has_nvidia()) // 1024} GiB"
        rows = [("/boot/efi", esp_size, "VFAT"),
                ("/", self.tr("Resto del disco"), fs)]
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.quick_table.setItem(i, j, QTableWidgetItem(text))
        disk = self.quick_disk()
        self.quick_warn.setText(
            self.tr(
                "ATENCIÓN: se borrará TODO el contenido de {disk}. "
                "No se modificará nada hasta que inicies la instalación."
            ).format(disk=disk)
            if disk else
            self.tr("No se ha detectado ningún disco libre donde instalar.")
        )

    @staticmethod
    def _in_use(node):
        """¿Algún volumen del disco está montado (p.ej. el USB live)?"""
        mp = node.get("mountpoint") or ""
        if mp and mp != "[SWAP]":
            return True
        return any(DisksPage._in_use(c) for c in node.get("children", []))

    # --- Helpers de la tarjeta de asignacion ---

    def _make_help_btn(self):
        # Icono "?" con tooltip: sustituye a los bloques de texto fijos
        # para ahorrar espacio vertical en pantallas pequeñas.
        btn = QToolButton()
        btn.setObjectName("helpButton")
        btn.setText("?")
        btn.setFixedSize(22, 22)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        return btn

    def translate_ui(self):
        self.titl.setText(self.tr("Dónde instalar CuerdOS"))
        self.btn_mode_quick.setText(self.tr("Instalación rápida"))
        self.btn_mode_manual.setText(self.tr("Manual"))
        self.quick_disk_label.setText(self.tr("Disco donde instalar:"))
        self.quick_fs_label.setText(self.tr("Sistema de archivos:"))
        for i in range(self.quick_fs_combo.count()):
            self.quick_fs_combo.setItemText(i, fs_info.label(self.quick_fs_combo.itemData(i), upper=True))
        self.quick_table_title.setText(self.tr("Resumen"))
        self.quick_table.setHorizontalHeaderLabels(
            [self.tr("Pto. de montaje"), self.tr("Tamaño"), self.tr("Sistema")])

        self.help_luks.setToolTip(self.tr(
            "Crea un contenedor cifrado en la partición raíz. Se pedirá la "
            "frase al arrancar el equipo.\n\n"
            "Todo el sistema (incluido /home) vivirá dentro del contenedor "
            "cifrado, sin usar las particiones Home/Swap separadas. El swap "
            "lo cubre zram de serie. Recomendación: frase larga (12+ caracteres)."
        ))

        self.luks_check.setText(self.tr("Cifrar partición raíz (LUKS2)"))
        self.lbl_luks_pass.setText(self.tr("Frase de cifrado:"))
        self.lbl_luks_pass2.setText(self.tr("Repetir frase:"))

        self.btn_mode_along.setText(self.tr("Equilibrado"))
        self.cargar_discos()
        self.along.retranslate()
        # Solo se ofrece si se detecta otro sistema
        found = bool(alongside.candidates(self.editor.model))
        self.btn_mode_along.setVisible(found)
        self._update_page_help()
        self._update_quick_summary()
        # Solo se vuelve a pintar: releer los discos descartaría los cambios
        # pendientes del editor.
        self.editor.retranslate()

    def _apply_luks_policy(self):
        """Muestra/oculta la frase LUKS; el editor valida que no haya /home ni swap."""
        on = self.luks_check.isChecked()
        self.luks_fields.setVisible(on)
        self.luks_pass.setEnabled(on)
        self.luks_pass2.setEnabled(on)
        if not on:
            self.luks_pass.clear()
            self.luks_pass2.clear()
        self.editor.set_luks(on)

    def validate_luks(self):
        """Valida la frase LUKS. Devuelve (ok, mensaje)."""
        if not self.luks_check.isChecked():
            return True, ""
        p1, p2 = self.luks_pass.text(), self.luks_pass2.text()
        if not p1 or not p2:
            return False, self.tr(
                "Introduce y confirma la frase de cifrado LUKS."
            )
        if p1 != p2:
            return False, self.tr("Las frases de cifrado no coinciden.")
        if p1.strip() != p1 or len(p1) < 4:
            return False, self.tr(
                "La frase no puede empezar ni terminar con espacios y debe "
                "tener al menos 4 caracteres."
            )
        return True, ""

    def cargar_discos(self):
        prev_quick = self.quick_disk_combo.currentData()
        self.quick_disk_combo.clear()

        for disk in SystemDetector.detect_disks():
            label = f"{disk['model']} ({disk['size']})"
            busy = self._in_use(disk)
            self.quick_disk_combo.addItem(
                label + (" " + self.tr("(en uso)") if busy else ""), disk['name'])
            if busy and not self.demo:
                # Un disco con volúmenes montados (el USB live) no es elegible.
                # En modo demo no se toca nada, así que se puede elegir cualquiera.
                self.quick_disk_combo.model().item(
                    self.quick_disk_combo.count() - 1).setEnabled(False)

        model = self.quick_disk_combo.model()
        free = [i for i in range(self.quick_disk_combo.count()) if model.item(i).isEnabled()]
        keep = self.quick_disk_combo.findData(prev_quick)
        self.quick_disk_combo.setCurrentIndex(
            keep if keep in free else (free[0] if free else -1))
