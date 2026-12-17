"""Category-specific qualification and refitting. No network, no permanent checkpoints."""
import argparse, hashlib, json, os, platform, re, subprocess, sys, tempfile, threading, time
from pathlib import Path
from types import SimpleNamespace
from Forecast import parse_prompt
from Lean_Forecast import publish
from Checkpoint_Run import atomic
ROOT=Path(__file__).resolve().parent
POLICY='V39_ADAPTIVE_CLIENT_2'
REQUALIFY_MONTHS=3

def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def context():
    return {'policy':POLICY,'require_logical_x':os.getenv('USFS_REQUIRE_LOGICAL_X','0'),'logic_assessment_sha256':os.environ.get('USFS_LOGIC_HASH'),'package_sha256':sha(ROOT/'Package_File_Hashes.json'),'metadata':{p.name:sha(p) for p in sorted((ROOT/'metadata').glob('*.csv'))},'platform':platform.platform(),'machine':platform.machine(),'python':platform.python_version()}
def signature(y,x,names,dates,n):
    import numpy as np
    h=hashlib.sha256();h.update(json.dumps([names,dates[:n]],ensure_ascii=False,separators=(',',':')).encode())
    for ar in (y[:n],x[:n]):
        ar=np.asarray(ar,dtype='<f8').copy();ar[np.isnan(ar)]=np.nan;h.update(ar.tobytes(order='C'))
    return h.hexdigest()
def benchmark(y,o,H=3):
    import numpy as np
    return {'LAST':[float(y[o])]*H,'SEASONAL':[float(y[o+h-12]) for h in range(1,H+1)],'RECENT':[max(0.,float(y[o+h-12]+np.median(y[o-5:o+1]-y[o-17:o-11]))) for h in range(1,H+1)]}
def snapshot(model):
    keys=('selected_candidate','selected_fixed_x','tuning_metrics','evaluation_metrics','evaluation_benchmarks','ardl_mode','approach_comparison','challenger_future_x_holdout_metrics','challenger_future_x_holdout_pass','future_x_challenger_decision')
    return {k:model[k] for k in keys if k in model}
def monitoring(state,y,x,names,dates):
    from Universal_Forecasting_Engine import ms
    if state['context']!=context():return False,'Package, metadata or runtime changed',None
    n=len(y);prev=state['last_n'];start=state['qualification_n']
    if n<prev or signature(y,x,names,dates,prev)!=state['data_signature']:return False,'History revised, schema changed or data shortened',None
    if n-start>=REQUALIFY_MONTHS:return False,'Scheduled three-month requalification',None
    if n==prev:return True,'Unchanged category dataset; refit qualified model',None
    actual=[float(v) for v in y[prev:n]];fc=state['last_forecast'][:len(actual)];den=sum(abs(v) for v in actual)
    if not actual or len(fc)!=len(actual) or den<=0:return False,'New data cannot be monitored',None
    w=lambda pred:100*sum(abs(v-p) for v,p in zip(actual,pred))/den
    err=w(fc);bench={k:w(v[:len(actual)]) for k,v in state['last_benchmarks'].items()};hist=state.get('final_holdout_metrics',state['model']['evaluation_metrics'])['WAPE_pct']
    check={'months':[ms(v) for v in dates[prev:n]],'cases':len(actual),'WAPE_pct':err,'benchmark_WAPE_pct':bench,'historical_holdout_WAPE_pct':hist,'threshold_pct':max(hist*1.5,hist+5.0),'benchmark_margin_pp':5.0}
    # Early warning only, not an independent three-horizon holdout.
    if err>max(hist*1.5,hist+5.) or err>min(bench.values())+5.:return False,'Recent realized forecast error exceeded monitoring threshold',check
    # Monitor projected X actually used in previous forecast when observed X is now available.
    for r in state.get('projected_x',[]):
        from Universal_Forecasting_Engine import month
        pos=month(r['x_input_month'])-dates[0];j=r['source_column']-2
        if pos<=n-2 and pos>=12 and pos>=prev-1:
            import math
            a=float(x[pos,j]);naive=float(x[pos-12,j]);p=float(r['x_input_value'])
            if not all(map(math.isfinite,(a,naive,p))) or abs(a-p)>abs(a-naive)+1e-10*max(1.,abs(a-naive)):
                return False,'Newly observed projected X failed seasonal benchmark',check
    return True,'Append-only data; recent forecast monitoring passed',check

