"""Compare two completed V3.5 outputs. Exact equality standard (stricter than tolerance)."""
import argparse,csv,json,hashlib
from pathlib import Path

def load(p):return json.loads(p.read_text())
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def checkpoints(p):
    result={}
    identity=load(p.parent/'checkpoint_identity.json')
    def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    for f in sorted(p.glob('*.json')):
        r=load(f);key=tuple(r['key'])
        if key in result or r['payload_sha256']!=digest(r['payload']) or r['identity_sha256']!=digest(identity):raise ValueError('Invalid checkpoint: '+str(f))
        result[key]=r['payload_sha256']
    if not result:raise ValueError('Missing checkpoint records')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('run_a');p.add_argument('run_b');p.add_argument('--report',required=True);a=p.parse_args();A=Path(a.run_a).resolve();B=Path(a.run_b).resolve();checks={};errors=[]
    def check(name,fn):
        try:checks[name]=bool(fn())
        except Exception as e:checks[name]=False;errors.append(name+': '+str(e))
    check('distinct_directories',lambda:A!=B)
    check('completed',lambda:all(load(x/'status.json')['status']=='PASS_EXECUTION_PILOT' for x in (A,B)))
    check('run_identity',lambda:load(A/'run_identity.json')==load(B/'run_identity.json'))
    check('runtime_identity',lambda:all(load(A/'baseline/checkpoint_identity.json')[k]==load(B/'baseline/checkpoint_identity.json')[k] for k in ('platform','machine','python','packages','args')))
    for rel in ['baseline_summary.json','baseline/checkpoint_plan.json','baseline/legacy_42_results/checkpoint_plan.json']:
        check(rel,lambda rel=rel:load(A/rel)==load(B/rel))
    for rel in ['baseline/forecast.csv','baseline/validation.csv','baseline/candidate_metrics.csv','baseline/selected_validation.csv','baseline/selected_variables.csv','baseline/x_qualification_final.csv','baseline/legacy_42_results/forecast.csv','baseline/legacy_42_results/validation.csv','baseline/legacy_42_results/candidate_metrics.csv']:
        check(rel,lambda rel=rel:csvrows(A/rel)==csvrows(B/rel))
    for prefix in ['baseline','baseline/legacy_42_results']:
        for rel in ['x_gate_decisions.json','x_gate_variants.json','x_gate_selected_sets.json','x_gate_effective_metrics.json']:
            check(prefix+'/'+rel,lambda prefix=prefix,rel=rel:load(A/prefix/rel)==load(B/prefix/rel))
        for rel in ['x_gate_validation.csv','x_gate_future_x.csv','x_gate_stability.csv']:
            check(prefix+'/'+rel,lambda prefix=prefix,rel=rel:csvrows(A/prefix/rel)==csvrows(B/prefix/rel))
    for rel in ['baseline/checkpoints','baseline/legacy_42_results/checkpoints']:
        check(rel,lambda rel=rel:checkpoints(A/rel)==checkpoints(B/rel))
    for rel in ['results/Forecast_Months.csv','results/Used_Variables.csv','results/Historical_Used_Data.csv','results/Used_Variable_Definitions.csv']:
        check(rel,lambda rel=rel:csvrows(A/rel)==csvrows(B/rel))
    check('results/Forecast_Report.json',lambda:load(A/'results/Forecast_Report.json')==load(B/'results/Forecast_Report.json'))
    report={'status':'PASS_EXACT_REPRODUCIBILITY_COMPARISON' if all(checks.values()) else 'NOT_VERIFIED_OR_MISMATCH','checks':checks,'errors':errors,'independent_execution_provenance':'Requires operator attestation; separate directories alone do not prove independent runs.','production_approved':False}
    with Path(a.report).open('x') as f:json.dump(report,f,indent=2)
    print(json.dumps(report,indent=2));return 0 if all(checks.values()) else 1
if __name__=='__main__':raise SystemExit(main())
