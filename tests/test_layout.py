"""Enforce the test-layout rule (SPEC §13): every module with code has a matching test file.

`walkforward/engine/broker.py` -> `tests/engine/test_broker.py`. Modules that are
still docstring-only stubs are exempt until they get code.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = REPO_ROOT / "walkforward"


def has_code(path: Path) -> bool:
    """True if the module contains anything beyond a docstring and imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    body = tree.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return any(not isinstance(node, ast.Import | ast.ImportFrom) for node in body)


def expected_test(module: Path) -> Path:
    rel = module.relative_to(PACKAGE)
    return REPO_ROOT / "tests" / rel.parent / f"test_{rel.name}"


def test_has_code(tmp_path: Path) -> None:
    cases = {
        '"""Only a docstring."""\n': False,
        '"""Doc."""\nfrom __future__ import annotations\nimport os\n': False,
        "": False,
        '"""Doc."""\nX = 1\n': True,
        "def f() -> None: ...\n": True,
    }
    for source, expected in cases.items():
        path = tmp_path / "m.py"
        path.write_text(source)
        assert has_code(path) is expected, source


def test_expected_test_mirrors_package() -> None:
    assert expected_test(PACKAGE / "engine" / "broker.py") == REPO_ROOT / "tests/engine/test_broker.py"
    assert expected_test(PACKAGE / "cli.py") == REPO_ROOT / "tests/test_cli.py"


def test_every_module_with_code_has_a_test_file() -> None:
    missing = [
        str(expected_test(m).relative_to(REPO_ROOT))
        for m in sorted(PACKAGE.rglob("*.py"))
        if m.name != "__init__.py" and has_code(m) and not expected_test(m).exists()
    ]
    assert missing == [], f"modules without tests: {missing}"


def test_init_files_stay_trivial() -> None:
    """Package __init__ files hold no logic, so the rule above cannot be dodged through them."""
    heavy = [
        str(p.relative_to(REPO_ROOT))
        for p in PACKAGE.rglob("__init__.py")
        if p.parent != PACKAGE and has_code(p)
    ]
    assert heavy == []
