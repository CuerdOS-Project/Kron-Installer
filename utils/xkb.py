"""Traduce pulsaciones con una distribución XKB concreta (libxkbcommon vía ctypes).

Permite probar en el instalador el teclado elegido sin tocar el del compositor.
"""
import ctypes
import ctypes.util
import os

_KEY_UP, _KEY_DOWN = 0, 1
_COMPOSING, _COMPOSED, _CANCELLED = 1, 2, 3

_SPECIAL = {
    "jp106": ("jp", ""), "jp-OADG109A": ("jp", ""), "kr106": ("kr", ""),
    "la-latin1": ("latam", ""), "uk": ("gb", ""),
    "es-olpc": ("es", "olpc"), "es-winkeys": ("es", "winkeys"),
    "latam-winkeys": ("latam", "winkeys"), "fr-afnor": ("fr", "afnor"),
    "fr-bepo": ("fr", "bepo"), "de-mobii": ("de", "mobii"), "pt-olpc": ("pt", "olpc"),
    "jp-winkeys": ("jp", "winkeys"), "kr-hangul": ("kr", "hangul"),
    "kr-winkeys": ("kr", "winkeys"), "us-winkeys": ("us", "winkeys"),
    "uk-winkeys": ("gb", "winkeys"), "de-winkeys": ("de", "winkeys"),
    "fr-winkeys": ("fr", "winkeys"), "it-winkeys": ("it", "winkeys"),
    "pt-winkeys": ("pt", "winkeys"), "tr-winkeys": ("tr", "winkeys"),
}


def layout_for_keymap(keymap):
    """(layout, variant) XKB para un mapa de consola; igual que backend_install.sh."""
    if keymap in _SPECIAL:
        return _SPECIAL[keymap]
    for i, ch in enumerate(keymap):
        if ch in "-_" and i:
            return keymap[:i], ""
    return keymap, ""


class _RuleNames(ctypes.Structure):
    _fields_ = [(n, ctypes.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]


def _load():
    name = ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0"
    try:
        lib = ctypes.CDLL(name)
    except OSError:
        return None
    vp, c_int, c_u32 = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32
    sig = {
        "xkb_context_new": (vp, [c_int]),
        "xkb_context_unref": (None, [vp]),
        "xkb_keymap_new_from_names": (vp, [vp, ctypes.POINTER(_RuleNames), c_int]),
        "xkb_keymap_unref": (None, [vp]),
        "xkb_state_new": (vp, [vp]),
        "xkb_state_unref": (None, [vp]),
        "xkb_state_update_key": (c_int, [vp, c_u32, c_int]),
        "xkb_state_key_get_one_sym": (c_u32, [vp, c_u32]),
        "xkb_state_key_get_utf8": (c_int, [vp, c_u32, ctypes.c_char_p, ctypes.c_size_t]),
        "xkb_compose_table_new_from_locale": (vp, [vp, ctypes.c_char_p, c_int]),
        "xkb_compose_table_unref": (None, [vp]),
        "xkb_compose_state_new": (vp, [vp, c_int]),
        "xkb_compose_state_unref": (None, [vp]),
        "xkb_compose_state_feed": (c_int, [vp, c_u32]),
        "xkb_compose_state_get_status": (c_int, [vp]),
        "xkb_compose_state_get_utf8": (c_int, [vp, ctypes.c_char_p, ctypes.c_size_t]),
        "xkb_compose_state_reset": (None, [vp]),
    }
    try:
        for fn, (res, args) in sig.items():
            f = getattr(lib, fn)
            f.restype, f.argtypes = res, args
    except AttributeError:
        return None
    return lib


_LIB = _load()


def _locale():
    for var in ("LC_ALL", "LC_CTYPE", "LANG"):
        v = os.environ.get(var)
        if v:
            return v
    return "C"


class XkbTranslator:
    """Convierte códigos de tecla XKB (evdev + 8) en texto, con teclas muertas."""

    def __init__(self, layout, variant=""):
        self._ctx = self._keymap = self._state = self._ctable = self._cstate = None
        if _LIB is None or not layout:
            return
        self._ctx = _LIB.xkb_context_new(0)
        names = _RuleNames(None, None, layout.encode(), variant.encode(), None)
        self._keymap = _LIB.xkb_keymap_new_from_names(self._ctx, ctypes.byref(names), 0)
        if not self._keymap:
            self.close()
            return
        self._state = _LIB.xkb_state_new(self._keymap)
        self._ctable = _LIB.xkb_compose_table_new_from_locale(self._ctx, _locale().encode(), 0)
        if self._ctable:
            self._cstate = _LIB.xkb_compose_state_new(self._ctable, 0)

    @property
    def ok(self):
        return bool(self._state)

    def close(self):
        for attr, fn in (("_cstate", "xkb_compose_state_unref"), ("_ctable", "xkb_compose_table_unref"),
                         ("_state", "xkb_state_unref"), ("_keymap", "xkb_keymap_unref"),
                         ("_ctx", "xkb_context_unref")):
            ptr = getattr(self, attr)
            if ptr:
                getattr(_LIB, fn)(ptr)
            setattr(self, attr, None)

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def press(self, keycode, repeat=False):
        """Texto que produce la pulsación ('' si no escribe nada)."""
        if not self._state:
            return ""
        if not repeat:
            _LIB.xkb_state_update_key(self._state, keycode, _KEY_DOWN)
        buf = ctypes.create_string_buffer(16)
        if _LIB.xkb_state_key_get_utf8(self._state, keycode, buf, 16) <= 0:
            buf.value = b""
        text = buf.value.decode("utf-8", "replace")
        if self._cstate:
            sym = _LIB.xkb_state_key_get_one_sym(self._state, keycode)
            if _LIB.xkb_compose_state_feed(self._cstate, sym):
                status = _LIB.xkb_compose_state_get_status(self._cstate)
                if status == _COMPOSING:
                    return ""
                if status == _COMPOSED:
                    out = ctypes.create_string_buffer(32)
                    _LIB.xkb_compose_state_get_utf8(self._cstate, out, 32)
                    _LIB.xkb_compose_state_reset(self._cstate)
                    return out.value.decode("utf-8", "replace")
                if status == _CANCELLED:
                    _LIB.xkb_compose_state_reset(self._cstate)
                    return ""
        return text

    def release(self, keycode):
        if self._state:
            _LIB.xkb_state_update_key(self._state, keycode, _KEY_UP)
