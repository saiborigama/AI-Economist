"""Compare final pilot across platforms: exact discrete decisions, explicit numerical tolerance."""
import argparse,json,math
from pathlib import Path
from Output_Report import rows
p=argparse.ArgumentParser();p.add_argument('run_a');p.add_argument('run_b');p.add_argument('--report',required=True);a=p.parse_args();A=Path(a.run_a);B=Path(a.run_b)
def load(p):return json.loads(p.read_text(encoding='utf-8'))
x,y=[load(z/'results/Forecast_Report.json') for z in (A,B)];c={}
c['distinct_paths']=A.resolve()!=B.resolve();c['completed']=all(load(z/'status.json')['status']=='PASS_EXECUTION_PILOT' for z in (A,B));c['run_identity']=load(A/'run_identity.json')==load(B/'run_identity.json')
for k in ('pilot_model','promotion_gate','common_x_variables','common_x_count','total_units'):c[k]=x[k]==y[k]
c['months_and_rounded_forecast']=[(v['month'],v['baseline_units']) for v in x['forecast']]==[(v['month'],v['baseline_units']) for v in y['forecast']]
c['raw_units_tolerance']=len(x['forecast'])==len(y['forecast']) and all(math.isclose(v['raw_units'],w['raw_units'],rel_tol=1e-9,abs_tol=1e-6) for v,w in zip(x['forecast'],y['forecast']))
for k in ('tuning_metrics','holdout_metrics'):
 c[k]=x[k].keys()==y[k].keys() and all((v==y[k][j] if v is None or isinstance(v,int) else isinstance(y[k][j],(int,float)) and math.isclose(v,y[k][j],rel_tol=1e-9,abs_tol=1e-8)) for j,v in x[k].items())
xx,yy=[rows(z/'results/Used_Variables.csv') for z in (A,B)];numeric={'component_weight','x_input_value','x_annual_change'}
c['used_variable_register']=len(xx)==len(yy) and all(v.keys()==w.keys() and all((u==w[k] if k not in numeric or u=='' or w[k]=='' else math.isclose(float(u),float(w[k]),rel_tol=1e-9,abs_tol=1e-6)) for k,u in v.items()) for v,w in zip(xx,yy))
report={'status':'PASS_FINAL_PILOT_COMPARISON' if all(c.values()) else 'MISMATCH_OR_UNVERIFIED','checks':c,'scope':'Final pilot only; not full candidate/checkpoint equality. Independence requires operator attestation.','production_approved':False}
with Path(a.report).open('x',encoding='utf-8') as f:json.dump(report,f,indent=2)
print(json.dumps(report,indent=2));raise SystemExit(0 if all(c.values()) else 1)
