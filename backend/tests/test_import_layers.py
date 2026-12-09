"""The layering rule for backend modules.

1. Shared read modules and business modules never import routes/ or assistant/.
2. assistant/ never imports routes/.
3. Only routes/assistant.py and routes/admin_ai.py import assistant/.

So Joe (assistant/) and the HTTP routes both build on the same shared code,
and no import cycle can form between them.
"""
import ast

from conftest import BACKEND

ROUTE_FILES_ALLOWED_TO_IMPORT_ASSISTANT = {"assistant.py", "admin_ai.py"}


def _imports(path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relative import: stays inside its own package
                found.add(path.parent.name)
            elif node.module:
                found.add(node.module.split(".")[0])
    return found


def _python_files(folder):
    return sorted(p for p in folder.glob("*.py"))


def test_shared_and_business_modules_do_not_import_routes_or_assistant():
    bad = []
    for path in _python_files(BACKEND):
        if path.name == "app.py":  # the app factory registers the routes
            continue
        hits = _imports(path) & {"routes", "assistant"}
        if hits:
            bad.append(f"{path.name} imports {sorted(hits)}")
    assert not bad, bad


def test_assistant_does_not_import_routes():
    folder = BACKEND / "assistant"
    if not folder.exists():
        return
    bad = [f"assistant/{p.name}" for p in _python_files(folder) if "routes" in _imports(p)]
    assert not bad, bad


def test_only_joe_routes_import_assistant():
    bad = [
        f"routes/{p.name}"
        for p in _python_files(BACKEND / "routes")
        if p.name not in ROUTE_FILES_ALLOWED_TO_IMPORT_ASSISTANT and "assistant" in _imports(p)
    ]
    assert not bad, bad
