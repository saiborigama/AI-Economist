"""Optional economic intelligence pilot over the V3.7 statistical engine."""
import argparse,csv,json,os,re,subprocess,sys,time
from pathlib import Path
from Forecast import parse_prompt
from Dataset_Validation import sha
from Checkpoint_Run import atomic
from Economic_Intelligence_Agent import assess
ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('prompt',nargs='?');p.add_argument('--workbook',default=str(ROOT/'DATA FILE.xlsx'));p.add_argument('--output-root',default=str(ROOT));p.add_argument('--expected-input-sha256');p.add_argument('--requalify',action='store_true');p.add_argument('--full-search',action='store_true');p.add_argument('--refresh-logic',action='store_true');p.add_argument('--statistical-only',action='store_true');p.add_argument('--assess-only',action='store_true');p.add_argument('--cached-logic-only',action='store_true');p.add_argument('--require-logic',action='store_true');a=p.parse_args();start=time.monotonic()
    try:
        prompt=a.prompt or input('Forecast request: ');work=Path(a.workbook).resolve();target=parse_prompt(prompt,work);root=Path(a.output_root).resolve()
        a.expected_input_sha256=a.expected_input_sha256 or sha(work)
        env={k:v for k,v in os.environ.items() if k not in ('GROQ_API_KEY','OPENAI_API_KEY','GEMINI_API_KEY','USFS_LOGIC_GUIDANCE','USFS_LOGIC_HASH')}
        pre=[sys.executable,str(ROOT/'Verify_Baseline_Package.py'),'--workbook',str(work)]
        if a.expected_input_sha256:pre+=['--expected-input-sha256',a.expected_input_sha256]
        check=subprocess.run(pre,env=env,capture_output=True,text=True,encoding='utf-8')
        if check.returncode:raise ValueError('Preflight failed: '+check.stdout)
        if a.statistical_only and (a.assess_only or a.require_logic or a.cached_logic_only):raise ValueError('Conflicting logical modes')
        if a.refresh_logic and a.cached_logic_only:raise ValueError('Cannot refresh in cached-only mode')
        logic=assess(work,target,root,refresh=a.refresh_logic,offline=a.statistical_only,cached_only=a.cached_logic_only)
        rows=logic['assessments'];print('Economic intelligence: '+logic['status'],flush=True)
        if a.assess_only or a.require_logic and not rows:
            print('Logical assessments: '+str(len(rows))+'; '+str(logic.get('error_type','')),flush=True)
            return 0 if rows else 1
        env['USFS_REQUIRE_LOGICAL_X']='1' if not a.statistical_only or os.getenv('USFS_REQUIRE_LOGICAL_X')=='1' else '0'
        if rows:
            env['USFS_LOGIC_GUIDANCE']=json.dumps({str(r['column_id']):r['relevance'] for r in rows},sort_keys=True)
            env['USFS_LOGIC_HASH']=logic['assessment_sha256']
        cmd=[sys.executable,str(ROOT/'V37_Forecast.py'),prompt,'--workbook',str(work),'--output-root',str(root)]
        if a.expected_input_sha256:cmd+=['--expected-input-sha256',a.expected_input_sha256]
        if a.requalify:cmd+=['--requalify']
        if a.full_search:cmd+=['--full-search']
        rc=subprocess.run(cmd,env=env).returncode
        if rc:return rc
        dest=root/('Full_Search_Reference' if a.full_search else 'results')/re.sub(r'[^A-Za-z0-9]+','_',target)
        reportpath=dest/'Forecast_Report.json';report=json.loads(reportpath.read_text(encoding='utf-8'))
        with (dest/'Used_Variables.csv').open(encoding='utf-8-sig',newline='') as f:used=list(csv.DictReader(f))
        selected_ids={int(r['source_column']) for r in used if r.get('source_column')}
        selected=[r for r in rows if r['column_id'] in selected_ids]
        names={r['column_id']:r['name'] for r in logic.get('metadata',{}).get('variables',[])}
        info={'version':'3.9','statistical_engine_version':report.get('engine_version'),'status':logic['status'],'provider':logic.get('provider'),'model':logic.get('model'),'assessment_sha256':logic.get('assessment_sha256'),'batch_models':logic.get('batch_models'),'assessments_count':len(rows),'selected_assessments':[{'variable':names.get(r['column_id'],'UNKNOWN'),**r} for r in selected],'selected_fixed_x_variant':report.get('selected_fixed_x_variant'),'policy':'AUTOMOBILE_LOGIC_GATE_2' if env['USFS_REQUIRE_LOGICAL_X']=='1' else 'STATISTICAL_ONLY','review_status':'UNREVIEWED_ECONOMIC_HYPOTHESES' if rows else 'UNAVAILABLE','production_approved':False,'elapsed_seconds':round(time.monotonic()-start,2)}
        atomic(dest/'Economic_Logic.json',{**info,'all_assessments':[{'variable':names.get(r['column_id'],'UNKNOWN'),**r} for r in rows],'error_type':logic.get('error_type'),'batches_saved':logic.get('batches_saved'),'batches_total':logic.get('batches_total')})
        report['economic_intelligence']=info;atomic(reportpath,report)
        import hashlib
        handoff={'schema':'USFS_BASELINE_HANDOFF_1','version':'3.9','status':'STATISTICAL_PILOT_NOT_PRODUCTION_APPROVED','target':target,'request':report['request'],'model':report['pilot_model'],'selected_approach':report['selected_approach'],'forecast':report['forecast'],'total_units':report['total_units'],'holdout_metrics':report['holdout_metrics'],'common_x_variables':report['common_x_variables'],'ensemble_selection':report.get('ensemble_selection',{}).get('selected'),'economic_assessment_sha256':logic.get('assessment_sha256'),'forecast_report_sha256':hashlib.sha256(reportpath.read_bytes()).hexdigest(),'industry_adjustment_applied':False,'production_approved':False}
        atomic(dest/'Baseline_Handoff.json',handoff)
        text='\nUSFS V3.9 economic intelligence: '+logic['status']+'\nIn economic mode, X variables must pass logical relevance and statistical qualification. Historical-only mode uses its statistical gates.\n'
        for r in selected:text+=f"{names.get(r['column_id'],'UNKNOWN')}: {r['relevance']} | {r['direction']} | {r['mechanism']} | Caveat: {r['caveat']}\n"
        text+='Logical relationships are hypotheses, not proven causal effects. No production approval.\n'
        with (dest/'Forecast_Report.txt').open('a',encoding='utf-8') as f:f.write(text)
        print(text,flush=True);return 0
    except KeyboardInterrupt:return 130
    except Exception as e:print('BLOCKED_OR_FAILED:',e);return 1
if __name__=='__main__':raise SystemExit(main())
