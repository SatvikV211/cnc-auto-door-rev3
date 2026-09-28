"""Repair disconnected RevB trays, preserving source files and assembly inventory.

Run with the bundled Python 3.12 runtime and .cad-deps.  This is a geometry
repair and interference check, not structural certification or a flat pattern.
"""
from pathlib import Path
import json
import math
import os
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '.cad-deps'))
import cadquery as cq

SOURCE = ROOT / 'output/Satvik_V_Adjustable_Assembly_RevB'
TARGET = ROOT / 'output/Satvik_V_Adjustable_Assembly_RevC'
MANUFACTURING = TARGET / 'Manufacturing'
GEOMETRY = TARGET / 'Editable_Master/Geometry'
V = cq.Vector
PITCH = math.pi


def box(l, w, h, x, y, z):
    return cq.Solid.makeBox(l, w, h, V(x, y, z))


def original_section(x, length, y, width, z, top):
    """Unpierced 2 mm U section, with R2 inside / R4 outside bends."""
    rt = math.sqrt(2)
    height = top - z
    return (cq.Workplane('YZ').moveTo(4, 0).lineTo(width - 4, 0)
            .threePointArc((width - 4 + 4/rt, 4 - 4/rt), (width, 4))
            .lineTo(width, height).lineTo(width - 2, height)
            .lineTo(width - 2, 4)
            .threePointArc((width - 4 + 2/rt, 4 - 2/rt), (width - 4, 2))
            .lineTo(4, 2).threePointArc((4 - 2/rt, 4 - 2/rt), (2, 4))
            .lineTo(2, height).lineTo(0, height).lineTo(0, 4)
            .threePointArc((4 - 4/rt, 4 - 4/rt), (4, 0)).close()
            .extrude(length).val().translate((x, y, z)))


def load_parts():
    rows = json.loads((SOURCE / 'Editable_Master/parts.json').read_text())
    for row in rows:
        row['shape'] = cq.Shape.importBrep(str(
            SOURCE / 'Editable_Master/Geometry' / (row['name'] + '.brep')))
    return rows


def repair(rows):
    source = {p['name']: p for p in rows}
    changes = {}

    def changed(name, additions=(), cuts=(), process=None, note=None):
        old = source[name]
        shape = old['shape']
        for added in additions:
            shape = shape.fuse(added)
        for cut in cuts:
            shape = shape.cut(cut)
        shape = shape.clean()
        assert shape.isValid() and len(shape.Solids()) == 1, (
            name, shape.isValid(), len(shape.Solids()))
        changes[name] = {**old, 'shape': shape, 'revision': 'C',
                         'process': process or old['process'],
                         'note': note or old['note']}
        bb = shape.BoundingBox()
        changes[name]['bbox'] = [getattr(bb,k) for k in
                                ['xmin','xmax','ymin','ymax','zmin','zmax']]

    changed('C01_Telescopic_tray', [box(20, 9, 2, 20, 10, 0)],
            note='S235 2 mm; R2 inside bends. Retain an uncut floor tie at '
                 'X20-40 across the door aperture. This is left of the '
                 'complete operating door-link sweep; all other RevB features retained.')

    changed('C02_Telescopic_tray', [
        box(10, 6, 2, 305, 100, 2.5),
        box(20, 114, 1, 300, 3, 62.5),
        box(20, 114, 1, 980, 3, 62.5),
    ], process='Laser cut + bend S235 2 mm rails/floor; fixture weld '
               'two S235 1 mm top straps, 20 x 114 mm',
       note='Structural tray weldment. Keep both continuous front floor reliefs '
            'open. Retain a 10 mm long rear floor tie X305-315, Y101-105. '
            'Permanent top straps at X300-320 and X980-1000, Z62.5-63.5 '
            'join the front and rear walls; machine/fixture strap underside '
            'to preserve 0.5 mm nominal inner-lid clearance. C05 lid fits '
            'between straps. Verify weld distortion, stiffness and final '
            'running clearances before manufacture release.')

    changed('C03_Telescopic_tray', [original_section(990, 8, 6, 108, 5, 61)],
            note='S235 2 mm; R2 inside bends. Retain an 8 mm '
                 'unpierced U section X990-998 to connect every floor '
                 'strip and both portions of the relieved front wall. '
                 'Keep the original final 2 mm reliefs for C24 end-cap fit. Upstream '
                 'rack hardware and operating door tongue stop before this tie.')

    changed('C05_Lift_off_cover', cuts=[
        box(20.2, 116, 3, 299.9, 2, 62),
        box(20.2, 116, 3, 979.9, 2, 62),
    ], note='Stainless 1 mm. RevC shortened lift-off lid, X320.1-979.9 '
            '(659.8 mm). Permanent C02 top straps occupy each 20 mm end. '
            'Provide 0.1 mm nominal end seam clearance; original spring-catch '
            'cutouts retained. End gaps require coolant sealing review.')
    return changes


