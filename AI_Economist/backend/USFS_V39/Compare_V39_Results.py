"""Compare completed category output folders; independence still needs operator evidence."""
import argparse,json,math,hashlib
from pathlib import Path
from Output_Report import rows

def load(p):return json.loads(p.read_text(encoding='utf-8'))
def close(a,b):return isinstance(a,(int,float)) and isinstance(b,(int,float)) and math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-6)
def run(a,b):
    A,B=map(Path,(a,b));x,y=[load(z/'Forecast_Report.json') for z in (A,B)];checks={}
    checks['distinct_folders']=A.resolve()!=B.resolve()
    for k in ('engine_version','pilot_model','selected_approach','common_x_variables','common_x_count','total_units','promotion_gate'):checks[k]=x.get(k)==y.get(k)
    checks['v39']=x.get('engine_version')==y.get('engine_version')=='3.9'
    for k in ('category','workbook_sha256','forecast_months','geography','sales_definition','data_dictionary_sha256','target_definitions_sha256'):checks[k]=x['request'].get(k)==y['request'].get(k)
    checks['logic_identity']=x.get('economic_intelligence',{}).get('assessment_sha256')==y.get('economic_intelligence',{}).get('assessment_sha256')
    checks['fresh_qualification']=x.get('execution_mode')==y.get('execution_mode')=='QUALIFICATION'
    checks['handoff_integrity']=all(load(z/'Baseline_Handoff.json')['forecast_report_sha256']==hashlib.sha256((z/'Forecast_Report.json').read_bytes()).hexdigest() for z in (A,B))
    checks['rounded_forecast']=[(r['month'],r['baseline_units']) for r in x['forecast']]==[(r['month'],r['baseline_units']) for r in y['forecast']]
    checks['raw_forecast']=len(x['forecast'])==len(y['forecast'])==3 and all(close(v['raw_units'],w['raw_units']) for v,w in zip(x['forecast'],y['forecast']))
    for k in ('tuning_metrics','holdout_metrics'):
        xx,yy=x[k],y[k];checks[k]=xx.keys()==yy.keys() and all((v==yy[j] if v is None or isinstance(v,int) else close(v,yy[j])) for j,v in xx.items())
    xx,yy=[rows(z/'Model_Weights.csv') for z in (A,B)];checks['weights']=len(xx)==len(yy) and all(v['model']==w['model'] and v['approach']==w['approach'] and close(float(v['weight']),float(w['weight'])) for v,w in zip(xx,yy))
    xx,yy=[rows(z/'Used_Variables.csv') for z in (A,B)];nums={'component_weight','x_input_value','x_annual_change'}
    checks['used_variables']=len(xx)==len(yy) and all(v.keys()==w.keys() and all((u==w[k] if k not in nums or not u or not w[k] else close(float(u),float(w[k]))) for k,u in v.items()) for v,w in zip(xx,yy))
    return {'status':'PASS_NUMERICAL_COMPARISON' if all(checks.values()) else 'MISMATCH_OR_UNVERIFIED','checks':checks,'independent_execution':'REQUIRES_OPERATOR_EVIDENCE','production_approved':False}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('category_run_a');p.add_argument('category_run_b');p.add_argument('--report');a=p.parse_args();r=run(a.category_run_a,a.category_run_b);text=json.dumps(r,indent=2);print(text)
    if a.report:
        with Path(a.report).open('x',encoding='utf-8') as f:f.write(text+'\n')
    raise SystemExit(0 if r['status']=='PASS_NUMERICAL_COMPARISON' else 1)
