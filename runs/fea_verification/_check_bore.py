import json, math, sys
from odbAccess import openOdb
out = {}
for j in ['mesh_thin_c3d8', 'mesh_opt_c3d8']:
    odb = openOdb(j + '.odb', readOnly=True)
    step = odb.steps['Step-1']
    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]
    coords = {n.label: (float(n.coordinates[0]), float(n.coordinates[1]), float(n.coordinates[2])) for n in inst.nodes}
    uf = step.frames[-1].fieldOutputs['U']
    min_r_init, min_r_def = 1e9, 1e9
    for v in uf.values:
        x0, y0, z0 = coords.get(v.nodeLabel, (0,0,0))
        r0 = math.hypot(x0, y0)
        if r0 < 0.5: continue
        rd = math.hypot(x0 + float(v.data[0]), y0 + float(v.data[1]))
        if r0 < min_r_init: min_r_init = r0
        if rd < min_r_def: min_r_def = rd
    out[j] = {'min_r_initial_mm': round(min_r_init, 3), 'min_r_final_mm': round(min_r_def, 3), 'bore_closed': bool(min_r_def < 0.25)}
    odb.close()
print('INNER_BORE_CHECK:', json.dumps(out))
