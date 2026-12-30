"""Import helper for modules whose package ``__init__`` may be mid-edit by other work."""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]


def load_module(dotted: str) -> ModuleType:
    """Import ``dotted`` normally; if its package fails to import, load the file directly."""
    try:
        return importlib.import_module(dotted)
    except ImportError:
        name = dotted.replace(".", "_") + "_standalone"
        if name in sys.modules:
            return sys.modules[name]
        spec = importlib.util.spec_from_file_location(name, ROOT / (dotted.replace(".", "/") + ".py"))
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
