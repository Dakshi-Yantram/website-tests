"""Feature-by-feature report for `python agent.py hims`: one row per screen, with an honest status.

"OPENED - NO BUG DETECTED" means the generic checks ran; it does not prove the screen's business rules.
"""
from __future__ import annotations

import csv
from pathlib import Path

from .redaction import assert_clean_obj, redact_obj

BUG, MINOR, OK = "BUG FOUND", "OPENED - MINOR ISSUES", "OPENED - NO BUG DETECTED"
LISTED = "NOT RUN"
UNTESTED = ("REDIRECTED", "NEEDS RECORD", "NOT REACHED", "NO LOGIN", "NOT ASSIGNED TO A ROLE")
SPEC_TEXT = {"": "none", "draft": "draft only (never runs)", "placeholder": "approved placeholder (no real check)", "verified": "approved with real checks"}


def _status(route, roles, result):
    """-> (status, note) for one screen from everything the run recorded."""
    from .hims_catalog import pattern
    rx = pattern(route)
    hits = [f for f in result.findings if any(rx.match(p) for p in f.pages)]
    bugs = [f for f in hits if f.severity in ("High", "Medium")]
    if bugs:
        return BUG, "; ".join(f"{f.id} {f.title}" for f in bugs[:3])
    rows = [r for r in result.route_results if r["route"] == route]
    if any(r["status"] == "ERROR" for r in rows):
        return BUG, next(r["detail"] for r in rows if r["status"] == "ERROR")
    if any(r["status"] == "OPENED" for r in rows) or any(rx.match(p.path) for p in result.pages if p.role != "anonymous"):
        return (MINOR, "; ".join(f"{f.id} {f.title}" for f in hits[:3])) if hits else (OK, "")
    for wanted in ("NEEDS RECORD", "REDIRECTED", "NOT REACHED"):
        for r in rows:
            if r["status"] == wanted:
                return wanted, f"{r['role']}: {r['detail']}"
    if not roles:
        return "NOT ASSIGNED TO A ROLE", "add it to config/hims_roles.yml"
    reasons = [f"{o.role}: {o.reason}" for o in result.roles if o.role in roles]
    return "NO LOGIN", "; ".join(reasons[:2]) or "none of these roles was run: " + ", ".join(roles)


def rows_for(cat, role_map, coverage, result) -> list:
    from .hims_catalog import routes_for_roles
    per_role = routes_for_roles(cat["screens"], role_map)
    out = []
    for s in cat["screens"]:
        route = s["path"]
        roles = [r for r, paths in per_role.items() if route in paths]
        if result:
            seen_by = [r["role"] for r in result.route_results if r["route"] == route]
            status, note = _status(route, list(dict.fromkeys(roles + seen_by)), result)
        else:
            status, note = LISTED, ""
        out.append({"screen": route, "roles": ", ".join(roles), "result": status, "workflow_file_coverage": SPEC_TEXT[coverage.get(route, "")],
                    "source": s["source"], "note": note})
    return out


def _cell(v) -> str:
    v = str(v)
    return "'" + v if v[:1] in "=+-@" else v


def write(cat, role_map, coverage, result, out_dir, run_id) -> dict:
    rows = rows_for(cat, role_map, coverage, result)
    data = redact_obj({"rows": rows, "endpoints": cat["endpoints"]})
    assert_clean_obj(data, what="feature report")
    rows, endpoints = data["rows"], data["endpoints"]
    counts: dict = {}
    for r in rows:
        counts[r["result"]] = counts.get(r["result"], 0) + 1
    untested = sum(v for k, v in counts.items() if k in UNTESTED)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {"csv": out_dir / f"hims_features_{run_id}.csv", "md": out_dir / f"hims_features_{run_id}.md"}
    with paths["csv"].open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows({k: _cell(v) for k, v in r.items()} for r in rows)
    verified = sum(r["workflow_file_coverage"] == SPEC_TEXT["verified"] for r in rows)
    md = [f"# Hospital feature report - {run_id}", "",
          f"- Screens in the app: **{len(rows)}** ({cat['screens_from']})",
          f"- Screens opened by an approved workflow file with real checks: **{verified}**",
          "- Result counts: " + ", ".join(f"{v} {k}" for k, v in counts.items())]
    if result:
        md += [f"- Not tested: **{untested}** (do not read this run as full testing unless this is 0)",
               "- 'No bug detected' = page loaded and generic checks ran. Business rules (billing, clinical logic) are NOT verified."]
    else:
        md += ["- No browser was opened: this is the list of what has to be tested, not a test result."]
    md += ["", "## Screens", "", "| Screen | Roles | Result | Workflow coverage | Note |", "|---|---|---|---|---|"]
    md += [f"| `{r['screen']}` | {r['roles']} | {r['result']} | {r['workflow_file_coverage']} | {str(r['note']).replace('|', '/')} |" for r in rows]
    if endpoints:
        bare = [e for e in endpoints if not e["auth_middleware"]]
        md += ["", "## Backend endpoints", "",
               f"{len(endpoints)} endpoints read from source. **This command does not call or test them directly.** "
               "Only the calls a screen makes while it is open are observed.", "",
               f"### {len(bare)} endpoints with no auth middleware visible on the route (review by hand)", "",
               "Static reading only. Login endpoints are expected here, and a check may exist inside the controller.", "",
               "| Method | Path | File |", "|---|---|---|"]
        md += [f"| {e['method']} | `{e['path']}` | {e['source']} |" for e in bare]
    paths["md"].write_text("\n".join(md) + "\n", encoding="utf-8")
    return {**paths, "counts": counts, "untested": untested}
