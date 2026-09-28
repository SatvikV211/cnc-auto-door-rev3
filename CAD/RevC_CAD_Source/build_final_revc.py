"""Rebuild the submitted Rev C STEP from the frozen, verified CAD inputs.

Portable packaging entry point prepared 12 September 2026. The original Rev C
integration and repair scripts are preserved in original_scripts/. This entry
point uses the completed Rev C BREP snapshot and its recorded placement rules,
so it does not depend on the mutable, earlier working directory.

Python 3.12; dependencies are pinned in requirements.txt. Run --help for options.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback
import zipfile

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def check_inputs():
    manifest = json.loads((HERE / "source_manifest.json").read_text(encoding="utf-8"))
    for relative, expected in manifest["source_file_hashes"].items():
        if digest(HERE / relative) != expected:
            raise RuntimeError("Source checksum changed: " + relative)
    archive = HERE / "RevC_geometry_inputs.zip"
    with zipfile.ZipFile(archive) as bundle:
        if set(bundle.namelist()) != set(manifest["input_member_hashes"]):
            raise RuntimeError("Input archive inventory changed")
        for relative, expected in manifest["input_member_hashes"].items():
            if hashlib.sha256(bundle.read(relative)).hexdigest() != expected:
                raise RuntimeError("Input checksum changed: " + relative)
    print("Source checksums PASS: 155 frozen Rev C component inputs", flush=True)
    return manifest


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-inputs", action="store_true", help="Check all inputs without loading the CAD engine")
    parser.add_argument("--output", type=Path, default=HERE.parent / "Rebuilt_RevC" / "Satvik_V_CNC_AutoDoor_Assembly_RevC.step")
    parser.add_argument("--reference-step", type=Path, help="Also compare geometry, names and colors against the submitted STEP")
    args = parser.parse_args()
    manifest = check_inputs()
    if args.check_inputs:
        return
    if args.output.exists():
        raise FileExistsError("Choose a new --output path; file already exists: " + str(args.output))

    import cadquery as cq
    original = load_module("revc_original_integration", HERE / "original_scripts" / "integrate_revc.py")
    placement = load_module("revc_frozen_placement", HERE / "placement.py")
    assembly = cq.Assembly(name="Satvik_V_RevC_Review_L1500_S1100")
    expected = {}
    with tempfile.TemporaryDirectory(prefix="revc_cad_inputs_") as temporary:
        working = Path(temporary).resolve()
        with zipfile.ZipFile(HERE / "RevC_geometry_inputs.zip") as bundle:
            for member in bundle.infolist():
                resolved = (working / member.filename).resolve()
                if not resolved.is_relative_to(working):
                    raise RuntimeError("Unsafe input path: " + member.filename)
                bundle.extract(member, working)
        rows = json.loads((working / "parts.json").read_text(encoding="utf-8"))
        original.require(len(rows) == 155, "Expected 155 named components")
        configuration = placement.state(250, 250, stroke=1100, fraction=0)
        original.require(configuration == manifest["configuration_mm"], "Review configuration changed")
        for index, row in enumerate(rows):
            if index % 25 == 0:
                print("Loading Rev C component", index, "/", len(rows), flush=True)
            shape = cq.Shape.importBrep(str(working / "geometry" / (row["name"] + ".brep")))
            properties = original.properties(shape)
            original.require(properties["valid"], "Invalid input: " + row["name"])
            original.require(properties["solids"] == row["solids"], "Solid count changed: " + row["name"])
            original.require(abs(properties["volume_mm3"] - row["volume"]) <= max(1e-5, row["volume"] * 1e-9), "Volume changed: " + row["name"])
            original.require(max(abs(a-b) for a, b in zip(properties["bbox_mm"], row["bbox"])) <= 1e-4, "Bounds changed: " + row["name"])
            if row["custom"]:
                original.require(properties["solids"] == 1, "Custom part is disconnected: " + row["name"])
            posed = placement.posed({**row, "shape": shape}, configuration)
            original.require(row["name"] not in expected, "Duplicate component name")
            expected[row["name"]] = posed
            assembly.add(posed, name=row["name"], color=cq.Color(*row["color"]))

        original.require(sum(row["solids"] for row in rows) == 245, "Expected 245 solids")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        print("Exporting", str(args.output), flush=True)
        assembly.save(str(args.output), exportType="STEP", mode="default")
        comparisons = []
        documents = []
        paths = [args.output] + ([args.reference_step] if args.reference_step else [])
        for path in paths:
            print("Reopening and verifying", str(path), flush=True)
            actual, total, document, reader = original.read_step_components(path)
            documents.append((document, reader))
            checks, warnings = original.compare_step(expected, actual, rows)
            original.require(len(total.Solids()) == 245, "STEP total solid count changed")
            comparisons.append({
                "path": str(path.resolve()), "sha256": digest(path),
                "named_components": len(checks), "solids": len(total.Solids()),
                "geometry_status": "PASS", "color_status": "WARNINGS" if warnings else "PASS",
                "bbox_mm": original.bounds(total), "color_warnings": warnings,
                "max_bbox_error_mm": max(check["bbox_max_error_mm"] for check in checks),
                "max_centroid_error_mm": max(check["center_max_error_mm"] for check in checks),
            })
        report = {
            "status": "PASS_WITH_COLOR_WARNINGS" if any(item["color_warnings"] for item in comparisons) else "PASS",
            "source_basis": "Frozen final Rev C component geometry and recorded placement functions",
            "configuration_mm": configuration, "checks": comparisons,
            "note": "STEP timestamps/serialization may change file hashes; geometry, names, placements and colors are checked separately.",
        }
        report_path = args.output.with_suffix(".verification.json")
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    # Match the original build's explicit exit after successful writes/checks;
    # avoids an OCP/VTK interpreter teardown failure on the original Windows host.
    code = 0
    try:
        main()
    except SystemExit as exc:
        code = exc.code or 0
    except Exception:
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
