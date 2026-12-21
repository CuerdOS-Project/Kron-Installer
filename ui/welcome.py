from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QHBoxLayout, QComboBox, QSizePolicy
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import QSize, QRectF
from PySide6.QtCore import (
    Qt, Signal, QPropertyAnimation, QParallelAnimationGroup, QEasingCurve,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QPushButton
import os

from ui import icons, ux
from ui.combo import SafeComboBox as QComboBox  # popup dentro de la ventana (ver ui/combo.py)


class WelcomePage(QWidget):
    languageChanged = Signal(str)
    aboutRequested = Signal()

    def __init__(self, sys_data, images_dir=None):
        super().__init__()
        self._images_dir = images_dir
        self.setup_ui(sys_data)
        self.translate_ui()

    def _scale_logo(self):
        # El logo es un SVG: se rasteriza al tamaño final y a la densidad
        # de pantalla para que quede nitido.
        if not self._logo_path or not os.path.isfile(self._logo_path):
            return
        dpr = self.devicePixelRatioF()
        w = max(1, int(ux.logo_width(self.width(), self.height())))
        h = max(1, int(w / ux.LOGO_ASPECT))
        # Con escalas fraccionarias (1.25, 1.5...) el QLabel con politica
        # Ignored colapsaba a ~1 px de alto y el logo se veia como una linea.
        # Se fija el tamaño logico del label al del logo.
        self._logo.setFixedSize(w, h)
        # QIcon.pixmap() ya multiplica por el factor de escala de Qt 6, lo que
        # duplicaba la escala (logo recortado a 1.25/1.5). Se renderiza el SVG
        # directamente a tamaño fisico exacto.
        renderer = QSvgRenderer(self._logo_path)
        pw, ph = max(1, round(w * dpr)), max(1, round(h * dpr))
        pm = QPixmap(pw, ph)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, pw, ph))
        painter.end()
        pm.setDevicePixelRatio(dpr)
        self._logo.setPixmap(pm)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale_logo()

    def setup_ui(self, sys_data):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(32, 32, 32, 12)
        main_layout.setSpacing(16)

        # --- Selector idioma (esquina superior derecha) ---
        top_bar = QHBoxLayout()

        # Boton "Acerca de": esquina superior izquierda de la bienvenida,
        # la unica pagina donde tiene sentido (identidad / version).
        self.btn_about = QPushButton()
        self.btn_about.setObjectName("aboutIconButton")
        self.btn_about.setFixedSize(36, 36)
        self.btn_about.setCursor(Qt.PointingHandCursor)
        self.btn_about.setIconSize(QSize(24, 24))
        self.btn_about.setIcon(icons.icon("help-about", icons.TITLE_COLOR, 24))
        self.btn_about.clicked.connect(self.aboutRequested.emit)
        top_bar.addWidget(self.btn_about)
        top_bar.addStretch()

        language_icon = QLabel()
        language_icon.setPixmap(
            icons.pixmap(
                "preferences-desktop-locale", 20, dpr=self.devicePixelRatioF()
            )
        )

        self.lang_combo = QComboBox()
        self.lang_combo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.lang_combo.setMinimumWidth(120)

        self.lang_combo.addItem("Español", "es_ES")
        self.lang_combo.addItem("English", "en_US")
        self.lang_combo.addItem("Galego", "gl_ES")
        self.lang_combo.addItem("Português", "pt_BR")
        self.lang_combo.addItem("Català", "ca_ES")
        self.lang_combo.addItem("Deutsch", "de_DE")
        self.lang_combo.addItem("Français", "fr_FR")
        self.lang_combo.addItem("日本語", "ja_JP")
        self.lang_combo.addItem("한국어", "ko_KR")
        self.lang_combo.addItem("Italiano", "it_IT")
        self.lang_combo.addItem("Türkçe", "tr_TR")
        self.lang_combo.addItem("Pусский", "ru_RU")
        self.lang_combo.addItem("Polski", "pl_PL")

        self.lang_combo.setCurrentIndex(1)
        self.lang_combo.currentIndexChanged.connect(self.on_language_changed)

        top_bar.addWidget(language_icon)
        top_bar.addWidget(self.lang_combo)

        main_layout.addLayout(top_bar)

        # --- Contenido centrado ---
        center = QVBoxLayout()
        center.addStretch()

        # Logo grande centrado
        logo = QLabel()
        self._logo = logo
        logo.setAlignment(Qt.AlignCenter)
        # El pixmap no debe imponer tamano minimo (evita logo recortado/desbordado)
        logo.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._logo_path = os.path.join(self._images_dir, "logo.svg") if self._images_dir else "images/logo.svg"
        self._scale_logo()
        center.addWidget(logo, alignment=Qt.AlignCenter)

        center.addSpacing(20)

        self.welcome_label = QLabel()
        self.welcome_label.setObjectName("welcomeTitle")
        self.welcome_label.setAlignment(Qt.AlignCenter)
        self.welcome_label.setWordWrap(True)
        center.addWidget(self.welcome_label)

        center.addSpacing(20)

        # Tarjeta de estado de red
        self.has_net = sys_data["net"]
        self.net_card = QWidget()
        self.net_card.setFixedWidth(380)

        if self.has_net:
            self.net_card.setObjectName("netCardOnline")
        else:
            self.net_card.setObjectName("netCardOffline")

        net_layout = QVBoxLayout(self.net_card)
        net_layout.setContentsMargins(20, 14, 20, 14)
        net_layout.setAlignment(Qt.AlignCenter)

        self.net_label = QLabel()
        self.net_label.setObjectName("netCardLabel")
        self.net_label.setWordWrap(True)
        self.net_label.setAlignment(Qt.AlignCenter)

        net_layout.addWidget(self.net_label)
        center.addWidget(self.net_card, alignment=Qt.AlignCenter)

        center.addStretch()
        main_layout.addLayout(center, 1)

    def translate_ui(self):
        self.btn_about.setToolTip(self.tr("Acerca de"))
        self.welcome_label.setText(
            self.tr("Bienvenido al asistente de instalación de CuerdOS")
        )

        if self.has_net:
            self.net_label.setText(
                self.tr(
                    "Se ha detectado conexion a internet.\n"
                    "Instalador en modo online."
                )
            )
        else:
            self.net_label.setText(
                self.tr(
                    "No se ha detectado conexion a internet.\n"
                    "Instalador en modo offline."
                )
            )

    def on_language_changed(self):
        lang = self.lang_combo.currentData()
        self.languageChanged.emit(lang)

    def prepare_entrance(self):
        self._entr_items = [self.welcome_label, self.net_card]
        self._entr_fx = []
        for item in self._entr_items:
            fx = QGraphicsOpacityEffect(item)
            fx.setOpacity(0.0)
            item.setGraphicsEffect(fx)
            self._entr_fx.append(fx)

    def play_entrance(self):
        if not getattr(self, "_entr_fx", None):
            self.prepare_entrance()
        group = QParallelAnimationGroup(self)
        for fx in self._entr_fx:
            fade = QPropertyAnimation(fx, b"opacity", group)
            fade.setDuration(ux.ENTRANCE_MS)
            fade.setStartValue(0.0)
            fade.setEndValue(1.0)
            fade.setEasingCurve(QEasingCurve.InOutCubic)
            group.addAnimation(fade)

        def done():
            for item in self._entr_items:
                item.setGraphicsEffect(None)
            self._entr_fx = []

        group.finished.connect(done)
        self._entr_group = group
        group.start()
