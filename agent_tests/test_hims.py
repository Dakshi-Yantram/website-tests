"""`python agent.py hims`: source parsing, the screen-by-screen pass and the feature report (local synthetic app only)."""
import csv

from qa_agent import hims_catalog, hims_report

from test_explorer import app, explore  # noqa: F401  (pytest fixture + helper)


def _write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_frontend_parser_follows_nested_and_mounted_routes(tmp_path):
    _write(tmp_path, "src/routes/routes.tsx", """
import Sub from "./SubRoutes";
<Routes>
  <Route path="/login" element={<Snack><Login path="x" /></Snack>} />
  <Route path="/dash/*" element={<Sub />} />
  {/* <Route path="/old" element={<Old />} /> */}
</Routes>""")
    _write(tmp_path, "src/routes/SubRoutes.tsx", """
<Routes>
  <Route path="/" element={<Layout />}>
    <Route index element={<Home />} />
    <Route path="list">
      <Route index element={<List />} />
      <Route path=":id" element={<Profile />} />
    </Route>
  </Route>
</Routes>""")
    screens = {s["path"]: s["needs_record"] for s in hims_catalog.parse_frontend(tmp_path)}
    assert screens == {"/login": False, "/dash": False, "/dash/list": False, "/dash/list/:id": True}


def test_backend_parser_reports_paths_methods_and_visible_auth(tmp_path):
    _write(tmp_path, "app.js", """
const BED_ROUTE = require("./v1/routes/bed");
const API_PATH = "/api/v1";
const BED_PATH = API_PATH + "/bed";
app.use(BED_PATH, BED_ROUTE);""")
    _write(tmp_path, "v1/routes/bed.js", """
router.route("/:id").get(verifyAccess, getOne).delete(removeOne);
router.post("/assign", assignBed);""")
    got = {(e["method"], e["path"], e["auth_middleware"]) for e in hims_catalog.parse_backend(tmp_path)}
    assert got == {("GET", "/api/v1/bed/:id", True), ("DELETE", "/api/v1/bed/:id", False), ("POST", "/api/v1/bed/assign", False)}


def test_committed_snapshot_and_role_map_cover_the_departments():
    screens = hims_catalog.build()["screens"]
    routes = hims_catalog.routes_for_roles(screens, hims_catalog.load_role_map())
    assert len(screens) > 200 and all(routes.values())


def test_every_listed_screen_is_opened_or_honestly_marked(app, tmp_path):  # noqa: F811
    listed = ["/app/billing", "/app/blank", "/app/no-link-screen", "/app/patient/:id"]
    result = explore(app, tmp_path, ["reception"], max_pages=1, anonymous_check=False, cross_role_check=False,
                     routes_by_role={"reception": listed})
    got = {r["route"]: r["status"] for r in result.route_results}
    assert got["/app/billing"] == "OPENED" and got["/app/blank"] == "OPENED"      # beyond --max-pages, still opened
    assert got["/app/patient/:id"] == "NEEDS RECORD"
    assert [m for m, p in app.log if m != "GET" and "emailLogin" not in p] == []

    cat = {"screens": [{"path": p, "source": "x", "needs_record": ":" in p} for p in [*listed, "/never/run"]],
           "screens_from": "test", "endpoints": []}
    role_map = {"reception": ["/app"], "pharmacy": ["/never"]}
    paths = hims_report.write(cat, role_map, {}, result, tmp_path / "out", "t1")
    rows = {r["screen"]: r["result"] for r in csv.DictReader(paths["csv"].open(encoding="utf-8-sig"))}
    assert rows["/app/billing"] == "BUG FOUND" and rows["/app/blank"] == "BUG FOUND"
    assert rows["/app/patient/:id"] == "NEEDS RECORD"
    assert rows["/never/run"] == "NO LOGIN"
    assert paths["untested"] >= 2 and "do not read this run as full testing" in paths["md"].read_text(encoding="utf-8")
