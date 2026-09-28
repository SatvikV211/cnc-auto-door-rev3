"""Repair isolated Rev B spacer solids and clarify the verified REX interface.

Inputs are read-only Rev B geometry. Outputs contain four replacement spacers,
metadata patches, and verification; no whole assembly is built.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".cad-deps"))
import cadquery as cq

OLD = ROOT / "output" / "Satvik_V_Adjustable_Assembly_RevB"
NEW = ROOT / "output" / "Satvik_V_Adjustable_Assembly_RevC"
OLD_GEOMETRY = OLD / "Editable_Master" / "Geometry"
GEOMETRY = NEW / "Editable_Master" / "Geometry"
MANUFACTURING = NEW / "Manufacturing"
XC, ZC = 280.0, 34.2
KEY_PHASE_DEG = (XC % math.pi - math.pi / 2) / 15 * 180 / math.pi
SPACERS = [("16", 16.0, 4.0), ("30", 30.0, 7.0),
           ("47", 47.0, 7.0), ("64", 64.0, 4.5)]
VOL_TOL = 1e-6
SOURCES = [
    {
        "url": "https://www.gobilda.com/1309-series-sonic-hub-8mm-rex-bore/",
        "publisher": "goBILDA",
        "accessed": "2026-09-07",
        "finding": "8 mm REX has 7 mm across flats and tips ground to an 8 mm diameter; manufacturer explicitly permits an 8 mm round bearing.",
    },
    {
        "url": "https://www.gobilda.com/8mm-rex-shaft-with-e-clip-stainless-steel-168mm-length/",
        "publisher": "goBILDA",
        "accessed": "2026-09-07",
        "finding": "REX combines an 8 mm round envelope and 7 mm hex profile and is compatible with 8 mm round-bore bearings.",
    },
]


def read_shape(name: str) -> cq.Shape:
    return cq.Shape.importBrep(str(OLD_GEOMETRY / (name + ".brep")))


def box(dx, dy, dz, x, y, z):
    return cq.Solid.makeBox(dx, dy, dz, cq.Vector(x, y, z))


def cylinder(radius, length, y):
    return cq.Solid.makeCylinder(radius, length, cq.Vector(XC, y, ZC), cq.Vector(0, 1, 0))


def bounds(shape):
    b = shape.BoundingBox()
    return [b.xmin, b.xmax, b.ymin, b.ymax, b.zmin, b.zmax]


def difference_volume(left, right):
    return left.cut(right).Volume() + right.cut(left).Volume()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verified_rex_shaft(shaft, report):
    """Check the shape against documented REX geometry without changing it."""
    radius = 3.5 / math.cos(math.pi / 6)
    vertices = [
        (radius * math.cos(math.pi / 6 + k * math.pi / 3),
         radius * math.sin(math.pi / 6 + k * math.pi / 3))
        for k in range(6)
    ]
    nominal = cq.Workplane("XY").polyline(vertices).close().extrude(45.5).val()
    nominal = nominal.intersect(cq.Solid.makeCylinder(4, 45.5))
    nominal = nominal.rotate((0, 0, 0), (0, 0, 1), -15)
    nominal = nominal.rotate((0, 0, 0), (1, 0, 0), -90).translate((XC, 66, ZC))
    rear_section = shaft.intersect(box(20, 45.5, 20, XC - 10, 66, ZC - 10))
    profile_error = difference_volume(rear_section, nominal)
    require(profile_error < VOL_TOL, "C30 does not match nominal 8 mm REX profile")
    rear_bearing = read_shape("P13_608_2RS_103.5")
    rear_interference = shaft.intersect(rear_bearing).Volume()
    require(rear_interference < VOL_TOL, "C30 interferes with nominal rear bearing")

    # Preserve rear insertion for the manufacturer's non-split REX hub. Clamp
    # slots flex; its body is not two separable halves for radial installation.
    hub = read_shape("P03_REX_Sonic_hub")
    samples = []
    for offset in range(0, 61, 2):
        samples.append({"hub_rear_offset_mm": offset,
                        "interference_mm3": shaft.intersect(hub.translate((0, offset, 0))).Volume()})
    maximum = max(s["interference_mm3"] for s in samples)
    seated_overlap = samples[0]["interference_mm3"]
    # The imported manufacturer hub has a tiny inherited seated overlap with
    # the nominal shaft. Preserve and report it, testing that insertion adds
    # no obstruction above that measured baseline; do not label it zero-fit.
    require(maximum <= seated_overlap + VOL_TOL,
            "Sonic hub insertion adds an obstruction above its seated CAD-fit baseline")
    # Show why filling the last bearing segment to full round is not a repair.
    filled = shaft.fuse(cylinder(4, 8, 103.5))
    round_samples = [filled.intersect(hub.translate((0, n, 0))).Volume()
                     for n in range(0, 61, 2)]
    require(max(round_samples) > 0.01, "Full-round insertion obstruction not reproduced")
    report["shaft_interface"] = {
        "decision": "Retain C30 shape. Correct documentation to preserve ground outer arcs of REX, not a full cylindrical rear journal.",
        "geometry_changed": False,
        "supplier_nominal_profile_match_difference_mm3": profile_error,
        "rear_bearing_nominal_interference_mm3": rear_interference,
        "sonic_hub_insertion_samples": samples,
        "sonic_hub_seated_inherited_overlap_mm3": seated_overlap,
        "sonic_hub_insertion_max_interference_mm3": maximum,
        "sonic_hub_additional_insertion_interference_mm3": max(0.0, maximum - seated_overlap),
        "rejected_full_round_rear_journal_max_insertion_interference_mm3": max(round_samples),
        "limits": "Nominal geometry and assembly compatibility only; inherited manufacturer hub CAD-fit overlap is explicitly reported, not certified as zero. Supplier compatibility does not certify a custom shaft material, tolerances, fatigue life, or bearing contact stress.",
    }


def repair_spacer(name, y, length, shaft, key, report):
    original = read_shape(name)
    require(len(original.Solids()) == 2, name + ": detached-cap defect not reproduced")
    # Old notch stops at radius 5.6 while OD is radius 5.7. Extend it beyond the
    # OD to produce one manufacturable C-shaped piece with the same functional
    # main solid and no unsupported outer cap.
    cutter = box(3.3, length + 2, 8.0, XC - 1.65, y - 1, ZC + 2.3)
    cutter = cutter.rotate((XC, 0, ZC), (XC, 1, ZC), KEY_PHASE_DEG)
    fixed = original.cut(cutter).clean()
    require(fixed.isValid(), name + ": invalid repaired shape")
    require(len(fixed.Solids()) == 1, name + ": repaired spacer is not a single solid")
    removed = original.cut(fixed).Volume()
    added = fixed.cut(original).Volume()
    require(removed > 0 and added < VOL_TOL, name + ": repair must only remove the cap")
    main_original = max(original.Solids(), key=lambda shape: shape.Volume())
    main_difference = difference_volume(fixed, main_original)
    require(main_difference < VOL_TOL, name + ": functional main geometry changed")
    shaft_interference = fixed.intersect(shaft).Volume()
    key_interference = fixed.intersect(key).Volume()
    require(shaft_interference < VOL_TOL and key_interference < VOL_TOL,
            name + ": shaft/key interference")
    # Test loading along the bare keyed shaft; other stack parts load in sequence.
    max_insertion_overlap = 0.0
    for target_y in range(-25, 130, 5):
        candidate = fixed.translate((0, target_y - y, 0))
        max_insertion_overlap = max(max_insertion_overlap,
                                    candidate.intersect(shaft).Volume(),
                                    candidate.intersect(key).Volume())
    require(max_insertion_overlap < VOL_TOL, name + ": axial loading is obstructed")
    brep_path = GEOMETRY / (name + ".brep")
    step_path = MANUFACTURING / (name + ".step")
    fixed.exportBrep(str(brep_path))
    cq.exporters.export(fixed, str(step_path))
    reloaded = cq.Shape.importBrep(str(brep_path))
    require(reloaded.isValid() and len(reloaded.Solids()) == 1, name + ": BREP round-trip invalid")
    step_reloaded = cq.importers.importStep(str(step_path)).val()
    require(step_reloaded.isValid() and len(step_reloaded.Solids()) == 1, name + ": STEP round-trip invalid")
    require(difference_volume(fixed, step_reloaded) < VOL_TOL, name + ": STEP round-trip changed geometry")
    report["spacers"].append({
        "name": name,
        "old_solid_count": len(original.Solids()),
        "new_solid_count": len(fixed.Solids()),
        "valid": fixed.isValid(),
        "removed_detached_cap_mm3": removed,
        "added_volume_mm3": added,
        "difference_from_original_functional_solid_mm3": main_difference,
        "shaft_interference_mm3": shaft_interference,
        "key_interference_mm3": key_interference,
        "sampled_axial_loading_max_interference_mm3": max_insertion_overlap,
        "brep_and_step_round_trip": "PASS",
    })
    return fixed


def main():
    GEOMETRY.mkdir(parents=True, exist_ok=True)
    MANUFACTURING.mkdir(parents=True, exist_ok=True)
    rows = {r["name"]: r for r in json.loads((OLD / "Editable_Master" / "parts.json").read_text())}
    report = {"status": "RUNNING", "revision": "C", "sources": SOURCES, "spacers": []}
    patches = []
    shaft = read_shape("C30_Keyed_REX_countershaft")
    key = read_shape("P11_Parallel_key_3x3x46")
    verified_rex_shaft(shaft, report)
    # Shape is inherited: only the ambiguous manufacturing language changes.
    shaft_metadata = dict(rows["C30_Keyed_REX_countershaft"])
    shaft_metadata["note"] = (
        "L102.5; keyseat 3 P9 x 1.6 deep, 47 long. Rear 45.5 mm is REX: "
        "six flats 7.00 +/-0.03 AF intersect the original diameter-8 h6 ground envelope. "
        "Preserve the front round journal and the six original ground outer arcs at the rear bearing. "
        "Do not replace the rear REX section with a full round journal; the Sonic hub loads from the rear. "
        "Verify fit on the actual purchased hub and bearing before final assembly."
    )
    patches.append({"name": shaft_metadata["name"], "geometry_changed": False,
                    "inherit_geometry_from": str(OLD_GEOMETRY / (shaft_metadata["name"] + ".brep")),
                    "metadata": shaft_metadata})
    for suffix, y, length in SPACERS:
        name = "P12_Shaft_spacer_" + suffix
        fixed = repair_spacer(name, y, length, shaft, key, report)
        metadata = dict(rows[name])
        metadata.update({"solids": 1, "volume": fixed.Volume(), "bbox": bounds(fixed)})
        metadata["note"] = (
            f"Diameter 8.1 bore, diameter 11.4 OD, length {length:g}. "
            "Mill a 3.3-wide axial key-clearance notch fully open to the OD and through the entire length. "
            "The finished part is one C-shaped solid; leave no detached outer cap. "
            "Nominal key side clearance 0.15 each side. Deburr; keep thrust faces flat. "
            "Do not clamp the bearing outer ring."
        )
        patches.append({"name": name, "geometry_changed": True,
                        "geometry": str(GEOMETRY / (name + ".brep")),
                        "step": str(MANUFACTURING / (name + ".step")), "metadata": metadata})
    report["status"] = "PASS"
    (MANUFACTURING / "drivetrain_repairs.json").write_text(
        json.dumps({"revision": "C", "patches": patches, "sources": SOURCES}, indent=2), encoding="utf-8")
    (MANUFACTURING / "drivetrain_verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"status": "PASS", "replacement_solids": 4,
                      "shaft_shape_retained": True, "metadata_patches": len(patches),
                      "report": str(MANUFACTURING / "drivetrain_verification.json")}, indent=2))


if __name__ == "__main__":
    main()
