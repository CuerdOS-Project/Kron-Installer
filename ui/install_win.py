from PySide6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QMessageBox, QLabel, QSizePolicy
)
from PySide6.QtCore import (
    Qt, QSize, QTranslator, QPoint, QPropertyAnimation, QParallelAnimationGroup,
    QEasingCurve,
)
from PySide6.QtGui import QIcon, QShortcut, QKeySequence
from PySide6.QtWidgets import QGraphicsOpacityEffect
from ui import styles
from ui.intro import EntryIntro, ResultOverlay
from ui.welcome import WelcomePage
from ui.language import LanguagePage
from ui.mirrors import MirrorsPage
from ui.users import UsersPage
from ui.disks import DisksPage
from ui.installation import InstallationPage
from ui.review_page import ReviewPage
from ui.installation_error import InstallationErrorPage
from ui.completion import CompletionPage
from ui.about import AboutDialog
from utils.system_utils import SystemDetector
from install.config_collector import InstallerConfigCollector
import subprocess
import os


class _CenteredFooter(QWidget):
    # Barra cuyo widget central se mantiene en el centro exacto (X=0) de la
    # ventana, sin depender del ancho de los botones laterales.

    def __init__(self, parent=None):
        super().__init__(parent)
        self._center = None

    def set_center(self, widget):
        self._center = widget
        widget.setParent(self)
        widget.show()
        self._recenter()

    def _recenter(self):
        w = self._center
        if w is None:
            return
        w.adjustSize()
        w.move((self.width() - w.width()) // 2, (self.height() - w.height()) // 2)
        w.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._recenter()


class StepDots(QWidget):
    # Indicador de progreso en puntos (estilo K-Hello): el punto activo es
    # mas grande y resaltado; los pasos hechos conservan un verde suave.

    def __init__(self, count, parent=None):
        super().__init__(parent)
        self.setObjectName("stepDots")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignCenter)
        self._dots = []
        for _ in range(count):
            d = QLabel("\u25cf")
            d.setAlignment(Qt.AlignCenter)
            d.setFixedWidth(18)
            self._dots.append(d)
            layout.addWidget(d)
        self.set_current(0)

    def set_current(self, current, names=None):
        for i, d in enumerate(self._dots):
            if i == current:
                color, size = "#7bcf93", 20
            elif i < current:
                color, size = "#3e5f4a", 13
            else:
                color, size = "#3a4a42", 13
            d.setStyleSheet(
                f"color: {color}; font-size: {size}px; background: transparent;"
            )
            if names and i < len(names):
                d.setToolTip(names[i])


class AnimatedStack(QStackedWidget):
    # Pila de paginas con transicion de deslizamiento + fundido (estilo
    # K-Hello): la pagina nueva entra desde la derecha al avanzar y desde
    # la izquierda al retroceder.
    DURATION = 340
    SHIFT = 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self._group = None
        self._page = None

    def setCurrentIndex(self, index):
        cur = self.currentIndex()
        if index == cur or not self.isVisible() or self.count() == 0:
            super().setCurrentIndex(index)
            return
        self._finish()
        direction = 1 if index > cur else -1
        super().setCurrentIndex(index)
        page = self.currentWidget()
        end = QPoint(page.pos())
        fx = QGraphicsOpacityEffect(page)
        fx.setOpacity(0.0)
        page.setGraphicsEffect(fx)
        group = QParallelAnimationGroup(self)
        fade = QPropertyAnimation(fx, b"opacity", group)
        fade.setDuration(self.DURATION)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        slide = QPropertyAnimation(page, b"pos", group)
        slide.setDuration(self.DURATION)
        slide.setStartValue(QPoint(end.x() + self.SHIFT * direction, end.y()))
        slide.setEndValue(end)
        slide.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(fade)
        group.addAnimation(slide)
        self._page, self._end, self._group = page, end, group
        group.finished.connect(self._finish)
        group.start()

    def _finish(self):
        group, page = self._group, self._page
        self._group = self._page = None
        if group is not None:
            group.stop()
            group.deleteLater()
        if page is not None:
            page.setGraphicsEffect(None)
            page.move(self._end)

    def resizeEvent(self, event):
        self._finish()
        super().resizeEvent(event)


