"""Run inside Fusion: Utilities > Scripts and Add-Ins > add this folder > Run.

Uses the verified Rev C L1500 STEP and frozen component manifest.
Creates a NEW document, verifies native assembly motion and exports a local F3D.
No network server, external Python installation, or pip dependencies are needed.
"""
import importlib.util
import json
import math
from pathlib import Path
import time
import traceback
import zipfile

import adsk.core
import adsk.fusion

HERE = Path(__file__).resolve().parent
BUILD_ROOT = HERE.parents[2] / "Fusion_builds"
BUILD_DIR = BUILD_ROOT / time.strftime("%Y%m%d_%H%M%S")
SPEC = importlib.util.spec_from_file_location("cnc_door_configuration", HERE / "configuration.py")
cfg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cfg)
ATTR = "CNC_Auto_Door_RevC"
SETUP_NAMES = ("SETUP - Middle enclosure slide", "SETUP - Inner enclosure slide")
REP = {
    "fixed": "C01_Telescopic_tray",
    "stage1": "C02_Telescopic_tray",
    "stage2": "C03_Telescopic_tray",
    "carriage": "C31_Front_bearing_and_door_link",
    "rotor": "C30_Keyed_REX_countershaft",
    "input": "P01b_Motor_output_shaft",
}
LABEL = {
    "fixed": "01 Fixed enclosure, rack and installed mounts",
    "stage1": "02 Middle section and aligned rack",
    "stage2": "03 Inner section and aligned rack",
    "carriage": "04 Door carriage and motor housing",
    "rotor": "05 Countershaft, three pinions and bevel wheel",
    "input": "06 Motor output shaft and bevel pinion",
}


def require(value, message):
    if not value:
        raise RuntimeError(message)
    return value


def items(collection):
    return [collection.item(i) for i in range(collection.count)]


