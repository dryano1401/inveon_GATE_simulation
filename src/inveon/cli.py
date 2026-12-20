"""Command-line interface: ``inveon <command> ...``.

Commands
--------
``inveon info``
    Package, opengate and Geant4 versions; packaged data paths.
``inveon validate-config CONFIG.yaml [--legacy-dir DIR]``
    Validate a configuration; optionally check its provenance entries
    against the extracted legacy archive (``$INVEON_LEGACY_DIR``).
``inveon simulate {pet,spect,ct} --config CONFIG.yaml [--output-dir D] [--seed N|auto] [--dry-run]``
    Run a simulation through ``inveon.<modality>.simulation.SIMULATION_CLASS``.
    Exits with status 3 and a clear message while the modality is not
    implemented.
``inveon gui [--host H] [--port P] [--no-browser] [--work-dir D] [--config-dir D] [--max-jobs N]``
    Local web GUI to configure and launch simulations (see docs/gui.md).
``inveon convert voxel ASCII OUT.mhd [--centre X Y Z]``
    Convert a GATE ASCII voxel image to MetaImage (image centred at the
    given position, default origin).

Exit codes: 0 success, 1 runtime error, 2 usage / invalid configuration,
3 not implemented.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_NOT_IMPLEMENTED = 3

log = logging.getLogger("inveon")


def _legacy_text() -> str | None:
    from .core.legacy import find_legacy_dir

    path, source = find_legacy_dir()
    return f"{path} ({source})" if path else None


def _cmd_info(args: argparse.Namespace) -> int:
    from .core.manifest import environment_info
    from .core.materials import materials_db_path

    info = environment_info()
    try:
        import opengate_core

        g4_data = str(opengate_core.get_g4_data_folder())
    except Exception as exc:  # pragma: no cover - environment dependent
        g4_data = f"unavailable ({exc})"
    info["paths"] = {
        "materials_db": str(materials_db_path()),
        "geant4_data": g4_data,
        "INVEON_LEGACY_DIR": os.environ.get("INVEON_LEGACY_DIR"),
        "legacy_dir": _legacy_text(),
    }
    if args.json:
        print(json.dumps(info, indent=2, sort_keys=True))
        return EXIT_OK
    print(f"inveon-opengate {info['package']['version'] or __version__}")
    git = info["git"]
    if git.get("commit"):
        print(
            f"git commit       {git['commit']}{' (dirty)' if git.get('dirty') else ''}"
        )
    tested = "" if info["opengate_is_tested_version"] else " (NOT a tested release)"
    print(f"opengate         {info['opengate']}{tested}")
    print(f"tested opengate  {', '.join(info['opengate_tested_versions'])}")
    print(f"opengate-core    {info['opengate_core']}")
    print(f"Geant4           {info['geant4']}")
    print(f"Python           {info['python']}")
    print(f"platform         {info['platform']}")
    for k, v in info["paths"].items():
        print(f"{k:<16} {v}")
    print(
        "status           early development; not validated against legacy or experiment"
    )
    return EXIT_OK


def _cmd_validate_config(args: argparse.Namespace) -> int:
    from .core.configuration import ConfigError, load_config, verify_provenance

    try:
        cfg = load_config(args.config, strict_modality=args.strict)
    except ConfigError as exc:
        print(f"invalid configuration: {exc}", file=sys.stderr)
        return EXIT_USAGE
    print(
        f"OK: {cfg.name} ({cfg.modality}), {len(cfg.timing.intervals_s)} run(s), "
        f"{len(cfg.provenance)} provenance entr{'y' if len(cfg.provenance) == 1 else 'ies'}"
    )
    if not cfg.modality_validated and cfg.modality_config is not None:
        print(
            f"warning: section '{cfg.modality}' not validated (no schema registered yet)"
        )
    from .core.legacy import find_legacy_dir

    legacy = find_legacy_dir(args.legacy_dir)[0]
    if legacy:
        problems = verify_provenance(cfg, legacy)
        if problems:
            for p in problems:
                print(f"provenance: {p}", file=sys.stderr)
            return EXIT_USAGE
        print(f"provenance checked against {legacy}: OK")
    return EXIT_OK


def _cmd_simulate(args: argparse.Namespace) -> int:
    from .core.configuration import ConfigError, load_config
    from .core.simulation import simulation_class_for

    try:
        cls = simulation_class_for(args.modality)
    except NotImplementedError as exc:
        print(f"not implemented yet: {exc}", file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"invalid configuration: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if cfg.modality != args.modality:
        print(
            f"configuration modality is {cfg.modality!r}, command asked for {args.modality!r}",
            file=sys.stderr,
        )
        return EXIT_USAGE
    seed: int | str | None = None
    if args.seed is not None:
        seed = "auto" if args.seed == "auto" else int(args.seed)
    try:
        sim = cls(cfg, output_dir=args.output_dir, seed=seed)
        result = sim.run(dry_run=args.dry_run)
    except ConfigError as exc:
        print(f"invalid configuration: {exc}", file=sys.stderr)
        return EXIT_USAGE
    print(f"manifest: {result.manifest_path}")
    return EXIT_OK


def _cmd_convert_voxel(args: argparse.Namespace) -> int:
    from .phantoms.voxel_io import ascii_to_metaimage

    try:
        summary = ascii_to_metaimage(args.ascii, args.output, centre_mm=args.centre)
    except (OSError, ValueError) as exc:
        print(f"conversion failed: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print(json.dumps({k: v for k, v in summary.items() if k != "histogram"}, indent=2))
    return EXIT_OK


def _cmd_gui(args: argparse.Namespace) -> int:
    from .gui.server import serve

    return serve(args)


def _seed_arg(value: str) -> str:
    if value == "auto" or (value.isdigit() and int(value) < 2**63):
        return value
    raise argparse.ArgumentTypeError("seed must be a non-negative integer or 'auto'")


def build_parser() -> argparse.ArgumentParser:
    """The argparse parser (exposed for tests and documentation)."""
    parser = argparse.ArgumentParser(
        prog="inveon",
        description="Inveon PET/SPECT/CT model for OpenGATE 10 "
        "(early development; not validated against legacy or experiment).",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    parser.add_argument(
        "-v", "--verbose", action="count", default=0, help="more log output"
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    p = sub.add_parser("info", help="show versions and data paths")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.set_defaults(func=_cmd_info)

    p = sub.add_parser("validate-config", help="validate a YAML configuration")
    p.add_argument("config", type=Path)
    p.add_argument(
        "--legacy-dir",
        type=Path,
        default=None,
        help="extracted legacy inveon/ directory (default: $INVEON_LEGACY_DIR, "
        "else <repo>/legacy/inveon if extracted)",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="fail if the modality section has no registered schema",
    )
    p.set_defaults(func=_cmd_validate_config)

    p = sub.add_parser("simulate", help="run a simulation")
    p.add_argument("modality", choices=("pet", "spect", "ct"))
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, default=None)
    p.add_argument("--seed", type=_seed_arg, default=None, help="integer or 'auto'")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="build and write the manifest, do not run",
    )
    p.set_defaults(func=_cmd_simulate)

    p = sub.add_parser("gui", help="start the local web GUI (opens a browser)")
    from .gui import add_arguments as _gui_arguments

    _gui_arguments(p)
    p.set_defaults(func=_cmd_gui)

    p = sub.add_parser("convert", help="format conversions")
    csub = p.add_subparsers(dest="what", metavar="WHAT")
    csub.required = True
    pv = csub.add_parser(
        "voxel", help="GATE ASCII voxel image -> MetaImage (.mhd/.raw)"
    )
    pv.add_argument("ascii", type=Path)
    pv.add_argument("output", type=Path)
    pv.add_argument(
        "--centre",
        type=float,
        nargs=3,
        default=(0.0, 0.0, 0.0),
        metavar=("X", "Y", "Z"),
        help="image centre in mm (default 0 0 0)",
    )
    pv.set_defaults(func=_cmd_convert_voxel)
    return parser


def _safe_console() -> None:
    """Never fail on a character the console cannot encode (Windows cp1252
    consoles; opengate's messages contain emoji): replace it instead."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(OSError, ValueError):  # exotic streams
                reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``inveon`` console script."""
    _safe_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    level = logging.WARNING - 10 * min(args.verbose, 2)
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")
    try:
        return int(args.func(args))
    except KeyboardInterrupt:  # pragma: no cover
        return EXIT_ERROR


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
