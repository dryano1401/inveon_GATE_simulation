"""opengate releases this package is tested on (standard library only).

Kept outside :mod:`inveon.core` so that light-weight entry points (the GUI's
dependency check, ``run_gui.py``) can read it before numpy/opengate are
importable. :mod:`inveon.core.compat` re-exports both constants.
"""

from __future__ import annotations

__all__ = ["BUNDLED_GEANT4", "TESTED_OPENGATE_VERSIONS"]

#: opengate releases on which the full test suite was run (all markers, with
#: the legacy archive). Others may work but are untested: a warning is logged.
TESTED_OPENGATE_VERSIONS: tuple[str, ...] = ("10.0.3", "10.1.2")

#: Geant4 release bundled in the opengate-core wheel of each tested opengate
#: release (``opengate_core.GateInfo.get_G4Version()``). Physics results may
#: differ between Geant4 releases; see project/VALIDATION_RESULTS.md.
BUNDLED_GEANT4: dict[str, str] = {
    "10.0.3": "geant4-11-03-patch-02",
    "10.1.2": "geant4-11-04-patch-03",
}