def log(message):
    print(message, flush=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    with (BUILD_DIR / "build_progress.log").open("a", encoding="utf-8") as stream:
        stream.write(time.strftime("%H:%M:%S ") + message + "\n")
    adsk.doEvents()


def match_parts(root, rows):
    """Match exact component names; reject unknown bodies and ambiguity."""
    require(root.bRepBodies.count == 0, "Unexpected root-owned geometry outside named components")
    wanted = {row["name"]: row for row in rows}
    found = {}
    unexpected = []
    for occ in items(root.allOccurrences):
        name = occ.component.name
        if name in wanted:
            require(name not in found, "Duplicate imported component: " + name)
            found[name] = occ
        elif occ.component.bRepBodies.count:
            unexpected.append(name)
    require(not unexpected, "Unmapped imported geometry: " + ", ".join(unexpected))
    require(set(found) == set(wanted), "Missing STEP components: " + ", ".join(sorted(set(wanted) - set(found))))
    for row in rows:
        bodies = items(found[row["name"]].component.bRepBodies)
        count = sum(1 for body in bodies if body.isSolid)
        require(count == row["solids"], "Solid count mismatch for %s: %s versus %s" % (row["name"], count, row["solids"]))
    return found


def datum(occ, world_mm, label):
    """A persistent component-owned point, returned in root assembly context."""
    comp = occ.component
    point = adsk.core.Point3D.create(*(v / 10 for v in world_mm))
    inverse = occ.transform2.copy()
    require(inverse.invert(), "Cannot invert occurrence transform")
    point.transformBy(inverse)
    plane = comp.xYConstructionPlane
    if abs(point.z) > 1e-9:
        pi = comp.constructionPlanes.createInput()
        require(pi.setByOffset(plane, adsk.core.ValueInput.createByReal(point.z)), "Cannot define datum plane")
        plane = require(comp.constructionPlanes.add(pi), "Cannot add datum plane")
        plane.name = "Datum plane - " + label
        plane.isLightBulbOn = False
    sketch = comp.sketches.add(plane)
    sketch.name = "Joint datum - " + label
    # modelToSketchSpace accounts for Fusion's actual sketch-plane orientation.
    sp = sketch.sketchPoints.add(sketch.modelToSketchSpace(point))
    sp.isFixed = True
    sketch.isLightBulbOn = False
    proxy = require(sp.createForAssemblyContext(occ), "Cannot make joint datum proxy")
    return adsk.fusion.JointGeometry.createByPoint(proxy)


def make_joint(root, moving, support, world, name, mode, axis, limits=None, lock=False):
    a = datum(moving, world, name + " moving")
    b = datum(support, world, name + " support")
    ji = root.joints.createInput(a, b)
    ji.isFlipped = False
    if mode == "rigid":
        require(ji.setAsRigidJointMotion(), "Cannot define rigid installation joint")
    elif mode == "slider":
        require(ji.setAsSliderJointMotion(adsk.fusion.JointDirections.CustomJointDirection, axis), "Cannot define slider")
    else:
        require(ji.setAsRevoluteJointMotion(adsk.fusion.JointDirections.CustomJointDirection, axis), "Cannot define revolute")
    joint = require(root.joints.add(ji), "Cannot create joint " + name)
    joint.name = name
    joint.isLightBulbOn = False
    if limits is not None:
        lim = joint.jointMotion.slideLimits
        lim.minimumValue = limits[0] / 10
        lim.maximumValue = limits[1] / 10
        lim.isMinimumValueEnabled = True
        lim.isMaximumValueEnabled = True
    if lock:
        joint.isLocked = True
    return joint


def link(root, first, second, name, linear=False, reversed=False):
    mi = root.motionLinks.createInput(first, second)
    mi.motionOne = adsk.fusion.JointMotionTypes.RevoluteJointRotateMotionType
    mi.motionTwo = (adsk.fusion.JointMotionTypes.SliderJointSlideMotionType if linear
                    else adsk.fusion.JointMotionTypes.RevoluteJointRotateMotionType)
    mi.valueOne = adsk.core.ValueInput.createByString("360 deg")
    mi.valueTwo = adsk.core.ValueInput.createByString("%.15g mm" % (30 * math.pi) if linear else "720 deg")
    mi.isReversed = reversed
    obj = require(root.motionLinks.add(mi), "Cannot create motion link " + name)
    obj.name = name
    return obj


def check_health(design, recompute=True):
    if recompute:
        require(design.computeAll(), "Fusion compute failed")
    failures = []
    warnings = []
    for obj in items(design.timeline):
        health = obj.healthState
        if health == adsk.fusion.FeatureHealthStates.ErrorFeatureHealthState:
            failures.append(obj.errorOrWarningMessage)
        elif health == adsk.fusion.FeatureHealthStates.WarningFeatureHealthState:
            warnings.append(obj.errorOrWarningMessage)
    require(not failures, "Fusion timeline errors: " + "; ".join(failures))
    return warnings


def expected_matrix(baseline, group, q_mm):
    """Independent rigid-body math in Fusion's internal centimetres."""
    c, s = 1.0, 0.0
    r = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    pivot = [0, 0, 0]
    if group == "rotor":
        c, s = math.cos(q_mm / 15), math.sin(q_mm / 15)
        r = [[c, 0, s], [0, 1, 0], [-s, 0, c]]
        pivot = [28, 0, 3.42]
    elif group == "input":
        c, s = math.cos(-2 * q_mm / 15), math.sin(-2 * q_mm / 15)
        r = [[1, 0, 0], [0, c, -s], [0, s, c]]
        pivot = [0, 9, 3.42]
    travel = q_mm / 10 if group in ("carriage", "rotor", "input") else 0
    t = [pivot[i] - sum(r[i][j] * pivot[j] for j in range(3)) + (travel if i == 0 else 0) for i in range(3)]
    out = [0.0] * 16
    for i in range(3):
        for j in range(4):
            out[4*i+j] = sum(r[i][k] * baseline[4*k+j] for k in range(3)) + (t[i] if j == 3 else 0)
    out[15] = 1.0
    return out


def verify_motion(design, found, rows, baseline, stroke):
    door = require(design.rootComponent.joints.itemByName("OPERATE - Door travel"), "Door joint missing")
    samples = []
    # Includes multi-turn rotations; comparing only modulo joint angle is insufficient.
    for q in [0, 15*math.pi/2, stroke/2, stroke, 0]:
        door.jointMotion.slideValue = q / 10
        adsk.doEvents()
        # Drive Joints is a transient operating pose. Rebuilding the timeline
        # here restores the installation pose and would erase the test motion.
        warnings = check_health(design, recompute=False)
        max_error = 0.0
        worst = None
        for row in rows:
            name = row["name"]
            actual = found[name].transform2.asArray()
            target = expected_matrix(baseline[name], cfg.effective_group(row["group"]), q)
            error = max(abs(a-b) for a, b in zip(actual, target))
            if error > max_error:
                max_error, worst = error, name
        if max_error >= 2e-5:
            diagnostics = {"door_mm": q, "representatives": {}, "joint_values": {}}
            for group, name in REP.items():
                diagnostics["representatives"][group] = {
                    "actual": list(found[name].transform2.asArray()),
                    "expected": expected_matrix(baseline[name], group, q),
                }
            for joint in items(design.rootComponent.joints):
                motion = joint.jointMotion
                diagnostics["joint_values"][joint.name] = (
                    motion.slideValue if hasattr(motion, "slideValue") else
                    motion.rotationValue if hasattr(motion, "rotationValue") else "rigid")
            log("Motion diagnostic: " + json.dumps(diagnostics))
        require(max_error < 2e-5, "Motion check at %.4f mm failed: %s matrix error %.8g" % (q, worst, max_error))
        samples.append({"door_mm": q, "components_checked": len(rows), "max_matrix_error_cm_or_unitless": max_error, "warnings": warnings})
        log("Verified all %s components at door %.3f mm" % (len(rows), q))
    return samples


def setup_joints(root):
    joints = [require(root.joints.itemByName(name), "Missing " + name) for name in SETUP_NAMES]
    require(all(j.jointMotion.jointType == adsk.fusion.JointTypes.SliderJointType for j in joints),
            "Enclosure connections must be sliders")
    return joints


def expected_setup_matrix(baseline, group, middle_mm, inner_mm):
    result = list(baseline)
    # The inner section rides on the middle section: translations accumulate.
    if group == "stage1":
        result[3] += middle_mm / 10
    elif group == "stage2":
        result[3] += (middle_mm + inner_mm) / 10
    return result


def check_setup_pose(design, found, rows, baseline, middle_mm, inner_mm):
    warnings = check_health(design, recompute=False)
    max_error = 0.0
    for row in rows:
        name = row["name"]
        target = expected_setup_matrix(baseline[name], cfg.effective_group(row["group"]), middle_mm, inner_mm)
        error = max(abs(a-b) for a,b in zip(found[name].transform2.asArray(), target))
        require(error < 2e-5, "Enclosure pose mismatch: %s at (%g,%g), error %g" % (name,middle_mm,inner_mm,error))
        max_error = max(max_error,error)
    return {"middle_delta_mm": middle_mm, "inner_delta_mm": inner_mm,
            "components_checked": len(rows), "max_matrix_error_cm_or_unitless": max_error,
            "warnings": warnings}


def verify_setup(design, found, rows, baseline, st):
    root = design.rootComponent
    first, second = setup_joints(root)
    door = root.joints.itemByName("OPERATE - Door travel")
    door.jointMotion.slideValue = 0
    for joint, extension in zip((first,second),(st["e1"],st["e2"])):
        joint.isLocked = False
        lim = joint.jointMotion.slideLimits
        require(lim.isMinimumValueEnabled and lim.isMaximumValueEnabled, "Enclosure limits not enabled")
        require(abs(lim.minimumValue + extension/10) < 1e-8 and
                abs(lim.maximumValue - (500-extension)/10) < 1e-8, "Enclosure limits incorrect")
    samples = []
    for e1,e2 in [(0,0),(500,0),(500,500),(0,500),(350,400),(st["e1"],st["e2"])]:
        x,y = e1-st["e1"], e2-st["e2"]
        first.jointMotion.slideValue = x/10
        second.jointMotion.slideValue = y/10
        adsk.doEvents()
        samples.append(check_setup_pose(design,found,rows,baseline,x,y))
        log("Verified enclosure extensions %g / %g mm" % (e1,e2))
    # A lock on the middle must hold it while the inner remains adjustable.
    first.isLocked = True
    require(first.isLocked, "Middle enclosure did not lock")
    second.jointMotion.slideValue = (400-st["e2"])/10
    adsk.doEvents()
    samples.append(check_setup_pose(design,found,rows,baseline,0,400-st["e2"]))
    second.isLocked = True
    require(first.isLocked and second.isLocked, "Enclosure locks were not retained")
    samples[-1]["middle_locked_while_inner_moved"] = True
    for joint in (first,second):
        joint.isLocked = False
    second.jointMotion.slideValue = 0
    first.jointMotion.slideValue = 0
    adsk.doEvents()
    check_setup_pose(design,found,rows,baseline,0,0)
    return samples


def lock_setup(root, locked):
    for joint in setup_joints(root):
        joint.isLocked = locked
    adsk.doEvents()
    require(all(j.isLocked == locked for j in setup_joints(root)), "Enclosure lock state mismatch")


def verify_saved_lock(app, design, found, rows, baseline, st):
    """A separate scratch archive tests locking at a non-home enclosure length."""
    first, second = setup_joints(design.rootComponent)
    first.isLocked = second.isLocked = False
    x,y = 350-st["e1"],400-st["e2"]
    first.jointMotion.slideValue = x/10
    second.jointMotion.slideValue = y/10
    adsk.doEvents()
    lock_setup(design.rootComponent, True)
    check_setup_pose(design,found,rows,baseline,x,y)
    if design.snapshots.hasPendingSnapshot:
        design.snapshots.add()
    scratch = BUILD_DIR / "Lock_persistence_check.f3d"
    require(design.exportManager.execute(design.exportManager.createFusionArchiveExportOptions(str(scratch))),
            "Cannot export lock persistence check")
    require(app.importManager.importToNewDocument(app.importManager.createFusionArchiveImportOptions(str(scratch))),
            "Cannot reopen lock persistence check")
    reopened = adsk.fusion.Design.cast(app.activeProduct)
    require(all(j.isLocked for j in setup_joints(reopened.rootComponent)), "Saved lock state did not persist")
    parts = match_parts(reopened.rootComponent, rows)
    result = check_setup_pose(reopened,parts,rows,baseline,x,y)
    result["both_locks_persisted"] = True
    # Unlocking after reopening must restore adjustability without deleting joints.
    lock_setup(reopened.rootComponent,False)
    first,second=setup_joints(reopened.rootComponent)
    first.jointMotion.slideValue=0
    second.jointMotion.slideValue=0
    adsk.doEvents()
    check_setup_pose(reopened,parts,rows,baseline,0,0)
    result["unlocked_and_returned_home"] = True
    return result


def build(app, ui, st, rows, report):
    source = HERE.parent / "Satvik_V_CNC_AutoDoor_Assembly_RevC.step"
    require(source.exists(), "Missing source STEP: " + str(source))
    log("Importing verified Rev C STEP into a new document")
    opts = app.importManager.createSTEPImportOptions(str(source))
    opts.isViewFit = False
    doc = require(app.importManager.importToNewDocument(opts), "STEP import failed")
    design = require(adsk.fusion.Design.cast(app.activeProduct), "No imported Fusion design")
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    root = design.rootComponent
    require(hasattr(root, "motionLinks"), "This Fusion version needs an update: native MotionLinks API is unavailable")
    doc.name = "Satvik V Rev C - L%g S%g - ADJUSTABLE" % (st["length"], st["stroke"])
    root.attributes.add(ATTR, "configuration", json.dumps(st))
    root.attributes.add(ATTR, "instructions", "Two SETUP sliders adjust the enclosure. Right-click each joint: Drive Joints, then Lock Motion. Joint distance 0 is the supplied installation length. Return both to 0 and lock before the full door demonstration. For a different fully aligned installation, rerun the builder to reset rack phase, mounts and door limits.")
    found = match_parts(root, rows)
    report["import"] = {"named_parts": len(found), "solid_bodies": sum(r["solids"] for r in rows)}
    log("Matched %s named components and %s solids" % (len(found), report["import"]["solid_bodies"]))
    # The STEP contains the source installation positions. cfg supplies deltas
    # from that exact source state, not absolute poses from a different STEP.
    for occ in items(root.allOccurrences):
        if occ.isGroundToParent:
            occ.isGroundToParent = False
        if occ.isGrounded:
            occ.isGrounded = False
    for row in rows:
        occ = found[row["name"]]
        delta = cfg.placement_delta(row, st)
        transform = occ.transform2.copy()
        v = transform.translation
        transform.translation = adsk.core.Vector3D.create(v.x+delta[0]/10, v.y+delta[1]/10, v.z+delta[2]/10)
        occ.transform2 = transform
        for key in ("group", "process", "note"):
            occ.component.attributes.add(ATTR, key, str(row[key]))
        if "Lift_off_cover" in row["name"]:
            occ.isLightBulbOn = False
    if design.snapshots.hasPendingSnapshot:
        design.snapshots.add()
    baseline = {name: occ.transform2.asArray() for name, occ in found.items()}
    log("Creating six rigid assemblies and five native joints")
    for group, label in LABEL.items():
        members = adsk.core.ObjectCollection.create()
        for row in rows:
            if cfg.effective_group(row["group"]) == group:
                members.add(found[row["name"]])
        rg = require(root.rigidGroups.add(members, False), "Rigid group failed: " + group)
        rg.name = label
    refs = {g: found[name] for g, name in REP.items()}
    # Ground just the base; its rigid group anchors every fixed installation part.
    refs["fixed"].isGrounded = True
    j1 = make_joint(root, refs["stage1"], refs["fixed"], (550, 60, 0), SETUP_NAMES[0], "slider", root.xConstructionAxis, (-st["e1"],500-st["e1"]))
    j2 = make_joint(root, refs["stage2"], refs["stage1"], (800, 60, 0), SETUP_NAMES[1], "slider", root.xConstructionAxis, (-st["e2"],500-st["e2"]))
    door = make_joint(root, refs["carriage"], refs["fixed"], (280, 0, 34.2), "OPERATE - Door travel", "slider", root.xConstructionAxis, (0, st["stroke"]))
    rotor = make_joint(root, refs["rotor"], refs["carriage"], (280, 0, 34.2), "TRANSMISSION - Countershaft Y", "revolute", root.yConstructionAxis)
    motor = make_joint(root, refs["input"], refs["carriage"], (280, 90, 34.2), "TRANSMISSION - Motor shaft X", "revolute", root.xConstructionAxis)
    link(root, rotor, door, "Rack and pinion - 94.24777961 mm per turn", linear=True)
    link(root, rotor, motor, "Bevel gears - motor negative 2x countershaft", reversed=True)
    require(root.rigidGroups.count == 6 and root.joints.count == 5 and root.motionLinks.count == 2, "Incorrect assembly relationship counts")
    report["timeline_warnings"] = check_health(design)
    setup_joints(root)
    require(refs["fixed"].isGrounded, "Base occurrence is not pinned")
    for name, occ in found.items():
        drift = max(abs(a-b) for a, b in zip(occ.transform2.asArray(), baseline[name]))
        require(drift < 2e-5, "Joint creation changed an installed part pose: " + name)
    report["relationships"] = {"rigid_groups": 6, "native_joints": 5, "motion_links": 2,
                               "lockable_setup_sliders": 2, "unlocked_dofs": 3,
                               "operating_dofs_with_setup_locked": 1}
    log("Testing enclosure adjustment and independent locks")
    report["setup_samples"] = verify_setup(design,found,rows,baseline,st)
    lock_setup(root,True)
    log("Testing linked operating motion")
    report["motion_samples"] = verify_motion(design, found, rows, baseline, st["stroke"])
    require(all(j.isLocked for j in setup_joints(root)), "Enclosure unlocked during door operation")
    lock_setup(root,False)
    camera = app.activeViewport.camera
    camera.viewOrientation = adsk.core.ViewOrientations.IsoTopRightViewOrientation
    camera.isFitView = True
    app.activeViewport.camera = camera
    app.activeViewport.refresh()
    root.attributes.add(ATTR, "baseline_transforms", json.dumps(baseline))
    output = BUILD_DIR
    output.mkdir(parents=True, exist_ok=True)
    file = output / ("Satvik_V_RevC_L%g_S%g_Adjustable.f3d" % (st["length"], st["stroke"]))
    log("Exporting native F3D archive")
    export = design.exportManager.createFusionArchiveExportOptions(str(file))
    require(design.exportManager.execute(export), "F3D export failed")
    require(file.exists() and file.stat().st_size > 0, "F3D file missing after export")
    report["f3d"] = str(file)
    # Reopen the actual deliverable and test its stored joints, rather than only
    # trusting the unsaved in-memory model. Leave the reopened model visible.
    log("Reopening saved archive and checking persisted relationships")
    reopened = require(app.importManager.importToNewDocument(app.importManager.createFusionArchiveImportOptions(str(file))), "F3D reopen failed")
    reopened_design = adsk.fusion.Design.cast(app.activeProduct)
    reopened_root = reopened_design.rootComponent
    require(reopened_root.joints.count == 5 and reopened_root.rigidGroups.count == 6 and reopened_root.motionLinks.count == 2, "Saved assembly relationships were not preserved")
    reopened_parts = match_parts(reopened_root, rows)
    require(reopened_parts[REP["fixed"]].isGrounded, "Saved base occurrence is not pinned")
    require(not any(j.isLocked for j in setup_joints(reopened_root)), "Deliverable should start with setup unlocked")
    report["reopened_setup_samples"] = verify_setup(reopened_design,reopened_parts,rows,baseline,st)
    lock_setup(reopened_root,True)
    report["reopened_motion_samples"] = verify_motion(reopened_design, reopened_parts, rows, baseline, st["stroke"])
    log("Testing saved locks at an adjusted enclosure length")
    report["lock_persistence"] = verify_saved_lock(app,reopened_design,reopened_parts,rows,baseline,st)
    # Leave a fresh copy of the actual delivery archive, not the scratch lock test.
    require(app.importManager.importToNewDocument(app.importManager.createFusionArchiveImportOptions(str(file))),
            "Cannot reopen final adjustable archive")
    final_design = adsk.fusion.Design.cast(app.activeProduct)
    require(not any(j.isLocked for j in setup_joints(final_design.rootComponent)), "Final setup state is not unlocked")
    app.activeDocument.name = "Rev C - ADJUSTABLE DEMO - L%g" % st["length"]
    app.activeViewport.fit()
    report["status"] = "PASS"
    report["notes"] = ["Geometry remains imported solids; original sketch/extrude manufacturing history was not reconstructed.", "Two enclosure setup sliders start unlocked. Use Drive Joints and Lock Motion; zero distance is the supplied installation pose.", "Manual enclosure sliding is a setup-motion demonstration. Rack phase, host mount/shim placement and door limits do not automatically readjust. Return setup sliders to zero before the full door demonstration, or rerun the builder for a fully aligned alternative installation.", "Rigid bearing representations match the source model; internal bearing rolling elements are not separately simulated.", "Motion checks validate CAD kinematics, not physical machine performance."]
    return file


def run(context, verified_rows=None):
    ui = None
    report = {"status": "STARTED", "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        report["fusion_version"] = app.version
        text, cancelled = ui.inputBox(
            "Enter Middle extension, Inner extension, Door stroke (mm).\n"
            "Extensions: each 0-500. Stroke: 600 to 600 + both extensions.\n"
            "Example: 250,250,1100 gives a 1500 mm enclosure.\n\n"
            "A new document and local F3D are created. The build verifies every component at closed, intermediate and open positions.",
            "Build adjustable and lockable CNC Auto Door - Rev C", "250,250,1100")
        if cancelled:
            return
        values = [float(v.strip()) for v in text.split(",")]
        require(len(values) == 3, "Enter exactly three comma-separated numbers")
        st = cfg.state(*values)
        report["configuration"] = st
        if verified_rows is None:
            raise RuntimeError("Run the verified RevC_CAD_Source entry point.")
        rows = verified_rows
        file = build(app, ui, st, rows, report)
        log("PASS - " + str(file))
        ui.messageBox("Created and reopened a verified Fusion assembly.\n\n"
                      "155 components; six rigid groups; five joints; two motion links.\n"
                      "To move: right-click OPERATE - Door travel and choose Drive Joints or Animate Joint Relationships.\n"
                      "The two SETUP enclosure sliders are UNLOCKED. Drive either, then right-click Lock Motion.\n"
                      "Return SETUP distances to 0 and lock both before the full door demonstration.\n\n"
                      "Saved locally:\n" + str(file), "CNC Auto Door - Complete")
    except Exception:
        report["status"] = "FAIL"
        report["error"] = traceback.format_exc()
        log(report["error"])
        if ui:
            ui.messageBox("The build stopped and did not report success.\nReport folder: " + str(BUILD_DIR) + "\n\n" + report["error"], "CNC Auto Door - Build check")
    finally:
        BUILD_DIR.mkdir(parents=True, exist_ok=True)
        (BUILD_DIR / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
