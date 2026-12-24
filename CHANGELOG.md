# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- CIF TLS 1.2 fallback now attaches its verified SSL context to the HTTPS handler;
  numeric COD IDs obey the same host allowlist as URLs, and per-call download
  caps cannot exceed the configured server limit.
- CIF download and output-directory failures return structured tool errors.
- Explicit failure flags and malformed result envelopes can no longer be reported
  as successful jobs merely because the launcher exited zero; launcher diagnostics
  are also checked even when the output file does not contain the failure marker.
- Added offline regression tests for these cases.

## [0.4.6] - 2026-12-18

### Added
- `MATERIAL_STUDIO_KEEP_JOBS` (default `0`, keep everything): keep only the newest N
  folders in `<workspace>\.material-studio-mcp\jobs` and delete the older ones after
  each run. Takes 187 probe jobs (7.8 MB) off a long-lived workspace.
- A test cross-checks every setting name the generators emit against the
  `*.Scripting.xml` files shipped with the installed Materials Studio (skipped when
  MS is absent). That is the check that would have caught `MaxIterations` and
  `CutoffEnergy`.

### Fixed
- `MATERIAL_STUDIO_RUNNER_ARGS` kept the quotes in a quoted token (`shlex(..., posix=False)`),
  so a path with spaces reached argv wrapped in literal quotes.
- `material_studio_get_status` walked the install roots twice for the same candidate list.
- `material_studio_reflex_xrd` accepted `two_theta_min >= two_theta_max`.
- `material_studio_build_surface_slab` accepted the all-zero Miller index `(0, 0, 0)`.

## [0.4.5] - 2026-12-18

### Fixed
- **Exporting into a folder that does not exist yet** failed with
  "Destination folder for output does not exist". `execute()` now creates the parent
  folder of every `output_file` before launching (all tools that export a file).
- **A failed job reported the wrong message.** The HTML log often only says
  "Couldn't parse the script, possibly due to a syntax error" while `script.pl.out`
  carries the real reason ("Unable to import document ... the file does not exist").
  The reply's `error` now prefers `script.pl.out`.

### Verified on Materials Studio 20.1
- forcite_dynamics (water, Coarse, task defaults) completes
- material_studio_build_tnt (dedicated tool, 21 atoms)
- build_molecule into a not-yet-existing sub-folder

## [0.4.4] - 2026-12-18

Setting names checked against the scripting definitions shipped with Materials Studio
20.1 (`share/Components/Scripting/*.Scripting.xml`) and confirmed by real runs.

### Fixed
- **DMol3 `max_iterations` was passed as `"MaxIterations"`**, which MS rejects with
  "None of the tasks support the 'MaxIterations' setting" - every DMol3 call with the
  default 50 iterations failed. The GeometryOptimization step cap is `"Iterations"`.
- **CASTEP cutoff used `CutoffEnergy`**; MS calls it `EnergyCutoff`.
- **CASTEP `task="GeometryOptimization"`** was rejected: the Task value is
  "Geometry Optimization", so the generated script now calls
  `Modules->CASTEP->GeometryOptimization->Run(...)` directly.
- **CASTEP `task="BandStructure"`** is not a CASTEP task. It now runs the Properties
  task (`Task => "Properties"`, `CalculateBandStructure => "Dispersion"`) through the
  Energy object, which is how MS 20.1 exposes it.

### Verified on Materials Studio 20.1
- dmol3_optimize (water, Coarse, 3 iterations): returns total energy, converged false
- castep_calculate Energy with cutoff_energy_ev=250: total energy -31877.61 eV
- castep_calculate BandStructure: completes
- castep_calculate GeometryOptimization on a P1 Si cell: completes

## [0.4.3] - 2026-12-18

### Fixed
- **Molecule templates had unphysical geometry.** `ethanol` was a linear C-C-O
  (180 deg) with a 1.25 A C-C bond; `tnt` placed its nitro oxygens 60 deg from the
  C-N bond and left a 0.92 A H...O contact. Both are rebuilt from tetrahedral
  internal coordinates, and a test now checks bond lengths, angles and non-bonded
  clashes for all five templates.
- The six simulation tools (`forcite_optimize`, `forcite_dynamics`,
  `castep_calculate`, `castep_energy_script`, `reflex_xrd`, `dmol3_optimize`) never
  resolved relative paths against the workspace, so `input_file="water.xsd"` was
  looked up inside the job directory. They now go through the schema models that
  already existed for them.
- `material_studio_run_script` accepted `args` and documented them as "passed after
  --", but dropped them before launching. `execute()` forwards them now.
- `working_dir` resolved against the process cwd instead of the workspace.
- `material_studio_fetch_cif(output_dir="cif")` wrote relative to the process cwd.
- `material_studio_search_builtin(category="..")` could walk outside the structure
  library.
- `material_studio_build_molecule` now rejects duplicate atom ids and bonds that
  point at unknown ids instead of emitting Perl that fails inside Materials Studio.
