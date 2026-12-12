import json
from odbAccess import openOdb
out = {}
for g in ['Solid_H228', 'Hollow_Taper']:
    odb = openOdb('cax_' + g + '_sp46.odb', readOnly=True)
    step = odb.steps['Step-1']
    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]
    n0 = {n.label: (float(n.coordinates[0]), float(n.coordinates[1])) for n in inst.nodes}
    elems = {e.label: [int(x) for x in e.connectivity] for e in inst.elements if e.type == 'CAX4'}
    # Pick 3 frames ~ 33%, 66%, 100% of stroke
    nfr = len(step.frames)
    fidxs = [max(1, nfr//3), max(2, 2*nfr//3), nfr-1]
    frames_out = []
    for fi in fidxs:
        fr = step.frames[fi]
        u_map = {v.nodeLabel: (float(v.data[0]), float(v.data[1])) for v in fr.fieldOutputs['U'].values}
        pe_map = {}
        for v in fr.fieldOutputs['PEEQ'].values:
            pe_map.setdefault(v.elementLabel, []).append(float(v.data))
        quads = []
        vals = []
        for eid, conn in elems.items():
            pts = [[round(n0[nl][0]+u_map[nl][0], 3), round(n0[nl][1]+u_map[nl][1], 3)] for nl in conn]
            quads.append(pts)
            vals.append(round(sum(pe_map[eid])/len(pe_map[eid]), 4))
        frames_out.append({'frame_frac': round(float(fr.frameValue), 2), 'quads': quads, 'peeq': vals})
    out[g] = frames_out
    odb.close()
json.dump(out, open('cax_contours_sp46.json', 'w'))
print('Saved deformed R-Z PEEQ contours')
