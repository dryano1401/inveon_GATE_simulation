#!/usr/bin/env python
"""Start the inveon GUI from this source checkout, without installing it.

Usage (any Python environment, e.g. a conda env, that already has the
dependencies opengate, numpy, scipy, pyyaml, itk and uproot)::

    python run_gui.py [--host 127.0.0.1] [--port 0] [--no-browser]
                      [--work-dir DIR] [--config-dir DIR] [--max-jobs N]

The options are those of ``inveon gui``. ``<this directory>/src`` is put at
the front of ``sys.path`` (so this checkout is used even if another copy of
the package is installed), the simulations started from the GUI get the same
directory on their ``PYTHONPATH``, and ``<this directory>/configs`` is found
automatically.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"


def _main() -> int:
    if sys.version_info < (3, 10):  # noqa: UP036 - friendly message for old envs
        print("The inveon GUI needs Python 3.10 or newer.", file=sys.stderr)
        return 2
    if not (SRC / "inveon" / "__init__.py").is_file():
        print(f"error: {SRC / 'inveon'} not found next to run_gui.py", file=sys.stderr)
        return 2
    sys.path.insert(0, str(SRC))
    from inveon.gui import TESTED_OPENGATE_VERSIONS, check_dependencies

    missing, warnings = check_dependencies()
    if missing:
        print(
            "The inveon GUI cannot start: missing Python package(s): "
            + ", ".join(missing)
            + "\nInstall them into this environment, for example:\n    "
            + f'"{sys.executable}" -m pip install '
            + " ".join(
                f"opengate=={TESTED_OPENGATE_VERSIONS[-1]}" if m == "opengate" else m
                for m in missing
            ),
            file=sys.stderr,
        )
        return 2
    # version warnings are printed by the server itself
    del warnings
    from inveon.gui.server import main

    return main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(_main())
