"""Lo que cambia entre sistemas: captura, ventana del juego, overlay y atajos.

    from lostark_helper import platform
    P = platform.current()      # módulo linux o windows
"""

from __future__ import annotations

import sys


def current():
    if sys.platform == "win32":
        from . import windows as P
    else:
        from . import linux as P
    return P
