# Web GUI

`inveon gui` starts a small web interface on your own computer, laid out as
an acquisition console: register a study, choose a gantry and protocol,
run a prescan check, start (or abort) the simulated acquisition and review
the data. It is a front end to the same `inveon simulate` command; it adds
no physics and no new results.

This is a development release. The model is **not validated**; see
`project/VALIDATION_RESULTS.md` and `project/KNOWN_LIMITATIONS.md`. The GUI
shows this notice on every page.

The GUI uses only the Python standard library (`http.server`) and plain
HTML/CSS/JavaScript served from the package. It makes no requests to the
internet and loads nothing from a CDN.

## Starting it

### Installed package

```bash
inveon gui                       # opens your browser
inveon gui --no-browser          # print the address only
```

### Existing conda/Python environment, without installing this package

If your environment already has the dependencies (for example a conda
environment you use for GATE work), run the script at the repository root:

```bash
cd /path/to/inveon_GATE_simulation
python run_gui.py
```

`run_gui.py` puts the checkout's `src/` directory first on `sys.path`, so the
`inveon` package is used straight from the checkout; nothing is installed or
changed in the environment. Simulations started from the GUI are run with the
same Python (`sys.executable`) and get the same `src/` directory prepended to
`PYTHONPATH`, so they import the same copy of the package. The protocols in the
checkout's `configs/` directory are found automatically, whatever the current
directory.

The packages needed are `opengate`, `numpy`, `scipy`, `pyyaml`, `itk` and
`uproot`. If one is missing, `run_gui.py` stops with a message that names the
missing packages and the `pip install` command for that interpreter.

The package is tested with **opengate 10.0.3 and 10.1.2**
(`TESTED_OPENGATE_VERSIONS` in `src/inveon/_versions.py`, shared by the GUI,
`inveon info` and the run manifest). With any other version the GUI starts
and prints a warning that the version is untested; simulations may fail or
behave differently.

### Options

Both `inveon gui` and `python run_gui.py` accept:

| Option | Default | Meaning |
|---|---|---|
| `--host H` | `127.0.0.1` | address to listen on (see *Safety model*) |
| `--port P` | `0` | TCP port; `0` picks a free one |
| `--no-browser` | off | do not open a browser |
| `--work-dir D` | `./inveon_runs` | where runs and the run history are written |
| `--config-dir D` | — | extra protocol directory (repeatable); `INVEON_CONFIG_DIR` (separated by the OS path separator) works too |
| `--max-jobs N` | `1` | simulations run at the same time; others wait in the queue |

The console prints the address, including a session token, for example
`http://127.0.0.1:53412/?token=…`. Open exactly that address. Stop the server
with Ctrl-C; running simulations are terminated first.

## Workflow: the acquisition console

The page is laid out like the console of a scanner. Everything it shows is
**simulated**; nothing is measured and no scanner is controlled.

![Console overview: status strip, study registration, subject and source, scanner view](images/gui/console_overview.png)

**Status strip** (always visible at the top):

* *Gantry* — PET, SPECT, CT. Selecting one shows that modality's protocols.
  A gantry with a simulation running is marked busy.
* *System* — the console state, taken from the real job: **Ready** (valid
  protocol, nothing running), **Not ready** (the configuration does not
  validate), **Setting up** (queued, prescan, or Geant4 building the
  geometry), **Acquiring** (particles being tracked), **Processing**
  (Geant4 has stopped; outputs and manifest being written), **Completed**,
  **Aborted**, **Fault**. The final state stays until the next action.
  *Setting up / Acquiring / Processing* come from the markers opengate writes
  to the log (`Simulation: START`, `Simulation: STOP`), which are the same in
  opengate 10.0.3 and 10.1.2.
* *System software* — package, opengate and Geant4 versions. The Geant4
  version is read once, in the background, by a short subprocess with the
  same Python that runs the simulations.
* The *development release, not validated* notice and the legacy archive
  state are shown on every view.

The work runs top to bottom in five panels:

1. **Study registration** — study name, subject/phantom ID, operator, notes.
   This is bookkeeping only: it never changes a simulation input. The study
   name (or else the subject) becomes part of the run folder name after
   being reduced to ASCII letters, digits, `-`, `_` and `.` (no path
   separators, no `..`, Windows device names such as `CON` get a `_`
   suffix). The fields are stored as `study.json` in the run folder and in
   the run history. The folder name is previewed under the field.
