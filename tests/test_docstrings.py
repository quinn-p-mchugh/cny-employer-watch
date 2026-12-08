"""Every function, method, and class has a docstring, including private and nested ones.

Ruff's docstring rules (`D`) only cover public names, and `pydoclint`
only checks docstrings that exist. This test closes the gap without
another tool. See CONTRIBUTING.md, "Code style".
"""

import ast
from pathlib import Path

from conftest import ROOT

SOURCES = [*sorted((ROOT / "cew").rglob("*.py")), ROOT / "pipeline.py", *sorted((ROOT / "scripts").glob("*.py"))]


def undocumented(path: Path) -> list[str]:
    """Functions and classes in a file that have no docstring.

    Args:
        path: A Python file.

    Returns:
        "file:line name" for each one.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return [
        f"{path.relative_to(ROOT)}:{node.lineno} {node.name}"
        for node in ast.walk(tree)
        if isinstance(node, kinds) and not ast.get_docstring(node)
    ]


def test_every_function_and_class_has_a_docstring():
    missing = [name for path in SOURCES for name in undocumented(path)]
    assert not missing, "Add a Google-style docstring to:\n" + "\n".join(missing)
