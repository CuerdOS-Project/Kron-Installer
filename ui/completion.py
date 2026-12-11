from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout
from PySide6.QtCore import Qt
from ui import styles
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QFrame, QHBoxLayout
from ui.result_widgets import InfoTile, StatusBadge, reveal
from ui.title_widget import make_page_title

class AdaptiveLabel(QLabel):
    # Un QLabel que ajusta automáticamente su tamaño de fuente para caber en su ancho.
    
    def __init__(self, text="", min_font_size=10, max_font_size=28, parent=None):
        super().__init__(text, parent)
        self.min_font_size = min_font_size
        self.max_font_size = max_font_size
        self.setWordWrap(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_font_size()

    def setText(self, text):
        super().setText(text)
        self.adjust_font_size()

    def adjust_font_size(self):
        text = self.text()
        if not text:
            return

        # Comenzar con el tamaño máximo
        current_font = self.font()
        font_size = self.max_font_size
        
        while font_size >= self.min_font_size:
            current_font.setPointSize(font_size)
            metrics = QFontMetrics(current_font)
            
            # Calcular el rectángulo que ocuparía el texto con este tamaño de fuente
            # Usamos el ancho actual del widget menos un margen de seguridad
            rect = metrics.boundingRect(0, 0, self.width() - 10, 1000, 
                                      Qt.AlignHCenter | Qt.TextWordWrap, text)
            
            # Si el texto cabe en una o dos líneas (dependiendo de la importancia)
            # Para el título queremos que sea preferiblemente 1 o 2 líneas
            # Para el mensaje podemos permitir más pero con fuente legible
            if rect.height() <= self.height() or font_size == self.min_font_size:
                break
                
            font_size -= 1
            
        self.setFont(current_font)


class CompletionPage(QWidget):
    # Página de finalización que se muestra después de completar la instalación.

    def __init__(self, images_dir=None):
        super().__init__()
        self._images_dir = images_dir
        self.setup_ui()
        self.translate_ui()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*styles.margins(32, 24, 32, 12))
        main_layout.setSpacing(0)

        self.titl = QLabel()
        self.titl.setObjectName("title")
        main_layout.addWidget(make_page_title(self.titl, "system-software-install"))
        main_layout.addSpacing(12)

        content_card = QFrame()
        content_card.setObjectName("formCard")
        content_layout = QVBoxLayout(content_card)
        content_layout.setContentsMargins(30, 16, 30, 20)
        content_layout.setSpacing(0)
        content_layout.addStretch(1)

        self.badge = StatusBadge(True, 120)
        content_layout.addWidget(self.badge, alignment=Qt.AlignCenter)

        self.success_title = AdaptiveLabel(min_font_size=16, max_font_size=30)
        self.success_title.setObjectName("completionTitle")
        self.success_title.setAlignment(Qt.AlignCenter)
        self.success_title.setFixedHeight(52)
        content_layout.addWidget(self.success_title)

        self.success_msg = AdaptiveLabel(min_font_size=12, max_font_size=15)
        self.success_msg.setObjectName("completionSubtitle")
        self.success_msg.setAlignment(Qt.AlignCenter)
        self.success_msg.setFixedHeight(48)
        content_layout.addWidget(self.success_msg)
        content_layout.addSpacing(18)

        self.tiles = [InfoTile("media-eject"), InfoTile("system-reboot"), InfoTile("user-identity")]
        row = QHBoxLayout()
        row.setSpacing(12)
        for tile in self.tiles:
            row.addWidget(tile, 1)
        content_layout.addLayout(row)
        content_layout.addStretch(1)
        main_layout.addWidget(content_card, 1)

    def showEvent(self, event):
        super().showEvent(event)
        reveal([self.success_title, self.success_msg, *self.tiles], delay=500, step=110)

    def translate_ui(self):
        self.titl.setText(self.tr("Instalación completada"))
        self.success_title.setText(self.tr("¡Bienvenido a CuerdOS!"))
        self.success_msg.setText(
            self.tr(
                "Tu sistema ha sido instalado correctamente.\n"
                "Haz clic en 'Reiniciar' para completar el proceso."
            )
        )
        self.tiles[0].set_texts(
            self.tr("Retira el medio de instalación"),
            self.tr("Extrae el USB o DVD antes de que el equipo vuelva a arrancar."),
        )
        self.tiles[1].set_texts(
            self.tr("Reinicia el equipo"),
            self.tr("El sistema arrancará desde el disco donde lo instalaste."),
        )
        self.tiles[2].set_texts(
            self.tr("Inicia sesión"),
            self.tr("Entra con el usuario que creaste durante la instalación."),
        )
