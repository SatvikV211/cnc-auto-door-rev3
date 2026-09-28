# Rev C CAD scripting source

## Open the adjustable and lockable final CAD

Open `../Satvik_V_CNC_AutoDoor_Constrained_RevC.f3d` in Fusion using
**File > Open > Open from my computer**. This is the ready-to-use native
assembly, now updated with two enclosure sliders. Reopen this latest file;
older already-open Fusion tabs keep their previous constraints. Opening the
STEP instead gives static imported geometry without joints.

### Demonstrate enclosure adjustment and locking

1. Keep the door closed. Expand **Relationships > Joints** in the Browser.
2. Right-click **SETUP - Middle enclosure slide > Drive Joints**. Enter
   **100 mm**, press Tab to preview, then click OK. The middle and inner
   sections move outward together.
3. Right-click that joint and select **Lock Motion**. The middle stays put.
4. Right-click **SETUP - Inner enclosure slide > Drive Joints**, enter
   **150 mm**, press Tab, then OK. Select **Lock Motion** for that joint too.
   Both sections are now locked at the chosen setting.
5. To retain a changed position, use **Capture Position** if shown, then save
   the Fusion design. A non-home locked setting was exported and reopened in
   the live tests, including unlocking and returning it home afterwards.
6. To adjust again, right-click the relevant joint and clear **Lock Motion**
   (or choose **Unlock Motion**, depending on the menu wording), then drive it.

Both setup sliders start **unlocked**. In the supplied L1500 model their joint
distances are **-250 to +250 mm**. A distance of **0 mm is the original 250 mm
extension**, not fully collapsed. Overall length is
**1500 + middle joint distance + inner joint distance**, in mm.
The example above gives 1750 mm. Only the outer base is grounded.

### Then demonstrate the door

Unlock the two SETUP sliders, drive **each back to 0 mm**, and lock both again.
This restores the aligned L1500 setup for the full 1100 mm door stroke.

Expand **Relationships** in the Fusion Browser, locate **OPERATE - Door travel**,
right-click it and choose **Drive Joints** or **Animate Joint Relationships**.
The door travels from 0 to 1100 mm; its pinions and motor shaft rotate together.
Do not use **Animate Joint** to assess the complete mechanism: use the option
that includes joint relationships.

The L1500 / S1100 assembly has 155 named components / 245 solids, six rigid groups,
five native joints and two motion links. Each section remains rigid internally.
There are two setup sliding freedoms plus the linked door mechanism. With both
SETUP sliders locked, door travel is the single operating freedom.
The lift-off cover starts hidden
so the mechanism is visible; switch its visibility on when needed.

Manual telescoping is a setup-motion demonstration: rack tooth phase, host
mount/shim positions and door limits do **not** automatically readjust.
For an alternative fully aligned installation, rerun the builder with the
required extensions and compatible door stroke. Do not present arbitrary
dragged positions as manufacturing-validated installations.

Actual Fusion tests checked the full 0-500 mm extension range of each enclosure
section, independent locking, and lock persistence at 350/400 mm extensions.
Door tests passed at 0, 23.562, 550, 1100 and back to 0 mm, then passed
again after reopening the saved F3D. Every test checked all 155 component
transforms. See `../Satvik_V_Fusion_Motion_Verification_RevC.json` for the results.

## Run the Fusion scripting file

1. Extract the complete submission ZIP. Keep this folder beside the final STEP
   inside the `CAD` folder.
2. In Fusion, open **Utilities > Scripts and Add-Ins** and add an existing script.
3. Select the **RevC_CAD_Source** folder. If the picker asks for a file instead,
   select `RevC_CAD_Source.py` inside this folder.
4. Select **RevC_CAD_Source** in the Scripts list and click **Run**.

Fusion requires the folder, Python entry point and manifest to share a name:
`RevC_CAD_Source/RevC_CAD_Source.py` and
`RevC_CAD_Source/RevC_CAD_Source.manifest`. This follows
[Autodesk's folder-naming guidance](https://www.autodesk.com/support/technical/article/caas/sfdcarticles/sfdcarticles/Failed-to-add-script-The-script-and-manifest-do-not-have-the-same-name-as-the-folder-error-in-Fusion.html).

The Fusion entry point uses Fusion's built-in Python. It verifies the supplied
STEP checksum and component inventory, then builds the native constraints in a
new document. Accept `250,250,1100` for the delivered final configuration.
For another installation length, enter middle extension, inner extension and
door stroke in mm. Each extension is 0-500 mm; stroke is 600 to
600 + both extensions. The script repositions racks and brackets before adding
the lockable enclosure sliders. Other configurations have placement-math tests; the
supplied native F3D was live-tested at L1500 / S1100.

Each run tests enclosure movement/locking and door motion, exports a timestamped local F3D under
`Fusion_builds` beside the submission folder, reopens it and repeats the tests.
It never replaces your currently open model. A build is successful only when
the completion message and `build_report.json` say PASS. No external Python or
CadQuery installation is needed for this Fusion entry point.

## Rebuild the CAD in standalone Python

`build_final_revc.py` is the portable entry point for rebuilding the submitted
L1500 / S1100 / closed-door CAD assembly. Run it with Python 3.12 and the
dependencies in `requirements.txt` from a terminal outside Fusion.

```powershell
python -m pip install -r requirements.txt
python build_final_revc.py --check-inputs
python build_final_revc.py
```

The output is written to `../Rebuilt_RevC/` by default. To choose a different
output and compare the rebuild against the supplied final STEP:

```powershell
python build_final_revc.py --output "rebuild/RevC.step" --reference-step "../Satvik_V_CNC_AutoDoor_Assembly_RevC.step"
```

The script refuses to overwrite an existing STEP. Each rebuild also writes a
verification JSON file. Allow several minutes for export and component checks.

## Included source and inputs

- `RevC_CAD_Source.py` and its matching `.manifest`: the Fusion script entry point.
- `fusion_motion.py`: native assembly creation, motion checks, F3D export/reopen.
- `configuration.py`: installation limits, rack phases and bracket/shim offsets.
- `original_scripts/integrate_revc.py`: the original integration/export script
  used for the final Rev C CAD. Its SHA-256 matches the recorded build provenance.
- `original_scripts/repair_trays.py` and `repair_drivetrain.py`: the original
  Rev C geometry repair scripts retained from the working project.
- `placement.py`: the exact executable placement functions saved with the
  verified Rev C export, with their required constants added.
- `RevC_geometry_inputs.zip`: all 155 final component BREP files plus the
  original Rev C parts manifest, copied and checked against build provenance.
- `source_manifest.json`: source/input checksums, final STEP identity and
  configuration.

The portable entry point was prepared for this handoff on 12 September 2026.
It uses the frozen **completed Rev C geometry**, the recorded placement rules,
and the original integration script's STEP verification functions. It checks
155 named components and 245 solids, including geometry, placements and colors.
It therefore does not need the earlier project folders or vendor downloads.

The original repair/integration scripts retain their original project-relative
paths for provenance; use `build_final_revc.py` to run this portable package.
This package rebuilds from component geometry rather than regenerating all
parts from dimension parameters. STEP is a static CAD exchange assembly; native
Fusion joints are supplied separately in the F3D and Fusion script. Original
part sketch/extrude manufacturing history is not reconstructed. File hashes can change on
re-export because STEP timestamps and serialization can change.

The manufacturing and validation status remains as documented in the final
design report and drawing pack. Model/source preparation assisted by OpenAI
Codex; engineering review responsibility remains with Satvik V.
