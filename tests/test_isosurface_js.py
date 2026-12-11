"""web/js/isosurface.js (the orbital isosurface) run under node; skipped without node."""

import json
import os
import shutil
import subprocess

import pytest

import orbitus

NODE = shutil.which("node")
HERE = os.path.dirname(os.path.abspath(__file__))
JS = os.path.join(os.path.dirname(orbitus.__file__), "web", "js", "isosurface.js")

pytestmark = pytest.mark.skipif(NODE is None, reason="node not available")


@pytest.fixture(scope="module")
def res():
    out = subprocess.run([NODE, os.path.join(HERE, "isosurface_check.mjs"), JS],
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _closed(topo):
    return topo["badInterior"] == 0 and topo["badBoundary"] == 0 and topo["sameDirection"] == 0 and topo["degenerate"] == 0


@pytest.mark.parametrize("sign", ["pos", "neg"])
def test_sphere(res, sign):
    s = res["sphere"][sign]
    assert s["triangles"] > 1000
    assert s["maxErrOverH"] < 0.05          # vertices on the exact sphere (old method: up to 1 h)
    assert s["minDot"] > 0.99               # normals point outward
    assert s["unitErr"] < 1e-6
    assert s["winding"]["worst"] > 0.99     # triangle winding agrees with the normals
    assert _closed(s["topo"]) and s["components"] == 1


def test_sphere_negated_field_gives_same_mesh(res):
    assert res["sphere"]["pos"]["key"] == res["sphere"]["neg"]["key"]
    assert res["sphere"]["pos"]["vertices"] == res["sphere"]["neg"]["vertices"]


def test_p_lobes(res):
    p = res["p"]
    for k in ("pos", "neg"):
        assert p[k]["components"] == 1 and _closed(p[k]["topo"]), p[k]
        assert p[k]["winding"]["worst"] > 0.9
    assert p["pos"]["xmin"] > 0 and p["neg"]["xmax"] < 0
    assert p["pos"]["xmin"] == pytest.approx(-p["neg"]["xmax"], abs=1e-6)
    assert p["pos"]["xmax"] == pytest.approx(-p["neg"]["xmin"], abs=1e-6)
    assert p["pos"]["cx"] == pytest.approx(-p["neg"]["cx"], abs=1e-3)
    assert p["pos"]["triangles"] == p["neg"]["triangles"]
    assert p["surfErrOverH"] < 0.2
    assert p["outerNormal"] > 0.99


def test_random_field_watertight(res):
    for r in res["random"]:
        t = r["topo"]
        # closed everywhere inside the box; open edges only where the surface meets a face
        assert t["badInterior"] == 0 and t["sameDirection"] == 0 and t["degenerate"] == 0, r
        assert r["unitErr"] < 1e-6
        # a few slivers near saddles may tilt against the gradient normal (< 0.2 %)
        assert r["winding"]["bad"] <= 0.002 * r["winding"]["counted"], r


def test_surface_cut_by_box(res):
    assert res["cut"]["triangles"] > 0
    assert res["cut"]["topo"]["badInterior"] == 0 and res["cut"]["topo"]["badBoundary"] > 0
    assert res["empty"] == {"vertices": 0, "triangles": 0}
