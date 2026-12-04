"""Static feature catalogue of the Hospital app: every frontend screen and backend endpoint, read from source text.

Nothing from the application is executed. The parser understands the React Router (nested <Route>) and Express
(app.use + router.route/.get/...) styles used by HospitalDashboard / HospitalBackend.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "config" / "hims_features.json"
ROLES_FILE = ROOT / "config" / "hims_roles.yml"
METHODS = ("get", "post", "put", "patch", "delete")


def _strip_comments(text: str) -> str:
    # Quoted strings are matched first and kept: a route like "/dash/*" must not be read as the start of a comment.
    rx = r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|/\*.*?\*/|(?m:^[ \t]*//[^\n]*)"""
    return re.sub(rx, lambda m: m.group(1) or "", text, flags=re.S)


def _tag_end(text: str, start: int) -> int:
    """Index of the '>' closing the JSX tag that starts at `start` (skips {...} expressions and quoted strings)."""
    depth, quote, i = 0, "", start
    while i < len(text):
        c = text[i]
        if quote:
            quote = "" if c == quote else quote
        elif c in "\"'`":
            quote = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ">" and depth == 0:
            return i
        i += 1
    raise ValueError("unterminated JSX tag")


def _top_level(attrs: str) -> str:
    """The tag's own attributes only: everything inside {...} (element={<X path=.../>}) is removed."""
    out, depth = [], 0
    for c in attrs:
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif depth == 0:
            out.append(c)
    return "".join(out)


def _join(parent: str, child: str) -> str:
    parts = [p for p in (parent + "/" + child).split("/") if p and p != "*"]
    return "/" + "/".join(parts)


def _routes_in(file: Path, prefix: str, seen: tuple, out: dict, src: Path):
    text = _strip_comments(file.read_text(encoding="utf-8", errors="replace"))
    imports = dict(re.findall(r"import\s+(\w+)\s+from\s+[\"'](\.[^\"']+)[\"']", text))
    stack = [prefix]
    for m in re.finditer(r"<Route(?=[\s>/])|</Route>", text):
        if m.group(0) == "</Route>":
            if len(stack) > 1:
                stack.pop()
            continue
        end = _tag_end(text, m.end())
        attrs = text[m.end():end]
        selfclosing = attrs.rstrip().endswith("/")
        own = _top_level(attrs)
        pm = re.search(r"\bpath\s*=\s*[\"']([^\"']*)[\"']", own)
        path = _join(stack[-1], pm.group(1)) if pm else stack[-1]
        mounted = False
        if pm and pm.group(1).endswith("*"):
            for name in re.findall(r"<(\w+)", attrs):
                rel = imports.get(name, "")
                if not rel:
                    continue
                target = next((p for p in (file.parent / (rel + ".tsx"), file.parent / (rel + ".jsx")) if p.is_file()), None)
                if target and target.resolve() not in seen and "<Routes" in target.read_text(encoding="utf-8", errors="replace"):
                    _routes_in(target, path, seen + (target.resolve(),), out, src)
                    mounted = True
        # a screen = something that renders on its own: a leaf, an index route, or a pathed route with its own page
        is_screen = not mounted and "element" in attrs and (selfclosing or re.search(r"\bindex\b", own))
        if is_screen:
            out.setdefault(path, file.relative_to(src).as_posix())
        if not selfclosing:
            stack.append(path)


def parse_frontend(root) -> list:
    root = Path(root)
    entry = next((p for p in root.rglob("routes.tsx") if "node_modules" not in p.parts), None)
    if entry is None:
        raise FileNotFoundError(f"routes.tsx not found under {root}")
    out: dict = {}
    _routes_in(entry, "", (entry.resolve(),), out, entry.parent.parent)
    return [{"path": p, "source": s, "needs_record": ":" in p} for p, s in sorted(out.items())]


