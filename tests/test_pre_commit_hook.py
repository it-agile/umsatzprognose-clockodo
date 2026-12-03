"""Tests fuer den pre-commit-Hook, der staged Python-Dateien mit ``ruff format`` formatiert.

`.githooks/pre-commit` hat keine `.py`-Endung (Git verlangt den exakten Dateinamen
``pre-commit``) und wird deshalb ueber ``importlib`` statt eines normalen ``import``
geladen. Die Git-Interaktion (``staged_dateien()``, ``main()``) wird hier nicht
getestet - dafuer bräuchte es ein echtes Git-Repository als Fixture; geprueft wird die
eigentliche Kernlogik, ``python_dateien_formatieren()``.
"""

from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path

HOOK_PFAD = Path(__file__).resolve().parent.parent / ".githooks" / "pre-commit"

# Kein `.py`-Suffix (Git verlangt den exakten Dateinamen `pre-commit`) - deshalb der
# Loader explizit statt der ueblichen Suffix-Erkennung von spec_from_file_location.
_loader = SourceFileLoader("pre_commit_hook", str(HOOK_PFAD))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
assert _spec is not None, f"Kein Modul-Spec fuer {HOOK_PFAD}"
_hook = importlib.util.module_from_spec(_spec)
_loader.exec_module(_hook)


def test_python_dateien_formatieren_formatiert_unformatierten_code(tmp_path):
    pfad = tmp_path / "modul.py"
    pfad.write_text("x=1\n", encoding="utf-8")

    veraendert = _hook.python_dateien_formatieren([str(pfad)])

    assert veraendert == [str(pfad)]
    assert pfad.read_text(encoding="utf-8") == "x = 1\n"


def test_python_dateien_formatieren_laesst_bereits_formatierten_code_unveraendert(tmp_path):
    pfad = tmp_path / "modul.py"
    pfad.write_text("x = 1\n", encoding="utf-8")

    veraendert = _hook.python_dateien_formatieren([str(pfad)])

    assert veraendert == []


def test_python_dateien_formatieren_ohne_dateien_tut_nichts():
    assert _hook.python_dateien_formatieren([]) == []
