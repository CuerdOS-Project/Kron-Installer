from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QComboBox, QCheckBox,
    QFrame, QSizePolicy
)
from ui import styles
from ui.title_widget import make_page_title
from utils.system_utils import SystemDetector
from ui.combo import SafeComboBox as QComboBox  # popup dentro de la ventana (ver ui/combo.py)


class MirrorsPage(QWidget):
    def __init__(self, sys_data):
        super().__init__()
        self._has_nvidia = SystemDetector.has_nvidia()
        self._was_local = True   # el mirror inicial es "ISO local"
        self.setup_ui(sys_data)
        self.translate_ui()

    def setup_ui(self, sys_data):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*styles.margins(32, 24, 32, 12))
        main_layout.setSpacing(0)

        # Titulo de pagina
        self.titl = QLabel()
        self.titl.setObjectName("title")
        main_layout.addWidget(make_page_title(self.titl, "network-server"))
        main_layout.addSpacing(20)

        self.page_help = QLabel()
        self.page_help.setObjectName("hintLabel")
        self.page_help.setWordWrap(True)
        main_layout.addWidget(self.page_help)
        main_layout.addSpacing(12)

        # --- Card: Mirror ---
        mirror_card = QFrame()
        mirror_card.setObjectName("formCard")
        mirror_card_layout = QVBoxLayout(mirror_card)
        mirror_card_layout.setContentsMargins(24, 20, 24, 20)
        mirror_card_layout.setSpacing(12)

        self.mirror_label = QLabel()
        self.mirror_label.setObjectName("subtitle")
        self.mirror_combo = QComboBox()
        self.mirror_combo.setMinimumWidth(200)
        self.mirror_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        mirror_card_layout.addWidget(self.mirror_label)
        mirror_card_layout.addWidget(self.mirror_combo)

        main_layout.addWidget(mirror_card)

        main_layout.addSpacing(12)

        # --- Card: Software adicional ---
        software_card = QFrame()
        software_card.setObjectName("formCard")
        software_card_layout = QVBoxLayout(software_card)
        software_card_layout.setContentsMargins(24, 20, 24, 20)
        software_card_layout.setSpacing(12)

        self.software_title = QLabel()
        self.software_title.setObjectName("subtitle")
        software_card_layout.addWidget(self.software_title)

        self.chk_nvidia = QCheckBox()
        self.chk_intel = QCheckBox()

        self.chk_nvidia.setEnabled(False)
        self.chk_intel.setEnabled(False)

        self.mirror_combo.currentIndexChanged.connect(self._actualizar_fuente)

        software_card_layout.addWidget(self.chk_nvidia)
        software_card_layout.addSpacing(4)
        software_card_layout.addWidget(self.chk_intel)
        software_card_layout.addStretch()

        main_layout.addWidget(software_card, 1)

    def translate_ui(self):
        self.titl.setText(self.tr("Canal de software"))
        self.page_help.setText(self.tr(
            "Aquí eliges el servidor desde el que se descargarán los paquetes y qué componentes adicionales se instalarán. "
            "Los repositorios no libres permiten acceder a software y firmware con licencias distintas a la base libre del sistema."
        ))
        self.mirror_label.setText(self.tr("Servidor de descarga (mirror)"))
        self.software_title.setText(self.tr("Software adicional"))

        self.mirror_combo.blockSignals(True)
        self.mirror_combo.clear()
        self.mirror_combo.addItem(self.tr("ISO local (actualizaré después)"), "Local")
        self.mirror_combo.addItem(self.tr("Predeterminado"), "Default")
        self.mirror_combo.addItem(self.tr("Europa, Finlandia"), "Finland")
        self.mirror_combo.addItem(self.tr("Europa, Alemania"), "Germany")
        self.mirror_combo.addItem(self.tr("Global, CDN"), "Global")
        self.mirror_combo.addItem(self.tr("Norteamérica, EE. UU."), "USA")
        self.mirror_combo.setCurrentIndex(0)

        self.chk_nvidia.setText(self.tr("Instalar drivers NVIDIA"))
        self.chk_nvidia.setToolTip(self.tr(
            "Instala los drivers propietarios de NVIDIA, optimizando el rendimiento "
            "gráfico y la compatibilidad con juegos y aplicaciones 3D."
        ))
        self.chk_intel.setText(self.tr("Instalar microcódigos Intel"))
        self.chk_intel.setToolTip(self.tr(
            "Instala microcódigos recientes de Intel para mejorar seguridad, "
            "estabilidad y compatibilidad con CPUs Intel modernas."
        ))
        self.mirror_combo.blockSignals(False)
        self._actualizar_fuente(self.mirror_combo.currentIndex())

    def _actualizar_fuente(self, _index):
        # Los drivers y microcódigos solo se pueden instalar desde una fuente en red.
        es_local = self.mirror_combo.currentData() == "Local"

        self.chk_nvidia.setEnabled(not es_local)
        self.chk_intel.setEnabled(not es_local)

        if es_local:
            self.chk_nvidia.setChecked(False)
            self.chk_intel.setChecked(False)
            self._was_local = True
        else:
            # Al pasar de ISO local a un mirror de red, marcar NVIDIA si hay
            # GPU NVIDIA. Entre mirrors de red se respeta lo que elija el usuario.
            if self._was_local and self._has_nvidia:
                self.chk_nvidia.setChecked(True)
            self._was_local = False
