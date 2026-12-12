from pathlib import Path
import re
import shutil

from PySide6.QtCore import Qt, Signal, QSize, QTimer, QUrl
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QSyntaxHighlighter, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QFrame,
    QPlainTextEdit,
    QFileDialog,
    QMessageBox,
    QSizePolicy,
)

from ui import icons, styles
from ui.result_widgets import StatusBadge, reveal
from ui.title_widget import make_page_title

_ERROR_RE = re.compile(r"(?i)\b(error|errors|failed|failure|fatal|cannot|unable|denied|no such)\b|\u2718")
_WARN_RE = re.compile(r"(?i)\b(warn|warning)\b")


class LogHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self._error = QTextCharFormat()
        self._error.setForeground(QColor("#ff8a8a"))
        self._error.setFontWeight(QFont.Weight.DemiBold)
        self._warn = QTextCharFormat()
        self._warn.setForeground(QColor("#e8c36a"))

    def highlightBlock(self, text):
        if _ERROR_RE.search(text):
            self.setFormat(0, len(text), self._error)
        elif _WARN_RE.search(text):
            self.setFormat(0, len(text), self._warn)


class InstallationErrorPage(QWidget):
    # Pantalla final para errores de instalación y gestión del registro.

    retry_requested = Signal()
    _DETAIL_LIMIT = 320

    def __init__(self, parent=None, log_path="/tmp/installation.log"):
        super().__init__(parent)
        self.log_path = Path(log_path)
        self.error_message = ""
        self.setup_ui()
        self.translate_ui()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*styles.margins(32, 24, 32, 12))
        main_layout.setSpacing(0)

        self.titl = QLabel()
        self.titl.setObjectName("title")
        main_layout.addWidget(make_page_title(self.titl, "dialog-error"))
        main_layout.addSpacing(12)

        card = QFrame()
        card.setObjectName("formCard")
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.setSpacing(22)

        side = QVBoxLayout()
        side.setSpacing(8)
        self.badge = StatusBadge(False, 104)
        side.addWidget(self.badge, 0, Qt.AlignHCenter)

        self.error_title = QLabel()
        self.error_title.setObjectName("errorTitle")
        self.error_title.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.error_title.setWordWrap(True)
        side.addWidget(self.error_title)

        self.error_summary = QLabel()
        self.error_summary.setObjectName("completionSubtitle")
        self.error_summary.setAlignment(Qt.AlignLeft | Qt.AlignBottom)
        self.error_summary.setWordWrap(True)
        side.addSpacing(6)
        side.addWidget(self.error_summary)

        self.error_detail = QLabel()
        self.error_detail.setObjectName("errorDetailLabel")
        self.error_detail.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.error_detail.setWordWrap(True)
        self.error_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        side.addWidget(self.error_detail)
        side.addStretch(1)

        self.log_hint = QLabel()
        self.log_hint.setObjectName("completionSubtitle")
        self.log_hint.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.log_hint.setWordWrap(True)
        side.addWidget(self.log_hint)

        side_box = QWidget()
        side_box.setObjectName("transparentBox")
        side_box.setFixedWidth(270)
        side_box.setLayout(side)
        card_layout.addWidget(side_box)

        log_col = QVBoxLayout()
        log_col.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(10)
        self.log_header = QLabel()
        self.log_header.setObjectName("panelHeader")
        header.addWidget(self.log_header)
        self.log_path_label = QLabel()
        self.log_path_label.setObjectName("panelPath")
        self.log_path_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.log_path_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header.addWidget(self.log_path_label, 1)
        log_col.addLayout(header)

        self.log_preview = QPlainTextEdit()
        self.log_preview.setObjectName("errorLog")
        self.log_preview.setReadOnly(True)
        self.log_preview.setMinimumHeight(170)
        self.log_preview.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._highlighter = LogHighlighter(self.log_preview.document())
        log_col.addWidget(self.log_preview, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        self.btn_copy = self._button("edit-copy", "actionButton", self.copy_error)
        self.btn_export_log = self._button("document-save", "actionButton", self.export_log)
        self.btn_open_log = self._button("text-x-log", "warnButton", self.open_log)
        for b in (self.btn_copy, self.btn_export_log, self.btn_open_log):
            buttons.addWidget(b)
        log_col.addLayout(buttons)

        self._log_col = QWidget()
        self._log_col.setObjectName("transparentBox")
        self._log_col.setLayout(log_col)
        card_layout.addWidget(self._log_col, 1)
        main_layout.addWidget(card, 1)

        self._side_items = [self.error_title, self.error_summary, self.error_detail, self.log_hint]
        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.timeout.connect(self._reset_copy_text)

    @staticmethod
    def _button(icon_name, object_name, slot):
        b = QPushButton()
        b.setObjectName(object_name)
        b.setIcon(icons.icon(icon_name, "#ffffff", 18))
        b.setIconSize(QSize(18, 18))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def showEvent(self, event):
        super().showEvent(event)
        reveal([*self._side_items, self._log_col], delay=450, step=90)

    def translate_ui(self):
        self.titl.setText(self.tr("Instalación fallida"))
        self.error_title.setText(self.tr("La instalación no se pudo completar."))
        self.error_summary.setText(self.tr("Se produjo el siguiente error:"))
        self.log_hint.setText(self.tr("El registro puede ayudar a diagnosticar el problema."))
        self.log_header.setText(self.tr("Registro de instalación"))
        self.btn_open_log.setText(self.tr("Abrir log"))
        self.btn_export_log.setText(self.tr("Exportar log"))
        self._reset_copy_text()
        if self.error_message:
            self._update_detail()

    def _reset_copy_text(self):
        self.btn_copy.setText(self.tr("Copiar error"))

    def _update_detail(self):
        text = self.error_message
        if len(text) > self._DETAIL_LIMIT:
            text = text[: self._DETAIL_LIMIT].rstrip() + "\u2026"
        self.error_detail.setText(text)
        self.error_detail.setToolTip(self.error_message)
        self.log_path_label.setText(str(self.log_path))
        self.log_path_label.setToolTip(str(self.log_path))

    def set_error(self, message, log_path=None):
        self.error_message = message or self.tr("Error desconocido")
        if log_path:
            self.log_path = Path(log_path)
        self._update_detail()
        self._load_log_preview()

    def copy_error(self):
        QApplication.clipboard().setText(self.error_message)
        self.btn_copy.setText(self.tr("Copiado"))
        self._copy_timer.start(1600)

    def _load_log_preview(self):
        if not self.log_path.is_file():
            self.log_preview.setPlainText(self.tr("El archivo de registro no está disponible."))
            return
        try:
            content = self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError as error:
            msg_open = self.tr('No se pudo abrir el registro de instalación.')
            content = f"{msg_open}: {error}"
        self.log_preview.setPlainText(content[-12000:])
        self.log_preview.moveCursor(QTextCursor.MoveOperation.End)

    def open_log(self):
        if not self.log_path.is_file():
            QMessageBox.warning(
                self,
                self.tr("Registro no disponible"),
                self.tr("El archivo de registro no está disponible."),
            )
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.log_path))):
            QMessageBox.warning(
                self,
                self.tr("Error"),
                self.tr("No se pudo abrir el registro de instalación."),
            )

    def export_log(self):
        if not self.log_path.is_file():
            QMessageBox.warning(
                self,
                self.tr("Registro no disponible"),
                self.tr("El archivo de registro no está disponible."),
            )
            return
        destination, _ = QFileDialog.getSaveFileName(
            self,
            self.tr("Exportar registro de instalación"),
            str(Path.home() / "kron-installation.log"),
            "Log files (*.log);;All files (*)",
        )
        if not destination:
            return
        try:
            shutil.copyfile(self.log_path, destination)
        except OSError as error:
            QMessageBox.critical(
                self,
                self.tr("Error"),
                self.tr('No se pudo exportar el registro de instalación.') + f": {error}",
            )
            return
        QMessageBox.information(
            self,
            self.tr("Registro exportado"),
            self.tr("El registro se exportó correctamente."),
        )
