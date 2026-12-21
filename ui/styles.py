import os
import re

# Factor de densidad global (1.0 = normal; < 1.0 = compacto para pantallas pequenas)
DENSITY = 1.0


def set_density(factor):
    global DENSITY
    DENSITY = max(0.7, min(1.0, float(factor)))


def scale(n, minimum=1):
    return max(minimum, int(round(n * DENSITY)))


def margins(l, t, r, b):
    return scale(l, 8), scale(t, 6), scale(r, 8), scale(b, 4)


def auto_density(height):
    """Densidad segun la altura util de la pantalla (px logicos)."""
    if height >= 950:
        return 1.0
    if height >= 820:
        return 0.92
    if height >= 740:
        return 0.85
    return 0.78


def _scale_sheet(sheet, factor):
    if factor >= 0.999:
        return sheet
    props = re.compile(r"^(\s*)(font-size|min-height|padding|margin)(\s*:\s*)([^;]+);", re.M)

    def px(m):
        v = max(1, int(round(int(m.group(1)) * factor)))
        return f"{v}px"

    def fix(m):
        value = re.sub(r"(\d+)px", px, m.group(4))
        return f"{m.group(1)}{m.group(2)}{m.group(3)}{value};"
    return props.sub(fix, sheet)


def global_stylesheet(assets_dir=None, density=None):
    """Retorna el stylesheet global.

    Si *assets_dir* se proporciona (ruta absoluta al directorio ui/assets),
    la flecha del QComboBox usara esa ruta en vez de una relativa al CWD.
    """
    _arrow_url = "ui/assets/arrow-down.svg"
    if assets_dir:
        _arrow_url = os.path.join(assets_dir, "arrow-down.svg")
    _sheet = """
    /* ============================
       GLOBAL
       ============================ */
    QWidget {
        background-color: #1f2421;
        color: #e6f1ea;
    }

    /* ============================
       LABELS
       ============================ */
    QLabel {
        color: #e6f1ea;
        background-color: transparent;
    }

    QLabel#title {
        font-size: 20px;
        font-weight: 600;
        color: #dff5e4;
        background-color: transparent;
    }

    QWidget#titleRow {
        background-color: transparent;
        padding-bottom: 10px;
        border-bottom: 1px solid #3a4a42;
    }

    QLabel#titleIcon {
        background-color: transparent;
    }

    QLabel#welcomeTitle {
        font-size: 32px;
        font-weight: 600;
        color: #dff5e4;
    }

    QLabel#welcomeSubtitle {
        font-size: 15px;
        font-weight: 500;
        color: #9fb7a7;
    }

    QLabel#completionTitle {
        font-weight: 600;
        color: #dff5e4;
        background: transparent;
    }

    QLabel#completionSubtitle {
        font-weight: 400;
        color: #9fb7a7;
        background: transparent;
    }

    QLabel#subtitle {
        font-size: 14px;
        color: #9fb7a7;
    }

    QLabel#footer {
        font-size: 13px;
        color: #7f9688;
    }

    QLabel#errorLabel {
        color: #d46b6b;
        font-size: 11px;
        font-weight: bold;
    }

    QLabel#statusLabel {
        font-size: 18px;
        color: #dff5e4;
    }

    QLabel#errorStatusLabel {
        font-size: 18px;
        color: #d46b6b;
    }

    QLabel#errorDetailLabel {
        color: #f0b2b2;
        font-size: 13px;
        font-weight: 500;
        background-color: #2a2424;
        border: 1px solid #5a3d3d;
        border-radius: 8px;
        padding: 10px 14px;
    }

    QLabel#welcomeTitle {
        color: #ffffff;
        font-size: 22px;
        font-weight: 300;
        background-color: transparent;
    }

    QLabel#netCardLabel {
        color: #ffffff;
        font-size: 14px;
        font-weight: bold;
    }

    /* ============================
       BOTON ACERCA DE (pie)
       ============================ */
    QPushButton#aboutIconButton {
        background-color: transparent;
        border: none;
        border-radius: 18px;
        padding: 0px;
    }

    QPushButton#aboutIconButton:hover {
        background-color: #2a312d;
    }

    /* ============================
       PANTALLAS FINALES
       ============================ */
    QLabel#hintLabel {
        font-size: 12px;
        color: #9fb7a7;
    }

    QWidget#transparentBox {
        background-color: transparent;
    }

    QFrame#infoTile {
        background-color: #252b28;
        border: 1px solid #3a4a42;
        border-radius: 10px;
    }

    QLabel#tileIcon {
        background-color: #1f2a24;
        border: 1px solid #3f6b50;
        border-radius: 20px;
    }

    QLabel#tileTitle {
        font-size: 13px;
        font-weight: 600;
        color: #dff5e4;
    }

    QLabel#tileText {
        font-size: 12px;
        color: #9fb7a7;
    }

    QLabel#errorTitle {
        font-size: 17px;
        font-weight: 600;
        color: #ffd0d0;
    }

    QLabel#panelHeader {
        font-size: 13px;
        font-weight: 600;
        color: #dff5e4;
    }

    QLabel#panelPath {
        font-size: 11px;
        color: #7f9688;
    }

    QPlainTextEdit#errorLog {
        background-color: #0d0f0e;
        color: #8cc997;
        border: 1px solid #3a4a42;
        border-radius: 8px;
        font-family: "Noto Sans Mono", monospace;
        font-size: 12px;
        padding: 8px;
    }

    /* ============================
       FORM CARD
       ============================ */
    QFrame#formCard {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 12px;
    }

    /* ============================
       ENVOLTORIO COMBO + "?"
       ============================ */
    QWidget#comboHelpWrap {
        background-color: transparent;
    }

    /* ============================
       BOTON DE AYUDA "?"
       ============================ */
    QToolButton#helpButton {
        background-color: #2a312d;
        color: #9fb7a7;
        border: 1px solid #3a4a42;
        border-radius: 11px;
        font-weight: bold;
        font-size: 12px;
        padding: 0px;
    }

    QToolButton#helpButton:hover {
        background-color: #3a4a42;
        color: #dff5e4;
    }

    /* ============================
       BOTONES DE NAVEGACION
       ============================ */
    QPushButton#navButton {
        background-color: #2c332f;
        padding: 10px 28px;
        border-radius: 8px;
        color: #d7efe0;
        font-weight: 500;
        font-size: 14px;
        border: 1px solid transparent;
        min-height: 20px;
    }

    QPushButton#navButton:hover {
        background-color: #3e5f4a;
        border: 1px solid #7bcf93;
    }

    QPushButton#navButton:pressed {
        background-color: #2b4a38;
    }

    QPushButton#navButton:disabled {
        background-color: #1f2421;
        color: #4a5a50;
        border: 1px solid #2a312d;
    }

    /* Boton Atras */
    QPushButton#backButton {
        background-color: #2c332f;
        padding: 10px 28px;
        border-radius: 8px;
        color: #d7efe0;
        font-weight: 500;
        font-size: 14px;
        border: 1px solid transparent;
        min-height: 20px;
    }

    QPushButton#backButton:hover {
        background-color: #3e5f4a;
        border: 1px solid #7bcf93;
    }

    QPushButton#backButton:pressed {
        background-color: #2b4a38;
    }

    /* Boton Siguiente (estado normal) */
    QPushButton#nextButton {
        background-color: #2c332f;
        padding: 10px 28px;
        border-radius: 8px;
        color: #d7efe0;
        font-weight: 500;
        font-size: 14px;
        border: 1px solid transparent;
        min-height: 20px;
    }

    QPushButton#nextButton:hover {
        background-color: #3e5f4a;
        border: 1px solid #7bcf93;
    }

    QPushButton#nextButton:pressed {
        background-color: #2b4a38;
    }

    /* Boton Instalar (estado verde en pagina Discos) */
    QPushButton#installButton {
        background-color: #6fa67a;
        border-radius: 8px;
        padding: 10px 28px;
        font-weight: 600;
        font-size: 14px;
        color: #ffffff;
        border: 1px solid #6fa67a;
        min-height: 20px;
    }

    QPushButton#installButton:hover {
        background-color: #323b36;
        border: 1px solid #6fa67a;
    }

    QPushButton#installButton:pressed {
        background-color: #26302a;
    }

    /* Boton Reiniciar (estado en pagina Instalacion completada) */
    QPushButton#rebootButton {
        background-color: #6fa67a;
        border-radius: 8px;
        padding: 10px 28px;
        font-weight: 600;
        font-size: 14px;
        color: #ffffff;
        border: 1px solid #6fa67a;
        min-height: 20px;
    }

    QPushButton#rebootButton:hover {
        background-color: #7bcf93;
        border: 1px solid #7bcf93;
    }

    QPushButton#rebootButton:pressed {
        background-color: #5a8f65;
    }

    /* ============================
       BOTONES DE ACCION
       (Autopart, Partition Manager, Toggle Log)
       ============================ */
    QPushButton#actionButton {
        background-color: #2a312d;
        border-radius: 8px;
        text-align: center;
        padding: 8px 16px;
        border: 1px solid transparent;
        color: #d7efe0;
        font-weight: 500;
        min-height: 20px;
    }

    QPushButton#actionButton:hover {
        background-color: #323b36;
        border: 1px solid #6fa67a;
    }

    QPushButton#actionButton:pressed {
        background-color: #26302a;
    }

    QPushButton#actionButton:disabled {
        background-color: #1f2421;
        color: #4a5a50;
        border: 1px solid #2a312d;
    }

    /* Botones de iconos del editor de particiones */
    QToolButton#iconButton {
        background-color: #2a312d;
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 6px;
        min-width: 22px;
        min-height: 22px;
        color: #d7efe0;
    }

    QToolButton#iconButton:hover {
        background-color: #323b36;
        border: 1px solid #6fa67a;
    }

    QToolButton#iconButton:pressed {
        background-color: #26302a;
    }

    QToolButton#iconButton:disabled {
        background-color: #1f2421;
        border: 1px solid #2a312d;
    }

    QToolButton#iconButton::menu-indicator {
        image: none;
    }

    QMenu {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 8px;
        padding: 6px;
        color: #e6f1ea;
    }

    QMenu::item {
        padding: 8px 18px 8px 12px;
        border-radius: 6px;
    }

    QMenu::item:selected {
        background-color: #3e5f4a;
        color: #ffffff;
    }

    /* Selector de modo de instalación (rápida / manual) */
    QPushButton#modeButton {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 8px;
        padding: 10px 16px;
        color: #d7efe0;
        font-weight: 500;
        min-height: 20px;
    }

    QPushButton#modeButton:hover {
        border: 1px solid #6fa67a;
    }

    QPushButton#modeButton:checked {
        background-color: #6fa67a;
        border: 1px solid #6fa67a;
        color: #ffffff;
        font-weight: 600;
    }

    QLabel#warnLabel {
        color: #e0b862;
        background-color: transparent;
    }

    /* Boton Autoparticionado (estilo warning/destacado) */
    QPushButton#warnButton {
        background-color: #6fa67a;
        border-radius: 8px;
        padding: 8px 16px;
        font-weight: 600;
        color: #ffffff;
        border: 1px solid #6fa67a;
        min-height: 20px;
    }

    QPushButton#warnButton:hover {
        background-color: #323b36;
        border: 1px solid #6fa67a;
        color: #6fa67a;
    }

    QPushButton#warnButton:pressed {
        background-color: #26302a;
    }

    /* Boton mostrar/ocultar contrasena */
    QPushButton#togglePassButton {
        background-color: transparent;
        border: 1px solid #3a4a42;
        border-radius: 6px;
        padding: 4px;
        color: #9fb7a7;
        font-size: 12px;
        min-height: 20px;
    }

    QPushButton#togglePassButton:hover {
        background-color: #323b36;
        border: 1px solid #6fa67a;
        color: #d7efe0;
    }

    QPushButton#togglePassButton:checked {
        color: #6fa67a;
        border: 1px solid #6fa67a;
    }

    /* ============================
    COMBO BOX
    ============================ */
    QComboBox {
        background-color: #2a312d;
        color: #e6f1ea;
        border: 1px solid #3a4a42;
        border-radius: 6px;
        padding: 8px 30px 8px 12px;
        min-height: 20px;
        font-size: 14px;
    }

    QComboBox:hover {
        border-color: #6fa67a;
    }

    QComboBox:disabled {
        background-color: #1f2421;
        color: #4a5a50;
        border-color: #2a312d;
    }

    QComboBox::drop-down {
        width: 30px;
        border: none;
        background: transparent;
    }

    QComboBox::down-arrow {
        width: 16px;
        height: 16px;
        image: url(_ARROW_URL_PLACEHOLDER_);
    }

    /* Desplegable */
    QComboBox QAbstractItemView, QListView#comboPopup {
        background-color: #2a312d;
        color: #e6f1ea;
        border: 1px solid #3a4a42;
        selection-background-color: #3e5f4a;
        selection-color: #ffffff;
        outline: none;
    }

    QComboBox QAbstractItemView::item, QListView#comboPopup::item {
        padding: 6px 12px;
        min-height: 28px;
    }

    QComboBox QAbstractItemView::item:hover, QListView#comboPopup::item:hover {
        background-color: #323b36;
    }

    QComboBox QAbstractItemView::item:selected, QListView#comboPopup::item:selected {
        background-color: #3e5f4a;
        color: #ffffff;
    }

    /* ============================
       LINE EDIT
       ============================ */
    QLineEdit {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 6px;
        padding: 8px 12px;
        color: #e6f1ea;
        selection-background-color: #3e5f4a;
        font-size: 14px;
        min-height: 20px;
    }

    QLineEdit:hover {
        border: 1px solid #4a5a50;
    }

    QLineEdit:focus {
        border: 1px solid #6fa67a;
    }

    QLineEdit:disabled {
        background-color: #1f2421;
        color: #4a5a50;
        border: 1px solid #2a312d;
    }

    /* ============================
       SPIN BOX (editor de particiones)
       ============================ */
    QSpinBox {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 6px;
        padding: 8px 12px;
        color: #e6f1ea;
        selection-background-color: #3e5f4a;
        font-size: 14px;
        min-height: 20px;
    }

    QSpinBox:hover {
        border: 1px solid #4a5a50;
    }

    QSpinBox:focus {
        border: 1px solid #6fa67a;
    }

    QSpinBox:disabled {
        background-color: #1f2421;
        color: #4a5a50;
        border: 1px solid #2a312d;
    }

    QSpinBox::up-button, QSpinBox::down-button {
        subcontrol-origin: border;
        width: 26px;
        background-color: #323b36;
        border: none;
        border-left: 1px solid #3a4a42;
    }

    QSpinBox::up-button {
        subcontrol-position: top right;
        border-top-right-radius: 6px;
        border-bottom: 1px solid #3a4a42;
    }

    QSpinBox::down-button {
        subcontrol-position: bottom right;
        border-bottom-right-radius: 6px;
    }

    QSpinBox::up-button:hover, QSpinBox::down-button:hover {
        background-color: #3e5f4a;
    }

    QSpinBox::up-button:pressed, QSpinBox::down-button:pressed {
        background-color: #2b4a38;
    }

    QSpinBox::up-arrow {
        width: 14px;
        height: 14px;
        image: url(_ARROW_UP_PLACEHOLDER_);
    }

    QSpinBox::down-arrow {
        width: 14px;
        height: 14px;
        image: url(_ARROW_URL_PLACEHOLDER_);
    }

    QSpinBox::up-arrow:hover {
        image: url(_ARROW_UP_HOVER_PLACEHOLDER_);
    }

    QSpinBox::down-arrow:hover {
        image: url(_ARROW_DOWN_HOVER_PLACEHOLDER_);
    }

    /* ============================
       CHECKBOX
       ============================ */
    QCheckBox {
        spacing: 8px;
        color: #b7d6c2;
        font-size: 14px;
        background-color: transparent;
    }

    QRadioButton {
        spacing: 8px;
        color: #b7d6c2;
        font-size: 14px;
        background-color: transparent;
    }

    QCheckBox::indicator {
        width: 18px;
        height: 18px;
        border-radius: 4px;
        border: 1px solid #6fa67a;
        background-color: #2a312d;
    }

    QCheckBox::indicator:hover {
        border: 1px solid #7bcf93;
    }

    QCheckBox::indicator:checked {
        background-color: #6fa67a;
        border: 1px solid #6fa67a;
    }

    QCheckBox::indicator:disabled {
        background-color: #1f2421;
        border: 1px solid #2a312d;
    }

    QCheckBox:disabled {
        color: #4a5a50;
    }

    /* ============================
       PROGRESS BAR
       ============================ */
    QProgressBar {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 8px;
        text-align: center;
        color: #e6f1ea;
        font-weight: 500;
        min-height: 24px;
        font-size: 13px;
    }

    QProgressBar::chunk {
        background-color: #6fa67a;
        border-radius: 7px;
    }

    /* ============================
       PLAIN TEXT EDIT (Terminal)
       ============================ */
    QPlainTextEdit {
        background-color: #0d0f0e;
        color: #8cc997;
        border: 1px solid #2a312d;
        border-radius: 8px;
        font-family: "Noto Sans Mono", monospace;
        font-size: 12px;
        padding: 8px;
    }

    /* ============================
       TARJETA RED (Online/Offline)
       ============================ */
    QWidget#netCardOnline {
        background-color: #2a5a3a;
        border-radius: 10px;
        border: 1px solid #3a7a4a;
    }

    QWidget#netCardOffline {
        background-color: #5a3a1a;
        border-radius: 10px;
        border: 1px solid #7a5a2a;
    }

    /* ============================
    TABLE WIDGET (Particiones)
    ============================ */
    QTableWidget {
        background-color: #2a312d;
        alternate-background-color: #252b28;
        gridline-color: #3a4a42;
        border: none;
        border-radius: 8px;
        color: #e6f1ea;
        font-size: 13px;
        selection-background-color: #3e5f4a;
        selection-color: #ffffff;
        outline: none;
    }

    QTableWidget::item {
        padding: 8px 10px;
        border-bottom: 1px solid #333b37;
    }

    QTableWidget::item:alternate {
        background-color: #252b28;
    }

    QTableWidget::indicator {
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid #6fa67a;
        background-color: #2a312d;
    }

    QTableWidget::indicator:checked {
        background-color: #6fa67a;
    }

    QTableWidget::indicator:disabled {
        border: 1px solid #3a4a42;
        background-color: #1f2421;
    }

    QHeaderView::section {
        background-color: #232926;
        color: #9fb7a7;
        padding: 8px 10px;
        border: none;
        border-bottom: 1px solid #3a4a42;
        border-right: 1px solid #333b37;
        font-weight: 600;
        font-size: 12px;
    }

    QTableWidget QTableWidgetCornerButton::section {
        background-color: #232926;
        border: none;
    }

    /* ============================
       SCROLLBAR
       ============================ */
    QScrollBar:vertical {
        background: #1f2421;
        width: 8px;
        margin: 0px;
    }

    QScrollBar::handle:vertical {
        background: #3a4a42;
        border-radius: 4px;
        min-height: 20px;
    }

    QScrollBar::handle:vertical:hover {
        background: #4f6b5c;
    }

    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {
        height: 0px;
    }

    QScrollBar::add-page:vertical,
    QScrollBar::sub-page:vertical {
        background: none;
    }

    QScrollBar:horizontal {
        background: #1f2421;
        height: 8px;
        margin: 0px;
    }

    QScrollBar::handle:horizontal {
        background: #3a4a42;
        border-radius: 4px;
        min-width: 20px;
    }

    QScrollBar::handle:horizontal:hover {
        background: #4f6b5c;
    }

    QScrollBar::add-line:horizontal,
    QScrollBar::sub-line:horizontal {
        width: 0px;
    }

    QScrollBar::add-page:horizontal,
    QScrollBar::sub-page:horizontal {
        background: none;
    }

    /* ============================
       MESSAGE BOX (Dialogos)
       ============================ */
    QMessageBox {
        background-color: #1f2421;
    }

    QMessageBox QLabel {
        color: #e6f1ea;
        background-color: transparent;
    }

    QMessageBox QPushButton {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 8px;
        padding: 8px 24px;
        color: #d7efe0;
        font-weight: 500;
        min-width: 90px;
        min-height: 20px;
    }

    QMessageBox QPushButton:hover {
        background-color: #323b36;
        border: 1px solid #6fa67a;
    }

    QMessageBox QPushButton:pressed {
        background-color: #26302a;
    }

    /* ============================
       TOOLTIP
       ============================ */
    QToolTip {
        background-color: #2a312d;
        color: #e6f1ea;
        border: 1px solid #3a4a42;
        border-radius: 6px;
        padding: 6px 10px;
        font-size: 12px;
    }

    /* ============================
       FORM LAYOUT LABELS
       ============================ */
    QFormLayout QLabel {
        color: #9fb7a7;
        font-size: 13px;
        font-weight: 500;
    }

    /* ============================
       FOOTER BAR
       ============================ */
    QWidget#footerBar {
        background-color: #181d1a;
        border-top: 1px solid #2a312d;
    }

    QLabel#stepCounter {
        color: #7f9688;
        font-size: 12px;
        background-color: transparent;
    }

    /* ============================
       SLIDES (Carrusel instalacion)
       ============================ */
    QFrame#slideWidget {
        background-color: transparent;
    }

    QLabel#slideImage {
        background-color: transparent;
    }

    QLabel#slideTitle {
        color: #dff5e4;
        font-size: 30px;
        font-weight: 700;
        background-color: transparent;
    }

    QLabel#slideBody {
        color: #9fb7a7;
        font-size: 14px;
        font-weight: 400;
        background-color: transparent;
    }

    QLabel#installHeader {
        color: #dff5e4;
        font-weight: 600;
        border-bottom: 1px solid #3a4a42;
    }

    QLabel#installPercent {
        color: #9fb7a7;
        background-color: transparent;
    }

    QProgressBar#installProgress {
        background-color: #323b36;
        border: none;
        border-radius: 2px;
        min-height: 4px;
        max-height: 4px;
    }

    QProgressBar#installProgress::chunk {
        background-color: #6fa67a;
        border-radius: 2px;
    }

    QPlainTextEdit#installTerminal, QTextEdit#installTerminal {
        background-color: #0d0f0e;
        color: #8cc997;
        border: none;
        border-radius: 0px;
        font-family: "Noto Sans Mono", monospace;
        font-size: 12px;
        padding: 12px;
    }

    QPushButton#slideNavButton {
        background-color: transparent;
        border: 1px solid #3a4a42;
        border-radius: 6px;
        color: #9fb7a7;
        font-size: 14px;
        font-weight: bold;
        padding: 0px;
    }

    QPushButton#slideNavButton:hover {
        background-color: #323b36;
        border: 1px solid #6fa67a;
        color: #e6f1ea;
    }

    QPushButton#slideNavButton:pressed {
        background-color: #26302a;
    }

    /* ============================
       PAGINA DE RESUMEN
       ============================ */
    QScrollArea#reviewScroll, QWidget#reviewContent {
        background-color: #1f2421;
    }

    QFrame#reviewHero {
        background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                                          stop:0 #2f5a40, stop:1 #243a2e);
        border: 1px solid #4c8a63;
        border-radius: 14px;
    }

    QLabel#reviewHeroIcon {
        background-color: rgba(255, 255, 255, 0.10);
        border: 1px solid rgba(223, 245, 228, 0.25);
        border-radius: 26px;
    }

    QLabel#reviewHeroCaption {
        font-size: 11px;
        font-weight: 600;
        color: #a9d9b8;
        background: transparent;
    }

    QLabel#reviewHeroTitle {
        font-size: 22px;
        font-weight: 600;
        color: #ffffff;
        background: transparent;
    }

    QLabel#reviewHeroSub {
        font-size: 13px;
        color: #cfe9d7;
        background: transparent;
    }

    QFrame#reviewCard {
        background-color: #2a312d;
        border: 1px solid #3a4a42;
        border-radius: 12px;
    }

    QLabel#reviewCardIcon {
        background-color: #1f2a24;
        border: 1px solid #3f6b50;
        border-radius: 16px;
    }

    QLabel#reviewCardTitle {
        font-size: 14px;
        font-weight: 600;
        color: #dff5e4;
    }

    QFrame#reviewSep {
        background-color: #38443d;
        border: none;
    }

    QLabel#reviewKey {
        font-size: 13px;
        color: #9fb7a7;
    }

    QLabel#reviewValue {
        font-size: 13px;
        font-weight: 600;
        color: #f1faf4;
    }

    QLabel#reviewChange {
        font-size: 13px;
        color: #e6f1ea;
    }

    QLabel#chipOn {
        background-color: #2f5a40;
        color: #b9f0c9;
        border: 1px solid #4c8a63;
        border-radius: 10px;
        padding: 2px 12px;
        font-size: 12px;
        font-weight: 600;
    }

    QLabel#chipOff {
        background-color: #232a26;
        color: #8a9f92;
        border: 1px solid #3a4a42;
        border-radius: 10px;
        padding: 2px 12px;
        font-size: 12px;
        font-weight: 600;
    }

    QFrame#reviewNote {
        background-color: #22302a;
        border: 1px solid #3f6b50;
        border-radius: 10px;
    }

    QLabel#reviewNoteText {
        font-size: 13px;
        font-weight: 600;
        color: #dff5e4;
    }
    """
    _dir = assets_dir or "ui/assets"
    _sheet = (_sheet
              .replace("_ARROW_UP_HOVER_PLACEHOLDER_", os.path.join(_dir, "arrow-up-hover.svg"))
              .replace("_ARROW_DOWN_HOVER_PLACEHOLDER_", os.path.join(_dir, "arrow-down-hover.svg"))
              .replace("_ARROW_UP_PLACEHOLDER_", os.path.join(_dir, "arrow-up.svg"))
              .replace("_ARROW_URL_PLACEHOLDER_", _arrow_url))
    return _scale_sheet(_sheet, DENSITY if density is None else density)
