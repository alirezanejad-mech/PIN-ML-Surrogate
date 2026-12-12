import json, os
from odbAccess import openOdb
out = {}
for j in ['exp_Solid_H20', 'exp_Solid_H228', 'exp_Hollow_Taper']:
    if not os.path.exists(j + '.odb'): continue
    odb = openOdb(j + '.odb', readOnly=True)
    hr = [h for h in odb.steps['Step-1'].historyRegions.values() if 'ALLKE' in h.historyOutputs][0]
    ie = max(p[1] for p in hr.historyOutputs['ALLIE'].data)
    ke_max = max(p[1] for p in hr.historyOutputs['ALLKE'].data)
    ae = abs(hr.historyOutputs['ALLAE'].data[-1][1])
    out[j] = {'ALLKE_max_pct_ALLIE': round(100.0*ke_max/max(ie,1e-12), 3), 'ALLAE_pct_ALLIE': round(100.0*ae/max(ie,1e-12), 3)}
    odb.close()
print('EXPLICIT_ENERGY_CHECK:', json.dumps(out))