2. **Subject and source** — what is on the bed in the selected protocol:
   phantom, sources and their activities. Activities that the configuration
   exposes (PET sources, CT photon emission rate, SPECT `test_source`) can be
   entered in **MBq, µCi or Bq**; the console converts exactly
   (1 µCi = 37 kBq = 0.037 MBq) and shows the value written to the
   configuration in Bq with its key. SPECT sources defined in the legacy
   macros are listed read-only, as read from the macros (activity, energy,
   defining macro line). CT has no tube current or kVp: the source is a
   spectrum file and a photon emission rate, and the panel says so.
3. **Acquisition protocol** — the protocol list for the gantry (filter,
   tags such as `smoke`, `paper-reconstructed`, `as-shipped`, and the file
   header comment as provenance). Its parameters are shown in scanner terms:
   energy window (LLD/ULD), coincidence window, radius of rotation, views and
   scan time per view, frames (runs), geometry mode and clean precedence,
   physics. Values that the protocol fixes are listed under *Fixed in this
   protocol*. A combination the package does not implement (for example
   `geometry.mode: clean` for CT) is shown with the loader's own error and
   the system goes to *Not ready*.
4. **Prescan check** — *Check setup* validates the configuration and runs a
   dry run (`inveon simulate --dry-run`: the simulation is built, nothing is
   tracked). Each line of the checklist is a check that is actually made:
   configuration valid, legacy archive present (if the protocol needs it),
   run folder and configuration written, simulation built (run manifest
   status `built`), output folder writable. Below it, what the build
   reported (expected primaries, and for SPECT the energy window, sources
   and views built from the macros). Changing a parameter marks the result
   as out of date.
5. **Acquire** — *Start acquisition* validates once more and starts the
   simulation (a confirmation is asked when more than 10⁷ primaries are
   expected). *Abort* asks for confirmation, then stops the simulation; its
   output is incomplete.

![Prescan checklist and the values reported by the build](images/gui/console_prescan.png)

While a simulation runs, the acquisition monitor shows:

| Readout | Source |
|---|---|
| Computing time (wall clock) | elapsed time of the job on this computer |
| Simulated scan time | the protocol's run timing (sum of the run intervals) |
| Frames (runs) | number of run intervals of the protocol |
| Expected primaries | estimate from the configuration, or the prescan/run manifest |
| Phase | opengate log markers |

The simulation does not report how far it is, so the progress bar is
indeterminate and no percentage or remaining time is shown; there are no
live count rates either. Simulated scan time and computing time are always
shown separately. The live log is folded away by default.

![Acquisition monitor of a running CT simulation and the study list](images/gui/console_acquiring.png)

**Scanner view** (right-hand column) — an inline schematic of the selected
gantry, updated with the parameters:

* PET: the detector ring, end shields and bed in the transaxial plane, drawn
  to scale from `inveon.pet.constants` for the protocol's
  `pet.geometry_variant`; the subject outline is indicative.
* SPECT: the heads at the radius of rotation with the collimator, and one
  line per view position. It is marked *schematic, not to scale*. The number
  of heads and, when `spect.ror_mm` is not set, the head position are taken
  from the replayed macros; no radius of rotation is inferred from them.
* CT: source, cone and detector along the axis, to scale from the
  configuration; the phantom box is indicative.

Under it, **as-built geometry** shows the pre-rendered images of
`docs/images/geometry/` (see [geometry_gallery.md](geometry_gallery.md)):
those rendered from exactly this configuration file, and, folded, the renders
of other configurations of the same modality, each named with its source
file. The images are served by `GET /api/geometry/image?name=…`, which only
accepts the fixed list of file names in `inveon.gui.console`. In an installed
package (no `docs/` directory) the panel says that no images are available.

**Study list and acquisition data review** — every run (acquisitions and
prescans) with its state, study, subject, gantry, protocol and computing
time. *Review* opens the study: study record, run summary (manifest status,
seed used, simulated scan time, expected primaries, Geant4 wall time and
version), the counters the run manifest reports (PET hits, singles, prompt
and delayed coincidences; SPECT hits and singles; CT photons generated, hits,
singles), the changes from the protocol, previews and the file list with
downloads. Previews are: SPECT projections, CT projections (PNG, linear grey
scale with the minimum and maximum of the data), PET counts table and singles
energy histogram (SVG). Large images are reduced by summing blocks of
pixels; the caption says so. A preview that cannot be made shows a message
instead; the run itself is unaffected.

