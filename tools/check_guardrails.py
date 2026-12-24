"""Verificador automatizado de guardrails arquiteturais, Clean Code e SOLID (zero dependências).

Uso: python tools/check_guardrails.py
Retorna 0 se todas as regras passarem; 1 com relatório arquivo:linha em caso de violação.
"""
from __future__ import annotations

import ast
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = REPO_ROOT / "jobfinder"

MAX_MODULE_LINES = 400
MAX_FUNCTION_LINES = 80

FORBIDDEN_LAYERS = {
    "domain": {"infra", "ingestion", "accounts", "web", "cli"},
    "infra": {"ingestion", "accounts", "web", "cli"},
    "accounts": {"ingestion", "web", "cli"},
    "ingestion": {"web", "cli"},
    "web": {"cli"},
}

DOMAIN_FORBIDDEN_STDLIB = {
    "sqlite3", "urllib", "http", "socket", "smtplib", "subprocess", "os", "pathlib", "ssl",
}

WEB_WRITE_TOKENS = ("INSERT ", "UPDATE ", "DELETE ", "ALTER TABLE", "CREATE TABLE", "DROP TABLE")
STRAY_ROOT_SUFFIXES = (".py", ".css", ".json")


def _module_name(py_file: Path) -> str:
    rel = py_file.relative_to(REPO_ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _layer_of(py_file: Path) -> str:
    rel = py_file.relative_to(PACKAGE_ROOT)
    return rel.parts[0] if len(rel.parts) > 1 else ""


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _parse_files(root: Path) -> list[tuple[Path, str, ast.Module]]:
    parsed = []
    for py_file in sorted(root.rglob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        parsed.append((py_file, src, ast.parse(src, str(py_file))))
    return parsed


def _iter_imports(tree: ast.Module):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, node.lineno, False
        elif isinstance(node, ast.ImportFrom):
            is_star = any(alias.name == "*" for alias in node.names)
            if node.module:
                yield node.module, node.lineno, is_star
                for alias in node.names:
                    if alias.name != "*":
                        yield f"{node.module}.{alias.name}", node.lineno, False


def check_root_cleanliness(root: Path = REPO_ROOT) -> list[str]:
    violations = []
    for item in sorted(root.iterdir()):
        if item.is_file() and item.suffix in STRAY_ROOT_SUFFIXES:
            violations.append(f"{item.name}:1 [root-clean] arquivo solto na raiz (mova para jobfinder/, config/ ou tools/)")
    return violations


def check_pyproject_zero_deps(root: Path = REPO_ROOT) -> list[str]:
    pyproject = root / "pyproject.toml"
    if not pyproject.exists():
        return ["pyproject.toml:1 [zero-deps] arquivo pyproject.toml ausente"]
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    deps = data.get("project", {}).get("dependencies", [])
    if deps:
        return [f"pyproject.toml:1 [zero-deps] dependências externas não permitidas: {deps}"]
    return []


def check_layer_boundaries(parsed) -> list[str]:
    violations = []
    for py_file, _, tree in parsed:
        layer = _layer_of(py_file)
        forbidden = FORBIDDEN_LAYERS.get(layer)
        if not forbidden:
            continue
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Import):
                targets = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                parts = node.module.split(".")
                if parts[0] == "jobfinder" and len(parts) == 1:
                    targets = [f"jobfinder.{a.name}" for a in node.names]
                else:
                    targets = [node.module]
            for name in targets:
                parts = name.split(".")
                if parts[0] == "jobfinder" and len(parts) > 1 and parts[1] in forbidden:
                    violations.append(f"{_rel(py_file)}:{node.lineno} [layer-boundary] {layer} não pode importar {parts[1]} ({name})")
    return violations


def check_circular_imports(parsed) -> list[str]:
    modules = {_module_name(p): p for p, _, _ in parsed}
    graph: dict[str, set[str]] = {m: set() for m in modules}
    for py_file, _, tree in parsed:
        src_mod = _module_name(py_file)
        for mod, _, _ in _iter_imports(tree):
            if mod in modules and mod != src_mod:
                # Ignora subpacote importando seu próprio __init__ implícito e vice-versa em re-export intencional
                if src_mod.startswith(mod + ".") or mod.startswith(src_mod + "."):
                    continue
                graph[src_mod].add(mod)

    violations = []
    seen_cycles = set()
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(node: str):
        state[node] = 1
        stack.append(node)
        for nxt in sorted(graph[node]):
            if state.get(nxt, 0) == 0:
                dfs(nxt)
            elif state.get(nxt) == 1:
                idx = stack.index(nxt)
                cycle = tuple(stack[idx:])
                canonical = min(cycle[i:] + cycle[:i] for i in range(len(cycle)))
                if canonical not in seen_cycles:
                    seen_cycles.add(canonical)
                    chain = " -> ".join([*cycle, nxt])
                    violations.append(f"{_rel(modules[node])}:1 [no-cycles] ciclo detectado: {chain}")
        stack.pop()
        state[node] = 2

    for mod in sorted(graph):
        if state.get(mod, 0) == 0:
            dfs(mod)
    return violations


def check_domain_purity(parsed) -> list[str]:
    violations = []
    for py_file, _, tree in parsed:
        if _layer_of(py_file) != "domain":
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module.split(".")[0]]
            else:
                continue
            for root_mod in mods:
                if root_mod in DOMAIN_FORBIDDEN_STDLIB:
                    violations.append(f"{_rel(py_file)}:{node.lineno} [domain-purity] import proibido no domínio: {root_mod}")
    return violations


