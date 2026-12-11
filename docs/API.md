# OrbiTUS: internal HTTP API (v1)

OrbiTUS is a single-user desktop application. The Python backend
(`orbitus.server`) listens on `127.0.0.1` only. It serves the web UI
(static files of `src/orbitus/web/` under `/`) and a JSON API under
`/api/`. The window is a pywebview window that shows `http://127.0.0.1:<port>/`;
the same page works in an ordinary browser, which is how the UI is tested.

This file is the contract between the backend and the web UI. Change it in the
same commit as the code.

## 1. Conventions

- JSON, UTF-8, both ways. Lengths are in Å. Energies come in Hartree (`*_ha`)
  and eV (`*_ev`, 1 Ha = 27.211386245988 eV). Frequencies are in cm⁻¹.
- eV is the unit shown first to students (as in the lecture scripts).
- Orbital indices are **1-based** (as in the lecture scripts). Atom indices and
  vibrational mode indices in arrays are 0-based; the label of a mode is ν1, ν2, …
  in order of increasing frequency.
- `spin` is **2S = Nα − Nβ** (as in the lecture scripts), not the multiplicity.
- Every `/api/` request carries the header `X-ORBITUS-Token: <token>`. The token is
  generated at start-up and is written into the served `index.html` as
  `<meta name="orbitus-token" content="…">` (the server replaces the placeholder
  `__ORBITUS_TOKEN__`). Without it the answer is 403. The server also rejects a
  `Host` header that is not `127.0.0.1:<port>` or `localhost:<port>`.
- Errors: HTTP 4xx/5xx with
  `{"error": {"code": "bad_spin", "message": "<Japanese, shown to the student as is>", "detail": "<optional, English or traceback>"}}`.
  Messages for students are Japanese and use 「，」「．」 as punctuation.
- All text shown to students that the backend produces (`message`, `note`,
  `warnings`, log lines of type `stage`) is Japanese.

## 2. Objects

### Settings

```json
{"theory": "hf", "xc": "b3lyp", "basis": "sto-3g", "charge": 0, "spin": 0, "method": "auto"}
```

- `theory`: `"hf"` or `"dft"`. `xc` is used only for `"dft"`.
- `method`: `"auto"` (restricted if spin = 0, unrestricted otherwise),
  `"restricted"`, `"unrestricted"`, `"rohf"` (restricted open-shell).
- The backend checks that the number of electrons and `spin` have the same parity.

### Structure

```json
{
  "revision": 3,
  "name": "XYZ_H2O",
  "formula": "H2O",
  "formula_html": "H<sub>2</sub>O",
  "natoms": 3,
  "n_electrons": 10,
  "atoms": [{"el": "O", "x": 0.0, "y": 0.0, "z": 0.0712}],
  "input_atoms": [{"el": "O", "x": 6.30121, "y": 0.0, "z": -0.38499}],
  "point_group": {
    "schoenflies": "C2v",
    "label_html": "C<sub>2v</sub>",
    "order": 4,
    "kind": "table",
    "irreps": ["A1", "A2", "B1", "B2"],
    "tolerance": 0.1,
    "symmetrized": true,
    "max_shift": 1.0e-15,
    "note": ""
  },
  "bonds": [{"i": 0, "j": 1, "length": 0.9584}],
  "angles": [{"i": 1, "j": 0, "k": 2, "angle": 104.45}],
  "suggested_spin": 0,
  "example": null,
  "warnings": []
}
```

- `atoms` is the **working geometry**: centred, rotated into the standard
  orientation of the point group (z = principal axis) and, if `symmetrized`,
  made exactly symmetric. Every calculation and every result (orbital cubes,
  normal modes, trajectories) refers to this frame. `input_atoms` is the file as
  read.
- `point_group.kind`: `"table"` (CrystOD has a character table, irreducible
  representation labels are available), `"linear"` (C∞v / D∞h, labels σ, π, δ
  with g/u), `"atom"` (a single atom, labels s, p, d, f), `"no_table"` (the
  group is recognised but there is no table; no labels), `"c1"`.
  `schoenflies` is `"Cinfv"` / `"Dinfh"` for linear molecules and `"Kh"` for an
  atom; `label_html` is `C<sub>∞v</sub>`, `D<sub>∞h</sub>`, `K<sub>h</sub>`.
- `angles` lists the angles j–i–k… precisely: `i` and `k` are bonded to the
  centre `j`. (In the example above the centre is atom 0, so the entry is
  `{"i": 1, "j": 0, "k": 2}`.)
- `revision` increases every time the working geometry changes.
- `example` (since 0.2.3): the id of the bundled example the structure was
  loaded from, `null` for a file. See section 8.

### Level (one line of an energy level diagram)

```json
{"label": "1t2", "irrep": "t2", "energy_ev": -14.163, "energy_ha": -0.52049,
 "degeneracy": 3, "electrons": 6, "orbitals": [3, 4, 5],
 "is_homo": true, "is_lumo": false}
```

`irrep` is lower case (orbital convention); `""` when there is no label, and
then `label` is `"MO 3–5"` or `"MO 7"`. `orbitals` are 1-based indices within
the spin channel. Orbitals are grouped into one level when their energies agree
within 2×10⁻³ eV and they carry the same label.

### ScfResult