![Acquisition data review of a completed CT study](images/gui/console_review.png)

**Service / advanced** (button at the top right) opens everything that is not
part of the console flow: the full parameter form built from the
configuration schema (with *modified from protocol default* markers), the raw
YAML editor and the resolved configuration, *Validate / Dry run / Run*
buttons, a custom output directory (must be new or empty), *Open a YAML file
by path*, *Rescan* of the configuration directories, the legacy archive path
for this session and the session details.

Each run gets its own directory under the work directory, named
`<time>-<modality>-[<study>-]<protocol>-<id>`, containing:

* `config.yaml` – the configuration that was run. Its header records the
  source protocol and every *modified from protocol default* change as
  `path: old -> new`;
* `run.log` – the command line and the console output;
* `study.json` – the study registration, if one was entered;
* `output/` – the simulation output (or the output directory you chose; it
  must be new or empty).

`jobs.json` in the work directory is the run history. Jobs that were still
queued or running when the server stopped are marked `interrupted`.

The legacy archive panel shows which legacy directory is used and whether it
is valid: `INVEON_LEGACY_DIR` if set, else the checkout's extracted
`legacy/inveon` (source "repository"; run `python -I tools/fetch_legacy.py`
once).
You can set a different path for the current session; it is passed to the
simulations started afterwards and is not saved.

## Safety model

The GUI can start processes on your computer, so it is locked down:

* It listens on `127.0.0.1` by default. `--host` with another address prints
  a warning: anyone who can reach that address **and** knows the token can
  start simulations under your account. There is no TLS.
* Every API request needs the random per-session token (compared in constant
  time). The page reads it from the address once and then removes it from
  the address bar.
* The `Host` header must be one of the server's own names and a browser
  `Origin`, if present, must match it. This blocks DNS-rebinding and
  cross-site requests. CORS pre-flight requests are refused.
* The only command it runs is `python -m inveon.cli simulate …`, with an
  argument list (no shell). Configurations come from the discovered protocol
  directories or an explicit existing YAML path. Edits are written as a new
  YAML file in the run directory and validated before launch.
* Files are served only from inside the run directories it created; paths are
  resolved and checked for containment, and symbolic links that point outside
  are refused. The as-built geometry images are served from a fixed list of
  file names only. Study fields are cleaned (control characters removed,
  length limited) and never reach the simulation command or configuration. Request bodies are limited to 2 MB.
* Pages are sent with a strict Content-Security-Policy and no-store caching.

## Platforms

The code is written to be cross-platform: on Windows simulations are started
in a new process group and stopped with Ctrl-Break, then `taskkill /T /F`,
then `kill()`; paths use `pathlib`, files are written as UTF-8 and console
messages are plain ASCII. It was developed on Linux. On Windows it has been
run only in CI (GitHub `windows-latest`, Python 3.12, opengate 10.0.3 and
10.1.2): `python run_gui.py --no-browser --port 0` starts without
installation, and dry runs, PET/SPECT/CT smoke simulations and the
cancellation of a running job work through its HTTP API. The browser page
itself (including the acquisition console) has not been exercised on
Windows. See
[installation.md](installation.md#windows).

## Limitations

* The console shows no progress fraction, remaining time or live count
  rates: the simulation does not report them. Counters appear when the run
  manifest is written.
* There are no configuration keys for a PET isotope name, CT tube voltage or
  current, bed position, or SPECT macro source activity; the console shows
  what the configuration and macros define and does not invent these.
* The form covers the main parameters only; anything else needs the YAML
  editor, which keeps only the header comment of the protocol file.
* For SPECT protocols whose activity is set in the replayed macros, and for
  voxel PET sources, the primary estimate is only available from a dry run.
* Swapping the SPECT collimator replaces the collimator and housing macros as
  the `combinations/` protocols do; check the result with *Dry run*.
* Progress is refreshed by polling (every second for the log, every few
  seconds for the run list).
* There is no user management; it is a single-user local tool.
