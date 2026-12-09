import json
import os
import time
import urllib.error
import urllib.request

import numpy as np
import pytest

from orbitus.engine import options, symmetry, xyzio

def _lecture_dir():
    """Folder with the lecture scripts and structures (optional).

    The comparison tests against the lecture material run only where that
    folder exists: set ORBITUS_LECTURE_DIR, or put the path on the first line of
    tests/.lecture_dir (not tracked by git).
    """
    path = os.environ.get("ORBITUS_LECTURE_DIR", "").strip()
    if not path:
        note = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".lecture_dir")
        if os.path.isfile(note):
            with open(note, encoding="utf-8") as f:
                path = f.readline().strip()
    return path


LECTURE = _lecture_dir()


# ------------------------------------------------------------- settings
# No test may read or write the user's real settings file (or the folder it names):
# ORBITUS_SETTINGS points at a temporary file for the whole session (module-scoped
# servers start before function fixtures) and at a fresh file for every test.

@pytest.fixture(scope="session", autouse=True)
def _session_settings_file(tmp_path_factory):
    old = os.environ.get("ORBITUS_SETTINGS")
    os.environ["ORBITUS_SETTINGS"] = str(tmp_path_factory.mktemp("settings") / "settings.json")
    yield
    if old is None:
        os.environ.pop("ORBITUS_SETTINGS", None)
    else:
        os.environ["ORBITUS_SETTINGS"] = old


from orbitus import settings as _settings_mod  # noqa: E402

REAL_DEFAULT_WORKSPACE = _settings_mod.default_workspace


@pytest.fixture(autouse=True)
def settings_file(tmp_path, monkeypatch):
    """A fresh settings file per test; the default folder (~/OrbiTUS) is replaced by a
    temporary one, so that a reset cannot create or touch the user's folder."""
    path = tmp_path / "orbitus-settings" / "settings.json"
    monkeypatch.setenv("ORBITUS_SETTINGS", str(path))
    monkeypatch.delenv("ORBITUS_WORKSPACE", raising=False)
    default = str(tmp_path / "default-OrbiTUS")
    monkeypatch.setattr(_settings_mod, "default_workspace", lambda: default)
    return path
needs_lecture = pytest.mark.skipif(not (LECTURE and os.path.isdir(LECTURE)), reason="lecture folder not available")


def example(name):
    return xyzio.read_file(options.example_path(name))[:2]


def prepare(name_or_atoms, tolerance=0.1, symmetrize=True):
    if isinstance(name_or_atoms, str):
        symbols, coords = example(name_or_atoms)
    else:
        symbols, coords = name_or_atoms
    W, pg, sym = symmetry.analyze(symbols, coords, tolerance, symmetrize)
    return symbols, W, pg, sym


def settings(**kw):
    s = dict(options.DEFAULT_SETTINGS)
    s.update(kw)
    return options.normalize_settings(s)


def random_rotation(rng):
    q, r = np.linalg.qr(rng.normal(size=(3, 3)))
    q = q * np.sign(np.diag(r))
    if np.linalg.det(q) < 0:
        q[:, 0] = -q[:, 0]
    return q


# ----------------------------------------------------------------- HTTP

class Client:
    def __init__(self, base, token):
        self.base = base
        self.token = token

    def request(self, method, path, body=None, token=True, text=False, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if token:
            req.add_header("X-ORBITUS-Token", self.token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
                return r.status, (raw.decode() if text else json.loads(raw))
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except Exception:
                return e.code, raw.decode(errors="replace")

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, body if body is not None else {}, **kw)

    def run_job(self, kind, settings=None, options=None, timeout=300):
        st, r = self.post("/api/jobs", {"kind": kind, "settings": settings or {}, "options": options or {}})
        assert st == 202, r
        return self.wait(r["job_id"], timeout)

    def wait(self, job_id, timeout=300):
        since, events = 0, []
        t0 = time.time()
        while time.time() - t0 < timeout:
            st, r = self.get(f"/api/jobs/{job_id}?since={since}")
            assert st == 200
            events += r["events"]
            since = r["next"]
            if r["status"] != "running":
                r["all_events"] = events
                return r
            time.sleep(0.2)
        raise TimeoutError(job_id)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    from orbitus import server as srv
    ws = tmp_path_factory.mktemp("workspace")
    os.environ["ORBITUS_NO_OPEN"] = "1"
    httpd, _ = srv.serve_in_thread(0, str(ws))
    base = srv.url_of(httpd).rstrip("/")
    client = Client(base, httpd.app.token)
    client.httpd = httpd
    client.workspace = str(ws)
    yield client
    srv.shutdown(httpd)