```json
{
  "revision": 3,
  "settings": {"theory": "hf", "xc": "b3lyp", "basis": "sto-3g", "charge": 0, "spin": 0, "method": "auto"},
  "method_label": "RHF",
  "converged": true,
  "e_tot_ha": -74.96306313, "e_tot_ev": -2039.8489,
  "s2": 0.0, "multiplicity": 1.0,
  "nao": 7, "nelec": [5, 5],
  "channels": ["restricted"],
  "orbitals": {"restricted": [{"index": 1, "energy_ha": -20.2516, "energy_ev": -551.074, "occ": 2.0, "irrep": "a1", "label": "1a1"}]},
  "levels": {"restricted": []},
  "homo": {"channel": "restricted", "index": 5, "energy_ev": -10.684, "label": "1b1"},
  "lumo": {"channel": "restricted", "index": 6, "energy_ev": 15.831, "label": "4a1"},
  "gap_ev": 26.515,
  "dipole_debye": [0.0, 0.0, 1.709, 1.709],
  "symmetry_note": "",
  "timing_s": 0.4
}
```

- `channels` is `["restricted"]` for RHF/RKS/ROHF/ROKS (ROHF has `occ` 2, 1, 0)
  and `["alpha", "beta"]` for UHF/UKS; `orbitals` and `levels` have one entry
  per channel.
- `homo` is the highest occupied and `lumo` the lowest empty orbital over
  **all** channels (UHF: α and β together, `channel` says which). `lumo` is
  `null` only when no channel has an empty orbital; `gap_ev` is then `null`.
  Otherwise `gap_ev` = E(LUMO) − E(HOMO), also when it is small or negative
  (UHF: the two orbitals may belong to different channels).
  (H with a minimal basis has no empty α orbital, so its `lumo` is the empty
  β 1s.)
- `symmetry_note` explains in Japanese why labels are missing, if they are.

### VibrationResult

```json
{
  "revision": 3,
  "settings": {},
  "method_label": "RHF",
  "e_tot_ha": -74.9659, "e_tot_ev": -2039.93,
  "linear": false,
  "n_modes": 3,
  "gamma_vib": "2A1 + B2",
  "gamma_vib_html": "2A<sub>1</sub> + B<sub>2</sub>",
  "modes": [
    {"index": 0, "label": "ν1", "freq_cm": 2170.0, "imaginary": false,
     "irrep": "a1", "ir_active": true, "raman_active": true,
     "energy_ev": 0.26905, "reduced_mass_amu": 1.09, "force_const_mdyne_A": 3.02,
     "level": 0,
     "displacements": [[0.0, 0.0, -0.07], [0.0, 0.42, 0.56], [0.0, -0.42, 0.56]]}
  ],
  "levels": [
    {"label": "ν1", "irrep": "a1", "freq_cm": 2170.0, "energy_ev": 0.26905,
     "degeneracy": 1, "modes": [0], "imaginary": false,
     "ir_active": true, "raman_active": true}
  ],
  "zpe_ev": 0.6633, "zpe_kjmol": 64.0,
  "has_imaginary": false,
  "note": "",
  "timing_s": 0.3
}
```

- An imaginary frequency has `imaginary: true` and `freq_cm` **negative**
  (−|ν|). It is left out of `zpe_ev`. `note` then tells the student to relax the
  structure first.
- `energy_ev` is hν̃ (the spacing of the levels Eₙ = (n + ½) hν̃).
- `displacements` is the Cartesian displacement of every atom in the working
  frame (not mass-weighted), normalised so that the largest atomic displacement
  of the mode has length 1.
- `ir_active` / `raman_active` are `null` when the selection rules are not
  available (`point_group.kind` is `no_table`). For `c1` every mode is active.
- `levels` groups degenerate modes; `modes` are 0-based indices into `modes`.
  The label of a level with several modes is e.g. `"ν2, ν3"`.

### OptimizeResult

```json
{
  "converged": true,
  "n_steps": 6,
  "trajectory": [{"step": 0, "energy_ha": -74.9, "energy_ev": -2038.1,
                  "grad_rms": 0.05, "grad_max": 0.08,
                  "coords": [[0.0, 0.0, 0.07], [0.0, 0.76, -0.56], [0.0, -0.76, -0.56]]}],
  "energy_change_ev": -0.349,
  "structure": {},
  "scf": {},
  "saved_xyz": "/Users/…/OrbiTUS/XYZ_H2O/XYZ_H2O-finish.xyz",
  "note": "",
  "timing_s": 2.1
}
```

`structure` is the new Structure (new `revision`) and `scf` the ScfResult at the
final geometry. `grad_rms` / `grad_max` are in Ha/Bohr. `coords` are in Å, in
the frame of the starting structure.

## 3. Endpoints

### `GET /api/meta`

```json
{
  "app": {"name": "OrbiTUS", "version": "0.2.3"},
  "versions": {"python": "3.12.13", "pyscf": "2.15.0", "crystod": "0.5.0", "geometric": "1.1.1"},
  "basis_sets": [{"id": "sto-3g", "label": "STO-3G", "group": "最小基底", "note": "最も小さい基底．計算は速いが精度は低い．"}],
  "functionals": [{"id": "b3lyp", "label": "B3LYP", "note": ""}],
  "methods": [{"id": "auto", "label": "自動 (閉殻は制限，開殻は非制限)"}],
  "defaults": {"settings": {"theory": "hf", "xc": "b3lyp", "basis": "sto-3g", "charge": 0, "spin": 0, "method": "auto"},
               "symmetrize": true, "tolerance": 0.1},
  "examples": [{"id": "H2O", "label": "水", "group": "triatomic", "name_en": "Water", "featured": true,
                "formula": "H2O", "formula_html": "H<sub>2</sub>O", "natoms": 3}],
  "example_groups": [{"id": "diatomic", "label": "二原子分子"}],
  "workspace": "/Users/…/OrbiTUS"
}
```

### `POST /api/structure`

Request, one of

```json
{"text": "<file content>", "filename": "XYZ_H2O.xyz", "symmetrize": true, "tolerance": 0.1}
{"example": "H2O", "symmetrize": true, "tolerance": 0.1}
```

