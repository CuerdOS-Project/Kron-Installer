"""Estimación sencilla de la fortaleza de una contraseña (0 = muy débil ... 4 = muy fuerte)."""
import math

_COMMON = {
    "123456", "1234567", "12345678", "123456789", "1234567890", "password", "passw0rd",
    "qwerty", "qwertyuiop", "abc123", "111111", "000000", "123123", "admin", "root",
    "letmein", "welcome", "iloveyou", "contraseña", "contrasena", "clave", "usuario",
    "cuerdos", "void", "linux", "changeme", "asdfgh", "asdfghjkl", "zxcvbn", "zxcvbnm",
}
_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890")
_LEVELS = (28, 36, 50, 70)      # bits mínimos para pasar a aceptable, fuerte...


def _run_chars(pw):
    """Caracteres que forman parte de tramos de 3+ consecutivos (abc, 321, qwe)."""
    flagged = set()
    low = pw.lower()
    for i in range(len(low) - 2):
        a, b, c = low[i:i + 3]
        step = ord(b) - ord(a)
        if step in (1, -1) and ord(c) - ord(b) == step:
            flagged.update((i, i + 1, i + 2))
            continue
        tri = a + b + c
        if any(tri in row or tri[::-1] in row for row in _ROWS):
            flagged.update((i, i + 1, i + 2))
    return len(flagged)


def level(password):
    """Nivel de 0 (muy débil) a 4 (muy fuerte)."""
    if not password:
        return 0
    low = password.lower()
    if low in _COMMON or len(set(password)) == 1 or len(password) < 6:
        return 0
    pool = 0
    for test, size in ((str.islower, 26), (str.isupper, 26), (str.isdigit, 10),
                       (lambda c: not c.isalnum(), 33)):
        if any(test(c) for c in password):
            pool += size
    uniq = len(set(password))
    effective = uniq + (len(password) - uniq) * 0.25
    effective -= _run_chars(password) * 0.75
    bits = max(effective, 0) * math.log2(max(pool, 2))
    return sum(bits >= limit for limit in _LEVELS)
