"""Compatibility layer between the supported opengate releases.

The package is tested on the opengate releases in
:data:`TESTED_OPENGATE_VERSIONS`. The differences that matter to this
package are isolated here, detected by **feature probes** on the installed
opengate (not by comparing version strings), so that the calling code
behaves identically on every tested release:

``user_hook_log``
    In opengate 10.1.x ``simulation_engine.user_hook_log`` (and the copy on
    the ``Simulation`` after a run) is a dictionary; in 10.0.x it is a plain
    ``list``. :func:`hook_log_set` / :func:`hook_log_get` store named entries
    in both: in a list, the entries live in one dictionary element tagged
    with :data:`_LIST_TAG`.
Source initialisation
    In 10.1.x a Python source configures separate C++ source objects in
    ``initialize_g4_source(g4_source, run_timing_intervals)``; in 10.0.x the
    Python ``GenericSource`` *is* the C++ ``GateGenericSource`` and is
    configured in ``initialize(run_timing_intervals)``.
    :func:`source_has_separate_g4_source` tells which applies, so a subclass
    (the CT X-ray source) sets its energy CDF in the right hook.
Image solids in ``init_only`` runs
    opengate keeps the ``GateImageBox`` solids of image volumes in
    ``volume_manager.solid_with_texture_init`` until the event loop starts
    (``SourceEngine.start``). With ``init_only=True`` the loop never starts,
    and in 10.0.x the run output sent back from a subprocess then references
    an unpicklable ``GateImageBox`` (``TypeError: cannot pickle``).
    :func:`release_unstarted_image_solids` empties the list from an
    after-init hook of an ``init_only`` run (the solids are only needed to
    draw textures in a visualisation that does not happen); applied on every
    release, so behaviour is the same everywhere.
Number of primaries of a source
    10.1.x names it ``number_of_primaries`` (``n`` deprecated); 10.0.x has
    only ``n``. :func:`set_number_of_primaries` sets whichever exists.
Source intensity in multi-threaded runs
    10.1.x divides a source's ``activity`` (and number of primaries) among
    the worker threads, so the configured activity is the total. 10.0.x
    gives every thread the full value: with N threads the run simulates N
    times the configured activity (verified: 1 kBq for 3 s with two threads
    gives 5950 primaries on 10.0.3, 3036 on 10.1.2).
    :func:`normalise_source_intensity_per_thread` divides by N on 10.0.x so
    the configured activity is the total on every release.
``PhysicsManager.find_region``
    Exists only in 10.1.x; :func:`find_region` reads the same look-up table
    (``volumes_regions_lut``) that both releases maintain.

Platform: :func:`remove_file` deletes an intermediate output (``hits.root``)
that may still be memory-mapped by a reader on Windows, where an open or
mapped file cannot be deleted.

Import of this module does not import opengate.
"""

from __future__ import annotations

import gc
import logging
import time
from importlib import metadata
from pathlib import Path
from typing import Any

from inveon._versions import BUNDLED_GEANT4, TESTED_OPENGATE_VERSIONS

__all__ = [
    "BUNDLED_GEANT4",
    "TESTED_OPENGATE_VERSIONS",
    "check_opengate_version",
    "find_region",
    "hook_log_get",
    "hook_log_set",
    "normalise_source_intensity_per_thread",
    "opengate_version",
    "release_unstarted_image_solids",
    "remove_file",
    "set_number_of_primaries",
    "source_has_separate_g4_source",
    "sources_split_intensity_among_threads",
]

log = logging.getLogger(__name__)

#: Marker key of the dictionary element used when ``user_hook_log`` is a list.
_LIST_TAG = "__inveon_hook_log__"

_warned = False


def opengate_version() -> str | None:
    """Installed opengate distribution version (``importlib.metadata``).

    ``opengate`` has no ``__version__`` attribute; the distribution metadata
    is the reliable source. ``None`` if opengate is not installed.
    """
    try:
        return metadata.version("opengate")
    except metadata.PackageNotFoundError:
        return None


def check_opengate_version() -> bool:
    """Log a warning (once per process) if opengate is not a tested release.

    Returns ``True`` if the installed version is in
    :data:`TESTED_OPENGATE_VERSIONS`.
    """
    global _warned
    v = opengate_version()
    ok = v in TESTED_OPENGATE_VERSIONS
    if not ok and not _warned:
        _warned = True
        log.warning(
            "opengate %s is not among the tested releases %s; results have "
            "not been verified with this version",
            v,
            ", ".join(TESTED_OPENGATE_VERSIONS),
        )
    return ok


def _list_store(log_list: list[Any], create: bool) -> dict[str, Any] | None:
    for item in log_list:
        if isinstance(item, dict) and item.get(_LIST_TAG) is True:
            return item
    if not create:
        return None
    store: dict[str, Any] = {_LIST_TAG: True}
    log_list.append(store)
    return store


