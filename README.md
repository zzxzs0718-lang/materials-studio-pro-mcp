# Materials Studio Pro MCP

**English** ｜ [简体中文](README.zh-CN.md)


[![tests](https://github.com/zzxzs0718-lang/materials-studio-pro-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/zzxzs0718-lang/materials-studio-pro-mcp/actions/workflows/tests.yml) 
![python](https://img.shields.io/badge/python-3.10%2B-blue) 
![platform](https://img.shields.io/badge/platform-Windows-lightgrey)
![license](https://img.shields.io/badge/license-MIT-green)

A local [MCP](https://modelcontextprotocol.io) server that drives **BIOVIA Materials Studio** headlessly on Windows through `MaterialsScript` (Perl) and `RunMatScript.bat`. Tested against Materials Studio **20.1** and **24.1** (client and x64 server installs).

It started as a merge of two existing projects. The 0.4 release rewrote the tool layer from scratch; the table below records where the original design came from and what is worth keeping from each:

| Origin | Influence on this design |
| --- | --- |
| [noc228076/Materials-Studio-mcp](https://github.com/noc228076/Materials-Studio-mcp) | automatic MS discovery, a typed tool surface, the structure-builder suite, and a job runner with tagged-JSON parsing |
| [DrYe1109/MS-MCP](https://github.com/DrYe1109/MS-MCP) | CIF intake policy (host allowlist + byte cap), workspace list/read, and the `MS_MCP_*` environment conventions |

Deliberately **out of scope**: the GUI queue (`ms_gui_*`, needs a `.pl` loop running inside the Materials Studio GUI process), the remote CASTEP batch SSH driver, and the web dashboard. They cannot work headless over stdio, which is what this server is for.


**24 tools** | **0 external services** | **Windows + Materials Studio 20.1/24.1** | **MIT**

> Drives a real Materials Studio install headlessly through `RunMatScript.bat`.
> Every builder and simulation tool accepts `dry_run: true` and returns the Perl it would run.

```mermaid
flowchart LR
    client["MCP client<br/>(stdio)"] -->|tool call| tools
    subgraph server["materials-studio-pro-mcp"]
        tools["tools/<br/>24 tools"] --> perlgen["perlgen<br/>MaterialsScript"]
        tools --> catalog["catalog<br/>templates · library"]
        perlgen --> job["job<br/>isolated dir + launch"]
        job --> envelope["envelope<br/>tagged JSON"]
        tools --> extra["cif · workspace"]
    end
    job -->|RunMatScript.bat| ms["Materials Studio<br/>20.1 / 24.1"]
    ms -->|stdout + MatStudioLog.htm| job
    envelope -->|parsed result| client
```

<details><summary><b>Contents</b></summary>

- [Tools](#tools-24)
- [Layout](#layout)
- [Requirements](#requirements)
- [Install](#install)
- [Client configuration](#client-configuration-stdio)
- [Configuration](#configuration)
- [Tests](#tests)
- [What Materials Studio actually does](#what-materials-studio-actually-does)
- [Module licensing](#module-licensing)
- [Safety](#safety)
- [Limitations](#limitations)
- [Provenance and licence](#provenance-and-licence)

</details>

## Tools (24)

**Status and raw execution**
- `material_studio_get_status` — runner path, install home, structures library, workspace, CIF policy
- `material_studio_list_script_templates` / `material_studio_validate_script`
- `material_studio_run_script` — run arbitrary MaterialsScript Perl in a fresh job directory

**Structure building**
- `material_studio_build_molecule`, `material_studio_build_tnt`
- `material_studio_build_crystal`, `material_studio_build_supercell`, `material_studio_build_surface_slab`
- `material_studio_search_builtin`, `material_studio_load_builtin`
- `material_studio_import_export`, `material_studio_structure_summary`
- `material_studio_list_atoms` — per-atom element and cartesian coordinates, plus fractional ones for periodic documents
- `material_studio_molecule_templates`

**CIF intake** (new)
- `material_studio_fetch_cif` — download a COD entry (`1010364` or a full URL) into the workspace, host-allowlisted, byte-capped, with cell/formula summary

**Simulation**
- `material_studio_forcite_optimize`, `material_studio_forcite_dynamics`
- `material_studio_dmol3_optimize` (new), `material_studio_castep_calculate`, `material_studio_castep_energy_script`
- `material_studio_reflex_xrd`

**Workspace files** (new)
- `material_studio_workspace_list`, `material_studio_workspace_read` — browse/read what the server produced, confined to the workspace root

Every building/simulation tool accepts `dry_run: true` and returns the generated Perl without launching Materials Studio.

Tool names are kept under 37 characters because the fully qualified name (`mcp__<serverName>__<tool>`) must fit the 64-character limit some clients enforce — longer names get truncated and become uncallable.

Relative `input_file` / `output_file` / `source_file` paths resolve against `MATERIAL_STUDIO_WORKSPACE`, so `output_file: "water.xsd"` lands next to your other workspace files rather than in the job's scratch folder. Each job keeps its Perl script, log and captured JSON under `<workspace>/.material-studio-mcp/jobs/<job-id>/`, and the `workspace_*` tools hide that folder.

When Materials Studio itself reports a failed run (`Completion status: (FAIL)`), the tool returns `ok: false` with the reason from the MaterialsScript output, and still includes the full job record for debugging.

## Layout

| Module | Role |
| --- | --- |
| `discovery.py` | launcher / install / structure-library discovery, environment parsing |
| `job.py` | isolated job directory, subprocess launch, result folding |
| `envelope.py` | tagged-JSON envelope, mixed-encoding decoding, log metric extraction |
| `perlgen.py` | MaterialsScript program generators, one per operation |
| `schema.py` | typed tool inputs; resolves relative paths against the workspace |
| `catalog.py` | molecule templates built from geometry, structure-library search |
| `tools/` | one module per domain (`status`, `structure`, `build`, `simulate`, `library`) |
| `cif.py` | COD intake with host allowlist and streaming byte cap |
| `workspace.py` | sandboxed listing and reading of job output |

Version 0.4 is a full rewrite of the tool layer. Tool names and parameters are unchanged;
the Perl programs, job runner and envelope format are new.

## Requirements

| | |
|---|---|
| OS | Windows (MaterialsScript and `RunMatScript.bat` are Windows-only) |
| Materials Studio | 20.1 or 24.1, client or x64 server install; the module you call must be licensed |
| Python | 3.10+ for the server itself |
| Client | any stdio MCP client |

The server never launches Materials Studio at import time; it discovers `RunMatScript.bat` / `RunMatserver.bat` on first use and reports what it found through `material_studio_get_status`.

## Install
```powershell
git clone https://github.com/zzxzs0718-lang/materials-studio-pro-mcp.git
cd materials-studio-pro-mcp
uv sync
uv pip install pytest        # only for development
```

Entry point: `.venv\Scripts\python.exe run_server.py` (no install step needed), or the `materials-studio-pro-mcp` console script after `uv pip install -e .`.

## Client configuration (stdio)

Any stdio MCP client. Replace `<repo>` with the clone location and `<workspace>` with a folder the server may write to:

```json
{
  "mcpServers": {
    "materials-studio-pro": {
      "command": "<repo>\\.venv\\Scripts\\python.exe",
      "args": ["run_server.py"],
      "cwd": "<repo>",
      "env": {
        "MATERIAL_STUDIO_WORKSPACE": "<workspace>",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

Long-running CASTEP/MD jobs can exceed a client's default tool timeout; raise it (for example `toolCallTimeoutMs: 3600000`) if your client exposes such a setting.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `MATERIAL_STUDIO_RUNNER` | auto-discovered | Explicit `RunMatScript.bat` / `RunMatserver.bat` |
| `MATERIAL_STUDIO_HOME` | — | Install home, e.g. `C:\Program Files (x86)\BIOVIA\Materials Studio 24.1` |
| `MATERIAL_STUDIO_WORKSPACE` | process cwd | Job output root; also the workspace-tool boundary |
| `MATERIAL_STUDIO_CORES` | `1` | `-np` value passed to the runner |
| `MATERIAL_STUDIO_STRUCTURES` | auto-detected `share\Structures` | Built-in structure library |
| `MATERIAL_STUDIO_SCRIPT_TIMEOUT` | `3600` | Per-script timeout, seconds |
| `MATERIAL_STUDIO_KEEP_JOBS` | `0` (keep all) | Delete the oldest `<workspace>\.material-studio-mcp\jobs` folders beyond this many |
| `MS_MCP_ALLOWED_CIF_HOSTS` | `www.crystallography.net,crystallography.net` | CIF download allowlist |
| `MS_MCP_MAX_CIF_BYTES` | `10MiB` | CIF size cap (clamped to 1 KiB – 100 MiB) |

## Tests

```powershell
.venv\Scripts\python.exe -m pytest -q
```

Unit tests never launch Materials Studio, so they run on any machine. To check a real installation, call `material_studio_get_status`, then run one `dry_run: true` tool and one trivial `material_studio_run_script` before trusting a long job.

## What Materials Studio actually does

These were measured on real installations, not copied from upstream docs. Unless stated otherwise a point was reproduced on both 20.1 and 24.1.

- `Documents->New(...)` always returns a **non-periodic** document; it has no `Lattice3D`. `build_crystal` therefore creates the cell with `Tools->CrystalBuilder->Crystal` (`SetSpaceGroup` → `SetCellParameters` → `Build`). The requested space group is applied by the builder, so fractional atoms are expanded by symmetry (NaCl: 2 coordinates in `F m -3 m` → 8 atoms, `space_group: "FM-3M"`).
- `material_studio_build_surface_slab` returns `ok: false` with `unsupported: true`: `Tools->SurfaceBuilder->CleaveSurface` hands back a `Task` whose source document cannot be set from a headless script (`Source document has not been set`). Cleave in the GUI and use the other tools on the saved `.xsd`.
- `material_studio_reflex_xrd` accepts only `TwoThetaMin` / `TwoThetaMax` (on `Reflex->ChangeSettings`) plus `CreateReflectionsStudyTable` (on `Run`). `StepSize` and `XRaySource` are rejected by both entry points, so those parameters were removed rather than silently ignored. A run returns a reflections study table (96 rows for the COD 1010364 test cell).
- Forcite has no `Convergence` setting. `material_studio_forcite_optimize` takes the optimised geometry from `$results->Structure` and reports `$results->Converged`; exporting the imported document would export the starting geometry.
- Forcite Dynamics cannot take an ensemble, temperature, step count or thermostat from a headless script: `Modules->Forcite->ChangeSettings`, `Forcite->Dynamics->ChangeSettings` (fails earlier with `State pointer is NULL`) and `Forcite->Dynamics->Run` all reject those keys. `material_studio_forcite_dynamics` therefore exposes only `forcefield` / `quality` and runs the task defaults; the parameters were removed instead of being accepted and ignored.
- The built-in structure library (`share/Structures`) is `.xsd` on 24.1 but `.msi` on 20.1. `search_builtin` matches both, and `load_builtin` copies whatever it finds; importing the copied `.msi` with the other tools works.
- `structure_summary` falls back to counting atoms when MS returns an empty `ChemicalFormula`, and reads `Lattice3D->GroupName` for the space group.

## Module licensing

Materials Studio modules are licensed separately, and the licence pack decides what runs:

- On the 20.1 install used for the latest verification, DMol3, Forcite (optimisation and dynamics), CASTEP and Reflex all ran: DMol3 reported `converged: true` with a total energy, Forcite wrote the convergence/energy study tables, and CASTEP returned `success: true` for a Coarse `Energy` run.
- On the earlier 24.1 install, DMol3 and Forcite were **not** licensed (`Failed to checkout MS_dmol license`, `Feature: MS_forcite_site … FlexNet error:-25,147`) and CASTEP produced a licensing error.

The server does not probe licences: it launches the run and surfaces the exact Materials Studio message. A run whose MaterialsScript reports `ok: false` (or legacy `success: false`) comes back as `ok: false` with that message in `error`, so a missing module never looks like a successful calculation.

## Safety

- `material_studio_run_script` executes arbitrary Perl in the Materials Studio process. Only expose this server to clients you trust with a local shell.
- CIF downloads (including numeric COD IDs) are restricted to HTTPS + allowlisted hosts before the first request and after redirects. The configured byte cap is enforced while streaming; a per-call `max_bytes` may only lower it.
- Workspace tools resolve every path and reject anything escaping the workspace root (including symlink/junction escapes).

## Limitations

- One job at a time per server process: `RunMatScript.bat` is launched synchronously and the runner does not queue.
- **ASCII paths only.** Materials Studio's Perl bridge converts strings to the system ANSI
  code page: one non-ASCII character in a path, a document name or a Perl comment makes it
  abort (`BSTR could not be converted ...`) or exit 0 with no output at all. Keep the
  workspace and file names ASCII (`D:\ms-work`, not `D:\毕设`); the runner refuses such a
  script up front instead of launching a job that quietly produces nothing.
- `material_studio_build_surface_slab` cannot work headless (`unsupported: true`); cleave the surface in the GUI and hand the saved `.xsd` to the other tools.
- No GUI queue, no remote CASTEP batch driver, no web dashboard — those need a running Materials Studio GUI process and cannot be driven over stdio.
- Charges, spectra and electronic structure come from whichever Materials Studio module you invoke; the server only moves structures and parses what the module prints.

## Provenance and licence

The design of the tool surface began with two upstream projects:

- `noc228076/Materials-Studio-mcp` - the idea of a typed tool layer, a job runner with
  tagged-JSON parsing, and MaterialsScript discovery. Its code shipped with **no licence file**,
  so none of it is used here.
- `DrYe1109/MS-MCP` (MIT) - CIF intake with a host allowlist and byte cap, workspace inspection,
  and the `MS_MCP_*` environment conventions.

Since 0.4.0 every module is written for this project: `discovery`, `job`, `envelope`, `perlgen`,
`schema`, `catalog` and the `tools/` package replaced the upstream-derived code; `cif.py` and
`workspace.py` were original from the start. The sections above record behaviour measured on a
real install, which is the part worth carrying forward.

