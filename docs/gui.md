# Web GUI

`inveon gui` starts a small web interface on your own computer for choosing a
protocol, changing its main parameters and launching PET, SPECT or CT
simulations. It is a front end to the same `inveon simulate` command; it adds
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

## Workflow

1. **Choose a modality tab** (PET, SPECT, CT). The list shows every protocol
   found under the configuration directories, with its description, header
   comment, tags (`smoke`, `paper-reconstructed`, `combination`, `as-shipped`)
   and whether it needs the legacy archive. *Open a YAML file by path* accepts
   any existing `.yaml`/`.yml` file.
2. **Edit parameters.** The form is built from the configuration schema:
   seed, threads, run timing, the atomic-deexcitation mode and the main
   modality parameters (PET energy and coincidence windows, source activity;
   SPECT collimator, digitizer, radius of rotation, head speed; CT extent,
   source angle, activity, rebinning). Read-only fields are shown for
   reference. Changed fields are marked *modified from protocol default*.
   The *Advanced* section holds the full YAML for edits the form does not
   cover.
3. **Estimate.** The estimated number of primaries is shown where it can be
   computed from the configuration, with a warning above 10⁷. For SPECT
   protocols whose source is defined in the replayed macros, use *Dry run*:
   it reports the value from the run manifest.
4. **Validate / Dry run / Run.** *Validate* checks the edited configuration on
   the server with the same loader as `inveon simulate`; errors are shown next
   to the field they concern where possible. *Dry run* builds the simulation
   and writes the manifest without tracking particles. *Run* starts the
   simulation.
5. **Follow the job.** The job panel shows status, elapsed time, the live log,
   the configuration that was run, the manifest and the output files.
   *Cancel* asks the simulation to stop and kills it if it does not stop
   within a few seconds.
6. **Previews** (when a run finishes): SPECT projections, CT projections (PNG,
   linear grey scale with the minimum and maximum of the data), PET counts
   table and singles energy histogram (SVG). Large images are reduced by
   summing blocks of pixels; the caption says so. A preview that cannot be
   made shows a message instead; the run itself is unaffected.

Each run gets its own directory under the work directory, named
`<time>-<modality>-<protocol>-<id>`, containing:

* `config.yaml` – the configuration that was run. Its header records the
  source protocol and every *modified from protocol default* change as
  `path: old -> new`;
* `run.log` – the command line and the console output;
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
  are refused. Request bodies are limited to 2 MB.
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
itself has not been exercised on Windows. See
[installation.md](installation.md#windows).

## Limitations

* The form covers the main parameters only; anything else needs the YAML
  editor, which keeps only the header comment of the protocol file.
* For SPECT protocols whose activity is set in the replayed macros, and for
  voxel PET sources, the primary estimate is only available from a dry run.
* Swapping the SPECT collimator replaces the collimator and housing macros as
  the `combinations/` protocols do; check the result with *Dry run*.
* Progress is refreshed by polling (every second for the log, every few
  seconds for the run list).
* There is no user management; it is a single-user local tool.