The format is detected from the content and the file name: XYZ (Å; extra
columns are ignored) or SDF / MOL V2000. Answer: `Structure`. Loading a
structure discards all results. 400 with a Japanese message when the file cannot
be read. 409 (`code: "busy"`) while a job is running (cancel it first).

### `GET /api/state`

```json
{"structure": null, "results": {"scf": null, "optimize": null, "vibration": null, "modiagram": null},
 "job": null}
```

`job` is `{"id": "j3", "kind": "optimize", "status": "running"}` when a job
exists that is running or was the last one. Used to restore the page after a
reload.

### `POST /api/estimate`

Request `{"settings": Settings}`. Answer

```json
{"nao": 96, "n_electrons": 42, "ok": true, "message": "",
 "cost": {"scf": "light", "optimize": "medium", "vibration": "heavy"},
 "hint": "基底関数 96 個．振動解析には数分かかる見込みです．"}
```

`ok` is false with a Japanese `message` when the settings cannot be run for
the current structure (parity of electrons and spin, unknown basis for an
element, …). `cost` values: `light`, `medium`, `heavy`.

### `POST /api/jobs`

Request `{"kind": "scf" | "optimize" | "vibration" | "modiagram", "settings": Settings, "options": {}}`.
Answer 202 `{"job_id": "j3"}`. 409 (`code: "busy"`) when another job is running,
400 when the request cannot be run (`code` e.g. `bad_spin`, `needs_molecule`,
`rohf_hessian`).

- `scf`: single point at the working geometry → `ScfResult`.
- `optimize`: geometry optimisation with geomeTRIC → `OptimizeResult`.
  Not available for a single atom. Options: `{"max_steps": 100}`.
- `vibration`: SCF, analytic Hessian, harmonic analysis →
  `{"scf": ScfResult, "vibration": VibrationResult}`. Not for a single atom and
  not for `rohf`.
- `modiagram`: the CrystOD molecular orbital diagram (fragment orbitals →
  molecular orbitals) → `{"html": "<a complete HTML document>", "left": "H2", "right": "O", "note": ""}`.
  Options: `{"left": "H2", "right": "O"}` (chemical formulas of the two
  fragments; both empty = let CrystOD choose central atom | ligands).
  Restricted calculations only.

### `GET /api/jobs/{id}?since=N`

```json
{"id": "j3", "kind": "optimize", "status": "running",
 "events": [], "next": 12, "elapsed_s": 3.2, "result": null, "error": null}
```

- `status`: `running`, `done`, `error`, `cancelled`.
- `events`: the events with `seq >= N`; `next` is the value to pass as `since`
  next time. The UI polls every 300–500 ms.
- `result` is set when `status` is `done`; `error` (`{"code", "message", "detail"}`)
  when it is `error`.

Events (`{"seq": 4, "t": 1.23, "type": …}`):

| type | fields | meaning |
|---|---|---|
| `stage` | `text` | a new phase, Japanese, e.g. `"SCF 計算中…"` |
| `log` | `text` | a line for the log tab |
| `scf_iter` | `cycle`, `e_tot_ha` | one SCF cycle |
| `geom_step` | the fields of one `trajectory` entry | one optimisation step |
| `progress` | `fraction` (0–1), `text` | coarse progress of a long phase |

### `POST /api/jobs/{id}/cancel`

Stops the job (the worker process is terminated). Answer `{"status": "cancelled"}`.
Results obtained before are kept.

### `GET /api/orbital?channel=restricted&index=5&points=60`

The orbital of the current ScfResult on a grid, as a Gaussian cube file
(`text/plain`), at most `points` points along the longest edge (cubic voxels;
default 60, allowed 30–120). The box depends on the orbital: at least the atoms
± 3.0 Bohr, widened until |ψ| on every wall is below 0.005 (the smallest
isovalue of the viewer), at most the atoms ± 20 Bohr; a very diffuse orbital
can still be cut at the 20 Bohr limit at low isovalues. A larger box means
larger voxels for the same `points`. 404 when
there is no ScfResult for the current structure revision.

### `POST /api/export`

Writes a file into the workspace folder of the molecule and answers
`{"path": "/Users/…/OrbiTUS/XYZ_H2O/MO_005_HOMO.cube"}`.

```json
{"what": "structure_xyz"}
{"what": "orbital_cube", "channel": "restricted", "index": 5, "points": 80}
{"what": "vibration_xyz", "mode": 0, "frames": 32, "amplitude": 0.25}
{"what": "modiagram_html"}
{"what": "results_json"}
```

### `POST /api/workspace/open`

Opens the workspace folder of the current molecule (or the workspace root) in
Finder / Explorer. Answer `{"path": "…"}`.

### `GET /api/examples/{id}`

The XYZ text of a bundled example (`text/plain`).

## 4. Backend notes (added with the first backend, 2026-12-06)

Additional fields (the UI may ignore them):

- `meta.platform` (`"darwin"`, `"win32"`, …); `meta.examples[]` also has `formula`, `natoms`;
  `meta.functionals[]` has `available` (false for ωB97X-D, which the PySCF 2.15 wheel cannot run;
  a job with it gets 400 `bad_xc`).
- `estimate`: `code` (when `ok` is false), `seconds` (`{"scf", "optimize", "vibration"}`,
  rough wall times on a student laptop), `method_label`.
- `ScfResult`: `homo` / `lumo` also carry `energy_ha`; `note` (Japanese) exists
  only when the SCF did not converge.
- `VibrationResult`: `gamma_vib_counts` (`[["A1", 2], ["B2", 1]]`), `hessian_timing_s`, `revision`.
  Linear molecules use the mode irreps `σg+`, `σu+`, `πg`, `πu` (D∞h) and `σ+`, `π` (C∞v);
  `gamma_vib` is then e.g. `"Σg+ + Σu+ + Πu"`.
