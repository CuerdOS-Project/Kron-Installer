from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit

from utils.xkb import XkbTranslator, layout_for_keymap

_NAV = {
    Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Home, Qt.Key_End,
    Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Delete, Qt.Key_Insert,
}


class KeyboardTestEdit(QLineEdit):
    """Campo que escribe según la distribución elegida y no la del compositor."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._keymap = ""
        self._xkb = None
        self.setAttribute(Qt.WA_InputMethodEnabled, False)

    @property
    def previewable(self):
        return self._xkb is not None

    def set_keymap(self, keymap):
        self._keymap = keymap or ""
        xkb = XkbTranslator(*layout_for_keymap(self._keymap)) if self._keymap else None
        self._xkb = xkb if xkb is not None and xkb.ok else None

    def keyPressEvent(self, e):
        code = e.nativeScanCode()
        if self._xkb is None or not code:
            super().keyPressEvent(e)
            return
        text = self._xkb.press(code, e.isAutoRepeat())
        if e.modifiers() & Qt.ControlModifier or e.key() in _NAV:
            super().keyPressEvent(e)
        elif text and text.isprintable():
            self.insert(text)
            e.accept()
        elif text:
            super().keyPressEvent(e)       # Retroceso, Intro, Tab...
        else:
            e.accept()                     # modificadores y teclas muertas

    def keyReleaseEvent(self, e):
        if self._xkb is not None and e.nativeScanCode():
            self._xkb.release(e.nativeScanCode())
        super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        self.set_keymap(self._keymap)      # evita modificadores "pegados"
        super().focusOutEvent(e)
