"""Idempotent sys.path bootstrap for modules/qsx-aos core package."""
import pathlib
import sys

CORE = pathlib.Path(__file__).resolve().parents[1] / "modules" / "qsx-aos"


def bootstrap() -> pathlib.Path:
    """Add CORE to sys.path in an idempotent manner."""
    str_core = str(CORE)
    if str_core not in sys.path:
        sys.path.insert(0, str_core)
    return CORE


def core() -> pathlib.Path:
    """Return path to core package."""
    return CORE


# Execute bootstrap on import so sys.path is immediately patched
bootstrap()
