"""HTTP API of version 0.2: theories, /api/dos, scans, new exports."""

import base64
import os
import time

import numpy as np
import pytest

PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def _load(server, example):
    st, r = server.post("/api/structure", {"example": example})
    assert st == 200, r
    return r


def test_meta_theories_and_version(server):
    st, m = server.get("/api/meta")
    assert st == 200
    assert m["app"]["version"] == "0.2.3"
    ids = [t["id"] for t in m["theories"]]
    assert ids == ["hf", "dft", "mp2", "ccsd", "ccsd_t"]
    t = {x["id"]: x for x in m["theories"]}
    assert t["ccsd_t"]["label"] == "CCSD(T)" and t["mp2"]["group"] == "電子相関" and t["hf"]["group"] == "平均場"
    assert all(x["note"] for x in m["theories"])


def test_mp2_scf_dos_and_exports(server):
    _load(server, "H2O")
    st, r = server.get("/api/dos")
    assert st == 404 and r["error"]["code"] == "no_result"
    st, r = server.post("/api/export", {"what": "dos_csv"})
    assert st == 404
    job = server.run_job("scf", {"theory": "mp2", "basis": "6-31g"})
    assert job["status"] == "done", job
    res = job["result"]
    assert res["theory_label"] == "MP2" and res["method_label"] == "RHF"
    c = res["correlation"]
    assert c["method"] == "mp2" and c["e_t_ha"] is None and c["e_t_ev"] is None
    assert abs(c["e_ref_ha"] + c["e_corr_ha"] - res["e_tot_ha"]) < 1e-12
    assert any(e["type"] == "stage" and "MP2" in e["text"] for e in job["all_events"])
    st, d = server.get("/api/dos?projection=mulliken")
    assert st == 200 and d["projection"] == "mulliken" and d["revision"] == res["revision"]
    assert [g["key"] for g in d["groups"]] == ["O:s", "O:p", "H:s"]
    st, d = server.get("/api/dos")
    assert d["projection"] == "lowdin"
    assert d["homo_ev"] == pytest.approx(res["homo"]["energy_ev"])
    st, r = server.get("/api/dos?projection=iao")
    assert st == 400
    # CSV
    st, r = server.post("/api/export", {"what": "dos_csv", "projection": "lowdin", "sigma_ev": 0.3, "points": 6000,
                                        "align": "homo", "e_min": None, "e_max": None, "pair": "O-H"})
    assert st == 200, r
    path = r["path"]
    assert os.path.basename(path) == "DOS_H2O.csv"
    with open(path, encoding="utf-8") as f:
        head = f.readline().strip()
    assert head == "energy_eV,total,O:s,O:p,H:s,COOP_O-H,COHP_O-H"
    arr = np.loadtxt(path, delimiter=",", skiprows=1)
    assert arr.shape == (6000, 7)
    nao = res["nao"]
    assert np.trapezoid(arr[:, 1], arr[:, 0]) == pytest.approx(2 * nao, abs=1e-2)
    st, r = server.post("/api/export", {"what": "dos_csv", "pair": "C-H"})
    assert st == 400 and r["error"]["code"] == "bad_options"
    st, r = server.post("/api/export", {"what": "dos_csv", "sigma_ev": -1})
    assert st == 400
    # figure_png
    data = "data:image/png;base64," + base64.b64encode(PNG_1x1).decode()
    st, r = server.post("/api/export", {"what": "figure_png", "name": "DOS", "data": data})
    assert st == 200 and os.path.basename(r["path"]) == "H2O-DOS.png"
    with open(r["path"], "rb") as f:
        assert f.read() == PNG_1x1
    for bad in ("../x", "a b", "", "x" * 41, "日本語", None):
        st, r = server.post("/api/export", {"what": "figure_png", "name": bad, "data": data})
        assert st == 400, bad
    st, r = server.post("/api/export", {"what": "figure_png", "name": "DOS",
                                        "data": "data:image/png;base64," + base64.b64encode(b"GIF89a....").decode()})
    assert st == 400
    st, r = server.post("/api/export", {"what": "figure_png", "name": "DOS", "data": "not base64 !!"})
    assert st == 400


def test_posthf_vibration_and_estimate(server):
    _load(server, "H2O")
    st, r = server.post("/api/jobs", {"kind": "vibration", "settings": {"theory": "ccsd"}})
    assert st == 400 and r["error"]["code"] == "posthf_hessian"
    st, e = server.post("/api/estimate", {"settings": {"theory": "ccsd_t", "basis": "cc-pvdz"}})
    assert st == 200 and e["ok"]
    assert set(e["cost"]) == {"scf", "optimize", "vibration", "scan"}
    assert e["theory_label"] == "CCSD(T)"
    st, e1 = server.post("/api/estimate", {"settings": {"basis": "cc-pvdz"}})
    assert e["seconds"]["scf"] > e1["seconds"]["scf"]
    _load(server, "N2")
    st, a = server.post("/api/estimate", {"settings": {}, "scan": {"n_points": 41}})
    st, b = server.post("/api/estimate", {"settings": {}})
    assert a["seconds"]["scan"] > b["seconds"]["scan"]
    assert a["hint"].count("．") == 2 and "スキャン" not in a["hint"]