- `OptimizeResult`: `revision`; every trajectory entry (and `geom_step` event) also has `grad_norm`.
- `modiagram` result: `schoenflies`, `homo`, `lumo` (`{"label", "energy_ev"}` from CrystOD), `revision`.
- `GET /api/orbital` sends the header `X-Cube-Shape: nx,ny,nz`.

Error codes besides those named above: `no_structure`, `bad_file`, `bad_json`,
`bad_settings`, `bad_charge`, `bad_basis`, `bad_xc`, `bad_tolerance`, `bad_options`,
`bad_kind`, `bad_fragment`, `needs_restricted` (modiagram with method
`unrestricted`), `no_result` (export of a result that does not exist), `no_job`,
`no_example`, `too_large`, `internal`; job errors: `calc_failed`, `opt_failed`,
`modiagram_failed`, `worker_died`, `apply_failed`.

Files written by `/api/export` (in `<workspace>/<name>/`): `<name>-structure.xyz`,
`MO_005_HOMO.cube` / `MO_006_LUMO.cube` / `MO_003_1b2.cube` (UHF: `MO_alpha_005_HOMO.cube`),
`VIB_01_2170cm-1.xyz` (multi-frame XYZ, imaginary: `VIB_01_512icm-1.xyz`),
`<name>-MO_diagram.html`, `<name>-results.json` (without the diagram HTML).
An optimisation saves `<name>-finish.xyz` there by itself.

Default fragments of the MO diagram (both `left` and `right` empty): the
heaviest element that occurs once is the right fragment and the rest the left
one (H2O → H2 | O, NH3 → H3 | N, CO2 → O2 | C); otherwise, with two elements,
one element each (C6H6 → H6 | C6); otherwise a homonuclear molecule is cut in
half (N2 → N | N); otherwise 400 `bad_fragment` asks for the fragments.

Revisions: a new structure revision (loading a structure, or an optimisation)
discards the `scf`, `vibration` and `modiagram` results that belong to an older
revision; after `optimize`, `results.scf` is the SCF at the optimised geometry
and `results.optimize` the optimisation itself.

Label alphabet (input for the UI's typography; all lower case for orbitals and
modes, `irrep` without the leading number, `label` with it):

- `kind: "table"`: CrystOD's irreps in lower case: `a1`, `b2`, `e`, `t2`, `a1g`, `e1u`,
  `b3u`, `a1'`, `e''`, `ag`, `a`, … (digits and `g`/`u` after the letter belong in a
  subscript; `'` and `''` are primes). Mode `irrep` uses the same names. `gamma_vib`
  uses the upper-case names (`2A1 + B2`).
- `kind: "linear"`: orbitals `σ`, `π`, `δ`, `φ`, followed by `g` or `u` for D∞h
  (`3σg`, `1πu`); modes `σg+`, `σu+`, `πg`, `πu` (D∞h) and `σ+`, `π` (C∞v), the `+`
  being a superscript; `gamma_vib` e.g. `Σg+ + Σu+ + Πu`.
- `kind: "atom"`: orbitals `s`, `p`, `d`, `f` (`irrep`) with the principal quantum
  number counted from l + 1 (`label`: `1s`, `2s`, `2p`, `3d`, `4f`).
- `kind: "c1"`: `a` (`1a`, `2a`, …). `kind: "no_table"`: empty.
- An orbital or mode whose irrep cannot be decided clearly has `irrep: ""`.

Text files: XYZ and cube files are written as UTF-8 with pure ASCII comment
lines (`σg` → `sigmag`, `ν1` → `nu1`); the orbital endpoint answers
`text/plain; charset=utf-8`. Workspace folder names keep non-ASCII file names
(`水.xyz` → `<workspace>/水/`).

Shutdown: closing the window or stopping the server terminates a running
worker process; the server can be restarted on the same port at once (macOS,
Linux).

## 5. Self-test

`python -m orbitus --self-test DIR [--self-test-timeout 240] [--no-window]`
runs a scripted scenario of the page in the real window (WKWebView / WebView2)
without a human.

- The workspace is `DIR/workspace` (never `~/OrbiTUS`); DIR is created if
  needed. Since 0.2.2 this comes from the settings file `DIR/settings.json`
  (written at start, pointing at `DIR/workspace`) instead of an override:
  `--workspace`, `--settings` and `$ORBITUS_WORKSPACE` are ignored, and the
  user's settings file is never read or written (section 7). The page is opened at `/?selftest=1`. With `--no-window` the URL with
  `?selftest=1` is printed and the process waits for the report, so the scenario
  can also run in an ordinary browser.
- `POST /api/selftest/report` (token required; 404 `not_found` when the app was
  not started with `--self-test`). Body:
  `{"ok": true, "user_agent": "…", "steps": [{"name": "load_h2o", "ok": true, "detail": "…", "seconds": 0.4}], "errors": ["…"], "images": {"orbital_homo": "data:image/png;base64,…"}}`.
  `ok` must be a boolean. Image names must match `[A-Za-z0-9_-]{1,40}`; values are
  base64 PNG, with or without the `data:image/png;base64,` prefix; the body is
  capped at 20 MB. Anything else: 400 `bad_report`, nothing written. Only the
  first valid report is accepted. Answer `{"written": [paths]}`.
- Written: `DIR/report.json` (the body without `images`, plus `received_at`, `app`,
  `versions` as in `/api/meta`, `platform` = `sys.platform`, `frozen`, and
  `images` = the list of image names) and `DIR/<name>.png` per image.
  `DIR/server.log` (UTF-8) collects the job stage lines, job errors and the
  tracebacks of 500 answers.
- After the report the app stops any job, closes the window, stops the server and
  exits with 0 (`ok` true) or 1 (`ok` false). Without a report within the timeout
  it writes `{"ok": false, "errors": ["timeout"], …}` and exits with 2; the same
  code (with another error text) when the window cannot be opened or is closed by
  hand before the report.

