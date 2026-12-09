import base64
import json
import os
import threading
import time
import urllib.request

import pytest

from conftest import Client
from orbitus import server as srv
from orbitus.selftest import SelfTest

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
PNG_URL = "data:image/png;base64," + base64.b64encode(PNG).decode()


def _client(httpd):
    return Client(srv.url_of(httpd).rstrip("/"), httpd.app.token)


def test_report_endpoint_404_without_selftest(server):
    st, r = server.post("/api/selftest/report", {"ok": True})
    assert st == 404 and r["error"]["code"] == "not_found"


@pytest.fixture
def selftest_server(tmp_path):
    finished = []
    ev = threading.Event()

    def on_finish(code):
        finished.append(code)
        ev.set()
    st = SelfTest(tmp_path / "st", timeout=60, on_finish=on_finish)
    httpd, _ = srv.serve_in_thread(0, st.workspace, st)
    yield httpd, st, finished, ev
    srv.shutdown(httpd)


def test_report_written_and_shutdown_triggered(selftest_server):
    httpd, st, finished, ev = selftest_server
    c = _client(httpd)
    assert st.workspace.startswith(st.dir)
    body = {"ok": True, "user_agent": "pytest", "steps": [{"name": "load_h2o", "ok": True, "detail": "", "seconds": 0.4}],
            "errors": [], "images": {"orbital_homo": PNG_URL, "vib-1": base64.b64encode(PNG).decode()}}
    s, r = c.post("/api/selftest/report", body)
    assert s == 200, r
    assert set(map(os.path.basename, r["written"])) == {"report.json", "orbital_homo.png", "vib-1.png"}
    with open(os.path.join(st.dir, "report.json"), encoding="utf-8") as f:
        rep = json.load(f)
    assert rep["ok"] is True and rep["steps"][0]["name"] == "load_h2o"
    assert "received_at" in rep and rep["versions"]["pyscf"] and rep["frozen"] is False and rep["platform"]
    assert "orbital_homo" not in json.dumps(rep.get("steps"))
    with open(os.path.join(st.dir, "orbital_homo.png"), "rb") as f:
        assert f.read() == PNG
    assert ev.wait(5) and finished == [0] and st.exit_code == 0
    assert os.path.exists(st.log_path)
    # a second report is refused
    s, r = c.post("/api/selftest/report", body)
    assert s == 400


def test_failed_report_exit_code_1(selftest_server):
    httpd, st, finished, ev = selftest_server
    s, r = _client(httpd).post("/api/selftest/report", {"ok": False, "errors": ["orbital view empty"]})
    assert s == 200 and ev.wait(5) and finished == [1]


@pytest.mark.parametrize("images", [
    {"../evil": PNG_URL}, {"a" * 41: PNG_URL}, {"bad name": PNG_URL},
    {"x": "data:image/jpeg;base64," + base64.b64encode(PNG).decode()},
    {"x": "data:image/png;base64,@@@"}, {"x": base64.b64encode(b"GIF89a").decode()}, {"x": 5},
])
def test_bad_images_rejected(selftest_server, images):
    httpd, st, finished, ev = selftest_server
    s, r = _client(httpd).post("/api/selftest/report", {"ok": True, "images": images})
    assert s == 400 and r["error"]["code"] == "bad_report"
    assert not os.path.exists(os.path.join(st.dir, "report.json"))
    assert finished == [] and st.exit_code is None
    assert not any(f.endswith(".png") for f in os.listdir(st.dir))


def test_timeout_writes_report(tmp_path):
    codes = []
    st = SelfTest(tmp_path / "t", timeout=0.5, on_finish=codes.append)
    st.start_timer()
    assert st.done.wait(5)
    with open(os.path.join(st.dir, "report.json"), encoding="utf-8") as f:
        rep = json.load(f)
    assert rep == {**rep, "ok": False, "errors": ["timeout"]}
    time.sleep(0.5)
    assert codes == [2] and st.exit_code == 2


def test_selftest_log_records_stages(selftest_server):
    httpd, st, finished, ev = selftest_server
    c = _client(httpd)
    c.post("/api/structure", {"example": "H2O"})
    r = c.run_job("scf")
    assert r["status"] == "done"
    with open(st.log_path, encoding="utf-8") as f:
        log = f.read()
    assert "stage: SCF 計算中" in log


def test_main_no_window_selftest_timeout(tmp_path, monkeypatch):
    """The real entry point in --no-window self-test mode: timeout -> exit 2, report written."""
    monkeypatch.setenv("ORBITUS_WORKSPACE", str(tmp_path / "unused"))  # restored after the test
    from orbitus.__main__ import main
    d = tmp_path / "m"
    t0 = time.time()
    code = main(["--no-window", "--self-test", str(d), "--self-test-timeout", "1"])
    assert code == 2 and time.time() - t0 < 15
    with open(d / "report.json", encoding="utf-8") as f:
        assert json.load(f)["errors"] == ["timeout"]
    assert (d / "workspace").is_dir() and (d / "server.log").exists()
    # the self-test never uses the user's settings: DIR/settings.json points at DIR/workspace,
    # and the override is dropped so that the scenario can change the folder
    with open(d / "settings.json", encoding="utf-8") as f:
        assert json.load(f)["workspace"] == str(d / "workspace")
    assert os.environ["ORBITUS_SETTINGS"] == str(d / "settings.json")
    assert "ORBITUS_WORKSPACE" not in os.environ
