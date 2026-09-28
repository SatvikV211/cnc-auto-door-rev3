"""Fusion entry point: add the RevC_CAD_Source folder in Scripts and Add-Ins.

Builds a constrained native Fusion assembly from the verified final STEP.
Uses Fusion's built-in Python/API and the standard library. Creates native
rigid groups, installation joints, door/shaft joints and transmission links.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import traceback
import zipfile

import adsk.core
import adsk.fusion

HERE = Path(__file__).resolve().parent
STEP_PATH = HERE.parent / "Satvik_V_CNC_AutoDoor_Assembly_RevC.step"


def sha256(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def verified_parts():
    if not STEP_PATH.is_file():
        raise RuntimeError(
            "The final STEP file was not found beside the RevC_CAD_Source folder.\n"
            "Extract the complete submission ZIP and keep the CAD folder together.\n\n"
            "Expected: " + str(STEP_PATH)
        )
    manifest = json.loads((HERE / "source_manifest.json").read_text(encoding="utf-8"))
    if sha256(STEP_PATH) != manifest["final_step_sha256"]:
        raise RuntimeError("The STEP differs from the verified final Rev C file. Use the STEP supplied with this source package.")
    archive = HERE / "RevC_geometry_inputs.zip"
    if sha256(archive) != manifest["source_file_hashes"]["RevC_geometry_inputs.zip"]:
        raise RuntimeError("The component input archive differs from the verified package.")
    with zipfile.ZipFile(archive) as bundle:
        parts_bytes = bundle.read("parts.json")
    if hashlib.sha256(parts_bytes).hexdigest() != manifest["input_member_hashes"]["parts.json"]:
        raise RuntimeError("The component inventory checksum differs from the verified package.")
    rows = json.loads(parts_bytes)
    if len(rows) != 155 or sum(row["solids"] for row in rows) != 245:
        raise RuntimeError("Unexpected Rev C component inventory.")
    return rows


def check_import(root, rows):
    expected = {row["name"]: row["solids"] for row in rows}
    found = {}
    unexpected = []
    if root.bRepBodies.count:
        raise RuntimeError("Imported bodies were placed outside named components; inspect the new document.")
    for index in range(root.allOccurrences.count):
        component = root.allOccurrences.item(index).component
        if component.bRepBodies.count == 0:
            continue  # STEP assembly containers have no bodies of their own.
        name = component.name
        if name not in expected:
            unexpected.append(name)
            continue
        if name in found:
            raise RuntimeError("Duplicate imported component: " + name)
        found[name] = sum(
            1 for body_index in range(component.bRepBodies.count)
            if component.bRepBodies.item(body_index).isSolid
        )
    missing = sorted(set(expected) - set(found))
    mismatched = [name for name in found if found[name] != expected[name]]
    if unexpected or missing or mismatched:
        raise RuntimeError(
            "Fusion opened the STEP, but its imported inventory needs inspection.\n"
            "Missing: " + ", ".join(missing[:8]) + "\n"
            "Unexpected: " + ", ".join(unexpected[:8]) + "\n"
            "Solid-count mismatch: " + ", ".join(mismatched[:8])
        )
    return len(found), sum(found.values())


def run(context):
    ui = None
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        rows = verified_parts()
        spec = importlib.util.spec_from_file_location("revc_native_motion", HERE / "fusion_motion.py")
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        native.run(context, verified_rows=rows)
    except Exception:
        details = traceback.format_exc()
        if ui:
            ui.messageBox("Rev C CAD could not be fully loaded and checked.\n\n" + details, "Rev C CAD loader")
        else:
            print(details)