def refit(run,selected,state,y,x,names,dates,info,prompt,H):
    from Universal_Forecasting_Engine import run as legacy_run, rounded, ms
    from Expanded_Forecast_By_Name import Pilot,IntegratedPilot,C,clean,require,BYKEY,NO_X_ALLOWED
    from threadpoolctl import threadpool_limits
    from Output_Report import export
    base=run/'baseline';model=state['model'];target=info['target'];fixed=model.get('selected_fixed_x');legacy=state['pilot_candidate'].startswith('LEGACY|')
    info={**info,'vintage_status':'UNKNOWN; historical revised values may differ from real-time releases'}
    with threadpool_limits(limits=1):
        if legacy:
            d=base/'legacy_42_results';d.mkdir();a=SimpleNamespace(workbook=str(selected),horizon=H,refit_state=model)
            legacy_run(a,read(ROOT/'Universal_Config.json'),d,None);f=read(d/'forecast.json');wrapper={**f,'selected_candidate':state['pilot_candidate'],**{k:model[k] for k in ('approach_comparison','challenger_future_x_holdout_metrics','challenger_future_x_holdout_pass','future_x_challenger_decision') if k in model}}
        else:
            _,k,s=model['selected_candidate'].split('|');require(bool(fixed)==(BYKEY[k]['uses_x'] and s!='NONE'),'Qualified model mapping mismatch')
            args=(y,x,names,dates,target,H,C['predictor_availability_lag_months'],model.get('ardl_mode','KNOWN_ONLY'))
            p=IntegratedPilot(*args,mapping=fixed['mapping'],anchor_index=fixed['anchor_index']) if fixed else Pilot(*args)
            v,details,pre=p.predict(k,len(y)-1,s,True)
            fc=[{'month':ms(dates[-1]+h),'horizon':h,'raw_units':v[h-1],'preclip_units':pre[h-1],'baseline_units':rounded(v[h-1])} for h in range(1,H+1)]
            f=clean({**model,'forecast':fc,'fit_details':details,'data_audit':info,'total_baseline_units':sum(r['baseline_units'] for r in fc)});wrapper=f
    atomic(base/'forecast.json',wrapper)
    atomic(run/'baseline_summary.json',{'pilot_source':'SELECTED_PILOT','pilot_forecast':f['forecast'],'pilot_candidate':state['pilot_candidate'],'promotion_gate':'REFIT_PREVIOUSLY_QUALIFIED_PILOT','workbook_sha256':read(run/'run_identity.json')['input_sha256']})
    export(run,prompt);atomic(run/'status.json',{'status':'PASS_EXECUTION_PILOT','production_approved':False});return f

def watch(run,stop):
    last=None
    while not stop.wait(3):
        messages=[]
        for label,path in [('Expanded',run/'baseline'),('Legacy',run/'baseline/legacy_42_results')]:
            try:
                d=read(path/'progress.json');screen=d.get('screen_origins_completed',0);t=d['tuning_configurations_completed'];total=d['tuning_configurations_planned'];g=d['x_gate_origins_saved'];messages.append(f'{label}: {screen} preliminary origins; {t}/{total} full tuning configs; {g} X-validation origins')
            except (OSError,ValueError,KeyError):pass
        msg=' | '.join(messages)
        if msg and msg!=last:print(msg,flush=True);last=msg

