"""Create a self-contained Rev C geometry inventory and a named review STEP.

Rev B files are read-only. Both independent repair reports must pass before
integration. STEP stores geometry, names, colors and placements, not native
Fusion joints or released drawing annotations.
"""

from __future__ import annotations

import ast
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".cad-deps"))
import cadquery as cq
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_ChildIterator, TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorGen, XCAFDoc_ColorSurf

SOURCE = ROOT / "output" / "Satvik_V_Adjustable_Assembly_RevB"
TARGET = ROOT / "output" / "Satvik_V_Adjustable_Assembly_RevC"
SOURCE_GEOMETRY = SOURCE / "Editable_Master" / "Geometry"
MASTER = TARGET / "Editable_Master"
GEOMETRY = MASTER / "Geometry"
MANUFACTURING = TARGET / "Manufacturing"
VERIFICATION = TARGET / "Verification"
CAD = TARGET / "CAD"
STEP_NAME = "Review_L1500_S1100_RevC.step"
POSITION_TOL_MM = 1e-4
RELATIVE_VOLUME_TOL = 1e-7
COLOR_TOL = 2e-6


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")


def bounds(shape):
    b = shape.BoundingBox()
    return [b.xmin, b.xmax, b.ymin, b.ymax, b.zmin, b.zmax]


def properties(shape):
    center = shape.Center()
    return {"solids": len(shape.Solids()), "valid": shape.isValid(),
            "volume_mm3": shape.Volume(), "bbox_mm": bounds(shape),
            "center_mm": [center.x, center.y, center.z],
            "faces": len(shape.Faces())}


def source_placement_functions():
    """Use actual source logic, without importing its side-effectful builder."""
    path = ROOT / "scripts" / "revb" / "build_adjustable.py"
    source = ast.parse(path.read_text(encoding="utf-8"))
    functions = [node for node in source.body
                 if isinstance(node, ast.FunctionDef) and node.name in ("state", "posed")]
    require(len(functions) == 2, "Source state/posed functions missing")
    namespace = {"math": math, "PITCH": math.pi, "XC": 280.0, "ZC": 34.2}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), namespace)
    return namespace["state"], namespace["posed"], path, ast.unparse(ast.Module(body=functions, type_ignores=[]))


def load_patches():
    tray_report_path = MANUFACTURING / "Tray_repair_verification.json"
    tray_parts_path = MANUFACTURING / "Tray_repair_parts.json"
    drive_report_path = MANUFACTURING / "drivetrain_verification.json"
    drive_parts_path = MANUFACTURING / "drivetrain_repairs.json"
    for path in [tray_report_path, tray_parts_path, drive_report_path, drive_parts_path]:
        require(path.is_file(), "Repair prerequisite is not complete: " + str(path))
    tray_report = json.loads(tray_report_path.read_text())
    drive_report = json.loads(drive_report_path.read_text())
    require(tray_report["new_material_interferences"] == [], "Tray clearance repair failed")
    require(tray_report["configuration_count"] == len(tray_report["cases_mm"]) > 0,
            "Tray report has no complete state list")
    require(drive_report["status"] == "PASS", "Drivetrain repair failed")
    require(tray_parts_path.stat().st_mtime >= tray_report_path.stat().st_mtime,
            "Tray patch manifest predates its verification report")
    patches = {}
    for row in json.loads(tray_parts_path.read_text()):
        name = row["name"]
        patches[name] = {"metadata": row, "geometry_changed": True,
                         "geometry": GEOMETRY / (name + ".brep"), "repair": "tray"}
    require(len(patches) == 4, "Expected four tray/lid patches")
    for patch in json.loads(drive_parts_path.read_text())["patches"]:
        name = patch["name"]
        require(name not in patches, "Overlapping repair ownership: " + name)
        patches[name] = {"metadata": patch["metadata"],
                         "geometry_changed": patch["geometry_changed"],
                         "geometry": Path(patch.get("geometry", patch.get("inherit_geometry_from"))),
                         "repair": "drivetrain"}
    require(len(patches) == 9, "Expected nine total component metadata patches")
    prerequisite_paths = [tray_report_path, tray_parts_path, drive_report_path, drive_parts_path]
    return patches, [{"path": str(path.relative_to(TARGET)), "sha256": sha256(path)}
                     for path in prerequisite_paths]


def label_name(label):
    value = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), value):
        return value.Get().ToExtString()
    return ""


