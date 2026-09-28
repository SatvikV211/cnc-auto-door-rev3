# Adjustable CNC Auto-Door — Rev C

Final design submission for a manually adjustable, motor-driven CNC sliding-door mechanism. The design uses telescoping enclosure trays, three overlapping rack lanes, and three pinions on a common shaft mounted to the moving door carriage.

**Status: digitally verified design submission; physical prototype and production qualification remain outstanding.**

## Start here

- [Design report](Design%20report/Satvik_V_Design_Report_RevC.pdf) — requirements, architecture, calculations, and limitations.
- [Manufacturing drawings](Manufacturing%20drawings/Satvik_V_Manufacturing_Drawings_RevC.pdf) — drawing package.
- [BOM and engineering workbook](BOM/Satvik_V_BOM_and_Engineering_RevC.xlsx) — components and preliminary engineering/cost information; missing quotations remain unresolved.
- [Native Fusion assembly](CAD/Satvik_V_CNC_AutoDoor_Constrained_RevC.f3d) — assembly with setup sliders, door joint, and motion relationships.
- [STEP assembly](CAD/Satvik_V_CNC_AutoDoor_Assembly_RevC.step) — static exchange geometry.
- [CAD source and operating instructions](CAD/RevC_CAD_Source/README.md) — opening, adjustment, motion demonstration, and rebuilding.
- [Vendor RFQ draft](Vendor%20RFQ%20mail/Satvik_V_Vendor_RFQ_Email_Draft_RevC.pdf) — draft only; does not establish vendor quotations or procurement.

## Configuration

The enclosure concept covers 1000–2000 mm length with two manually adjusted 0–500 mm extensions. Compatible nominal door stroke is 600–1600 mm depending on installation configuration. The supplied native assembly is the **1500 mm enclosure / 1100 mm stroke** configuration.

The setup sliders demonstrate enclosure adjustment and locking. Arbitrary slider positions do not automatically correct rack tooth phase, mounting/shim locations, or door limits. Use the documented builder to prepare another aligned installation.

## Verification and limitations

The included [Fusion verification record](CAD/Satvik_V_Fusion_Motion_Verification_RevC.json), dated 12 September 2026, reports checks of 155 named components and 245 solids, setup motion and locking, linked door motion, and export/reopen behavior for the supplied configuration. The [submission manifest](verification/submission_manifest.json) records historical checks and deliverable hashes.

These are digital checks. They do not establish measured door resistance, real rack handover and backlash behavior, clamp retention, thermal duty, endurance, stopping performance, or machine safety. Motor sizing and loading assumptions require physical validation. CAD rebuilds use frozen component geometry; the package does not reconstruct every part's original sketch/extrude history.

## Repository scope

This repository contains the final Rev C deliverables and their rebuild inputs. Earlier concepts, Rev B assemblies, interview material, local caches, downloaded development dependencies, and temporary exports are excluded. The historical scripts inside `CAD/RevC_CAD_Source/original_scripts` are retained as Rev C provenance; follow the portable entry point instructions rather than running those scripts directly.

Generated rebuilds should be kept outside the tracked deliverables. The original workspace remains separate from this repository.

## Attribution

Prepared for Satvik V's design submission. Model/source preparation was assisted by OpenAI Codex; engineering review responsibility remains with Satvik V. Referenced vendor parts and trademarks belong to their respective owners. No open-source or third-party redistribution license is granted by this repository.
