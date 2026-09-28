"""Placement functions frozen with the verified Rev C STEP export."""
import math
PITCH = math.pi
XC = 280.0
ZC = 34.2

def state(e1=250, e2=250, stroke=None, fraction=0):
    assert 0 <= e1 <= 500 and 0 <= e2 <= 500
    L = 1000 + e1 + e2
    stroke = L - 400 if stroke is None else stroke
    assert 600 <= stroke <= L - 400 and 0 <= fraction <= 1
    return dict(e1=e1, e2=e2, length=L, stroke=stroke, q=stroke * fraction, phase1=-math.remainder(e1, PITCH), phase2=-math.remainder(e1 + e2, PITCH))

def posed(p, s):
    sh = p['shape']
    g = p['group']
    dx = 0
    dy = 0
    if g == 'stage1':
        dx = s['e1']
    elif g == 'stage2':
        dx = s['e1'] + s['e2']
    elif g == 'rack1':
        dx = s['e1'] + s['phase1']
    elif g == 'rack2':
        dx = s['e1'] + s['e2'] + s['phase2']
    elif g in ['carriage', 'rotor', 'input']:
        dx = s['q']
        if g == 'rotor':
            sh = sh.rotate((XC, 0, ZC), (XC, 1, ZC), s['q'] / 15 * 180 / math.pi)
        if g == 'input':
            sh = sh.rotate((0, 90, ZC), (1, 90, ZC), -s['q'] / 15 * 2 * 180 / math.pi)
    elif g.startswith('mount'):
        j = int(g[5:])
        x = 80 + (s['length'] - 160) * j / 4
        for end, clear in [(1000, 25), (1000 + s['e1'], 25), (840, 30), (850 + s['e1'], 30)]:
            if abs(x - end) < clear:
                x = end - clear
        dx = x - (80 + 210 * j)
        stage = 0 if x < 1000 else 1 if x < 1000 + s['e1'] else 2
        if p['name'].startswith('C20'):
            dy = -3 * stage
        elif p['name'].startswith('P24'):
            dy = 5 if int(p['name'].split('_')[-1]) >= 6 - 3 * stage else 0
    return sh.translate((dx, dy, 0))
