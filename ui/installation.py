from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPlainTextEdit,
    QProgressBar, QPushButton, QFrame, QSizePolicy,
    QStackedWidget, QTextEdit, QGraphicsOpacityEffect
)
from PySide6.QtCore import Qt, Signal, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPixmap
import os
import re
import time
from html import escape
from install.install_thread import InstallWorker

_ASSETS_DIR = os.path.dirname(os.path.abspath(__file__))
_SLIDES_DIR = os.path.join(_ASSETS_DIR, "assets", "slides")


class _SlideWidget(QFrame):
    """Un slide individual: imagen a un lado, titulo y parrafo al otro,
    todo centrado como un unico bloque dentro del slide. La imagen se
    reescala segun el espacio disponible para que nunca quede recortada."""

    IMAGE_SIZE = 512

    def __init__(self, title, body, image=None, parent=None):
        super().__init__(parent)
        self.setObjectName("slideWidget")

        outer = QHBoxLayout(self)
        outer.setContentsMargins(32, 16, 32, 16)
        outer.setSpacing(0)
        outer.addStretch(1)

        content = QHBoxLayout()
        content.setSpacing(32)

        self._orig_pixmap = None
        self._lbl_image = None

        if image:
            image_path = os.path.join(_SLIDES_DIR, image)
            if os.path.isfile(image_path):
                pm = QPixmap(image_path)
                if not pm.isNull():
                    self._orig_pixmap = pm
                    lbl_image = QLabel()
                    lbl_image.setObjectName("slideImage")
                    lbl_image.setAlignment(Qt.AlignCenter)
                    lbl_image.setScaledContents(False)
                    lbl_image.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
                    self._lbl_image = lbl_image

        has_image = self._orig_pixmap is not None

        text_col = QVBoxLayout()
        text_col.setSpacing(12)
        text_col.addStretch()

        lbl_title = QLabel(title)
        lbl_title.setObjectName("slideTitle")
        lbl_title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter if has_image else Qt.AlignCenter)
        lbl_title.setWordWrap(True)
        text_col.addWidget(lbl_title)

        lbl_body = QLabel(body)
        lbl_body.setObjectName("slideBody")
        lbl_body.setAlignment(Qt.AlignLeft | Qt.AlignVCenter if has_image else Qt.AlignCenter)
        lbl_body.setWordWrap(True)
        lbl_body.setMaximumWidth(420)
        text_col.addWidget(lbl_body)

        text_col.addStretch()

        text_wrap = QWidget()
        text_wrap.setLayout(text_col)
        text_wrap.setMaximumWidth(420)
        content.addWidget(text_wrap, 0, Qt.AlignVCenter)
        if self._lbl_image is not None:
            content.addWidget(self._lbl_image, 0, Qt.AlignCenter)

        outer.addLayout(content)
        outer.addStretch(1)

        self._lbl_title = lbl_title
        self._lbl_body = lbl_body

        self._update_image_pixmap()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_image_pixmap()

    def _update_image_pixmap(self):
        if self._orig_pixmap is None or self._lbl_image is None:
            return

        # Espacio vertical disponible dentro del slide (restando margenes
        # y un colchon para que nunca se desborde ni se vea recortada).
        available_h = max(self.height() - 64, 60)
        available_w = max(int(self.width() * 0.45), 60)
        target = min(self.IMAGE_SIZE, available_h, available_w)

        scaled = self._orig_pixmap.scaled(
            target, target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._lbl_image.setPixmap(scaled)
        self._lbl_image.setFixedSize(scaled.size())

    def update_text(self, title, body):
        self._lbl_title.setText(title)
        self._lbl_body.setText(body)


class _SlideStack(QStackedWidget):
    DURATION = 360
    SHIFT = 28

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ghost = QLabel(self)
        self._ghost.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._ghost_fx = QGraphicsOpacityEffect(self._ghost)
        self._ghost.setGraphicsEffect(self._ghost_fx)
        self._ghost.hide()
        self._incoming = None
        self._incoming_fx = None
        self._direction = 1

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(self.DURATION)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self._finish)

    def slide_to(self, index, direction=1):
        if index == self.currentIndex():
            return
        self._anim.stop()
        self._finish()
        if not self.isVisible():
            self.setCurrentIndex(index)
            return
        self._direction = direction
        self._ghost.setPixmap(self.grab())
        self._ghost.setGeometry(self.rect())
        self.setCurrentIndex(index)
        self._incoming = self.currentWidget()
        self._incoming_fx = QGraphicsOpacityEffect(self._incoming)
        self._incoming_fx.setOpacity(0.0)
        self._incoming.setGraphicsEffect(self._incoming_fx)
        self._ghost_fx.setOpacity(1.0)
        self._ghost.show()
        self._ghost.raise_()
        self._anim.start()

    def _step(self, t):
        t = float(t)
        self._ghost_fx.setOpacity(1.0 - min(t / 0.6, 1.0))
        self._ghost.move(int(-self._direction * self.SHIFT * t), 0)
        if self._incoming_fx is not None:
            self._incoming_fx.setOpacity(min(max((t - 0.35) / 0.65, 0.0), 1.0))

    def _finish(self):
        self._ghost.hide()
        if self._incoming is not None:
            self._incoming.setGraphicsEffect(None)
        self._incoming = None
        self._incoming_fx = None


