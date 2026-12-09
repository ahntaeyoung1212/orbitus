import json
import os
import time
import urllib.request

import pytest

from conftest import LECTURE, needs_lecture


def test_index_token_and_static(server):
    with urllib.request.urlopen(server.base + "/") as r:
        html = r.read().decode()
        assert r.headers["Cache-Control"] == "no-store"
        assert r.headers["Content-Type"].startswith("text/html")
    assert f'content="{server.token}"' in html
    assert "__ORBITUS_TOKEN__" not in html
    st, _ = server.get("/vendor/3Dmol-min.js", text=True)
    assert st == 200
    assert 'src="img/brand.png"' in html
    with urllib.request.urlopen(server.base + "/img/brand.png") as r:  # header mark and favicon
        assert r.headers["Content-Type"] == "image/png"
        assert r.read(8) == b"\x89PNG\r\n\x1a\n"
    st, _ = server.get("/../../pyproject.toml", text=True)
    assert st == 404
    st, _ = server.get("/%2e%2e/%2e%2e/pyproject.toml", text=True)
    assert st == 404


def test_403_without_token_or_bad_host(server):
    st, r = server.get("/api/meta", token=False)
    assert st == 403 and r["error"]["code"] == "bad_token"
    st, r = server.get("/api/meta", headers={"Host": "evil.example:80"})
    assert st == 403


def test_meta(server):
    st, m = server.get("/api/meta")
    assert st == 200
    assert m["app"]["name"] == "OrbiTUS"
    assert len(m["basis_sets"]) == 24 and len(m["functionals"]) == 10
    assert m["defaults"]["settings"]["basis"] == "sto-3g"
    assert m["versions"]["pyscf"] == "2.15.0"
    assert any(e["id"] == "H2O" for e in m["examples"])
    assert m["workspace"] == server.workspace
    for b in m["basis_sets"]:
        assert "、" not in b["note"] and "。" not in b["note"]


def test_examples_endpoint(server):
    st, t = server.get("/api/examples/H2O", text=True)
    assert st == 200 and t.startswith("3")
    st, _ = server.get("/api/examples/nothing")
    assert st == 404


def test_bad_file_and_parity(server):
    st, r = server.post("/api/structure", {"text": "garbage", "filename": "x.xyz"})
    assert st == 400 and r["error"]["code"] == "bad_file"
    st, s = server.post("/api/structure", {"example": "OH"})
    assert st == 200 and s["suggested_spin"] == 1
    st, e = server.post("/api/estimate", {"settings": {"spin": 0}})
    assert st == 200 and e["ok"] is False and "奇数" in e["message"]
    st, r = server.post("/api/jobs", {"kind": "scf", "settings": {"spin": 0}})
    assert st == 400 and r["error"]["code"] == "bad_spin"
    assert "スピン 2S を 1" in r["error"]["message"]


def test_full_session(server):
    st, s = server.post("/api/structure", {"example": "H2O", "symmetrize": True, "tolerance": 0.1})
    assert st == 200
    assert s["point_group"]["schoenflies"] == "C2v" and s["natoms"] == 3
    rev = s["revision"]
    st, e = server.post("/api/estimate", {"settings": {}})
    assert e["ok"] and e["nao"] == 7 and set(e["cost"]) == {"scf", "optimize", "vibration", "scan"}

    # no SCF yet -> 404 for the orbital
    st, _ = server.get("/api/orbital?channel=restricted&index=5&points=40", text=True)
    assert st == 404

    r = server.run_job("scf")
    assert r["status"] == "done", r
    scf = r["result"]
    assert scf["revision"] == rev and scf["homo"]["label"] == "1b1"
    types = {ev["type"] for ev in r["all_events"]}
    assert {"stage", "scf_iter"} <= types
    seqs = [ev["seq"] for ev in r["all_events"]]
    assert seqs == list(range(len(seqs)))

    st, cube = server.get("/api/orbital?channel=restricted&index=5&points=40", text=True)
    assert st == 200 and cube.splitlines()[2].split()[0] == "3"
    st, _ = server.get("/api/orbital?channel=restricted&index=99&points=40", text=True)
    assert st == 400
    st, _ = server.get("/api/orbital?channel=restricted&index=5&points=10", text=True)
    assert st == 400

    st, state = server.get("/api/state")
    assert state["structure"]["revision"] == rev and state["results"]["scf"]["e_tot_ha"] == scf["e_tot_ha"]
    assert state["job"]["status"] == "done"

    st, p = server.post("/api/export", {"what": "orbital_cube", "channel": "restricted", "index": 5, "points": 40})
    assert st == 200 and p["path"].endswith("MO_005_HOMO.cube") and os.path.exists(p["path"])
    st, p = server.post("/api/export", {"what": "structure_xyz"})
    assert os.path.exists(p["path"])
    st, p = server.post("/api/workspace/open", {})
    assert st == 200 and p["path"].startswith(server.workspace)