def placed(row, e1, e2, q):
    shape = row['shape']
    group = row['group']
    dx = dy = 0
    if group == 'stage1':
        dx = e1
    elif group == 'stage2':
        dx = e1 + e2
    elif group == 'rack1':
        dx = e1 - math.remainder(e1, PITCH)
    elif group == 'rack2':
        dx = e1 + e2 - math.remainder(e1 + e2, PITCH)
    elif group in ('carriage', 'rotor', 'input'):
        dx = q
        if group == 'rotor':
            shape = shape.rotate((280, 0, 34.2), (280, 1, 34.2), q/15*180/math.pi)
        elif group == 'input':
            shape = shape.rotate((0, 90, 34.2), (1, 90, 34.2), -q/15*2*180/math.pi)
    elif group.startswith('mount'):
        j = int(group[5:])
        length = 1000 + e1 + e2
        x = 80 + (length - 160)*j/4
        for end, clear in [(1000, 25), (1000 + e1, 25), (840, 30), (850 + e1, 30)]:
            if abs(x-end) < clear:
                x = end-clear
        dx = x - (80 + 210*j)
        stage = 0 if x < 1000 else (1 if x < 1000 + e1 else 2)
        if row['name'].startswith('C20'):
            dy = -3*stage
        elif row['name'].startswith('P24'):
            dy = 5 if int(row['name'].split('_')[-1]) >= 6 - 3*stage else 0
    return shape.translate((dx, dy, 0))


def overlap_possible(a, b):
    aa, bb = a.BoundingBox(), b.BoundingBox()
    return min(min(getattr(aa, k+'max'), getattr(bb, k+'max')) -
               max(getattr(aa, k+'min'), getattr(bb, k+'min'))
               for k in 'xyz') > 1e-6


def conservative_bounds(row, e1, e2, q):
    """Cheap rejection before transforming large imported supplier BREP."""
    x0,x1,y0,y1,z0,z1 = row['bbox']
    group = row['group']
    dx = dy = 0
    if group == 'stage1':
        dx = e1
    elif group == 'stage2':
        dx = e1 + e2
    elif group == 'rack1':
        dx = e1 - math.remainder(e1, PITCH)
    elif group == 'rack2':
        dx = e1 + e2 - math.remainder(e1+e2, PITCH)
    elif group in ('carriage','rotor','input'):
        dx = q
        if group == 'rotor':
            radius = max(math.hypot(x-280,z-34.2) for x in [x0,x1] for z in [z0,z1])
            x0,x1,z0,z1 = 280-radius,280+radius,34.2-radius,34.2+radius
        elif group == 'input':
            radius = max(math.hypot(y-90,z-34.2) for y in [y0,y1] for z in [z0,z1])
            y0,y1,z0,z1 = 90-radius,90+radius,34.2-radius,34.2+radius
    elif group.startswith('mount'):
        j = int(group[5:])
        x = 80 + (840+e1+e2)*j/4
        for end,clear in [(1000,25),(1000+e1,25),(840,30),(850+e1,30)]:
            if abs(x-end) < clear:
                x = end-clear
        dx = x-(80+210*j)
        stage = 0 if x < 1000 else (1 if x < 1000+e1 else 2)
        if row['name'].startswith('C20'):
            dy = -3*stage
        elif row['name'].startswith('P24'):
            dy = 5 if int(row['name'].split('_')[-1]) >= 6-3*stage else 0
    return [x0+dx,x1+dx,y0+dy,y1+dy,z0,z1]


def bounds_overlap(a, b):
    aa = a.BoundingBox()
    return min(min(getattr(aa,k+'max'),b[i*2+1]) -
               max(getattr(aa,k+'min'),b[i*2]) for i,k in enumerate('xyz')) > 1e-6