## 6. Version 0.2: correlation methods, density of states, bond-length scan

These features existed in pyscf-cli and the lecture scripts (`--theory mp2/ccsd/ccsd_t`,
`calc_pyscf_dos.py`, `--pes`). Everything in sections 1–5 stays valid.

### 6.1 Correlation methods (MP2, CCSD, CCSD(T))

- `Settings.theory` is now one of `"hf"`, `"dft"`, `"mp2"`, `"ccsd"`, `"ccsd_t"`.
  For the last three the reference is Hartree–Fock with `method` as before
  (`auto`: RHF if spin = 0, else UHF). All electrons are correlated (no frozen
  core), as in the lecture scripts.
- `GET /api/meta` has `theories`:
  `[{"id": "hf", "label": "HF", "group": "平均場", "note": "…"}, {"id": "ccsd_t", "label": "CCSD(T)", "group": "電子相関", "note": "…"}]`.
- `ScfResult` gains two fields (for every theory):
  - `theory_label`: `"HF"`, the functional label (`"B3LYP"`), `"MP2"`, `"CCSD"`, `"CCSD(T)"`.
  - `correlation`: `null` for `hf` / `dft`, otherwise

    ```json
    {"method": "ccsd_t", "label": "CCSD(T)",
     "e_ref_ha": -74.9630, "e_ref_ev": -2039.8478,
     "e_corr_ha": -0.0495, "e_corr_ev": -1.3470,
     "e_t_ha": -0.0001, "e_t_ev": -0.0027,
     "converged": true, "timing_s": 0.4}
    ```

    `e_corr_*` is the whole correlation energy (for `ccsd_t` including the
    triples; `e_t_*` is the (T) part alone and is `null` for `mp2` / `ccsd`).
    `converged` refers to the coupled-cluster iterations (always true for MP2).
- With a correlation method, `e_tot_ha` / `e_tot_ev` of the `ScfResult` are the
  **total energy of the chosen theory** (`e_ref` + `e_corr`). `method_label`
  stays the label of the reference (`"RHF"`, `"UHF"`). `orbitals`, `levels`,
  `homo`, `lumo`, the orbital cubes and the density of states are those of the
  Hartree–Fock reference. `converged` is true only if the reference SCF and the
  correlation calculation both converged.
- Job events: `stage` lines for the correlation step; optionally
  `cc_iter` `{"cycle": 3, "e_corr_ha": -0.0491}` per coupled-cluster iteration.
- Jobs with a correlation method:
  - `scf`: reference SCF, then the correlation energy.
  - `optimize`: the geometry is optimised on the **reference (HF) surface**, as
    in the lecture script `calc_pyscf_relax.py`; the trajectory energies are HF
    energies; the final `scf` result carries the correlation energy at the final
    geometry; `OptimizeResult.note` says so in Japanese.
  - `vibration`: 400 `posthf_hessian` (vibrations are available for HF and DFT).
  - `modiagram`: allowed; CrystOD draws the Hartree–Fock orbitals; `note` says so.
  - `scan`: allowed; every point is a reference SCF plus the correlation energy.
- `POST /api/estimate`: `cost` and `seconds` take the correlation step into
  account and gain the key `scan` (cost of one scan with the given number of
  points). The request may carry `"scan": {"n_points": 21}` (default 21).

### 6.2 Density of states

`GET /api/dos?projection=lowdin` (or `mulliken`): the data from which the page
draws the density of states (DOS) of the current `ScfResult`. 404 `no_result`
when there is none for the current structure revision.

```json
{
  "revision": 3,
  "projection": "lowdin",
  "channels": ["restricted"],
  "states_per_orbital": 2,
  "orbitals": {"restricted": {"energy_ev": [-551.07, -34.22], "occ": [2.0, 2.0]}},
  "groups": [{"key": "O:s", "element": "O", "l": "s", "color": "#fe0300"},
             {"key": "O:p", "element": "O", "l": "p", "color": "#fe0300"},
             {"key": "H:s", "element": "H", "l": "s", "color": "#ffcccc"}],
  "weights": {"restricted": [[0.99, 0.80], [0.00, 0.05], [0.01, 0.15]]},
  "pairs": [{"key": "O-H", "a": "O", "b": "H"}, {"key": "H-H", "a": "H", "b": "H"}],
  "coop": {"restricted": {"O-H": [0.00, 0.21], "H-H": [0.00, 0.02]}},
  "cohp": {"restricted": {"O-H": [0.00, -5.10], "H-H": [0.00, -0.30]}},
  "icoop": {"restricted": {"O-H": 0.52, "H-H": -0.01}},
  "icohp": {"restricted": {"O-H": -20.1, "H-H": 0.2}},
  "homo_ev": -10.684, "lumo_ev": 15.831,
  "defaults": {"sigma_ev": 0.3, "points": 2000, "align": "absolute"}
}
```

- `weights[channel][g][i]` is the weight of group `g` (element × angular
  momentum) in orbital `i` (0-based position = orbital index − 1). For every
  orbital the weights add up to 1. `color` is the VESTA colour of the element.
- The page computes, with the normalised Gaussian
  g(E) = exp(−E² / 2σ²) / (σ √(2π)) and n = `states_per_orbital` (2 for one set
  of orbitals, 1 per channel for UHF/UKS):
  - DOS(E) = n Σᵢ g(E − εᵢ) in states/eV; partial DOS of a group: n Σᵢ wᵢ g(E − εᵢ);
  - COOP(E) = n Σᵢ `coop[pair][i]` g(E − εᵢ) and COHP(E) likewise with `cohp`
    (eV); the page plots −COHP, so that bonding is positive in both.
  UHF/UKS: the β channel is drawn downwards (negative).