@pytest.mark.slow
def test_optimize_vibration_modiagram_export(server):
    server.post("/api/structure", {"example": "H2O"})
    r = server.run_job("optimize", options={"max_steps": 50})
    assert r["status"] == "done", r.get("error")
    o = r["result"]
    assert o["converged"] and o["n_steps"] == len(o["trajectory"]) >= 2
    assert sum(1 for ev in r["all_events"] if ev["type"] == "geom_step") == o["n_steps"]
    assert o["structure"]["point_group"]["schoenflies"] == "C2v"
    assert o["saved_xyz"].endswith("H2O-finish.xyz") and os.path.exists(o["saved_xyz"])
    assert o["scf"]["revision"] == o["structure"]["revision"]
    assert o["energy_change_ev"] <= 0

    r = server.run_job("vibration")
    assert r["status"] == "done", r.get("error")
    v = r["result"]["vibration"]
    assert v["gamma_vib"] == "2A1 + B2" and not v["has_imaginary"]

    st, p = server.post("/api/export", {"what": "vibration_xyz", "mode": 0, "frames": 8, "amplitude": 0.2})
    assert st == 200
    with open(p["path"], encoding="utf-8") as f:
        assert f.read().count("\n3\n") == 7

    r = server.run_job("modiagram")
    assert r["status"] == "done", r.get("error")
    md = r["result"]
    assert md["left"] == "H2" and md["right"] == "O" and md["html"].lstrip().lower().startswith("<!doctype html")
    st, p = server.post("/api/export", {"what": "modiagram_html"})
    assert os.path.exists(p["path"])
    st, p = server.post("/api/export", {"what": "results_json"})
    with open(p["path"], encoding="utf-8") as f:
        data = json.load(f)
    assert data["results"]["vibration"]["gamma_vib"] == "2A1 + B2"
    assert "html" not in data["results"]["modiagram"]

    # state after a reload keeps everything
    st, state = server.get("/api/state")
    assert state["results"]["optimize"]["converged"] and state["results"]["vibration"]
    assert state["structure"]["revision"] == o["structure"]["revision"]


def test_needs_molecule_and_rohf(server):
    server.post("/api/structure", {"example": "He"})
    st, r = server.post("/api/jobs", {"kind": "optimize", "settings": {}})
    assert st == 400 and r["error"]["code"] == "needs_molecule"
    server.post("/api/structure", {"example": "O2"})
    st, r = server.post("/api/jobs", {"kind": "vibration", "settings": {"spin": 2, "method": "rohf"}})
    assert st == 400 and r["error"]["code"] == "rohf_hessian"


@pytest.mark.slow
def test_busy_and_cancel(server):
    server.post("/api/structure", {"example": "C6H6"})
    st, r = server.post("/api/jobs", {"kind": "vibration", "settings": {"basis": "6-31g*"}})
    assert st == 202
    jid = r["job_id"]
    time.sleep(1.0)
    st, r2 = server.post("/api/jobs", {"kind": "scf", "settings": {}})
    assert st == 409 and r2["error"]["code"] == "busy"
    st, r3 = server.post("/api/structure", {"example": "H2O"})
    assert st == 409
    st, c = server.post(f"/api/jobs/{jid}/cancel", {})
    assert st == 200 and c["status"] == "cancelled"
    st, j = server.get(f"/api/jobs/{jid}?since=0")
    assert j["status"] == "cancelled"
    # a new job can run now
    r = server.run_job("scf")
    assert r["status"] == "done"


@needs_lecture
@pytest.mark.slow
def test_lecture_h2o_and_glucose_sdf(server):
    with open(os.path.join(LECTURE, "SDF_D-glucose.sdf"), encoding="utf-8") as f:
        st, s = server.post("/api/structure", {"text": f.read(), "filename": "SDF_D-glucose.sdf"})
    assert st == 200 and s["formula"] == "C6H12O6" and s["point_group"]["kind"] == "c1"
    with open(os.path.join(LECTURE, "XYZ_H2O.xyz"), encoding="utf-8") as f:
        st, s = server.post("/api/structure", {"text": f.read(), "filename": "XYZ_H2O.xyz"})
    assert st == 200 and s["name"] == "XYZ_H2O" and s["point_group"]["schoenflies"] == "C2v"
    assert len(s["bonds"]) == 2


