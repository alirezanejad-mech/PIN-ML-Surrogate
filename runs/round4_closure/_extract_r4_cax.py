import json, math
from odbAccess import openOdb
def trapz(x, y): return sum(0.5*(y[i]+y[i-1])*(x[i]-x[i-1]) for i in range(1, len(x)))
def W_soft(ep, s, sy=52.0, e0=0.25): return sy*((1.0-s)*ep + s*e0*(1.0-math.exp(-ep/e0)))
manifest = json.load(open('r4_cax_manifest.json'))
out = []
for m in manifest:
    j = m['job_name']
    odb = openOdb(j + '.odb', readOnly=True)
    step = odb.steps['Step-1']
    hr = [h for h in step.historyRegions.values() if 'RF2' in h.historyOutputs][0]
    u = [-p[1] for p in hr.historyOutputs['U2'].data]
    f = [-p[1] for p in hr.historyOutputs['RF2'].data]
    ea_J = trapz(u, f)/1000.0
    sea = ea_J / float(m['mass_g'])
    fr = step.frames[-1]
    evol = {v.elementLabel: float(v.data) for v in fr.fieldOutputs['EVOL'].values}
    pe = {}
    for v in fr.fieldOutputs['PEEQ'].values:
        pe.setdefault(v.elementLabel, []).append(float(v.data))
    tv = sum(evol.values())
    pmean = sum((sum(pe[e])/len(pe[e]))*evol[e] for e in pe)/tv
    act_frac = sum(evol[e] for e in pe if (sum(pe[e])/len(pe[e])) >= 0.10)/tv
    w_mean_pe = W_soft(pmean, float(m['s']))
    mean_w_pe = sum(W_soft(sum(pe[e])/len(pe[e]), float(m['s']))*evol[e] for e in pe)/tv
    jensen_pen_pct = 100.0*(w_mean_pe - mean_w_pe)/max(w_mean_pe, 1e-9)
    # Min deformed inner bore radius (for hollow designs)
    inst = odb.rootAssembly.instances[list(odb.rootAssembly.instances.keys())[0]]
    r0_map = {n.label: float(n.coordinates[0]) for n in inst.nodes}
    min_r_def = 999.0
    if float(m['beta']) < 0.92:
        for v in fr.fieldOutputs['U'].values:
            r0 = r0_map.get(v.nodeLabel, 0.0)
            if r0 > 0.1:
                rd = r0 + float(v.data[0])
                if rd < min_r_def: min_r_def = rd
    else:
        min_r_def = 0.0
    out.append({
        'job_name': j, 'group': m['group'], 'geometry': m['geometry'], 's': m['s'], 'ref': m['ref'],
        'SEA_2D': round(sea, 4), 'PEEQ_vol_mean': round(pmean, 4),
        'active_vol_pct': round(100.0*act_frac, 1),
        'jensen_penalty_pct': round(jensen_pen_pct, 2),
        'min_r_bore_mm': round(min_r_def, 3),
    })
    odb.close()
json.dump(out, open('r4_cax_results.json', 'w'), indent=2)