def hook_log_set(simulation_engine: Any, key: str, value: Any) -> None:
    """Store ``value`` under ``key`` in ``simulation_engine.user_hook_log``."""
    hook_log = simulation_engine.user_hook_log
    if isinstance(hook_log, list):  # opengate 10.0.x
        store = _list_store(hook_log, create=True)
        assert store is not None
        store[key] = value
    else:  # opengate 10.1.x: dict-like UserHookLog
        hook_log[key] = value


def hook_log_get(obj: Any, key: str) -> Any:
    """Entry ``key`` of ``obj.user_hook_log`` (a simulation engine or a
    ``Simulation`` after its run); ``KeyError`` if absent."""
    hook_log = obj.user_hook_log
    if hook_log is None:
        raise KeyError(key)
    if isinstance(hook_log, list):  # opengate 10.0.x
        store = _list_store(hook_log, create=False)
        if store is None or key not in store:
            raise KeyError(key)
        return store[key]
    return hook_log[key]


def find_region(physics_manager: Any, volume_name: str) -> Any:
    """Region associated with ``volume_name``, or ``None``.

    Equivalent of ``PhysicsManager.find_region`` (opengate 10.1.x), using the
    ``volumes_regions_lut`` table present in every tested release.
    """
    fn = getattr(physics_manager, "find_region", None)
    if fn is not None:
        return fn(volume_name)
    return physics_manager.volumes_regions_lut.get(volume_name, None)


def source_has_separate_g4_source(source_cls: Any) -> bool:
    """``True`` if opengate configures a separate C++ source object through
    ``initialize_g4_source`` (10.1.x), ``False`` if the Python source object is
    itself the C++ source (10.0.x)."""
    return callable(getattr(source_cls, "initialize_g4_source", None))


def release_unstarted_image_solids(simulation_engine: Any) -> None:
    """Forget the pending image-box texture solids of an ``init_only`` run.

    No-op unless the engine runs with ``init_only`` (the event loop, which
    consumes and clears the list, would otherwise still run).
    """
    if not getattr(simulation_engine.simulation, "init_only", False):
        return
    vm = simulation_engine.simulation.volume_manager
    if getattr(vm, "solid_with_texture_init", None):
        vm.solid_with_texture_init = []


def set_number_of_primaries(source: Any, n: int) -> None:
    """Set the fixed number of primaries of an opengate source."""
    if hasattr(type(source), "number_of_primaries"):  # opengate 10.1.x
        source.number_of_primaries = n
    else:  # opengate 10.0.x
        source.n = n


def sources_split_intensity_among_threads() -> bool:
    """``True`` if opengate divides source activity / primaries among the
    worker threads itself (10.1.x), ``False`` if each thread gets the full
    value (10.0.x). Probe: the per-thread runtime ``user_info`` builder."""
    from opengate.sources.base import SourceBase

    return hasattr(SourceBase, "build_runtime_user_info_for_g4_source")


def normalise_source_intensity_per_thread(sim: Any) -> float:
    """Make the configured ``activity``/``n`` of every source the *total* over
    all threads (no-op if opengate already does so or the run is single
    threaded). Returns the factor applied (1.0 if nothing was changed).

    Call once, after the sources are complete and before ``sim.run``.
    """
    nthreads = int(getattr(sim, "number_of_threads", 1) or 1)
    if nthreads <= 1 or sources_split_intensity_among_threads():
        return 1.0
    for src in sim.source_manager.sources.values():
        activity = getattr(src, "activity", 0) or 0
        if activity > 0:
            src.activity = activity / nthreads
        n = getattr(src, "n", 0)
        if not isinstance(n, (int, float)):
            raise NotImplementedError(
                f"source {src.name}: per-run n with {nthreads} threads on "
                f"opengate {opengate_version()}"
            )
        if n > 0:
            if int(n) % nthreads:
                raise ValueError(
                    f"source {src.name}: n = {n} is not divisible by the "
                    f"{nthreads} threads (opengate {opengate_version()} gives "
                    "every thread the full n)"
                )
            src.n = int(n) // nthreads
    log.info(
        "opengate %s: source activities divided by %d threads (total activity "
        "as configured)",
        opengate_version(),
        nthreads,
    )
    return 1.0 / nthreads


def remove_file(path: str | Path, *, attempts: int = 5, delay_s: float = 0.2) -> bool:
    """Delete ``path``; return ``False`` (and log a warning) if it stays.

    On Windows a file that is still open or memory-mapped (e.g. by an uproot
    array that has not been garbage-collected yet) cannot be deleted
    (``PermissionError``): collect garbage and retry a few times instead of
    failing a finished simulation over an intermediate file.
    """
    p = Path(path)
    for i in range(attempts):
        try:
            p.unlink(missing_ok=True)
            return True
        except PermissionError:
            gc.collect()
            if i + 1 < attempts:
                time.sleep(delay_s)
    log.warning("could not delete %s (file in use); delete it manually", p)
    return False