def qualify(run,work,target,prompt,input_hash,env,full,H,failure_path=None):
    cmd=[sys.executable,str(ROOT/'Run_Baseline.py'),'--target',target,'--workbook',str(work),'--out',str(run),'--mode','fresh','--max-seconds','0','--horizon',str(H),'--prompt',prompt,'--expected-input-sha256',input_hash]
    stop=threading.Event();t=threading.Thread(target=watch,args=(run,stop),daemon=True);t.start()
    try:rc=subprocess.run(cmd,env=env).returncode
    finally:stop.set();t.join()
    if rc:
        if failure_path is not None:
            failure_path.parent.mkdir(parents=True,exist_ok=True)
            logs={}
            for log in sorted((run/'execution_audit').glob('*.txt'))+[run/'baseline/legacy_console.log']:
                if log.is_file():logs[str(log.relative_to(run))]=log.read_text(encoding='utf-8',errors='replace')[-24000:]
            atomic(failure_path,{'status':'BLOCKED_OR_FAILED','target':target,'exit_code':rc,'logs':logs})
            print('Failure evidence: '+str(failure_path),flush=True)
        for log in sorted((run/'execution_audit').glob('*.stderr.txt')):
            print('\n'.join(log.read_text(encoding='utf-8',errors='replace').splitlines()[-12:]))
        raise ValueError('Qualification failed; previous completed output unchanged')
    base=run/'baseline';summary=read(run/'baseline_summary.json');f=read(base/'forecast.json');model=read(base/'legacy_42_results/forecast.json') if summary['pilot_candidate'].startswith('LEGACY|') else f
    model.update({k:f[k] for k in ('approach_comparison','challenger_future_x_holdout_metrics','challenger_future_x_holdout_pass','future_x_challenger_decision') if k in f})
    counts={}
    for label,p in [('expanded',base),('legacy',base/'legacy_42_results')]:
        counts[label]={'configurations_screened':read(p/'forecast.json').get('expanded_configurations_screened' if label=='expanded' else 'configurations_screened'), 'x_validation_origins':read(p/'progress.json')['x_gate_origins_saved']}
        if (p/'progressive_screen.json').exists():counts[label]['full_tuning_shortlist']=read(p/'progressive_screen.json')['shortlisted_count']
        counts[label]['full_tuning_origins']=read(p/'progress.json')['tuning_origins_saved']
        vrows=read(p/'x_gate_variants.json');extra=[r for r in vrows if r['variant'].startswith('LOGIC_')];counts[label]['logic_variants_tested']=len(extra);counts[label]['logic_variants_qualified']=sum(r['status']=='ELIGIBLE_FIXED_X' for r in extra)
    return model,summary['pilot_candidate'],counts

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('prompt',nargs='?');ap.add_argument('--workbook',default=str(ROOT/'DATA FILE.xlsx'));ap.add_argument('--expected-input-sha256');ap.add_argument('--horizon',type=int);ap.add_argument('--requalify',action='store_true');ap.add_argument('--full-search',action='store_true',help='Optional full V3.7 bounded search; does not overwrite progressive qualification');ap.add_argument('--output-root',default=str(ROOT));a=ap.parse_args();start=time.monotonic()
    try:
        prompt=a.prompt or input('Forecast request: ');work=Path(a.workbook).resolve();target=parse_prompt(prompt,work);from Forecast import requested_horizon;H=a.horizon or requested_horizon(prompt);input_hash=sha(work)
        a.expected_input_sha256=a.expected_input_sha256 or input_hash
        if not 1<=H<=12:raise ValueError('Forecast horizon must be from 1 to 12 months')
        env=dict(os.environ,USFS_LOCAL_LEAN='1',USFS_PROGRESSIVE='0' if a.full_search else '1',PYTHONUNBUFFERED='1',PYTHONIOENCODING='utf-8');os.environ['USFS_PROGRESSIVE']=env['USFS_PROGRESSIVE']
        for key in ('GROQ_API_KEY','GEMINI_API_KEY','OPENAI_API_KEY'):env.pop(key,None)
        cmd=[sys.executable,str(ROOT/'Verify_Baseline_Package.py'),'--workbook',str(work)]
        if a.expected_input_sha256:cmd+=['--expected-input-sha256',a.expected_input_sha256]
        check=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',env=env)
        if check.returncode:raise ValueError('Preflight failed: '+check.stdout+check.stderr)
        from Forecast_By_Name import extract
        from Universal_Forecasting_Engine import read_input,ms
        from Output_Report import rows
        key=re.sub(r'[^A-Za-z0-9]+','_',target);root=Path(a.output_root).resolve();reg=root/'Qualified_Models'/(key+'.json');dest=root/('Full_Search_Reference' if a.full_search else 'results')/key
        with tempfile.TemporaryDirectory(prefix='usfs_v37_') as td:
            tmp=Path(td);selected=tmp/'selected.xlsx';extract(work,target,selected);y,x,names,dates,info=read_input(selected);n=len(y)
            reuse=False;state=None;monitor=None;reason='First qualification or explicit requalification';same_horizon=False
            if reg.is_file() and not (a.requalify or a.full_search):
                try:
                    state=read(reg)
                    if state['target']!=target:raise ValueError('Category mismatch')
                    same_horizon=state.get('horizon')==H
                    state['horizon']=H
                    reuse,reason,monitor=monitoring(state,y,x,names,dates)
                    if not same_horizon:reuse=False;reason='Requested horizon changed; requalify for matching historical evaluation'
                except (ValueError,KeyError,TypeError,IndexError,OSError) as e:reuse=False;reason='Stored qualification unusable: '+str(e)
            run=tmp/'run'
            if reuse:
                print('Refitting '+target+' independently: '+reason,flush=True)
                try:
                    base=run/'baseline';base.mkdir(parents=True);staged=base/'selected_input.xlsx';staged.write_bytes(selected.read_bytes());atomic(run/'run_identity.json',{'input_sha256':input_hash});model=refit(run,staged,state,y,x,names,dates,info,prompt,H);candidate=state['pilot_candidate'];counts=state['qualification_workload'];q_n=state['qualification_n'];q_month=state['qualification_month'];mode='REFIT'
                except Exception as e:
                    import shutil
                    shutil.rmtree(run,ignore_errors=True);reuse=False;reason='Refit failed; requalifying: '+str(e)
            if not reuse:
                print(('Full reference search' if a.full_search else 'Progressive category qualification')+': '+target+' | '+reason,flush=True)
                model,candidate,counts=qualify(run,work,target,prompt,input_hash,env,a.full_search,H,root/'Failure_Logs'/(key+'.json'));q_n=n;q_month=ms(dates[-1]);mode='FULL_REFERENCE' if a.full_search else 'QUALIFICATION'
            os.environ['USFS_FORECAST_HORIZON']=str(H)
            from Adaptive_Ensemble import apply
            try:
                try:ensemble_state=apply(run,prompt,state['ensemble_state'] if reuse and same_horizon else None)
                except Exception as e:
                    if not reuse:raise
                    import shutil
                    shutil.rmtree(run,ignore_errors=True);reuse=False;reason='Adaptive refit failed; requalifying: '+str(e)
                    model,candidate,counts=qualify(run,work,target,prompt,input_hash,env,a.full_search,H,root/'Failure_Logs'/(key+'.json'));q_n=n;q_month=ms(dates[-1]);mode='QUALIFICATION'
                    ensemble_state=apply(run,prompt)
            except Exception as e:
                failure=root/'Failure_Logs'/(key+'.json');failure.parent.mkdir(parents=True,exist_ok=True)
                if not failure.is_file() or 'Qualification failed' not in str(e):
                    atomic(failure,{'status':'BLOCKED_OR_FAILED','target':target,'stage':'ADAPTIVE_ENSEMBLE','error':type(e).__name__+': '+str(e)})
                raise
            for filename in ('All_Model_Comparison.csv','Eligible_Model_Forecasts.csv','Ensemble_Comparison.csv','Model_Weights.csv','Top_30_Model_Forecasts.csv'):
                if not (run/'results'/filename).is_file():raise ValueError('Adaptive output missing: '+filename)
            if sha(work)!=input_hash:raise ValueError('Workbook changed during execution')
            reportpath=run/'results/Forecast_Report.json';report=read(reportpath)
            original_metrics=report['holdout_metrics'];benchmarks=report['statistical_benchmarks'];bw=[v['WAPE_pct'] for v in benchmarks.values() if v and v.get('WAPE_pct') is not None];healthy=len(bw)==3 and original_metrics['WAPE_pct']<=min(bw)+1e-8
            report.update(engine_version='3.9',selected_fixed_x_variant=(model.get('selected_fixed_x') or {}).get('variant') if ensemble_state['selected']['method']=='SINGLE_INCUMBENT' else 'ADAPTIVE_MEMBER_SETS',execution_mode=mode,selection_reason=reason,qualification_month=q_month,qualification_workload=counts,holdout_scope='Qualification-time historical holdout; not recomputed in refit mode',recent_monitoring=monitor,reusable_qualification=healthy,elapsed_seconds=round(time.monotonic()-start,2),search_exhaustive=False,search_policy="V37_FULL_BOUNDED_COMBINATIONS" if a.full_search else POLICY,full_reference_mode=a.full_search)
            from Client_Qualification import collect_qualification
            qualification_detail=state.get('qualification_detail') if reuse else collect_qualification(run,names,y,x,dates,target)
            report['qualification_detail']=qualification_detail or {}
            atomic(reportpath,report)
            txt=run/'results/Forecast_Report.txt';txt.write_text(txt.read_text(encoding='utf-8')+f'\nExecution mode: {mode}\nQualification month: {q_month}\nHistorical holdout metrics refer to qualification period.\nReason: {reason}\n',encoding='utf-8')
            projections=[]
            for r in rows(run/'results/Used_Variables.csv'):
                if 'PROJECTED' in r['x_input_type'] or 'FORECAST' in r['x_input_type']:
                    projections.append({'x_input_month':r['x_input_month'],'source_column':int(r['source_column']),'x_input_value':float(r['x_input_value'])})
            newstate={'target':target,'horizon':H,'context':context(),'pilot_candidate':candidate,'model':snapshot(model),'qualification_n':q_n,'qualification_month':q_month,'qualification_workload':counts,'qualification_detail':qualification_detail,'ensemble_state':ensemble_state,'final_holdout_metrics':original_metrics,'last_n':n,'data_signature':signature(y,x,names,dates,n),'last_forecast':[r['raw_units'] for r in report['forecast']],'last_benchmarks':benchmark(y,n-1,H),'projected_x':projections}
            publish(run,dest)
            if not a.full_search:
                if healthy:reg.parent.mkdir(parents=True,exist_ok=True);atomic(reg,newstate)
                elif reg.exists():reg.unlink()
            print((dest/'Forecast_Report.txt').read_text(encoding='utf-8'));print(f'Completed in {time.monotonic()-start:.2f} seconds. Results: {dest}',flush=True)
        return 0
    except KeyboardInterrupt:print('Cancelled; no checkpoint retained.');return 130
    except Exception as e:print('BLOCKED_OR_FAILED:',e);return 1
if __name__=='__main__':raise SystemExit(main())