- A `working_dir` that points at a file returns `ok: false` instead of an MCP error.

### Verified on Materials Studio 20.1
- build_molecule (water, ethanol, TNT), build_crystal (Si, Fd-3m), build_supercell,
  list_atoms, structure_summary, import_export, forcite_optimize, reflex_xrd,
  run_script with args, fetch_cif (COD 1010364), search_builtin, load_builtin.

## [0.4.2] - 2026-12-15

Measured against a real Materials Studio 20.1 install, which exposed a failure mode
the test suite could not see: a job that never runs reports success.

### Fixed
- **A job that never ran is no longer reported as `ok: true`.** A non-ASCII path makes
  `RunMatScript.bat` exit 0 without writing a log or an envelope; the runner used to
  return `ok: true` with `parsed_json: null`. `JobResult.ran` now records whether
  Materials Studio produced any evidence, and `ok` requires it.
- **Non-ASCII paths are refused before launch** with the offending line and character,
  instead of launching a job that silently produces nothing. Applies to paths, document
  names and comments in a hand-written script.
- `output_file` in a reply collided with the tool's own `output` field: it reported the
  wrapper's `.pl.out` instead of the file the tool produced. Renamed to
  `materials_output_file`.
- A timeout killed only the batch wrapper, leaving `matserver` holding the licence. The
  launcher now starts in its own process group and `taskkill /T` takes the tree down.
- `LANG`/`LC_ALL`/`LC_CTYPE` inherited from the client made the bundled perl print locale
  warnings into every job; they are stripped from the child environment.

### Changed
- A reply carries only the last 4000 characters of `materials_log` and
  `materials_output`; the full files stay in the job directory.

## [0.4.1] - 2026-12-04

### Fixed
- `MATERIAL_STUDIO_COMMAND_TEMPLATE` handed Windows a one-element argv list, which
  `CreateProcess` quotes into a single impossible program name. It now passes the
  command line through on Windows and splits it with `shlex` elsewhere.
- A CIF redirect is checked against the host allow-list *before* it is followed, so a
  redirect can no longer reach a foreign host or downgrade to plain HTTP.
- The CIF download `User-Agent` reports the package version instead of the stale 0.3.0.
- A path containing a NUL byte raises `WorkspaceError` instead of `ValueError`.
- `MATERIAL_STUDIO_MCP_JOB_DIR` is always set for the child process, not only when the
  parent does not already define it.

### Changed
- CI runs on `actions/checkout@v7` and `actions/setup-python@v7`; the test matrix now
  covers Python 3.10 through 3.14 (3.13 and 3.14 added, both verified locally).
- Dependabot watches GitHub Actions and the pip manifests weekly.

## [0.4.0] - 2026-12-03

### Changed
- **Full rewrite of the tool layer.** `config.py`, `runner.py`, `scripts.py`, `models.py`,
  `templates.py` and `dmol3.py` are gone, replaced by:
  - `discovery.py` - launcher, install and structure-library discovery
  - `job.py` - isolated job directory, subprocess launch, result folding
  - `envelope.py` - tagged-JSON envelope, encoding handling, log metric extraction
  - `perlgen.py` - one generator per operation, emitting a shared `jstr`/`jbool`/`jnum` prelude
  - `schema.py` - typed inputs with workspace-relative path resolution
  - `catalog.py` - molecule templates built from geometry, structure-library search
  - `tools/` - five modules registering the 24 tools
- The result envelope uses new sentinels and a generic `emit(k => v, ...)` call instead of
  hand-written `print` chains.
- Molecule templates (water, methane, benzene, ethanol, TNT) are now constructed from bond
  lengths and angles rather than stored coordinate dumps.
- Tests split by concern (`envelope`, `discovery`, `job`, `perlgen`, `tools`), 121 in total.

### Unchanged
- All 24 tool names, parameter names and defaults.
- Job directory layout (`<workspace>/.material-studio-mcp/jobs/<prefix>-<stamp>-<id>`).
- Failure detection markers and the `MS_MCP_*` environment conventions.

### Verified
- Live on Materials Studio 20.1: status, water template build, `structure_summary`, `list_atoms`,
  NaCl in `F m -3 m` (2 fractional atoms -> 8 atoms), 2x2x2 supercell (64 atoms), density
  2.16 g/cm3 for NaCl against 2.16 g/cm3 experimental.
## [0.3.1] - 2026-12-03

### Fixed
- `server.py` imported the molecule-template helpers from `.scripts`, which only worked because of an
  accidental re-export; they now come from `.templates` directly.
- Five tool names had drifted above the 37-character budget and would be truncated by clients that
  cap `mcp__<server>__<tool>` at 64 characters: `forcite_geometry_optimization` → `forcite_optimize`,
  `reflex_powder_diffraction` → `reflex_xrd`, `search_builtin_structures` → `search_builtin`,
  `load_builtin_structure` → `load_builtin`, `list_molecule_templates` → `molecule_templates`.