class InstallWin(QWidget):
    def __init__(self, images_dir=None, demo=False, intro=True):
        super().__init__()
        self._images_dir = images_dir
        self._use_intro = intro
        self._result = None
        self._intro = None
        self._intro_started = False
        self.demo = demo
        self.translator = QTranslator()
        self.has_net = True
        self._confirm_install = False
        self.setup_ui()
        self.translate_ui()

    def setup_ui(self):
        scr = QApplication.primaryScreen()
        geo = scr.availableGeometry() if scr else None
        max_w = geo.width() if geo else 1000
        max_h = geo.height() if geo else 720
        self.setMinimumSize(min(820, max_w), min(620, max_h))
        self.resize(min(1000, int(max_w * 0.96)), min(720, int(max_h * 0.94)))

        # --- DETECCION DE HARDWARE ---
        self.system_data = {
            "efi": SystemDetector.detect_efi(),
            "net": SystemDetector.has_internet(),
            "timezones": SystemDetector.detect_timezones(),
            "locales": SystemDetector.detect_locales(),
            "keymaps": SystemDetector.detect_keymaps(),
            "display_manager": SystemDetector.detect_display_manager(),
        }
        self.has_net = self.system_data["net"]

        # --- Crear paginas ---
        self.pag_bienvenida = WelcomePage(self.system_data, images_dir=self._images_dir)
        self.pag_bienvenida.languageChanged.connect(self.set_language)
        self.pag_bienvenida.aboutRequested.connect(self.show_about)
        QShortcut(QKeySequence("F1"), self, activated=self.show_about)

        self.pag_idiomas = LanguagePage(self.system_data)
        self.pag_mirrors = MirrorsPage(self.system_data)
        self.pag_usuarios = UsersPage()
        self.pag_usuarios.set_autologin_support(self.system_data["display_manager"])
        self.pag_discos = DisksPage(self.system_data, demo=self.demo)
        self.pag_resumen = ReviewPage()
        self.pag_instalacion = InstallationPage(demo=self.demo)
        self.pag_error = InstallationErrorPage(self)
        self.pag_finalizacion = CompletionPage(images_dir=self._images_dir)

        # --- Definir orden de pasos ---
        self.steps = [
            ("welcome", self.tr("Bienvenida")),
            ("language", self.tr("Configuración regional")),
            ("mirrors", self.tr("Canal de software")),
            ("users", self.tr("Usuario")),
            ("disks", self.tr("Dónde instalar CuerdOS")),
            ("review", self.tr("Resumen")),
            ("install", self.tr("Instalación")),
            ("completion", self.tr("Finalización")),
        ]
        if not self.has_net:
            # Sin internet: quitar mirrors
            self.steps = [s for s in self.steps if s[0] != "mirrors"]

        # --- Layout principal: area central + pie (sin barra lateral) ---
        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ===== CENTRAL AREA (stack + footer) =====
        central_layout = QVBoxLayout()
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        # Stack de paginas
        self.stack = AnimatedStack()

        # Anadir paginas al stack en orden
        self.stack.addWidget(self.pag_bienvenida)
        self.stack.addWidget(self.pag_idiomas)
        if self.has_net:
            self.stack.addWidget(self.pag_mirrors)
        self.stack.addWidget(self.pag_usuarios)
        self.stack.addWidget(self.pag_discos)
        self.stack.addWidget(self.pag_resumen)
        self.stack.addWidget(self.pag_instalacion)
        self.stack.addWidget(self.pag_finalizacion)
        self.stack.addWidget(self.pag_error)

        central_layout.addWidget(self.stack, 1)

        # ===== FOOTER BAR =====
        self.footer_bar = _CenteredFooter()
        self.footer_bar.setObjectName("footerBar")
        self.footer_bar.setFixedHeight(styles.scale(68, 48))
        footer_layout = QHBoxLayout(self.footer_bar)
        footer_layout.setContentsMargins(28, 0, 28, 0)

        self.btn_atras = QPushButton()
        self.btn_atras.setObjectName("backButton")
        self.btn_atras.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        self.step_dots = StepDots(len(self.steps))
        self.footer_bar.set_center(self.step_dots)

        self.btn_siguiente = QPushButton()
        self.btn_siguiente.setObjectName("nextButton")
        self.btn_siguiente.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        footer_layout.addWidget(self.btn_atras)
        footer_layout.addStretch()
        footer_layout.addWidget(self.btn_siguiente)

        central_layout.addWidget(self.footer_bar)

        root_layout.addLayout(central_layout, 1)

        # --- Conexiones ---
        self.btn_atras.clicked.connect(self.ir_atras)
        self.btn_siguiente.clicked.connect(self.ir_siguiente)

        # Mensaje de finalizacion
        self.pag_instalacion.finished_success.connect(self._on_installation_success)
        self.pag_instalacion.finished_error.connect(self._on_installation_error)

        self.stack.currentChanged.connect(self._on_stack_page_changed)

        # Estado inicial
        self.actualizar_botones()
        self._update_stepper()

        # Cargar idioma por defecto
        self.set_language("en_US")

        # Intro de entrada: cubre la ventana y revela la bienvenida.
        self.pag_bienvenida.prepare_entrance()
        if self._use_intro:
            logo = os.path.join(self._images_dir, "logo.svg") if self._images_dir else "images/logo.svg"
            self._intro = EntryIntro(self, logo_path=logo,
                                     logo_rect_fn=self._welcome_logo_rect)
            self._intro.revealing.connect(self.pag_bienvenida.play_entrance)
            self._intro.finished.connect(self._on_intro_finished)

    def _welcome_logo_rect(self):
        from PySide6.QtCore import QRectF
        lbl = self.pag_bienvenida._logo
        pm = lbl.pixmap()
        if pm is None or pm.isNull():
            return None
        size = pm.deviceIndependentSize()
        tl = lbl.mapTo(self, QPoint(0, 0))
        return QRectF(tl.x() + (lbl.width() - size.width()) / 2.0,
                      tl.y() + (lbl.height() - size.height()) / 2.0,
                      size.width(), size.height())

    def show_about(self):
        AboutDialog(self).exec()

    def showEvent(self, event):
        super().showEvent(event)
        if self._intro_started:
            return
        self._intro_started = True
        if self._intro is not None:
            self._intro.start()
        else:
            self.pag_bienvenida.play_entrance()

    def _on_intro_finished(self):
        if self._intro is not None:
            self._intro.deleteLater()
            self._intro = None
        self.setFocus()

    def translate_ui(self):
        title = self.tr("Instalador Kron")
        if self.demo:
            title += " " + self.tr("(Modo demo)")
        self.setWindowTitle(title)
        self.btn_atras.setText(self.tr("Atrás"))
        self.btn_siguiente.setText(self.tr("Siguiente"))
        self._translate_stepper()

    def _step_names(self):
        texts = {
            "welcome": self.tr("Bienvenida"),
            "language": self.tr("Configuración regional"),
            "mirrors": self.tr("Canal de software"),
            "users": self.tr("Usuario"),
            "disks": self.tr("Dónde instalar CuerdOS"),
            "review": self.tr("Resumen"),
            "install": self.tr("Instalación"),
            "completion": self.tr("Finalización"),
        }
        return [texts[k] for k, _ in self.steps]

    def _translate_stepper(self):
        self.step_dots.set_current(self.stack.currentIndex(), self._step_names())

    def _update_stepper(self):
        self.step_dots.set_current(self.stack.currentIndex(), self._step_names())

    def _on_stack_page_changed(self, index):
        is_install_page = isinstance(self.stack.widget(index), InstallationPage)
        is_completion_page = isinstance(self.stack.widget(index), CompletionPage)
        is_error_page = isinstance(self.stack.widget(index), InstallationErrorPage)
        # La página de instalación trae su propia barra inferior
        self.footer_bar.setVisible(not (is_install_page or is_error_page))

    # --- Boton 'Siguiente' ---
    def ir_siguiente(self):
        index = self.stack.currentIndex()
        curr_widget = self.stack.currentWidget()

        if isinstance(curr_widget, UsersPage):
            if not curr_widget.validate_passwords() or not curr_widget.confirm_weak_passwords():
                return

        if isinstance(curr_widget, DisksPage):
            collector = InstallerConfigCollector(
                parent=self,
                paginas={
                    "idiomas": self.pag_idiomas,
                    "usuarios": self.pag_usuarios,
                    "mirrors": self.pag_mirrors,
                    "discos": self.pag_discos,
                },
                system_data=self.system_data
            )
            config = collector.collect_data()
            if config:
                self.pag_resumen.show_config(config)
                self.stack.setCurrentWidget(self.pag_resumen)
                self.actualizar_botones()
                self._update_stepper()
            return

        if isinstance(curr_widget, ReviewPage):
            config = curr_widget.config
            self.stack.setCurrentWidget(self.pag_instalacion)
            self.actualizar_botones()
            self._update_stepper()
            self.pag_instalacion.iniciar_instalacion(config)
            return

        if isinstance(curr_widget, CompletionPage):
            if self.demo:
                self.close()
                return
            subprocess.Popen(
                ["pkexec", "reboot"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return

        if index < self.stack.count() - 1:
            self.stack.setCurrentIndex(index + 1)
        self.actualizar_botones()
        self._update_stepper()

    # --- Boton 'Atrás' ---
    def ir_atras(self):
        index = self.stack.currentIndex()
        if index > 0:
            self.stack.setCurrentIndex(index - 1)
        self.actualizar_botones()
        self._update_stepper()

    def actualizar_botones(self):
        index = self.stack.currentIndex()

        # Primera pagina: ocultar boton atras
        self.btn_atras.setVisible(index != 0)

        if isinstance(self.stack.currentWidget(), ReviewPage):
            self.btn_siguiente.setText(self.tr("Instalar"))
            self.btn_siguiente.setObjectName("installButton")
            self.btn_siguiente.setStyle(self.btn_siguiente.style())
            self.btn_siguiente.setVisible(True)
        elif isinstance(self.stack.currentWidget(), InstallationPage):
            self.btn_siguiente.setText(self.tr("Reiniciar"))
            self.btn_siguiente.setObjectName("rebootButton")
            self.btn_siguiente.setStyle(self.btn_siguiente.style())
            self.btn_atras.setVisible(False)
            self.btn_siguiente.setVisible(False)
        elif isinstance(self.stack.currentWidget(), CompletionPage):
            self.btn_siguiente.setText(self.tr("Reiniciar"))
            self.btn_siguiente.setObjectName("rebootButton")
            self.btn_siguiente.setStyle(self.btn_siguiente.style())
            self.btn_atras.setVisible(False)
            self.btn_siguiente.setVisible(True)
        elif isinstance(self.stack.currentWidget(), InstallationErrorPage):
            self.btn_siguiente.setVisible(False)
            self.btn_atras.setVisible(False)
        else:
            self.btn_siguiente.setText(self.tr("Siguiente"))
            self.btn_siguiente.setObjectName("nextButton")
            self.btn_siguiente.setStyle(self.btn_siguiente.style())


    def _plane_path(self):
        return os.path.join(self._images_dir, "plane.svg") if self._images_dir else "images/plane.svg"

    def _play_result(self, ok, on_reveal, message=""):
        # Anima el cierre (avion verde que despega / avion rojo con opciones de log).
        # Con --no-intro se omite y se navega directamente.
        if not self._use_intro or not os.path.isfile(self._plane_path()):
            on_reveal()
            return
        if self._result is not None:
            self._result.deleteLater()
        ov = ResultOverlay(
            self, ok, plane_path=self._plane_path(),
            title=self.tr("Algo falló"),
            subtitle=message.strip().splitlines()[0] if message and message.strip() else "")
        ov.revealing.connect(on_reveal)
        ov.finished.connect(self._on_result_finished)
        if not ok:
            ov.open_log.connect(self.pag_error.open_log)
            ov.export_log.connect(self.pag_error.export_log)
        self._result = ov
        ov.start()

    def _on_result_finished(self):
        if self._result is not None:
            self._result.deleteLater()
            self._result = None
        self.setFocus()

    def _on_installation_success(self):
        # Sin animacion: se muestra directamente el resultado.
        self._show_completion()

    def _show_completion(self):
        # Navega a la página de finalización cuando la instalación termina.
        index = self.stack.indexOf(self.pag_finalizacion)
        self.stack.setCurrentIndex(index)
        self.actualizar_botones()
        self._update_stepper()

    def _on_installation_error(self, message):
        # Prepara el detalle del fallo (y el log) antes de animar: las opciones
        # del overlay actuan sobre la pagina de error.
        self.pag_error.set_error(message, "/tmp/installation.log")
        self._show_error()

    def _show_error(self):
        self.stack.setCurrentWidget(self.pag_error)
        self.actualizar_botones()
        self._update_stepper()

    def set_language(self, lang_code):
        QApplication.instance().removeTranslator(self.translator)

        if self.translator.load(f"i18n/{lang_code}.qm"):
            QApplication.instance().installTranslator(self.translator)

        self.translate_ui()
        self.pag_bienvenida.translate_ui()
        self.pag_idiomas.translate_ui()
        self.pag_mirrors.translate_ui()
        self.pag_usuarios.translate_ui()
        self.pag_discos.translate_ui()
        self.pag_resumen.translate_ui()
        self.pag_instalacion.translate_ui()
        self.pag_error.translate_ui()
        self.pag_finalizacion.translate_ui()

    def closeEvent(self, event):
        if isinstance(self.stack.currentWidget(), (InstallationPage, CompletionPage, InstallationErrorPage)):
            if self.pag_instalacion.install_finished:
                event.accept()
                return

        reply = QMessageBox.question(
            self,
            self.tr("¿Salir del instalador?"),
            self.tr("¿Estás seguro de que deseas salir? La instalación no ha finalizado."),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            event.accept()
        else:
            event.ignore()