@pytest.mark.slow
def test_scan_job_list_clear_and_csv(server):
    _load(server, "H2O")
    st, r = server.post("/api/jobs", {"kind": "scan", "settings": {}, "options": {}})
    assert st == 400 and r["error"]["code"] == "needs_diatomic"
    _load(server, "H2")
    for bad in ({"r_min": 0.1, "r_max": 2}, {"r_min": 2, "r_max": 1}, {"r_max": 11}, {"n_points": 2},
                {"n_points": 102}, {"r_min": "x"}, {"n_points": 2.5}):
        st, r = server.post("/api/jobs", {"kind": "scan", "settings": {}, "options": bad})
        assert st == 400 and r["error"]["code"] == "bad_options", bad
    job = server.run_job("scan", {}, {"r_min": 0.5, "r_max": 1.1, "n_points": 13})
    assert job["status"] == "done", job
    sc = job["result"]
    assert sc["id"] == "s1" and len(sc["points"]) == 13 and sc["fit"]["ok"]
    assert abs(sc["fit"]["r_e"] - 0.7122) < 0.002
    pts = [e for e in job["all_events"] if e["type"] == "scan_point"]
    assert len(pts) == 13 and pts[0]["r"] == pytest.approx(0.5)
    st, s = server.get("/api/state")
    assert [x["id"] for x in s["results"]["scans"]] == ["s1"]
    rev = s["structure"]["revision"]
    assert s["results"]["scf"] is None          # the structure and its results are untouched
    # CSV
    st, r = server.post("/api/export", {"what": "scan_csv"})
    assert st == 200 and os.path.basename(r["path"]) == "H2-scan.csv"
    with open(r["path"], encoding="utf-8") as f:
        lines = f.read().strip().split("\n")
    assert lines[0] == "series,label,r_A,E_Ha,E_eV,converged"
    assert len(lines) == 14 and lines[1].startswith('s1,"HF / STO-3G，2S = 0",0.500000,')
    # an optimisation keeps the scans
    job = server.run_job("optimize", {})
    assert job["status"] == "done"
    st, s = server.get("/api/state")
    assert s["structure"]["revision"] > rev and [x["id"] for x in s["results"]["scans"]] == ["s1"]
    # at most 8, oldest dropped
    for _ in range(8):
        job = server.run_job("scan", {}, {"r_min": 0.6, "r_max": 0.8, "n_points": 3})
        assert job["status"] == "done"
    st, s = server.get("/api/state")
    ids = [x["id"] for x in s["results"]["scans"]]
    assert ids == [f"s{i}" for i in range(2, 10)]
    st, r = server.post("/api/scans/clear", {"id": "s5"})
    assert st == 200 and "s5" not in [x["id"] for x in r["scans"]] and len(r["scans"]) == 7
    st, r = server.post("/api/scans/clear", {"id": "s5"})
    assert st == 404
    st, r = server.post("/api/scans/clear", {})
    assert st == 200 and r["scans"] == []
    st, r = server.post("/api/export", {"what": "scan_csv"})
    assert st == 404
    # loading a structure clears them
    server.run_job("scan", {}, {"r_min": 0.6, "r_max": 0.8, "n_points": 3})
    _load(server, "H2")
    st, s = server.get("/api/state")
    assert s["results"]["scans"] == []


def test_scan_cancel_between_points(server):
    _load(server, "N2")
    st, r = server.post("/api/jobs", {"kind": "scan", "settings": {"theory": "ccsd_t", "basis": "cc-pvdz"},
                                      "options": {"r_min": 0.9, "r_max": 1.6, "n_points": 101}})
    assert st == 202
    jid = r["job_id"]
    t0 = time.time()
    while time.time() - t0 < 120:
        st, j = server.get(f"/api/jobs/{jid}")
        if any(e["type"] == "scan_point" for e in j["events"]):
            break
        time.sleep(0.1)
    st, c = server.post(f"/api/jobs/{jid}/cancel")
    assert st == 200 and c["status"] == "cancelled"
    st, s = server.get("/api/state")
    assert s["results"]["scans"] == [] and s["job"]["status"] == "cancelled"
    job = server.run_job("scan", {}, {"r_min": 1.0, "r_max": 1.2, "n_points": 3})
    assert job["status"] == "done"


def test_optimize_with_mp2_uses_hf_surface(server):
    _load(server, "H2")
    job = server.run_job("optimize", {"theory": "mp2", "basis": "6-31g"})
    assert job["status"] == "done", job
    res = job["result"]
    assert "HF" in res["note"] and "MP2" in res["note"]
    scf = res["scf"]
    c = scf["correlation"]
    assert c["method"] == "mp2" and scf["theory_label"] == "MP2"
    # trajectory energies are HF energies; the change compares HF with HF
    last = res["trajectory"][-1]["energy_ha"]
    assert abs(last - c["e_ref_ha"]) < 1e-6
    assert res["energy_change_ev"] == pytest.approx(c["e_ref_ev"] - res["trajectory"][0]["energy_ev"])
    r = res["structure"]["bonds"][0]["length"]
    assert abs(r - 0.7300) < 0.003          # RHF/6-31G bond length of H2 (not the MP2 one)
