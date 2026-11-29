import ast
from pathlib import Path

ENGINE_DIR = Path(__file__).parents[2] / "engine"
FORBIDDEN_IMPORT_ROOTS = {
    "db",
    "httpx",
    "os",
    "pathlib",
    "random",
    "requests",
    "socket",
    "sqlite3",
    "streamlit",
    "subprocess",
    "time",
    "tools",
    "urllib",
    "yaml",
}
FORBIDDEN_CALLS = {
    ("date", "today"),
    ("datetime", "now"),
    ("datetime", "today"),
    ("datetime", "utcnow"),
    ("time", "time"),
}


def _trees() -> dict[Path, ast.Module]:
    return {
        path: ast.parse(path.read_text(encoding="utf-8"))
        for path in sorted(ENGINE_DIR.glob("*.py"))
    }


def test_engine_has_no_io_clock_or_framework_imports() -> None:
    violations: list[str] = []
    for path, tree in _trees().items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = {alias.name.split(".", 1)[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots = {node.module.split(".", 1)[0]}
            else:
                continue
            forbidden = roots & FORBIDDEN_IMPORT_ROOTS
            if forbidden:
                violations.append(f"{path.name}: imports {sorted(forbidden)}")
    assert violations == []


def test_engine_does_not_call_the_clock_or_open_files() -> None:
    violations: list[str] = []
    for path, tree in _trees().items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id == "open":
                violations.append(f"{path.name}: calls open()")
            if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
                call = (node.func.value.id, node.func.attr)
                if call in FORBIDDEN_CALLS:
                    violations.append(f"{path.name}: calls {call[0]}.{call[1]}()")
    assert violations == []


def test_engine_has_no_binary_float_literals() -> None:
    violations: list[str] = []
    for path, tree in _trees().items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                violations.append(f"{path.name}: float literal at line {node.lineno}")
    assert violations == []