- `coop[pair][i]` is the Mulliken overlap population of orbital `i` between the
  atoms of element `a` and the atoms of element `b`, per state:
  COOP_i = Σ_{μ,ν} C_μi S_μν C_νi over μ on an atom of `a` and ν on a
  *different* atom of `b` **and** μ on `b`, ν on `a` (both orders; for `a` = `b`:
  all ordered pairs of different atoms of that element). `cohp[pair][i]` is the
  same sum with the Fock matrix F of the converged SCF instead of S, in eV.
  Bonding: COOP > 0, COHP < 0. Sum rules, per orbital: on-site + all pair COOP
  = 1; on-site + all pair COHP = εᵢ. Relation to the lecture script
  `calc_pyscf_dos.py` (and pyscf-cli `dos.py`): their pair population sums one
  order only and uses the core Hamiltonian, so our COOP is exactly **twice**
  theirs, and our COHP uses **F instead of h_core** (as LOBSTER-type COHP).
  The Löwdin / Mulliken group weights are identical to the lecture script.
  `icoop` / `icohp` are the sums over the occupied orbitals weighted with the
  occupations. A pair appears only when the molecule has two different atoms
  for it.
- `energy_ev` are absolute orbital energies; "align to the HOMO" is done by the
  page (E − `homo_ev`).

Exports (`POST /api/export`):

```json
{"what": "dos_csv", "projection": "lowdin", "sigma_ev": 0.3, "points": 2000,
 "align": "absolute", "e_min": null, "e_max": null, "pair": "O-H"}
{"what": "figure_png", "name": "DOS", "data": "data:image/png;base64,…"}
```

- `dos_csv` writes `DOS_<name>.csv`: `energy_eV`, `total` (UHF: `total_alpha`,
  `total_beta`), one column per group key (UHF: `<key>_alpha`, `<key>_beta`; β
  negative, as drawn), and `COOP_<pair>` / `COHP_<pair>` when `pair` is given.
  For UHF/UKS the pair columns are `COOP_<pair>_alpha`, `COOP_<pair>_beta`
  (physical sign, bonding positive, **not** flipped) and their sum
  `COOP_<pair>`, which is the curve the page draws; likewise `COHP_<pair>_alpha`,
  `COHP_<pair>_beta`, `COHP_<pair>` (COHP itself; the page plots −COHP). `e_min` / `e_max` `null` = lowest orbital − pad to highest
  orbital + pad with pad = max(3 eV, 6σ), as in the lecture script. The numbers
  must equal what the page draws.
- `figure_png` saves any figure the page rendered: `<name>-<figure name>.png`.
  The figure name must match `[A-Za-z0-9_-]{1,40}`; the body is capped at 20 MB.

### 6.3 Bond-length scan

For a molecule with exactly two atoms (otherwise 400 `needs_diatomic`).

`POST /api/jobs` with `{"kind": "scan", "settings": Settings, "options": {"r_min": 0.5, "r_max": 2.5, "n_points": 21}}`:
`n_points` single-point calculations at equally spaced bond lengths (Å,
`0.2 ≤ r_min < r_max ≤ 10`, `3 ≤ n_points ≤ 101`; otherwise 400 `bad_options`),
from the shortest to the longest. The structure is not changed.

Event per finished point: `scan_point`
`{"index": 3, "r": 0.8, "e_tot_ha": -1.1108, "e_tot_ev": -30.2264, "converged": true}`.

Result (`ScanResult`):

```json
{
  "id": "s1",
  "label": "HF / STO-3G，2S = 0",
  "settings": {}, "method_label": "RHF", "theory_label": "HF",
  "atoms": ["H", "H"],
  "points": [{"index": 0, "r": 0.5, "e_tot_ha": -1.0429, "e_tot_ev": -28.378, "converged": true}],
  "minimum": {"index": 2, "r": 0.7, "e_tot_ha": -1.1173, "e_tot_ev": -30.403},
  "fit": {"ok": true, "r_e": 0.7122, "e_min_ha": -1.1175, "e_min_ev": -30.409,
          "k_ev_per_A2": 57.9, "freq_cm": 5480.0, "points_used": 5, "note": ""},
  "r_current": 0.74,
  "timing_s": 3.2
}
```

- `e_tot_*` is the total energy of the chosen theory at that bond length.
  A point whose calculation did not converge has `converged: false` (it is kept
  and drawn hollow) and is not used for `minimum` and `fit`.
- `fit`: a polynomial through the points around the lowest point gives the
  equilibrium bond length `r_e`, the energy there, the force constant
  k = d²E/dR² and from it the harmonic wavenumber ν̃ = √(k/μ) / 2πc (μ: reduced
  mass with the same atomic masses as the vibrational analysis). `ok` is false
  with a Japanese `note` when the lowest point is at an end of the range or
  there are too few converged points around it. `note` also reminds the student
  that this is an estimate and that ③ gives the proper value.
- `r_current` is the bond length of the working geometry.
- `GET /api/state`: `results.scans` is the list of ScanResults of the current
  molecule, oldest first, at most 8 (a ninth drops the oldest). Loading a
  structure (`POST /api/structure`) clears it; an optimisation does not.
- `POST /api/scans/clear` with `{}` removes all scans, with `{"id": "s1"}` one.
  Answer `{"scans": [remaining ScanResults]}`.
- Export `{"what": "scan_csv"}` writes `<name>-scan.csv` with one line per
  point: `series`, `label`, `r_A`, `E_Ha`, `E_eV`, `converged`.

### 6.4 Self-test

The scenario of section 5 gains the steps `mp2_h2o`, `dos_h2o` and `scan_h2`
(and the images `dos_h2o`, `scan_h2`).

### 6.5 Backend notes for version 0.2 (added with the backend, 2026-12-07)

