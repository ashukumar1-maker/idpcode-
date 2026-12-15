"""Static guards (AD-19, AD-26, AD-27): import boundaries, no free-form output, one reveal() caller, no mutable
module state, unchanged runtime dependencies."""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "barcode_detector"
PII = SRC / "pii"
PURE = ["registry", "validators", "masking", "engine", "request", "errors"]
GUARDED = sorted(PII.glob("*.py")) + [SRC / "sensitive.py", SRC / "textlayer.py"]
STDLIB = set(sys.stdlib_module_names)


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _imports(path: Path):
    """(level, module, names) for every import statement."""
    for n in ast.walk(_tree(path)):
        if isinstance(n, ast.Import):
            for a in n.names:
                yield 0, a.name, []
        elif isinstance(n, ast.ImportFrom):
            yield n.level, n.module or "", [a.name for a in n.names]


def test_pure_pii_modules_import_only_stdlib_and_pii_siblings():
    siblings = {p.stem for p in PII.glob("*.py")}
    for name in PURE:
        for level, module, names in _imports(PII / f"{name}.py"):
            if level == 0:
                assert module.split(".")[0] in STDLIB, (name, module)
                assert module.split(".")[0] not in {"logging", "warnings"}, (name, module)
            else:
                assert level == 1 and (module in siblings or (module == "" and set(names) <= siblings)), (name, module)


def test_only_locate_imports_pdfium_or_geometry_within_pii():
    for path in PII.glob("*.py"):
        for level, module, names in _imports(path):
            touches = module.split(".")[0] in {"pypdfium2", "numpy", "cv2", "zxingcpp"} or "geometry" in module.split(".")
            if path.stem != "locate":
                assert not touches, (path.name, module)
    assert any("geometry" in m for _, m, _ in _imports(PII / "locate.py"))


def test_pii_does_not_import_pipeline_passes_render_fusion_isolation_or_adapters():
    banned = {"pipeline", "passes", "render", "fusion", "isolation", "adapters", "other_lines", "textlayer", "config"}
    for path in PII.glob("*.py"):
        for level, module, names in _imports(path):
            parts = set(module.split(".")) | (set(names) if level else set())
            assert not parts & banned, (path.name, module, names)


def test_modules_outside_pii_use_only_the_public_package():
    for path in SRC.rglob("*.py"):
        if PII in path.parents:
            continue
        for level, module, names in _imports(path):
            parts = module.split(".")
            if "pii" in parts:
                assert parts[-1] == "pii", (path.name, module)        # `from .pii import X`, never `.pii.engine`


def test_runtime_dependency_lists_are_unchanged():
    assert (ROOT / "requirements.txt").read_text().split() == [
        "pypdfium2==5.15.2", "zxing-cpp==3.2.0.post1", "opencv-python-headless==5.1.0.95", "numpy==2.5.4",
        "azure-functions==1.26.0", "azure-storage-blob==12.31.1"]      # the storage SDK is for the Azure Storage source
    text = (ROOT / "pyproject.toml").read_text()
    deps = re.search(r"^dependencies = \[(.*?)\]", text, re.S | re.M).group(1)
    assert re.findall(r'"([^"]+)"', deps) == ["pypdfium2==5.15.2", "zxing-cpp==3.2.0.post1",
                                              "opencv-python-headless==5.1.0.95", "numpy==2.5.4"]
    assert "jsonschema" not in (ROOT / "requirements.txt").read_text()


def test_no_print_logging_or_warnings_in_pii_sensitive_and_textlayer():
    for path in GUARDED:
        tree = _tree(path)
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
                assert n.func.id not in {"print", "breakpoint", "input"}, path.name
            if isinstance(n, ast.Name):
                assert n.id not in {"logging", "warnings", "log", "logger"}, path.name
        for level, module, names in _imports(path):
            assert module.split(".")[0] not in {"logging", "warnings", "traceback", "sys"}, (path.name, module)


def test_no_raise_with_a_non_constant_argument_in_pii_sensitive_and_textlayer():
    seen = 0
    for path in GUARDED:
        for n in ast.walk(_tree(path)):
            if not isinstance(n, ast.Raise) or n.exc is None:
                continue
            seen += 1
            if isinstance(n.exc, ast.Call):
                assert all(isinstance(a, ast.Constant) for a in n.exc.args) and not n.exc.keywords, path.name
                assert not any(isinstance(x, (ast.JoinedStr, ast.Name)) for a in n.exc.args for x in ast.walk(a))
            else:
                assert isinstance(n.exc, ast.Name), path.name          # a bare class name: no message at all
    assert seen >= 4


def test_reveal_has_exactly_one_production_caller_the_handler_serialiser():
    callers = []
    for path in SRC.rglob("*.py"):
        for n in ast.walk(_tree(path)):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "reveal":
                callers.append(path.relative_to(SRC).as_posix())
    assert callers == ["adapters/handler.py"]


def test_sensitive_is_not_a_str_subclass():
    from barcode_detector.sensitive import Sensitive
    assert str not in Sensitive.__mro__ and not issubclass(Sensitive, str)


_ALLOWED_CALLS = {"compile", "compile_pattern", "frozenset", "tuple", "MappingProxyType", "PiiRule", "PiiRequest",
                  "Sensitive"}


def _immutable(node) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Tuple):
        return all(_immutable(e) for e in node.elts)
    if isinstance(node, ast.BinOp):
        return _immutable(node.left) and _immutable(node.right)
    if isinstance(node, ast.Name):
        return True
    if isinstance(node, ast.Call):
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        return name in _ALLOWED_CALLS
    if isinstance(node, ast.Attribute):
        return True
    return False


def test_pii_modules_have_no_module_level_mutable_state():
    for path in GUARDED:
        for n in _tree(path).body:
            if isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                if any(isinstance(t, ast.Attribute) for t in targets):     # PiiRequest.OFF = <frozen instance>
                    assert _immutable(n.value), (path.name, ast.dump(n)[:80])
                    continue
                assert _immutable(n.value), (path.name, ast.dump(n)[:120])
            if isinstance(n, ast.Global):
                raise AssertionError("global statement")


def test_no_global_statements_or_caches_in_guarded_modules():
    for path in GUARDED:
        for n in ast.walk(_tree(path)):
            assert not isinstance(n, ast.Global), path.name
            assert not (isinstance(n, ast.Attribute) and n.attr in {"lru_cache", "cache"}), path.name
            assert not (isinstance(n, ast.Name) and n.id in {"lru_cache", "cache"}), path.name
