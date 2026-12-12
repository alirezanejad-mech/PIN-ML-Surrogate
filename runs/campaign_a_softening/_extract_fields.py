import json, math, os
from odbAccess import openOdb
manifest = json.load(open('ca_manifest.json'))
out = {}
for m in manifest:
    j = m['job_name']
    if not os.path.exists(j + '.odb'): continue
    odb = openOdb(j + '.odb', readOnly=True)
    step = odb.steps['Step-1']
    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]
    # Element centroids (initial Z)
    ncoords = {n.label: float(n.coordinates[2]) for n in inst.nodes}
    ez = {}
    for el in inst.elements:
        if el.type.startswith('C3D8'):
            ez[el.label] = sum(ncoords[n] for n in el.connectivity) / float(len(el.connectivity))
    fr = step.frames[-1]
    peeq_f = fr.fieldOutputs['PEEQ']
    s_f = fr.fieldOutputs['S']
    el_peeq = {}
    for v in peeq_f.values:
        if v.elementLabel in ez:
            el_peeq.setdefault(v.elementLabel, []).append(float(v.data))
    el_mises = {}
    for v in s_f.values:
        if v.elementLabel in ez:
            el_mises.setdefault(v.elementLabel, []).append(float(v.mises))
    pvals = [sum(v)/len(v) for v in el_peeq.values()]
    mvals = [sum(v)/len(v) for v in el_mises.values()]
    mean_p = sum(pvals)/len(pvals)
    std_p = math.sqrt(sum((x - mean_p)**2 for x in pvals)/len(pvals))
    max_p = max(pvals)
    # 12 axial bins along z/H0
    H0 = float(m['H0'])
    bins = [[] for _ in range(12)]
    for eid, vals in el_peeq.items():
        b = min(11, max(0, int((ez[eid] / H0) * 12.0)))
        bins[b].append(sum(vals)/len(vals))
    z_prof = [round(sum(b)/len(b), 4) if b else 0.0 for b in bins]
    out[j] = {
        'peeq_mean': round(mean_p, 4), 'peeq_std': round(std_p, 4),
        'peeq_cv': round(std_p / max(mean_p, 1e-9), 4), 'peeq_max': round(max_p, 4),
        'mises_mean': round(sum(mvals)/len(mvals), 2),
        'peeq_z_profile': z_prof,
        'peeq_hist_vals': [round(x, 4) for x in pvals],
    }
    odb.close()
json.dump(out, open('ca_fields.json', 'w'), indent=2)
print('Extracted fields for', len(out), 'jobs')
