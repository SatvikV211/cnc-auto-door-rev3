"""Installation configuration for the Rev C Fusion assembly (millimetres).

This module uses only the Python standard library.  The source is the L1500
STEP, whose geometry already includes the source installation positions.  Each
``placement_delta`` is a translation from that STEP, not an absolute placement.
The operating door starts closed; shaft motion is subsequently provided by the
Fusion joints.  ``validate`` returns the three normalized floats it checks.
"""

import math
from numbers import Real


_GROUPS = {
    "fixed": "fixed",
    "stage1": "stage1",
    "stage2": "stage2",
    "rack0": "fixed",
    "rack1": "stage1",
    "rack2": "stage2",
    "carriage": "carriage",
    "rotor": "rotor",
    "input": "input",
    **{"mount%d" % i: "fixed" for i in range(5)},
}


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("%s must be a finite number in millimetres." % name)
    try:
        number = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("%s must be a finite number in millimetres." % name) from exc
    if not math.isfinite(number):
        raise ValueError("%s must be a finite number in millimetres." % name)
    return number


def validate(e1, e2, stroke):
    """Return finite ``(e1, e2, stroke)`` floats or raise ``ValueError``.

    Each setup extension must be in [0, 500] mm, inclusive.  Stroke must be in
    [600, 600 + e1 + e2] mm, inclusive.  Booleans and strings are not numbers.
    """
    e1 = _number(e1, "Extension 1")
    e2 = _number(e2, "Extension 2")
    stroke = _number(stroke, "Stroke")
    if not 0.0 <= e1 <= 500.0:
        raise ValueError("Extension 1 must be between 0 and 500 mm.")
    if not 0.0 <= e2 <= 500.0:
        raise ValueError("Extension 2 must be between 0 and 500 mm.")
    # Use the generator's evaluation order so a decimal stroke at its exact
    # displayed limit is not rejected by a different floating-point sum.
    maximum_stroke = (1000.0 + e1 + e2) - 400.0
    if not 600.0 <= stroke <= maximum_stroke:
        raise ValueError(
            "Stroke must be between 600 and %g mm for these extensions."
            % maximum_stroke
        )
    return e1, e2, stroke


def state(e1=250, e2=250, stroke=1100):
    """Return the validated installation state, with ``q=0`` (door closed).

    Keys match the geometry generator: e1, e2, length, stroke, q, phase1, phase2.
    Rack phases use IEEE remainder, exactly as ``build_adjustable.state`` does.
    """
    e1, e2, stroke = validate(e1, e2, stroke)
    return {
        "e1": e1,
        "e2": e2,
        "length": 1000.0 + e1 + e2,
        "stroke": stroke,
        "q": 0.0,
        "phase1": -math.remainder(e1, math.pi),
        "phase2": -math.remainder(e1 + e2, math.pi),
    }


def effective_group(group):
    """Map a manifest group into one of the six operational rigid groups.

    Racks are clamped to their respective trays after phase adjustment.  Host
    mounts are clamped to the stationary machine after individual shim/bracket
    placement, so all five mounts join the fixed group.  Unknown groups fail.
    """
    try:
        return _GROUPS[group]
    except (KeyError, TypeError) as exc:
        raise ValueError("Unknown Rev C motion group: %r" % (group,)) from exc


def _mount_pose(part, setup):
    """Match the generator's sequential bracket-clearance and shim rules."""
    index = int(part["group"][5:])
    x = 80.0 + (setup["length"] - 160.0) * index / 4.0
    # The order is material: a correction at one boundary can meet another.
    for end, clearance in (
        (1000.0, 25.0),
        (1000.0 + setup["e1"], 25.0),
        (840.0, 30.0),
        (850.0 + setup["e1"], 30.0),
    ):
        if abs(x - end) < clearance:
            x = end - clearance
    stage = 0 if x < 1000.0 else (1 if x < 1000.0 + setup["e1"] else 2)
    y = 0.0
    if part["name"].startswith("C20"):
        y = -3.0 * stage
    elif part["name"].startswith("P24"):
        shim_index = int(part["name"].rsplit("_", 1)[1])
        y = 5.0 if shim_index >= 6 - 3 * stage else 0.0
    return x - (80.0 + 210.0 * index), y, 0.0


_SOURCE = state(250, 250, 1100)


def placement_delta(part, setup):
    """Return ``(dx, dy, dz)`` in mm from the verified L1500 STEP to ``setup``.

    ``part`` is a parts.json row and ``setup`` is a state() result.  Apply this
    translation to the complete named component, including all its bodies,
    before creating rigid groups.  Length adjustment relocates individual
    bracket/shim parts; those parts are rigid only after installation setup.
    """
    group = part["group"]
    effective_group(group)
    if setup["q"] != 0.0:
        raise ValueError("Installation placement requires a closed door (q=0).")
    if group.startswith("mount"):
        target = _mount_pose(part, setup)
        source = _mount_pose(part, _SOURCE)
        return tuple(target[i] - source[i] for i in range(3))
    if group == "stage1":
        dx = setup["e1"] - _SOURCE["e1"]
    elif group == "stage2":
        dx = (setup["e1"] + setup["e2"]) - (_SOURCE["e1"] + _SOURCE["e2"])
    elif group == "rack1":
        dx = (setup["e1"] + setup["phase1"]) - (_SOURCE["e1"] + _SOURCE["phase1"])
    elif group == "rack2":
        dx = (setup["e1"] + setup["e2"] + setup["phase2"]) - (_SOURCE["e1"] + _SOURCE["e2"] + _SOURCE["phase2"])
    else:
        dx = 0.0
    return dx, 0.0, 0.0