- `test_scripts.py` imported the template helpers from the wrong module.

### Changed
- Project metadata: classifiers, keywords, project URLs, `dev` extra, ruff configuration.
- Import order normalised across `src/` and `tests/`; unused imports removed (ruff clean).
- README: added requirements, limitations and badges, corrected stale tool names and the
  description of the live-installation check.
- CI runs ruff on Linux and pytest on Windows for Python 3.10, 3.11 and 3.12.

### Added
- `tests/test_docs.py`: fails if the README names a tool that does not exist, if the tool count is
  stale, or if any tool name breaks the 64-character client limit.

## [0.3.0] - 2026-11-30

### Added
- COD CIF intake (`material_studio_fetch_cif`) with host allowlist, redirect re-check and byte cap.
- DMol3 geometry optimisation (`material_studio_dmol3_optimize`).
- Workspace inspection (`material_studio_workspace_list`, `material_studio_workspace_read`) confined
  to the workspace root, including symlink/junction escape checks.
- Periodic builders: `material_studio_build_crystal`, `material_studio_build_supercell`,
  and the documented headless limitation of `material_studio_build_surface_slab`.
- Built-in structure library search/load plus a molecule template registry.

### Changed
- Merged the two upstream projects; dropped the GUI queue, the remote CASTEP batch driver and the
  web dashboard because they cannot work over stdio.
- CIF and workspace tools follow the `MS_MCP_*` environment conventions.
## [0.2.0] - 2026-09-07

### Added
- **Periodic Crystal & Surface Modeling**:
  - `material_studio_build_crystal`: Build 3D periodic crystal structures from lattice constants ($a, b, c, \alpha, \beta, \gamma$), fractional atomic coordinates, and international space groups (e.g. `P 42/m n m`).
  - `material_studio_build_supercell`: Expand crystal structures into supercells along lattice vectors (e.g. $2\times2\times2$, $3\times3\times1$).
  - `material_studio_build_surface_slab`: Cleave crystal surfaces along specified Miller indices ($h, k, l$) with customizable vacuum slab thickness.
- **DFT & Molecular Dynamics Simulation**:
  - `material_studio_castep_calculate`: First-principles DFT calculation supporting Energy, GeometryOptimization, and BandStructure tasks with customizable exchange-correlation functionals and cutoff energy.
  - `material_studio_forcite_dynamics`: Classical molecular dynamics simulation supporting NVT, NPT, and NVE ensembles with thermostat/barostat control and trajectory export.
  - `material_studio_reflex_powder_diffraction`: Powder X-ray diffraction (XRD) pattern simulation with multiple radiation sources (Cu Kα, Mo Kα, etc.) and customizable $2\theta$ range.
- **Official Structures Library & Molecular Templates**:
  - Auto-detection of BIOVIA Materials Studio official crystal structures directory (`share/Structures`).
  - `material_studio_search_builtin_structures`: Fuzzy keyword search over thousands of built-in crystals (metals, semiconductors, zeolites, catalysts).
  - `material_studio_load_builtin_structure`: One-click copy and format conversion for library structures into standard `.xsd`.
  - Decoupled molecular templates registry (`templates.py`) covering Water, Methane, Benzene, TNT, and Ethanol.
- **Multi-Core Acceleration**:
  - Full-pipeline parallel execution using `-np <cores>` and `MATERIAL_STUDIO_CORES` environment variable across all computation tools.
- **Packaging & Developer Experience**:
  - Added `material_studio_mcp_server/__main__.py` for native `python -m material_studio_mcp_server` and `uv run material-studio-mcp-server` invocation.
  - Added Hatchling / PEP 621 build configuration in `pyproject.toml`.

### Changed
- **Architectural Decoupling**:
  - Separated Pydantic models into `models.py` with strict Pydantic v2 validation and enums.
  - Separated molecular template assets into `templates.py`.
  - Refactored `runner.py`, `scripts.py`, and `server.py` into cohesive single-responsibility modules.
- **Testing**:
  - Expanded automated test suite from 11 to 31 tests covering unit testing, Perl generation, multi-core scheduling, and dry-run execution with 100% pass rate.
- **Documentation**:
  - Modernized `README.md` with dual client setup guides (`uv run` and `python -m`).
  - Completely sanitized all documentation and parameter schemas to prevent private path leakage.

### Removed
- Deleted `start-material-studio-mcp.cmd` to eliminate `spawn ENOENT` errors on Windows MCP clients and avoid stdio JSON-RPC stream corruption.
- Removed hardcoded TNT coordinates and monolithic script structure.

---

## [0.1.0] - 2026-09-06

### Added
- Initial proof-of-concept FastMCP server for BIOVIA Materials Studio automation.
- Basic MaterialsScript execution via `RunMatScript.bat`.
- Initial TNT generation and Forcite geometry optimization tools.