Clarifications of 6.1–6.3 (the contract text above was not changed):

- COOP / COHP: definition, sum rules and relation to the lecture script are in 6.2.
- `pairs` lists the hetero pairs first (in order of first appearance of the
  elements), then the homo pairs: H2O → `O-H`, `H-H`.
- `dos_csv` column order: totals, groups (same order as `groups`, α before β),
  then COOP (UHF: `_alpha`, `_beta`, sum), then COHP likewise. With
  `align: "homo"`, `e_min` / `e_max` and `energy_eV` are relative to the HOMO.
  Accepted: 0.005 ≤ `sigma_ev` ≤ 10, 50 ≤ `points` ≤ 20000, `align` ∈
  {`absolute`, `homo`}; otherwise 400 `bad_options` (also for an unknown `pair`).
- `figure_png`: `data` is a `data:image/png;base64,` URL or bare base64; a
  bad name, bad base64 or a non-PNG body gives 400 `bad_options`.
- `correlation` also has `reference` (`"RHF"`, `"UHF"`, `"ROHF"`). ROHF
  reference: MP2 is PySCF's semi-canonical ROMP2; CCSD / CCSD(T) run as UCCSD
  (and its (T)) on the semi-canonical ROHF orbitals. `cc_iter.e_corr_ha` is the
  energy of the new amplitudes of that iteration (before the DIIS step).
- Scan: every point starts from PySCF's default initial guess, as pyscf-cli
  `energy --pes` (each point equals a single point at that bond length; a
  point on another SCF solution cannot drag its neighbours along). The atoms
  move along the bond axis of the working geometry around its midpoint.
  `scf_iter` events are not sent during a scan (only `stage`, `log`,
  `progress`, `scan_point`). `ScanResult` also has `reduced_mass_amu` and
  `revision`; `label` gains `，電荷 +1` for charged molecules and the method
  (`，ROHF`) when it is not `auto`. Fit: the (up to) five converged points
  nearest to the lowest one (two on each side when possible) are interpolated
  with a polynomial of degree n − 1 (quartic for five points); r_e is the root
  of dE/dr between the neighbours of the lowest point. Masses: PySCF's
  isotope-averaged masses, as `harmonic_analysis`.
- `POST /api/scans/clear` with an unknown `id`: 404 `no_result`. `scan_csv`
  with no scans: 404 `no_result`. The `series` column is the scan `id`.
- `estimate`: also `theory_label`; for a correlation method `seconds.vibration`
  is still the HF estimate (the job itself is refused with `posthf_hessian`).
  `hint` is one short sentence: the number of basis functions and a
  qualitative word for the heaviest relevant step (atom: エネルギー準位の計算;
  correlation method: 構造緩和; otherwise 振動解析), e.g.
  `基底関数 7 個．振動解析はすぐに終わります．`; the times are only in `seconds`.
- Student-facing texts use the lecture terms: 構造緩和, 結合長の走査, 振動解析,
  エネルギー準位, 状態密度; the fit note points to ② 構造緩和 and ③ 振動解析.
- `OptimizeResult` with a correlation method: `energy_change_ev` compares
  reference energies (first trajectory point with `correlation.e_ref_ev`), since
  the trajectory is on the HF surface.
- New error codes: `needs_diatomic`, `posthf_hessian`.

## 7. Version 0.2.2: results folder chosen in the app

The student can choose the folder that receives the results in the 「設定」
dialog of the header. The choice is saved and used again after a restart.

### 7.1 Which folder is used

1. `--workspace PATH` or `$ORBITUS_WORKSPACE`: an override for this run. The
   setting is then **locked** (cannot be changed from the page).
2. The folder saved in the settings file. If it cannot be used at start
   (cannot be created or is not writable: a removed USB stick, a deleted network
   share), the default is used for this run, the settings file stays as it is,
   and `warning` (below) says so; the page shows it once as a toast and a log line.
3. The default `~/OrbiTUS` (`%USERPROFILE%\OrbiTUS` on Windows).

The chosen folder itself is the root: molecule folders are created directly
inside it (`<folder>/<name>/`). `meta.workspace` is always the folder in use.

### 7.2 Settings file

UTF-8 JSON, `{"version": 1, "workspace": "/Users/…/結果"}` (`ensure_ascii=False`),
written atomically (temporary file `.settings-*.tmp` in the same folder, then
`os.replace`). A missing or unreadable file means "no settings".

| | location |
|---|---|
| `--settings FILE` or `$ORBITUS_SETTINGS` | that file (tests, self-test) |
| macOS | `~/Library/Application Support/OrbiTUS/settings.json` |
| Windows | `%LOCALAPPDATA%\OrbiTUS\settings.json` (the uninstaller removes it; an upgrade install keeps it) |
| others | `$XDG_CONFIG_HOME/orbitus/settings.json` (default `~/.config`) |

`python -m orbitus --settings FILE` sets `$ORBITUS_SETTINGS` for the run (like
`--workspace` sets `$ORBITUS_WORKSPACE`).

### 7.3 `GET /api/settings`

```json
{
  "workspace": "/Users/…/OrbiTUS",
  "default": "/Users/…/OrbiTUS",
  "is_default": true,
  "locked": false,
  "source": "default",
  "settings_file": "/Users/…/Library/Application Support/OrbiTUS/settings.json",
  "can_pick": true,
  "warning": null
}
```

- `source`: `"override"` (7.1 step 1), `"settings"` or `"default"`.
- `can_pick`: a native folder dialog is available (the page runs in the
  pywebview window); false with `--no-window` and `--browser`.
- `warning`: the Japanese start-up message when the saved folder could not be
  used, e.g. `保存先 /Volumes/USB/結果 が使えないため，既定の /Users/…/OrbiTUS に保存します．フォルダ /Volumes/USB/結果 を作れません（…）．`;
  null otherwise (and after a successful change).