def check_stdlib_only(parsed) -> list[str]:
    allowed = set(sys.stdlib_module_names) | {"jobfinder"}
    violations = []
    for py_file, _, tree in parsed:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                mods = [node.module.split(".")[0]]
            else:
                continue
            for root_mod in mods:
                if root_mod not in allowed:
                    violations.append(f"{_rel(py_file)}:{node.lineno} [stdlib-only] dependência externa não permitida: {root_mod}")
    return violations


def check_web_readonly(parsed) -> list[str]:
    violations = []
    for py_file, _, tree in parsed:
        if _layer_of(py_file) != "web":
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                upper = node.value.upper()
                if any(tok in upper for tok in WEB_WRITE_TOKENS):
                    violations.append(f"{_rel(py_file)}:{node.lineno} [web-readonly] SQL de escrita em web/: {node.value[:60]!r}")
    return violations


def check_clean_code(parsed) -> list[str]:
    violations = []
    for py_file, src, tree in parsed:
        line_count = src.count("\n") + 1
        if line_count > MAX_MODULE_LINES:
            violations.append(f"{_rel(py_file)}:{line_count} [module-size] {line_count} linhas (máximo {MAX_MODULE_LINES})")
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names):
                violations.append(f"{_rel(py_file)}:{node.lineno} [no-wildcard] 'import *' proibido")
            elif isinstance(node, ast.ExceptHandler) and node.type is None:
                violations.append(f"{_rel(py_file)}:{node.lineno} [no-bare-except] 'except:' nu proibido")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                violations.append(f"{_rel(py_file)}:{node.lineno} [no-eval-exec] '{node.func.id}()' proibido")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                length = node.end_lineno - node.lineno + 1
                if length > MAX_FUNCTION_LINES:
                    violations.append(f"{_rel(py_file)}:{node.lineno} [func-size] {node.name}() tem {length} linhas (máximo {MAX_FUNCTION_LINES})")
    return violations


def check_paths_and_assets() -> list[str]:
    sys.path.insert(0, str(REPO_ROOT))
    from jobfinder import paths
    from jobfinder.web import public as public_web

    violations = []
    targets = (
        paths.CONFIG_DIR,
        paths.ASSETS_DIR,
        paths.STATIC_DIR,
        paths.SITE_CSS,
        paths.DASHBOARD_CSS,
        paths.BRAND_SVG,
        paths.DEFAULT_DISCOVERY_CONFIG,
        paths.DEFAULT_ATS_SEEDS,
        paths.DEFAULT_COMPANIES_CONFIG,
    )
    for target in targets:
        if not target.exists():
            violations.append(f"{target} [paths] caminho ausente")
    if public_web.CSS_VERSION == "0":
        violations.append("jobfinder/web/public/ui.py [paths] CSS_VERSION inválido ('0')")
    return violations


def run_all_checks(root: Path = REPO_ROOT) -> list[str]:
    parsed = _parse_files(root / "jobfinder")
    violations: list[str] = []
    violations.extend(check_root_cleanliness(root))
    violations.extend(check_pyproject_zero_deps(root))
    violations.extend(check_layer_boundaries(parsed))
    violations.extend(check_circular_imports(parsed))
    violations.extend(check_domain_purity(parsed))
    violations.extend(check_stdlib_only(parsed))
    violations.extend(check_web_readonly(parsed))
    violations.extend(check_clean_code(parsed))
    violations.extend(check_paths_and_assets())
    return violations


def main() -> int:
    violations = run_all_checks()
    if violations:
        print(f"GUARDRAILS FALHARAM ({len(violations)} violação(ões)):", file=sys.stderr)
        for item in violations:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("GUARDRAILS OK: arquitetura, ciclos, pureza de domínio, stdlib-only, web read-only, Clean Code e assets verificados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
