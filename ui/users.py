import re
import unicodedata

from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QLineEdit, QFrame,
    QPushButton, QSizePolicy, QFormLayout, QCheckBox, QMessageBox
)
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QColor, QPainter

from ui import icons, styles
from ui.title_widget import make_page_title
from utils.password_strength import level as password_level

_LEVEL_COLORS = ("#d46b6b", "#d4956b", "#d6c76b", "#8fbf7a", "#5fd08a")
_WEAK_MAX_LEVEL = 1


class StrengthMeter(QWidget):
    """Barra de cuatro tramos con el nivel de la contraseña y su texto."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._level = -1
        self._bar = QWidget()
        self._bar.setFixedHeight(6)
        self._bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._bar.paintEvent = self._paint_bar
        self._text = QLabel()
        self._text.setMinimumWidth(styles.scale(90))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._bar, 1, Qt.AlignVCenter)
        lay.addWidget(self._text)

    def set_level(self, level, text=""):
        self._level = level
        color = _LEVEL_COLORS[level] if level >= 0 else "transparent"
        self._text.setText(text)
        self._text.setStyleSheet(f"color:{color}; font-size:{styles.scale(11)}px; font-weight:bold;")
        self._bar.update()

    def _paint_bar(self, _event):
        p = QPainter(self._bar)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        segments, gap = 5, 4
        seg = (self._bar.width() - gap * (segments - 1)) / segments
        for i in range(segments):
            lit = i <= self._level
            p.setBrush(QColor(_LEVEL_COLORS[self._level]) if lit else QColor("#3a4a42"))
            p.drawRoundedRect(QRectF(i * (seg + gap), 0, seg, self._bar.height()), 3, 3)
        p.end()


class UsersPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setup_ui()
        self.translate_ui()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*styles.margins(32, 24, 32, 12))
        main_layout.setSpacing(0)

        # Titulo de pagina
        self.titl = QLabel()
        self.titl.setObjectName("title")
        main_layout.addWidget(make_page_title(self.titl, "system-users"))
        main_layout.addSpacing(14)

        # ===== Unica card con todo el formulario =====
        card = QFrame()
        card.setObjectName("formCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 20, 24, 20)
        card_layout.setSpacing(4)

        # --- FormLayout unico: label izquierda, input derecha ---
        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(16)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setFormAlignment(Qt.AlignLeft)
        self.nombre_label = QLabel()
        self.nombre_equipo = QLineEdit("cuerdos-pc")

        self.username_label = QLabel()
        self.username_name = QLineEdit("CuerdOS User")

        self.user_label = QLabel()
        self.user_name = QLineEdit()

        form.addRow(self.nombre_label, self.nombre_equipo)
        form.addRow(self.username_label, self.username_name)
        form.addRow(self.user_label, self.user_name)

        card_layout.addLayout(form)

        # --- Separador ---
        sep1 = QFrame()
        sep1.setFixedHeight(1)
        sep1.setStyleSheet(
            "border: none; border-top: 1px solid #3a4a42;"
        )
        card_layout.addSpacing(6)
        card_layout.addWidget(sep1)
        card_layout.addSpacing(10)

        # --- Seccion 2: Contrasena de usuario ---
        self.pass_label = QLabel()
        self.pass_label.setObjectName("subtitle")
        card_layout.addWidget(self.pass_label)
        card_layout.addSpacing(4)

        pass_form = QFormLayout()
        pass_form.setVerticalSpacing(10)
        pass_form.setHorizontalSpacing(16)
        pass_form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        pass_form.setFormAlignment(Qt.AlignLeft)

        self.user_pass_label = QLabel()

        self.user_pass = QLineEdit()
        self.user_pass.setEchoMode(QLineEdit.Password)
        self.user_pass.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.btn_show_user_pass = QPushButton()
        self.btn_show_user_pass.setObjectName("togglePassButton")
        self.btn_show_user_pass.setFixedSize(32, 32)
        self.btn_show_user_pass.setCheckable(True)
        self.btn_show_user_pass.setIconSize(QSize(16, 16))
        self._set_eye_icon(self.btn_show_user_pass, visible=False)
        self.btn_show_user_pass.clicked.connect(self._toggle_user_pass_visibility)

        user_pass_row = QHBoxLayout()
        user_pass_row.setSpacing(8)
        user_pass_row.addWidget(self.user_pass)
        user_pass_row.addWidget(self.btn_show_user_pass)

        self.user_pass_confirm_label = QLabel()
        self.user_pass_confirm = QLineEdit()
        self.user_pass_confirm.setEchoMode(QLineEdit.Password)
        self.user_pass_confirm.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.user_strength = StrengthMeter()

        pass_form.addRow(self.user_pass_label, user_pass_row)
        pass_form.addRow("", self.user_strength)
        pass_form.addRow(self.user_pass_confirm_label, self.user_pass_confirm)

        self.user_pass_error = QLabel()
        self.user_pass_error.setObjectName("errorLabel")
        self.user_pass_error.hide()
        pass_form.addRow("", self.user_pass_error)

        card_layout.addLayout(pass_form)

        # --- Usar la misma contrasena para root ---
        self.chk_same_pass = QCheckBox()
        self.chk_same_pass.setObjectName("samePasswordCheck")
        self.chk_same_pass.toggled.connect(self._on_same_pass_toggled)
        card_layout.addSpacing(6)
        card_layout.addWidget(self.chk_same_pass)

        # --- Separador ---
        sep2 = QFrame()
        sep2.setFixedHeight(1)
        sep2.setStyleSheet(
            "border: none; border-top: 1px solid #3a4a42;"
        )
        card_layout.addSpacing(6)
        card_layout.addWidget(sep2)
        card_layout.addSpacing(10)

        # --- Seccion 3: Contrasena de root ---
        self.root_label = QLabel()
        self.root_label.setObjectName("subtitle")
        card_layout.addWidget(self.root_label)
        card_layout.addSpacing(4)

        root_form = QFormLayout()
        root_form.setVerticalSpacing(10)
        root_form.setHorizontalSpacing(16)
        root_form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        root_form.setFormAlignment(Qt.AlignLeft)

        self.root_pass_label = QLabel()

        self.root_pass = QLineEdit()
        self.root_pass.setEchoMode(QLineEdit.Password)
        self.root_pass.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.btn_show_root_pass = QPushButton()
        self.btn_show_root_pass.setObjectName("togglePassButton")
        self.btn_show_root_pass.setFixedSize(32, 32)
        self.btn_show_root_pass.setCheckable(True)
        self.btn_show_root_pass.setIconSize(QSize(16, 16))
        self._set_eye_icon(self.btn_show_root_pass, visible=False)
        self.btn_show_root_pass.clicked.connect(self._toggle_root_pass_visibility)

        root_pass_row = QHBoxLayout()
        root_pass_row.setSpacing(8)
        root_pass_row.addWidget(self.root_pass)
        root_pass_row.addWidget(self.btn_show_root_pass)

        self.root_pass_confirm_label = QLabel()
        self.root_pass_confirm = QLineEdit()
        self.root_pass_confirm.setEchoMode(QLineEdit.Password)
        self.root_pass_confirm.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.root_strength = StrengthMeter()

        root_form.addRow(self.root_pass_label, root_pass_row)
        root_form.addRow("", self.root_strength)
        root_form.addRow(self.root_pass_confirm_label, self.root_pass_confirm)

        self.root_pass_error = QLabel()
        self.root_pass_error.setObjectName("errorLabel")
        self.root_pass_error.hide()
        root_form.addRow("", self.root_pass_error)

        self.root_form_container = QWidget()
        self.root_form_container.setLayout(root_form)
        card_layout.addWidget(self.root_form_container)

        # --- Inicio de sesión automático ---
        self.autologin_check = QCheckBox()
        self.autologin_check.setObjectName("autologinCheck")
        self.autologin_check.setEnabled(False)
        self.autologin_check.hide()
        card_layout.addSpacing(12)
        card_layout.addWidget(self.autologin_check)

        self.autologin_info = QLabel()
        self.autologin_info.setObjectName("hintLabel")
        self.autologin_info.setWordWrap(True)
        self.autologin_info.hide()
        card_layout.addWidget(self.autologin_info)

        main_layout.addWidget(card)
        main_layout.addStretch()

        # Conexiones
        self.username_name.textChanged.connect(self._update_login)
        self._update_login(self.username_name.text())

        self.user_pass.textChanged.connect(self._validate_user_password)
        self.user_pass_confirm.textChanged.connect(self._validate_user_password)
        self.root_pass.textChanged.connect(self._validate_root_password)
        self.root_pass_confirm.textChanged.connect(self._validate_root_password)

        self.user_pass.textChanged.connect(self._update_strength)
        self.root_pass.textChanged.connect(self._update_strength)
        self.user_pass.textChanged.connect(self._sync_root_pass_if_needed)
        self.user_pass_confirm.textChanged.connect(self._sync_root_pass_if_needed)

    def translate_ui(self):
        self.titl.setText(self.tr("Información personal"))
        self.nombre_label.setText(self.tr("Nombre del equipo:"))
        self.username_label.setText(self.tr("Nombre completo:"))
        self.user_label.setText(self.tr("Usuario (login):"))
        self.pass_label.setText(self.tr("Contraseña del usuario"))
        self.root_label.setText(self.tr("Contraseña de root"))

        self.autologin_check.setText(self.tr("Iniciar sesión automáticamente"))
        self.autologin_info.setText(
            self.tr("Disponible con SDDM, LightDM, GDM y Greetd.")
        )

        self.user_pass_label.setText(self.tr("Contraseña:"))
        self.user_pass_confirm_label.setText(self.tr("Confirmar:"))
        self.root_pass_label.setText(self.tr("Contraseña:"))
        self.root_pass_confirm_label.setText(self.tr("Confirmar:"))

        self.user_pass.setPlaceholderText(self.tr("Contraseña"))
        self.root_pass.setPlaceholderText(self.tr("Contraseña"))
        self.user_pass_confirm.setPlaceholderText(self.tr("Repetir contraseña"))
        self.root_pass_confirm.setPlaceholderText(self.tr("Repetir contraseña"))

        self.user_pass_error.setText(
            self.tr("Las contraseñas de usuario no coinciden")
        )
        self.root_pass_error.setText(
            self.tr("Las contraseñas de root no coinciden")
        )

        self.chk_same_pass.setText(
            self.tr("Usar la misma contraseña para el usuario root")
        )
        self._update_strength()

    def _level_text(self, level):
        return (
            self.tr("Muy débil"), self.tr("Débil"), self.tr("Aceptable"),
            self.tr("Fuerte"), self.tr("Muy fuerte"),
        )[level]

    def _update_strength(self, *_):
        for edit, meter in ((self.user_pass, self.user_strength),
                            (self.root_pass, self.root_strength)):
            if edit.text():
                lvl = password_level(edit.text())
                meter.set_level(lvl, self._level_text(lvl))
            else:
                meter.set_level(-1)

    def confirm_weak_passwords(self):
        """Avisa si alguna contraseña es débil; True si se puede continuar."""
        checks = [(self.user_pass.text(), self.tr("del usuario"))]
        if not self.chk_same_pass.isChecked() and self.root_pass.text() != self.user_pass.text():
            checks.append((self.root_pass.text(), self.tr("de root")))
        for password, who in checks:
            lvl = password_level(password)
            if lvl > _WEAK_MAX_LEVEL:
                continue
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle(self.tr("Contraseña débil"))
            box.setText(
                self.tr("La contraseña {who} es {level}. Es fácil de adivinar.\n\n"
                        "¿Desea continuar de todas formas?").format(
                    who=who, level=self._level_text(lvl).lower())
            )
            go = box.addButton(self.tr("Continuar de todas formas"), QMessageBox.AcceptRole)
            change = box.addButton(self.tr("Cambiar la contraseña"), QMessageBox.RejectRole)
            box.setDefaultButton(change)
            box.setEscapeButton(change)
            box.exec()
            if box.clickedButton() is not go:
                return False
        return True

    def _update_login(self, text):
        normalized = unicodedata.normalize("NFKD", text)
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii")

        login = ascii_text.lower()
        login = re.sub(r"[^a-z0-9]+", "-", login)
        login = login.strip("-")

        self.user_name.setText(login)

    @staticmethod
    def _set_eye_icon(button, visible):
        button.setIcon(icons.icon("eye-on" if visible else "eye-off"))

    def _toggle_user_pass_visibility(self, checked):
        self.user_pass.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._set_eye_icon(self.btn_show_user_pass, visible=checked)

    def _toggle_root_pass_visibility(self, checked):
        self.root_pass.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._set_eye_icon(self.btn_show_root_pass, visible=checked)

    def _on_same_pass_toggled(self, checked):
        self.root_pass.setReadOnly(checked)
        self.root_pass_confirm.setReadOnly(checked)
        self.btn_show_root_pass.setEnabled(not checked)
        self.root_label.setVisible(not checked)
        self.root_form_container.setVisible(not checked)

        if checked:
            self.root_pass.setText(self.user_pass.text())
            self.root_pass_confirm.setText(self.user_pass_confirm.text())
            self.root_pass_error.hide()
        else:
            self._validate_root_password()

    def _sync_root_pass_if_needed(self):
        if self.chk_same_pass.isChecked():
            self.root_pass.setText(self.user_pass.text())
            self.root_pass_confirm.setText(self.user_pass_confirm.text())

    def _check_match(self, pass1, pass2, error_label, ctx_user):
        """Valida que dos campos de contrasena coincidan.

        Returns True si son validos (coinciden o estan vacios),
        False si hay error y muestra el mensaje en *error_label*.
        """
        if pass1:
            if not pass2:
                error_label.setText(
                    self.tr("Debe repetir la contraseña")
                )
                error_label.show()
                return False
            elif pass1 != pass2:
                error_label.setText(
                    self.tr("Las contraseñas de {ctx_user} no coinciden").format(ctx_user=ctx_user)
                )
                error_label.show()
                return False
        error_label.hide()
        return True

    def _validate_user_password(self):
        return self._check_match(
            self.user_pass.text(),
            self.user_pass_confirm.text(),
            self.user_pass_error,
            "usuario",
        )

    def _validate_root_password(self):
        return self._check_match(
            self.root_pass.text(),
            self.root_pass_confirm.text(),
            self.root_pass_error,
            "root",
        )

    def set_autologin_support(self, display_manager):
        # Configura la disponibilidad de autologin para el gestor detectado.
        supported_managers = {"sddm", "lightdm", "gdm", "greetd"}
        manager = (display_manager or "").lower()
        supported = manager in supported_managers

        self.autologin_check.setEnabled(supported)
        self.autologin_check.setVisible(supported)
        self.autologin_info.setVisible(supported)

        if not supported:
            self.autologin_check.setChecked(False)

    def validate_passwords(self):
        user_valid = self._validate_user_password()

        if self.chk_same_pass.isChecked():
            self.root_pass_error.hide()
            root_valid = user_valid

            if not self.user_pass.text():
                self.user_pass_error.setText(
                    self.tr("La contraseña de usuario es obligatoria")
                )
                self.user_pass_error.show()
                user_valid = False
                root_valid = False

            return user_valid and root_valid

        root_valid = self._validate_root_password()

        if not self.user_pass.text():
            self.user_pass_error.setText(
                self.tr("La contraseña de usuario es obligatoria")
            )
            self.user_pass_error.show()
            user_valid = False

        if not self.root_pass.text():
            self.root_pass_error.setText(
                self.tr("La contraseña de root es obligatoria")
            )
            self.root_pass_error.show()
            root_valid = False

        return user_valid and root_valid