def read_step_components(path):
    """Read names, colors and actual shapes from the exported XCAF assembly."""
    document = TDocStd_Document(TCollection_ExtendedString("RevC verification"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(True)
    require(reader.ReadFile(str(path)) == IFSelect_RetDone, "Cannot reopen exported STEP")
    require(reader.Transfer(document), "Cannot transfer reopened STEP")
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool_s(document.Main())
    roots = TDF_LabelSequence()
    shape_tool.GetFreeShapes(roots)
    require(roots.Length() == 1, "Expected one free assembly root in STEP")
    root_label = roots.Value(1)
    assembly_shape = cq.Shape.cast(shape_tool.GetShape_s(root_label))
    children = TDF_LabelSequence()
    require(shape_tool.GetComponents_s(root_label, children), "STEP root has no components")
    result = {}
    for index in range(1, children.Length() + 1):
        label = children.Value(index)
        referred = TDF_Label()
        has_reference = shape_tool.GetReferredShape_s(label, referred)
        name = label_name(label)
        if not name and has_reference:
            name = label_name(referred)
        require(name and name not in result, "Missing or duplicate reopened component name: " + name)
        shape = cq.Shape.cast(shape_tool.GetShape_s(label))
        colors = []
        for candidate in ([label, referred] if has_reference else [label]):
            for kind in [XCAFDoc_ColorSurf, XCAFDoc_ColorGen]:
                value = Quantity_Color()
                if color_tool.GetColor_s(candidate, kind, value):
                    colors.append([value.Red(), value.Green(), value.Blue()])
        color_scope = "component_label"
        if not colors:
            # STEP can carry a compound's uniform color on its constituent
            # solids/faces instead of the top-level component label.
            color_scope = "descendant_labels_or_subshapes"
            for candidate in ([label, referred] if has_reference else [label]):
                iterator = TDF_ChildIterator(candidate, True)
                while iterator.More():
                    for kind in [XCAFDoc_ColorSurf, XCAFDoc_ColorGen]:
                        value = Quantity_Color()
                        if color_tool.GetColor_s(iterator.Value(), kind, value):
                            colors.append([value.Red(), value.Green(), value.Blue()])
                    iterator.Next()
            for solid in shape.Solids():
                for kind in [XCAFDoc_ColorSurf, XCAFDoc_ColorGen]:
                    value = Quantity_Color()
                    if color_tool.GetColor(solid.wrapped, kind, value):
                        colors.append([value.Red(), value.Green(), value.Blue()])
        result[name] = {"shape": shape, "colors": colors, "color_scope": color_scope}
    # Hold the document/reader until all shape comparisons finish.
    return result, assembly_shape, document, reader


def compare_step(expected, actual, rows):
    require(set(expected) == set(actual), "Export/reimport component-name inventory changed")
    source_rows = {row["name"]: row for row in rows}
    comparisons = []
    color_warnings = []
    for index, (name, shape) in enumerate(expected.items()):
        if index % 25 == 0:
            print("STEP named-component verification", index, "/", len(expected), flush=True)
        before = properties(shape)
        after = properties(actual[name]["shape"])
        require(after["valid"], "Reopened STEP component invalid: " + name)
        require(before["solids"] == after["solids"], "STEP solid count changed: " + name)
        bbox_error = max(abs(a - b) for a, b in zip(before["bbox_mm"], after["bbox_mm"]))
        center_error = max(abs(a - b) for a, b in zip(before["center_mm"], after["center_mm"]))
        volume_error = abs(before["volume_mm3"] - after["volume_mm3"])
        require(bbox_error <= POSITION_TOL_MM, "STEP bounding box changed: " + name)
        require(center_error <= POSITION_TOL_MM, "STEP centroid changed: " + name)
        require(volume_error <= max(1e-5, before["volume_mm3"] * RELATIVE_VOLUME_TOL),
                "STEP volume changed: " + name)
        colors = actual[name]["colors"]
        # CadQuery converts source sRGB triples into an RGBA wrapper whose
        # GetRGB result is the same linear Quantity_Color used by this reader.
        original_color = cq.Color(*source_rows[name]["color"]).wrapped.GetRGB()
        wanted = [original_color.Red(), original_color.Green(), original_color.Blue()]
        color_error = max((abs(a-b) for color in colors for a,b in zip(wanted,color)), default=None)
        color_verified = color_error is not None and color_error <= COLOR_TOL
        if not color_verified:
            color_warnings.append({"name": name,
                                   "reason": "No explicit component/descendant color found" if not colors else "Reopened color differs",
                                   "expected_linear_rgb": wanted, "found_linear_rgb": colors,
                                   "max_color_error": color_error})
        comparisons.append({"name": name, "solids": after["solids"], "valid": True,
                            "bbox_max_error_mm": bbox_error, "center_max_error_mm": center_error,
                            "volume_error_mm3": volume_error, "color_max_error": color_error,
                            "color_verified": color_verified,
                            "color_assignment_scope": actual[name]["color_scope"],
                            "color_assignments_checked": len(colors)})
    return comparisons, color_warnings


def main(verify_existing=False):
    patches, prerequisites = load_patches()
    for directory in [MASTER, GEOMETRY, MANUFACTURING, VERIFICATION, CAD]:
        directory.mkdir(parents=True, exist_ok=True)
    source_manifest = SOURCE / "Editable_Master" / "parts.json"
    source_manifest_hash = sha256(source_manifest)
    original_rows = json.loads(source_manifest.read_text())
    require(len(original_rows) == 155, "Unexpected source component count")
    require(len({r["name"] for r in original_rows}) == 155, "Duplicate source component names")
    require(set(patches) <= {r["name"] for r in original_rows}, "Patch introduces a new assembly item")
    source_state, source_pose, rule_path, rule_text = source_placement_functions()
    configuration = source_state(250, 250, stroke=1100, fraction=0)
    created = datetime.now(timezone.utc).isoformat()
    dump(VERIFICATION / "Integration_verification.json",
         {"status": "RUNNING", "created_utc": created, "revision": "C"})
    rows, records, posed_shapes = [], [], {}
    assembly = cq.Assembly(name="Satvik_V_RevC_Review_L1500_S1100")
    for index, old_row in enumerate(original_rows):
        if index % 25 == 0:
            print("Integrating and validating BREP", index, "/", len(original_rows), flush=True)
        name = old_row["name"]
        patch = patches.get(name)
        row = dict(patch["metadata"] if patch else old_row)
        changed = bool(patch and patch["geometry_changed"])
        input_path = patch["geometry"] if changed else SOURCE_GEOMETRY / (name + ".brep")
        require(input_path.is_file(), "Missing component source: " + str(input_path))
        require(row["group"] == old_row["group"], "Patch changed motion group: " + name)
        require(row["color"] == old_row["color"], "Patch changed established color: " + name)
        original_path = SOURCE_GEOMETRY / (name + ".brep")
        original_hash = sha256(original_path)
        input_hash = sha256(input_path)
        output_path = GEOMETRY / (name + ".brep")
        if input_path.resolve() != output_path.resolve():
            shutil.copy2(input_path, output_path)
        require(sha256(output_path) == input_hash, "Self-contained BREP copy mismatch: " + name)
        shape = cq.Shape.importBrep(str(output_path))
        observed = properties(shape)
        require(observed["valid"], "Invalid BREP component: " + name)
        require(observed["solids"] == row["solids"], "BREP/metadata solid mismatch: " + name)
        require(abs(observed["volume_mm3"] - row["volume"]) <= max(1e-5, row["volume"] * 1e-9),
                "BREP/metadata volume mismatch: " + name)
        require(max(abs(a-b) for a,b in zip(observed["bbox_mm"],row["bbox"])) <= POSITION_TOL_MM,
                "BREP/metadata bounding box mismatch: " + name)
        if row["custom"]:
            require(observed["solids"] == 1, "Custom component remains disconnected: " + name)
        row.update(revision="C", geometry_revision="C" if changed else "B")
        rows.append(row)
        posed = source_pose({**row, "shape": shape}, configuration)
        posed_shapes[name] = posed
        assembly.add(posed, name=name, color=cq.Color(*row["color"]))
        records.append({"name": name, "group": row["group"],
                        "geometry_changed": changed, "metadata_changed": patch is not None,
                        "repair": patch["repair"] if patch else None,
                        "revb_geometry_sha256": original_hash,
                        "revc_geometry": str(output_path.relative_to(TARGET)),
                        "revc_geometry_sha256": input_hash, "geometry_properties": observed,
                        "review_pose_bbox_mm": bounds(posed)})
    require(len(rows) == 155, "Integrated inventory count is not 155")
    require(sum(r["solids"] for r in rows) == 245, "Integrated solid inventory is not 245")
    dump(MASTER / "parts.json", rows)
    # Snapshot executable function text as provenance, not a new joint solver.
    dump(MASTER / "Review_placement_definition.json", {
        "units": "mm", "configuration": configuration, "source_revision": "B",
        "source_functions": rule_text, "native_joint_solver": False,
        "description": "Geometry is already in source assembly coordinates; functions apply installation and operating placements. The review STEP is a static geometry snapshot."})
    with (MANUFACTURING / "Parts_and_processes.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Part", "Quantity", "Category", "Manufacturing_process", "Assembly_application", "Geometry_revision"])
        for row in rows:
            writer.writerow([row["name"], 1, "Custom" if row["custom"] else "Commercial / standard",
                             row["process"], row["note"], row["geometry_revision"]])

    step_path = CAD / STEP_NAME
    if not verify_existing:
        print("Exporting named/color Rev C review assembly STEP", flush=True)
        assembly.save(str(step_path), exportType="STEP", mode="default")
    else:
        print("Verifying previously exported STEP against every current component", flush=True)
    require(step_path.is_file() and step_path.stat().st_size > 0, "STEP export missing")
    print("Reopening STEP to verify names, colors and geometry", flush=True)
    reopened, reopened_shape, document, reader = read_step_components(step_path)
    checks, color_warnings = compare_step(posed_shapes, reopened, rows)
    require(len(reopened_shape.Solids()) == 245, "Reopened whole STEP solid count mismatch")
    overall = bounds(reopened_shape)
    require(abs(overall[0]) <= POSITION_TOL_MM and abs(overall[1] - 1500) <= POSITION_TOL_MM,
            "Reopened STEP length is not 1500 mm")
    # Verify source immutability after the full integration/export operation.
    for record in records:
        require(sha256(SOURCE_GEOMETRY / (record["name"] + ".brep")) == record["revb_geometry_sha256"],
                "Rev B source changed during integration: " + record["name"])
    require(sha256(source_manifest) == source_manifest_hash, "Rev B manifest changed during integration")
    report = {
        "status": "PASS_WITH_COLOR_WARNINGS" if color_warnings else "PASS",
        "created_utc": created, "revision": "C",
        "classification": "DESIGN REVIEW - NOT PRODUCTION RELEASED",
        "native_fusion_joints": False,
        "existing_export_reused_for_verification": verify_existing,
        "configuration_mm": configuration, "source_named_parts": len(original_rows),
        "source_solid_count": sum(row["solids"] for row in original_rows),
        "integrated_named_parts": len(rows), "integrated_solid_count": 245,
        "reopened_step_named_parts": len(reopened), "reopened_step_solid_count": len(reopened_shape.Solids()),
        "all_custom_parts_single_solid": True, "all_brep_components_valid": True,
        "geometry_verification_status": "PASS",
        "color_verification_status": "WARNINGS" if color_warnings else "PASS",
        "color_warnings": color_warnings,
        "reopened_step_bbox_mm": overall, "reopened_component_comparisons": checks,
        "geometry_changed_names": [record["name"] for record in records if record["geometry_changed"]],
        "metadata_changed_names": [record["name"] for record in records if record["metadata_changed"]],
        "source_files_unchanged": True,
        "verification_scope": "All 155 BREP components checked for validity, solids, volume and bounds; all 155 named STEP components reopened and checked for validity, solid count, volume, centroid and bounds. Explicit component or descendant RGB assignments checked separately; unresolved colors are warnings, never geometry passes. Tray additions and drivetrain repairs have their own prerequisite reports.",
        "not_certified": ["Native Fusion joints", "All-pair existing interference", "Continuous collision sweep",
                          "Strength or fatigue", "Weld procedure or distortion", "Physical fits and tolerances",
                          "Coolant sealing", "Machine installation", "Released production drawings"],
    }
    dump(VERIFICATION / "Integration_verification.json", report)
    dump(MASTER / "provenance.json", {
        "revision": "C", "created_utc": created, "classification": report["classification"],
        "revb_manifest": str(source_manifest), "revb_manifest_sha256": source_manifest_hash,
        "revc_manifest": "Editable_Master/parts.json", "revc_manifest_sha256": sha256(MASTER / "parts.json"),
        "placement_rule_source": str(rule_path), "placement_rule_source_sha256": sha256(rule_path),
        "integration_script_sha256": sha256(Path(__file__)), "repair_prerequisites": prerequisites,
        "assembly_step": str(step_path.relative_to(TARGET)), "assembly_step_sha256": sha256(step_path),
        "verification_report_sha256": sha256(VERIFICATION / "Integration_verification.json"),
        "parts": records})
    print(json.dumps({"status": report["status"], "named_parts": 155, "solids": 245,
                      "reopened_named_geometry_verified": len(checks),
                      "reopened_colors_verified": sum(c["color_verified"] for c in checks),
                      "color_warnings": color_warnings, "step": str(step_path)}, indent=2), flush=True)


if __name__ == "__main__":
    # OCP/VTK can crash at interpreter teardown on this host. All checks and file
    # writes finish before this explicit exit; exceptions produce a failure code.
    code = 0
    try:
        require(all(arg == "--verify-existing" for arg in sys.argv[1:]), "Unknown script argument")
        main(verify_existing="--verify-existing" in sys.argv)
    except Exception:
        code = 1
        traceback.print_exc()
        if VERIFICATION.is_dir():
            dump(VERIFICATION / "Integration_verification.json",
                 {"status": "FAIL", "revision": "C", "error": traceback.format_exc()})
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