def verify(rows, changes):
    original = {p['name']: p for p in rows}
    revised = [changes.get(p['name'], p) for p in rows]
    additions = [{**p, 'shape': solid}
                 for name, p in changes.items()
                 if not name.startswith('C05')
                 for solid in p['shape'].cut(original[name]['shape']).clean().Solids()]
    cases = []
    # Independent setup extremes, unequal stages, fractional phase and critical
    # near-end stops. Every case checks both ends and an operating traversal grid.
    for e1, e2 in [(0,0), (500,0), (0,500), (500,500), (250,250),
                   (137,483), (91.3,237.9), (485,15), (15,485), (499.9,.1)]:
        stroke = 600 + e1 + e2
        qs = {0., stroke, stroke/2}
        qs.update(stroke*j/8 for j in range(9))
        # Sample motor, bridge and door-tongue crossings of middle end straps.
        for x in [300+e1, 320+e1, 980+e1, 1000+e1]:
            qs.update(x-o for o in [110,121.45,238,260,280,300,310]
                      if 0 <= x-o <= stroke)
        cases.extend((e1,e2,q) for q in sorted(qs))
    clashes, booleans = [], 0
    for case_index, (e1, e2, q) in enumerate(cases):
        if case_index % 10 == 0:
            print('tray clearance case', case_index, '/', len(cases), flush=True)
        posed = {}
        bounds = {p['name']: conservative_bounds(p,e1,e2,q) for p in revised}
        for added in additions:
            a = placed(added,e1,e2,q)
            for other in revised:
                if added['name'] == other['name']:
                    continue
                if not bounds_overlap(a,bounds[other['name']]):
                    continue
                if other['name'] not in posed:
                    posed[other['name']] = placed(other,e1,e2,q)
                b = posed[other['name']]
                if not overlap_possible(a,b):
                    continue
                booleans += 1
                volume = a.intersect(b).Volume()
                if volume > 1e-4:
                    clashes.append({'e1':e1, 'e2':e2, 'q':q,
                                    'part':added['name'], 'other':other['name'],
                                    'new_overlap_mm3':volume})
                    print('NEW INTERFERENCE', clashes[-1], flush=True)
    return {'configuration_count':len(cases), 'boolean_checks':booleans,
            'new_material_interferences':clashes,
            'scope':'Only newly added tray material versus all revised/source '
                    'parts at listed discrete motion states; existing RevB '
                    'interferences and structural strength are not certified.',
            'cases_mm':cases,
            'analytic_clearance_bounds_mm':{
                'C01_tie_right_to_closed_door_tongue_left':220,
                'C02_strap_under_to_inner_lid_top':0.5,
                'C02_strap_top_to_outer_lid_under':0.5,
                'C02_strap_under_to_carriage_bridge_top':2.0,
                'C02_rear_floor_tie_to_outer_stop_tab_at_e1_500':15,
                'C03_end_tie_to_max_door_tongue_right':90,
                'C03_end_tie_to_middle_rack_max_phased_right':5-math.pi/2}}


def main():
    rows = load_parts()
    changes = repair(rows)
    result = verify(rows, changes)
    MANUFACTURING.mkdir(parents=True, exist_ok=True)
    GEOMETRY.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, p in changes.items():
        shape = p['shape']
        bounds = shape.BoundingBox()
        metadata = {k:v for k,v in p.items() if k != 'shape'}
        metadata.update(solids=len(shape.Solids()), volume=shape.Volume(),
                        bbox=[getattr(bounds,k) for k in
                              ['xmin','xmax','ymin','ymax','zmin','zmax']])
        manifest.append(metadata)
        print(name, metadata['solids'], metadata['volume'], flush=True)
    (MANUFACTURING/'Tray_repair_verification.json').write_text(json.dumps(result,indent=2))
    if result['new_material_interferences']:
        print(json.dumps(result['new_material_interferences'][:30],indent=2),flush=True)
        raise RuntimeError('Tray repair introduces interference; no geometry exported.')
    for name, p in changes.items():
        p['shape'].exportBrep(str(GEOMETRY/(name+'.brep')))
        cq.exporters.export(p['shape'],str(MANUFACTURING/(name+'.step')))
    (MANUFACTURING/'Tray_repair_parts.json').write_text(json.dumps(manifest,indent=2))
    print('TRAY REPAIR PASSED',len(result['cases_mm']),'states',flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        os._exit(1)
    sys.stdout.flush()
    os._exit(0)
