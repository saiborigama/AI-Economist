"""One entry point for a fresh or resumable statistical-only V3.5 pilot."""
import argparse, hashlib, json, os, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,obj):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(obj,indent=2)+'\n');os.replace(tmp,p)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--target',required=True);p.add_argument('--workbook',required=True);p.add_argument('--out',required=True);p.add_argument('--mode',choices=['fresh','resume'],required=True);p.add_argument('--max-seconds',type=float,default=20);p.add_argument('--horizon',type=int,default=3);p.add_argument('--expected-input-sha256');p.add_argument('--prompt');a=p.parse_args()
    out=Path(a.out).resolve();work=Path(a.workbook).resolve();state=out/'run_identity.json';engine=out/'baseline';diag=out/'x_diagnostics'
    if not 1<=a.horizon<=12:raise SystemExit('BLOCKED_OR_FAILED: horizon must be from 1 to 12 months')
    profile=json.loads((ROOT/'Automobile_Model_Profile.json').read_text()); model_ids='ALL' if os.getenv('USFS_PROGRESSIVE')=='0' else ','.join(profile['model_ids'])
    identity={'target':a.target,'input_sha256':sha(work),'manifest_sha256':sha(ROOT/'Package_File_Hashes.json'),'version':'3.7','logic_assessment_sha256':os.environ.get('USFS_LOGIC_HASH'),'horizon':a.horizon,'model':model_ids,'selection':'AUTO','metadata_hashes':{n:sha(ROOT/'metadata'/n) for n in ('Target_Definitions.csv','Data_Dictionary.csv')}}
    if a.expected_input_sha256 and identity['input_sha256']!=a.expected_input_sha256.lower():raise SystemExit('BLOCKED_OR_FAILED: workbook hash mismatch')
    if a.mode=='fresh':
        if out.exists():raise SystemExit('BLOCKED_OR_FAILED: fresh run needs a new directory')
        out.mkdir(parents=True);write(state,identity)
    elif not state.is_file() or json.loads(state.read_text())!=identity:raise SystemExit('BLOCKED_OR_FAILED: V3.5 run missing or identity mismatch')
    audit=out/'execution_audit';audit.mkdir(exist_ok=True)
    # Audit logs outside the engine checkpoint directory.
    def call(label,args):
        stem=audit/f'{len(list(audit.glob("*.command.json")))+1:04d}_{label}'
        cmd=[sys.executable,str(ROOT/args[0]),*map(str,args[1:])];write(stem.with_suffix('.command.json'),{'command':cmd});start=time.monotonic()
        with stem.with_suffix('.stdout.txt').open('w') as stdout, stem.with_suffix('.stderr.txt').open('w') as stderr:
            rc=subprocess.run(cmd,stdout=stdout,stderr=stderr,env={k:v for k,v in os.environ.items() if k not in ('GROQ_API_KEY','GEMINI_API_KEY','OPENAI_API_KEY')}).returncode
        write(stem.with_suffix('.result.json'),{'exit_code':rc,'seconds':time.monotonic()-start});return rc
    def status(s,reason,rc):
        write(out/'status.json',{'status':s,'reason':reason,'production_approved':False,'industry_adjustment_applied':False});print(s+': '+reason);return rc
    pre=['Verify_Baseline_Package.py','--workbook',work]
    pre+=['--expected-input-sha256',identity['input_sha256']]
    if call('preflight',pre):return status('BLOCKED_OR_FAILED','Preflight failed',1)
    s=engine/'status.json'
    if not s.is_file() or json.loads(s.read_text()).get('status')!='PASS_EXECUTION_PILOT':
        rc=call('baseline',['Expanded_Forecast_By_Name.py','--target',a.target,'--workbook',work,'--model',model_ids,'--compare-legacy','--selection','AUTO','--horizon',a.horizon,'--out',engine,'--resume','--max-seconds',a.max_seconds,'--expected-input-sha256',identity['input_sha256']])
        if rc==75:return status('PAUSED_RESUMABLE','Repeat same command with --mode resume',75)
        if rc:return status('BLOCKED_OR_FAILED','Engine failure; see logs',1)
    if sha(work)!=identity['input_sha256']:return status('BLOCKED_OR_FAILED','Workbook changed',1)
    f=json.loads((engine/'forecast.json').read_text());gate=f['promotion_gate']
    for ep in (engine,engine/'legacy_42_results'):
        if not (ep/'x_gate_effective_metrics.json').is_file() or not (ep/'x_gate_decisions.json').is_file():return status('BLOCKED_OR_FAILED','Integrated X gate evidence missing',1)
    if f.get('x_gate_policy')!='V35_COMMON_X_COUNT_TUNING_GATE':return status('BLOCKED_OR_FAILED','Incorrect X gate policy',1)
    if gate.startswith('NO_UPGRADE'):
        pilot=f['incumbent_forecast'];label='INCUMBENT_PILOT';pilot_x=f['incumbent_fixed_x']
    else:pilot=f['forecast'];label='SELECTED_PILOT';pilot_x=f['selected_fixed_x']
    write(out/'baseline_summary.json',{'status':'STATISTICAL_PILOT_ONLY','promotion_gate':gate,'pilot_source':label,'pilot_forecast':pilot,'expanded_engine_forecast':f['forecast'],'production_approved':False,'industry_adjustment_applied':False,'x_validation':'INTEGRATED_TUNING_GATE','selected_candidate':f['selected_candidate'],'selected_fixed_x':f['selected_fixed_x'],'pilot_fixed_x':pilot_x,'pilot_candidate':('LEGACY|'+f['legacy_selected_candidate'] if label=='INCUMBENT_PILOT' else f['selected_candidate'])})
    try:
        from Output_Report import export
        export(out,a.prompt)
    except Exception as e:return status('BLOCKED_OR_FAILED','Output validation failed: '+str(e),1)
    return status('PASS_EXECUTION_PILOT','Baseline and integrated common X gate complete; no production approval',0)
if __name__=='__main__':raise SystemExit(main())