def test_unavailable_functional(server):
    st, m = server.get("/api/meta")
    f = {x["id"]: x for x in m["functionals"]}
    assert f["b3lyp"]["available"] and not f["wb97x-d"]["available"]
    server.post("/api/structure", {"example": "H2O"})
    st, r = server.post("/api/jobs", {"kind": "scf", "settings": {"theory": "dft", "xc": "wb97x-d"}})
    assert st == 400 and r["error"]["code"] == "bad_xc"


@pytest.mark.parametrize("example, settings", [("O2", {"spin": 2}), ("CO2", {})])
def test_orbital_cube_linear_molecules(server, example, settings):
    server.post("/api/structure", {"example": example})
    r = server.run_job("scf", settings=settings)
    assert r["status"] == "done", r.get("error")
    h = r["result"]["homo"]
    assert "π" in h["label"]
    st, cube = server.get(f"/api/orbital?channel={h['channel']}&index={h['index']}&points=40", text=True)
    assert st == 200, cube
    cube.encode("ascii")  # pure ASCII
    assert "pi" in cube.splitlines()[0]
    st, p = server.post("/api/export", {"what": "orbital_cube", "channel": h["channel"], "index": h["index"],
                                        "points": 40})
    assert st == 200 and os.path.exists(p["path"])
    p["path"].encode("ascii")


@pytest.mark.slow
def test_japanese_file_name_optimise_export(server):
    st, s = server.post("/api/structure", {"text": "3\n水分子\nO 0 0 0\nH 0 0.8 -0.6\nH 0 -0.8 -0.6\n",
                                           "filename": "水.xyz"})
    assert st == 200 and s["name"] == "水"
    r = server.run_job("optimize")
    assert r["status"] == "done", r.get("error")
    path = r["result"]["saved_xyz"]
    assert path.endswith(os.path.join("水", "水-finish.xyz"))
    with open(path, encoding="utf-8") as f:
        f.read().encode("ascii")
    r = server.run_job("vibration")
    assert r["status"] == "done"
    written = []
    for what in ({"what": "vibration_xyz", "mode": 0, "frames": 4}, {"what": "structure_xyz"},
                 {"what": "results_json"}):
        st, p = server.post("/api/export", what)
        assert st == 200 and os.path.exists(p["path"])
        written.append(p["path"])
    for p in written[:2]:  # XYZ files: ASCII comment lines
        with open(p, encoding="utf-8") as f:
            f.read().encode("ascii")


def test_h_atom_lumo_and_gap(server):
    server.post("/api/structure", {"example": "H"})
    r = server.run_job("scf", settings={"spin": 1})
    res = r["result"]
    assert res["homo"]["channel"] == "alpha" and res["lumo"]["channel"] == "beta"
    assert abs(res["gap_ev"] - (res["lumo"]["energy_ev"] - res["homo"]["energy_ev"])) < 1e-9


def test_restart_same_port():
    from orbitus import server as srv
    httpd, _ = srv.serve_in_thread(0)
    port = httpd.server_address[1]
    urllib.request.urlopen(srv.url_of(httpd)).read()  # leaves a connection in TIME_WAIT
    srv.shutdown(httpd)
    httpd2, _ = srv.serve_in_thread(port)
    assert httpd2.server_address[1] == port
    srv.shutdown(httpd2)


def test_shutdown_terminates_worker(tmp_path):
    from orbitus import server as srv
    httpd, _ = srv.serve_in_thread(0, str(tmp_path))
    job = httpd.app.jobs.start("_sleep", {"symbols": [], "coords": [], "settings": {}, "seconds": 60}, 0)
    time.sleep(0.5)
    srv.shutdown(httpd)
    assert job.status == "cancelled" and not job.proc.is_alive()


def test_no_reverse_dns_on_start(monkeypatch):
    import socket
    from orbitus import server as srv

    def boom(*a, **k):
        raise AssertionError("name resolution during start-up")
    monkeypatch.setattr(socket, "getfqdn", boom)
    monkeypatch.setattr(socket, "gethostbyaddr", boom)
    monkeypatch.setenv("ORBITUS_HTTP_LOG", "1")  # the log line must not resolve either
    httpd, _ = srv.serve_in_thread(0)
    try:
        with urllib.request.urlopen(srv.url_of(httpd), timeout=10) as r:
            assert r.status == 200
    finally:
        srv.shutdown(httpd)