class InstallationPage(QWidget):
    finished_success = Signal()
    finished_error = Signal(str)

    # Imagenes de cada slide, en el mismo orden que _slide_texts().
    SLIDE_IMAGES = [
        "software.webp",
        "production.webp",
        "games.webp",
        "office.webp",
        "science.webp",
        "development.webp",
        "multimedia.webp",
    ]

    def _slide_texts(self):
        """Textos de los slides (titulo, cuerpo), traducibles y pensados
        para cualquier persona, sin tecnicismos."""
        return [
            (
                self.tr("Las bondades de CuerdOS"),
                self.tr(
                    "Un sistema rápido, ligero y estable, potenciado con las "
                    "herramientas de CuerdOS y un kernel personalizado, con "
                    "una apariencia amigable para ti. Instala y mantén tus "
                    "programas con Yelena Software y fpm."
                ),
            ),
            (
                self.tr("CuerdOS para artistas"),
                self.tr(
                    "Se adapta muy bien al diseño vectorial, la música, el "
                    "dibujo, la fotografía y mucho más. Tu creatividad no "
                    "tiene límites."
                ),
            ),
            (
                self.tr("CuerdOS para jugadores"),
                self.tr(
                    "Diseñado para jugar, desde los grandes títulos AAA "
                    "hasta los clásicos de siempre."
                ),
            ),
            (
                self.tr("CuerdOS para la oficina"),
                self.tr(
                    "Muy funcional para armar presentaciones, documentos y "
                    "cálculos, y mucho más para tu trabajo diario."
                ),
            ),
            (
                self.tr("CuerdOS para la ciencia"),
                self.tr(
                    "Una gran herramienta para estudiantes y para la "
                    "ciencia de datos."
                ),
            ),
            (
                self.tr("CuerdOS para desarrolladores"),
                self.tr(
                    "Ideal para crear y construir proyectos de alto "
                    "calibre, con todo lo que necesitas a la mano."
                ),
            ),
            (
                self.tr("CuerdOS para Media Center"),
                self.tr(
                    "Un sistema que puede convertirse en un centro "
                    "multimedia para tus películas, series, música y fotos."
                ),
            ),
        ]

    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.install_finished = False
        self.install_error = False
        self.worker = None
        self._current_slide = 0
        self._slide_count = len(self.SLIDE_IMAGES)
        self._demo_success_pending = False
        self._installing = False
        self._showing_log = False
        self._paused = False
        self._indeterminate = False
        self._phase_idx = None
        self._phase_total = None
        self._t0 = None
        self.setup_ui()
        self.translate_ui()

    #  UI
    def setup_ui(self):
        # Distribución estilo Ubiquity: el carrusel ocupa la ventana y abajo
        # queda una sola barra con controles, estado, progreso y registro.
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.titl = QLabel()
        self.titl.setObjectName("installHeader")
        self.titl.setAlignment(Qt.AlignCenter)
        self.titl.setFixedHeight(40)
        main_layout.addWidget(self.titl)

        self._content_stack = QStackedWidget()
        self.slide_stack = _SlideStack()
        self._slide_widgets = []
        for (title, body), image in zip(self._slide_texts(), self.SLIDE_IMAGES):
            widget = _SlideWidget(title, body, image=image)
            self._slide_widgets.append(widget)
            self.slide_stack.addWidget(widget)
        self._content_stack.addWidget(self.slide_stack)

        self.terminal = QTextEdit()
        self.terminal.setReadOnly(True)
        self.terminal.setObjectName("installTerminal")
        self.terminal.setLineWrapMode(QTextEdit.WidgetWidth)
        self.terminal.document().setMaximumBlockCount(5000)
        self._content_stack.addWidget(self.terminal)
        main_layout.addWidget(self._content_stack, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(24, 12, 24, 20)
        bar.setSpacing(6)

        def button(text, slot):
            b = QPushButton(text)
            b.setObjectName("slideNavButton")
            b.setFixedSize(34, 34)
            b.clicked.connect(slot)
            bar.addWidget(b, 0, Qt.AlignBottom)
            return b

        self.btn_slide_prev = button("\u2039", self._prev_slide)
        self.btn_pause = button("\u275A\u275A", self._toggle_pause)
        self.btn_slide_next = button("\u203A", self._next_slide)
        bar.addSpacing(14)

        status = QVBoxLayout()
        status.setSpacing(8)
        line = QHBoxLayout()
        self.texto_label = QLabel()
        self.texto_label.setObjectName("statusLabel")
        self.texto_label.setWordWrap(True)
        line.addWidget(self.texto_label, 1)
        self.percent_label = QLabel("0%")
        self.percent_label.setObjectName("installPercent")
        line.addWidget(self.percent_label)
        status.addLayout(line)

        self.progress = QProgressBar()
        self.progress.setObjectName("installProgress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.valueChanged.connect(
            lambda v: self.percent_label.setText(f"{max(v, 0)}%"))
        status.addWidget(self.progress)
        bar.addLayout(status, 1)
        bar.addSpacing(14)

        self.btn_log = button(">_", self.toggle_log)
        main_layout.addLayout(bar)

        # La barra interpola hacia el último valor recibido del worker.
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(300)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self.progress.setValue)

        # Timer para auto-rotar slides
        self._slide_timer = QTimer(self)
        self._slide_timer.setInterval(4500)
        self._slide_timer.timeout.connect(self._next_slide)

    def _toggle_pause(self):
        self._paused = not self._paused
        if self._paused:
            self._slide_timer.stop()
        elif self._installing:
            self._slide_timer.start()
        self._sync_buttons()

    def _sync_buttons(self):
        self.btn_pause.setText("\u25B6" if self._paused else "\u275A\u275A")
        self.btn_pause.setToolTip(
            self.tr("Reanudar") if self._paused else self.tr("Pausar"))
        self.btn_slide_prev.setToolTip(self.tr("Anterior"))
        self.btn_slide_next.setToolTip(self.tr("Siguiente"))
        self.btn_log.setToolTip(
            self.tr("Ocultar log") if self._showing_log else self.tr("Mostrar log"))
        for b in (self.btn_slide_prev, self.btn_pause, self.btn_slide_next):
            b.setEnabled(not self._showing_log)

    #  Slides
    def _next_slide(self):
        # En modo demo no se permite volver al inicio una vez que la
        # instalación terminó: el último slide debe verse completo.
        if self.demo and self._demo_success_pending and self._current_slide == self._slide_count - 1:
            self._slide_timer.stop()
            self._complete_success()
            return

        if self.demo and self._demo_success_pending:
            self._current_slide = min(self._current_slide + 1, self._slide_count - 1)
        else:
            self._current_slide = (self._current_slide + 1) % self._slide_count

        self.slide_stack.slide_to(self._current_slide, 1)
        if self._installing and not self._paused:
            self._slide_timer.start()

    def _prev_slide(self):
        self._current_slide = (self._current_slide - 1) % self._slide_count
        self.slide_stack.slide_to(self._current_slide, -1)
        if self._installing and not self._paused:
            self._slide_timer.start()

    #  Toggle log (slides <-> terminal en el mismo espacio)
    def toggle_log(self):
        if self._showing_log:
            # Volver a slides
            self._content_stack.setCurrentIndex(0)
            if self._installing and not self._paused:
                self._slide_timer.start()
            self._showing_log = False
        else:
            # Mostrar terminal
            self._content_stack.setCurrentIndex(1)
            self._slide_timer.stop()
            self._showing_log = True
        self._sync_buttons()

    #  Salida de instalacion (terminal)
    _LOG_COLORS = {
        "text": "#b9d6c0",
        "dim":  "#5f7468",
        "head": "#7fd18f",
        "ok":   "#7fd18f",
        "warn": "#e6c26a",
        "err":  "#f08a8a",
        "demo": "#7fb4d1",
    }
    _RE_ERR = re.compile(r"\b(error|fatal|failed|fail|no se pudo|cannot|can't)\b", re.I)
    _RE_WARN = re.compile(r"\b(warning|warn|note|aviso)\b", re.I)
    _RE_OK = re.compile(
        r"(configured|system updated|completad|correctamente|done|finished|created)", re.I
    )

    def _elapsed(self):
        if self._t0 is None:
            return "00:00"
        secs = int(time.monotonic() - self._t0)
        return f"{secs // 60:02d}:{secs % 60:02d}"

    def _log_line(self, text, kind="text", bold=False, gap=False):
        c = self._LOG_COLORS
        stamp = f'<span style="color:{c["dim"]}">[{self._elapsed()}]</span>'
        body = escape(text).replace(" ", "&nbsp;")
        weight = "font-weight:600;" if bold else ""
        html = (
            f'<span style="font-family:monospace;">{stamp}&nbsp;'
            f'<span style="color:{c[kind]};{weight}">{body}</span></span>'
        )
        if gap:
            self.terminal.append("")
        self.terminal.append(html)

    def _append_log(self, line):
        line = (line or "").rstrip()
        if not line:
            return

        # Inicio de fase: "[INFO] TOKEN" -> encabezado legible
        if line.startswith("[INFO] "):
            token = line[7:].strip()
            texto = self.UI_STATUS_TEXTS.get(token)
            if texto is not None:
                self._log_line(f"\u25B6 {texto}", "head", bold=True, gap=True)
            elif self._RE_ERR.search(token):
                self._log_line(f"\u2716 {token}", "err", bold=True)
            else:
                self._log_line(f"\u2022 {token}", "text")
            return

        if line.startswith("[DEMO]"):
            self._log_line("  " + line[6:].strip(), "demo")
            return

        if line.startswith("FATAL ERROR") or self._RE_ERR.search(line):
            self._log_line(f"\u2716 {line}", "err", bold=line.startswith("FATAL"))
        elif self._RE_WARN.search(line):
            self._log_line(f"\u26A0 {line}", "warn")
        elif self._RE_OK.search(line):
            self._log_line(f"\u2714 {line}", "ok")
        else:
            self._log_line(f"  {line}", "text")

    #  Instalacion
    def _set_progress_mode(self, indeterminate):
        # Cambia entre fases sin porcentaje (barra pulsante) y progreso
        # determinado. Lo decide el worker vía la señal mode_changed.
        self._indeterminate = indeterminate
        if indeterminate:
            self._anim.stop()
            self.progress.setRange(0, 0)
            self.percent_label.hide()
        else:
            self.progress.setRange(0, 100)
            self.percent_label.show()

    def _on_progress_value(self, value):
        if self._indeterminate:
            return
        self._animate_to(value)

    def _animate_to(self, target):
        target = max(0, min(100, int(target)))
        self._anim.stop()
        if target <= self.progress.value():
            # El worker garantiza monotonicidad; la UI además nunca
            # retrocede por su cuenta (defensa en profundidad).
            return
        self._anim.setStartValue(self.progress.value())
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_phase_changed(self, idx, total):
        self._phase_idx = idx
        self._phase_total = total

    def iniciar_instalacion(self, config_data):
        self._installing = True
        self._t0 = time.monotonic()
        self.terminal.clear()
        self._log_line(self.tr("Registro de instalación iniciado"), "head")
        self._current_slide = 0
        self.slide_stack.setCurrentIndex(0)
        if not self._showing_log and not self._paused:
            self._slide_timer.start()
        if self.demo:
            self.texto_label.setText(self.tr("Iniciando simulación (modo demo)..."))
        else:
            self.texto_label.setText(self.tr("Iniciando motor de instalación (Root)..."))
        self._set_progress_mode(False)
        self.progress.setValue(0)

        self.worker = InstallWorker(config_data, demo=self.demo)

        self.worker.status_update.connect(self.on_status_update)
        self.worker.progress_update.connect(self._on_progress_value)
        self.worker.mode_changed.connect(self._set_progress_mode)
        self.worker.phase_changed.connect(self._on_phase_changed)
        self.worker.log_update.connect(self._append_log)
        self.worker.finished_success.connect(self.on_success)
        self.worker.finished_error.connect(self.on_error)

        self._anim.stop()
        self._phase_idx = None
        self._phase_total = None
        self.worker.start()

    def on_status_update(self, token: str):
        texto = self.UI_STATUS_TEXTS.get(token)
        if texto is None:
            texto = self.tr("Realizando tareas del sistema...")
        # Contador global de fases (la posición global se comunica por texto
        # durante las fases indeterminadas, como en Calamares).
        if self._phase_idx is not None and self._phase_total is not None:
            texto += " " + self.tr("(Fase {0} de {1})").format(
                self._phase_idx, self._phase_total
            )
        self.texto_label.setText(texto)

    def translate_ui(self):
        self.titl.setText(self.tr("Instalación"))
        self._sync_buttons()

        self.UI_STATUS_TEXTS = {
            "INIT": self.tr("Iniciando motor de instalación..."),
            "CREATE_FS": self.tr("Creando sistemas de archivos..."),
            "COPY": self.tr("Copiando el sistema base..."),
            "REGIONAL_CONFIG": self.tr("Configurando idioma y zona horaria..."),
            "UPDATE_DOWNLOAD": self.tr("Descargando actualizaciones..."),
            "UPDATE_INSTALL": self.tr("Instalando actualizaciones..."),
            "MIRROR": self.tr("Configurando servidor de repositorios..."),
            "NON-FREE": self.tr("Configurando repositorios de software propietario."),
            "NVIDIA": self.tr("Instalando controladores NVIDIA..."),
            "INTEL": self.tr("Instalando microcódigos de Intel..."),
            "PACKAGES": self.tr("Instalando paquetes de la instalación completa..."),
            "USER_CONFIG": self.tr("Creando usuarios y contraseñas..."),
            "GRUB_INSTALL": self.tr("Instalando el cargador de arranque..."),
            "BOOTLOADER": self.tr("Instalando el cargador de arranque..."),
            "REMOVE_PACKAGES": self.tr("Eliminando paquetes seleccionados..."),
            "FINISH": self.tr("Finalizando instalación..."),
            "DONE": self.tr("Instalación completada correctamente"),
        }

        # No pisar el estado actual si la instalacion ya termino (bien o mal):
        # solo se usa este texto inicial mientras aun no ha arrancado nada.
        if not self.install_finished and not self.install_error and self.worker is None:
            self.texto_label.setText(self.tr("Preparando instalación..."))
        elif self.install_finished:
            self.texto_label.setText(self.tr("¡Instalación completada!"))
        elif self.install_error:
            self.texto_label.setText(self.tr("Error en la instalación"))

        for widget, (title, body) in zip(self._slide_widgets, self._slide_texts()):
            widget.update_text(title, body)

    def _complete_success(self):
        if self.install_finished:
            return
        self.install_finished = True
        self._demo_success_pending = False
        self.texto_label.setText(self.tr("¡Instalación completada!"))
        self._log_line(
            self.tr("\u2714 Instalación completada en {0}").format(self._elapsed()),
            "ok", bold=True, gap=True,
        )
        self._set_progress_mode(False)
        self.progress.setValue(100)
        self.finished_success.emit()

    def on_success(self):
        # El modo demo conserva el carrusel visible hasta pasar por el
        # último slide. La instalación real mantiene su comportamiento normal.
        if self.demo:
            self._demo_success_pending = True
            self._paused = False
            self._sync_buttons()
            self._slide_timer.start()
            return
        self._complete_success()

    def on_error(self, msg):
        self.install_error = True
        self._log_line(
            self.tr("\u2716 La instalación falló tras {0}: {1}").format(self._elapsed(), msg),
            "err", bold=True, gap=True,
        )
        self.texto_label.setObjectName("errorStatusLabel")
        self.texto_label.setStyle(self.texto_label.style())
        self.texto_label.setText(self.tr("Error en la instalación"))
        self._slide_timer.stop()
        self.finished_error.emit(msg)
