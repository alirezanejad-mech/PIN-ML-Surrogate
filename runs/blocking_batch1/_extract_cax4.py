import json, math, os
from odbAccess import openOdb
def trapz(x, y): return sum(0.5*(y[i]+y[i-1])*(x[i]-x[i-1]) for i in range(1, len(x)))
def W_soft(ep, s, sy=52.0, e0=0.25):
    # Exact integral_0^ep sy*(1 - s*(1 - exp(-x/e0))) dx
    return sy * ((1.0 - s)*ep + s*e0*(1.0 - math.exp(-ep/e0)))
manifest = json.load(open('cax_manifest.json'))
out = []
for m in manifest:
    j = m['job_name']
    odb = openOdb(j + '.odb', readOnly=True)
    step = odb.steps['Step-1']
    hr_rp = [hr for hr in step.historyRegions.values() if 'RF2' in hr.historyOutputs][0]
    u = [-p[1] for p in hr_rp.historyOutputs['U2'].data]
    f = [-p[1] for p in hr_rp.historyOutputs['RF2'].data]
    # Abaqus CAX4 RF2 is ALREADY total 2*pi axisymmetric force [N]
    ea_J = trapz(u, f) / 1000.0
    sea = ea_J / float(m['mass_g'])
    hr_e = [hr for hr in step.historyRegions.values() if 'ALLPD' in hr.historyOutputs][0]
    allpd_J = float(hr_e.historyOutputs['ALLPD'].data[-1][1]) / 1000.0
    allsd_pct = 100.0 * float(hr_e.historyOutputs['ALLSD'].data[-1][1]) / max(float(hr_e.historyOutputs['ALLIE'].data[-1][1]), 1e-12)
    fr = step.frames[-1]
    evol = {v.elementLabel: float(v.data) for v in fr.fieldOutputs['EVOL'].values}
    peeq_el = {}
    for v in fr.fieldOutputs['PEEQ'].values:
        peeq_el.setdefault(v.elementLabel, []).append(float(v.data))
    tot_v = 0.0; sum_pv = 0.0; sum_w = 0.0
    for eid, pvs in peeq_el.items():
        v = evol.get(eid, 0.0)
        pm = sum(pvs)/len(pvs)
        tot_v += v; sum_pv += pm * v
        sum_w += W_soft(pm, float(m['s'])) * v / 1000.0  # J
    p_mean_vw = sum_pv / max(tot_v, 1e-12)
    p_sd_vw = math.sqrt(sum(((sum(peeq_el[e])/len(peeq_el[e]) - p_mean_vw)**2)*evol.get(e,0.0) for e in peeq_el) / max(tot_v, 1e-12))
    out.append({
        'job_name': j, 'geometry': m['geometry'], 's': m['s'],
        'SEA_2D_kJ_kg': round(sea, 4), 'EA_2D_J': round(ea_J, 4),
        'ALLPD_J': round(allpd_J, 4), 'W_closure_J': round(sum_w, 4),
        'closure_ratio': round(sum_w / max(allpd_J, 1e-9), 4),
        'PEEQ_vol_mean': round(p_mean_vw, 4), 'PEEQ_vol_sd': round(p_sd_vw, 4),
        'ALLSD_pct': round(allsd_pct, 3),
    })
    odb.close()
json.dump(out, open('cax_results.json', 'w'), indent=2)
print('Extracted', len(out), 'CAX4 sway-decoupled runs')