### 7.4 `POST /api/settings/workspace`

```json
{"path": "/Users/…/Documents/計算 結果"}
{"reset": true}
```

Validates the folder, switches to it at once for everything written afterwards,
saves it in the settings file and answers like `GET /api/settings`. `reset`
switches to the default folder and removes `workspace` from the file. Files
already written stay where they are; nothing is moved or deleted.

Validation: surrounding whitespace and double quotes are removed, `~` is
expanded, the path must be absolute (on Windows with a drive or a UNC share),
an existing non-folder is refused, the folder is created (`makedirs`) and a
temporary file is created and removed in it. On any failure nothing changes.

| status | `code` | when |
|---|---|---|
| 400 | `bad_path` | no `path` string, empty, relative |
| 400 | `not_a_folder` | the path is an existing file |
| 400 | `cannot_create` | the folder cannot be created |
| 400 | `not_writable` | a file cannot be created in it |
| 409 | `busy` | a job is running |
| 409 | `locked` | an override is in force (7.1 step 1) |
| 500 | `settings_not_saved` | the settings file cannot be written (the folder in use does not change) |

### 7.5 `POST /api/settings/workspace/pick`

Body `{}`. Opens the native folder dialog of the window (pywebview
`create_file_dialog(FileDialog.FOLDER)`), starting in the current folder, waits
until it is closed and answers `{"path": "<chosen folder>"}` or `{"path": null}`
(cancelled). It only picks: the page puts the path into the text field and the
student applies it with 7.4. The server keeps answering other requests while the
dialog is open.

| status | `code` | when |
|---|---|---|
| 409 | `no_dialog` | no window (`--no-window`, `--browser`) |
| 409 | `dialog_open` | a dialog of this route is already open |
| 500 | `dialog_failed` | the dialog raised an exception (`detail` has it) |

### 7.6 Self-test

The scenario of section 5 gains the step `settings_workspace` (15 steps in all):
it reads `GET /api/settings`, changes the folder in the 「設定」 dialog to
`DIR/結果 フォルダ（テスト）` (a space and Japanese characters), checks
`GET /api/settings`, `meta.workspace` and that `structure_xyz` is saved inside
it, and changes back to `DIR/workspace` through 7.4.

## 8. Version 0.2.3: 137 sample molecules and the sample picker

### 8.1 Data

`src/orbitus/data/examples/<id>.xyz`, 137 files (125 molecules, 12 atoms),
listed in `engine/options.py` (`EXAMPLES`, `EXAMPLE_GROUPS`). The 31 examples
of 0.2.2 keep their ids, files and geometries. Line 2 of every new file says
where the structure comes from: a PubChem 3D conformer with its CID
(symmetrised to its point group, some re-optimised at HF/def2-SVP), an
idealised geometry, an experimental equilibrium bond length (the new
diatomics) or a hand-built geometry (BeH2, XeF2, BH3, B2H6). Ids are unique
also case-insensitively (Windows file names). PySCF 2.15's STO-3G has no Xe:
XeF2 and XeF4 need another basis (`bad_basis` with STO-3G).

### 8.2 `meta`

- `meta.examples[]` (display order: group by group): `id`, `label`
  (Japanese), `group`, `name_en`, `featured` (shown on the start screen),
  `formula`, `formula_html`, `natoms`.
- `meta.example_groups[]`: `{id, label}` in display order: `diatomic`
  二原子分子, `triatomic` 三原子分子, `hydride` 水素化物, `halide`
  ハロゲン化物と超原子価分子, `oxide` 酸化物・オキソ酸・単体, `hydrocarbon`
  炭化水素, `aromatic` 芳香族と複素環, `functional` 官能基をもつ有機分子,
  `bio` 生体に関わる分子, `atom` 原子.

### 8.3 Loading an example

`POST /api/structure {"example": id}` as before. Two values may come from the
table instead of the generic rules:

- `formula` / `formula_html`: an explicit conventional formula where Hill
  order would look odd (`H2SO4` instead of `H2O4S`, `SO2`, `NaCl`, `XeF4`, …).
- `suggested_spin`: an explicit 2S for triplet ground states (O2, B2, S2: 2).
  Otherwise the old rule (atoms by Hund's rules, O2 → 2, else the parity of
  the electron count); radicals such as NO, NO2 and OH come out as 1.

Both stay with the structure after an optimisation. `Structure.example` is the
id; the page reloads such a structure by its id when the symmetry options
change, so the formula and spin are kept.

### 8.4 Page

「サンプル分子 ▾」 opens a panel (`#samples-menu`) with a search field
(`#sample-search`) and the groups as headed sections with counts; every entry
is a `button.sp-item[data-id]`. The search matches the Japanese label, the
formula, `name_en` and the id (case-insensitive, NFKC, hiragana = katakana; all
words must match). Enter loads the first hit, Escape or a click outside closes
the panel, and 「該当する分子がありません．」 appears when nothing matches. The
button stays disabled while a job runs. The start screen shows the `featured`
examples and 「すべてのサンプル分子 (137 種類) を見る」, which opens the same
panel.

### 8.5 Self-test

Still 15 steps. `load_h2o` now opens the picker and clicks the entries like a
student; benzene is found by typing 「ベンゼン」 and pressing Enter.

### 8.6 Point-group detection

`engine/symmetry.EIGEN_TOLERANCES` gains a last value 1e-4 (now 0.01, 0.03,
0.1, 1e-4). Molecules whose two moments of inertia are nearly equal by accident
(cyclopentadiene) were treated as symmetric tops and came out as Cs; they now
get their full group (C2v). The new value comes last and only wins when it finds
more operations, so all other bundled samples keep their groups (pinned for all
137 in `tests/test_examples.py`).