def parse_backend(root) -> list:
    root = Path(root)
    app = next((p for p in root.rglob("app.js") if "node_modules" not in p.parts), None)
    if app is None:
        raise FileNotFoundError(f"app.js not found under {root}")
    text = _strip_comments(app.read_text(encoding="utf-8", errors="replace"))
    consts = {}
    for name, expr in re.findall(r"const\s+(\w+_PATH)\s*=\s*([^;]+);", text):
        consts[name] = "".join(consts.get(t.strip(), t.strip().strip("\"'")) for t in expr.split("+"))
    requires = dict(re.findall(r"const\s+(\w+)\s*=\s*require\(\s*[\"'](\./v1/routes/[^\"']+)[\"']\s*\)", text))
    out, done = [], set()
    for mount, var in re.findall(r"app\.use\(\s*([^,]+?)\s*,\s*(\w+)\s*\)", text):
        if var not in requires:
            continue
        base = consts.get(mount, mount.strip("\"'"))
        rel = requires[var]
        f = app.parent / (rel if rel.endswith(".js") else rel + ".js")
        if (base, f) in done or not f.is_file():
            continue
        done.add((base, f))
        src = _strip_comments(f.read_text(encoding="utf-8", errors="replace"))
        guarded_file = bool(re.search(r"router\.use\([^)]*(?:auth|verify|verfiy|rbac)", src, re.I))
        calls = []
        for chunk in re.split(r"(?=\brouter\s*\.)", src):
            r = re.match(r"router\s*\.\s*route\(\s*[\"'`]([^\"'`]*)[\"'`]\s*\)", chunk)
            if r:
                parts = re.split(r"\.\s*(%s)\s*\(" % "|".join(METHODS), chunk[r.end():])
                calls += [(parts[i], r.group(1), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]
                continue
            d = re.match(r"router\s*\.\s*(%s)\(\s*[\"'`]([^\"'`]*)[\"'`]" % "|".join(METHODS), chunk)
            if d:
                calls.append((d.group(1), d.group(2), chunk[d.end():].split(";")[0]))
        for method, path, handlers in calls:
            auth = guarded_file or bool(re.search(r"verify|verfiy|auth|rbac|AccessGate", handlers, re.I))
            out.append({"method": method.upper(), "path": _join(base, path), "source": f.name, "auth_middleware": auth})
    return out


def build(frontend=None, backend=None) -> dict:
    """Parse the given checkouts; anything not given comes from the committed snapshot."""
    cat = json.loads(SNAPSHOT.read_text(encoding="utf-8")) if SNAPSHOT.is_file() else {"screens": [], "endpoints": []}
    if frontend:
        cat["screens"], cat["screens_from"] = parse_frontend(frontend), "source checkout"
    else:
        cat["screens_from"] = "saved snapshot (config/hims_features.json) - pass --frontend to re-read the source"
    cat["endpoints"] = parse_backend(backend) if backend else []
    return cat


def load_role_map(path=None) -> dict:
    import yaml
    data = yaml.safe_load(Path(path or ROLES_FILE).read_text(encoding="utf-8")) or {}
    return {str(k): [str(p) for p in (v or [])] for k, v in (data.get("roles") or {}).items()}


def load_shared(path=None) -> list:
    """Screens every role should be able to open (exact paths, not prefixes)."""
    import yaml
    data = yaml.safe_load(Path(path or ROLES_FILE).read_text(encoding="utf-8")) or {}
    return [str(p) for p in data.get("shared") or []]


def under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix.rstrip("/") + "/")


def routes_for_roles(screens: list, role_map: dict) -> dict:
    return {role: [s["path"] for s in screens if any(under(s["path"], p) for p in prefixes)]
            for role, prefixes in role_map.items()}


def pattern(path: str) -> re.Pattern:
    """'/a/:id/b' -> regex matching the concrete (or ':id'-masked) address of that screen."""
    return re.compile("^" + "/".join("[^/]+" if s.startswith(":") else re.escape(s) for s in path.split("/")) + "$", re.I)


def spec_coverage(screens: list) -> dict:
    """How much of the app the committed workflow files really assert on: {screen path: 'verified'|'placeholder'|'draft'|''}."""
    import yaml
    rank = {"": 0, "draft": 1, "placeholder": 2, "verified": 3}
    out = {s["path"]: "" for s in screens}
    files = [ROOT / "workflows.yml", *sorted((ROOT / "workflows_approved").glob("*.yml")),
             *sorted((ROOT / "workflow_drafts" / "hospital").glob("*.yml"))]
    for f in files:
        try:
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        for w in doc.get("workflows", []):
            if w.get("app") != "hospital":
                continue
            steps = w.get("steps") or []
            if w.get("status") != "approved":
                level = "draft"
            elif any(s.get("action") == "require_verified" for s in steps):
                level = "placeholder"
            else:
                level = "verified"
            for s in steps:
                if s.get("action") != "goto":
                    continue
                target = "/" + str(s.get("path", "")).split("?")[0].strip("/")
                for screen in out:
                    if screen.lower() == target.lower() and rank[level] > rank[out[screen]]:
                        out[screen] = level
    return out
