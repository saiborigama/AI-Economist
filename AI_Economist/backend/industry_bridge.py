"""Connect the verified Step08B Activa experiment; never promote it to a validated forecast."""
import hashlib,json,os
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
ROOT=Path(__file__).resolve().parent/'industry'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))

def bundle():
    manifest=read(ROOT/'manifest.json')
    for name,digest in manifest.items():
        if sha(ROOT/name)!=digest:raise ValueError('Industry pilot file identity mismatch')
    source=ROOT/'pilot'
    external=os.environ.get('INDUSTRY_INTELLIGENCE_ROOT')
    if external:
        source=Path(external)/'05_Test_Results'/'Step08B'/'ACTIVA'/'2026-12-15'
        for p in (ROOT/'pilot').iterdir():
            q=source/p.name
            if not q.is_file() or p.read_bytes().replace(b'\r\n',b'\n')!=q.read_bytes().replace(b'\r\n',b'\n'):
                raise ValueError('External industry handoff differs from reviewed pilot')
    h=read(source/'Industry_Revision_Handoff.json'); s=read(source/'Step08B_Summary.json'); a=read(source/'Scenario_Assumptions_and_Results.json')
    b=read(ROOT/'baseline'/'Baseline_Handoff.json')
    if h['baseline_handoff_sha256']!=sha(ROOT/'baseline'/'Baseline_Handoff.json') or h['baseline_workbook_sha256_reported']!=b['request']['workbook_sha256'] or h['baseline_model']!=b['model'] or h['baseline_holdout_metrics']!=b['holdout_metrics'] or h['promote_as_final_forecast'] is not False or h['production_approved'] is not False or h['industry_revision_is_scenario'] is not True or h['accuracy_improvement']!='NOT_ESTABLISHED':raise ValueError('Industry handoff provenance mismatch')
    if h['months']!=[dict(r,period_type=h['months'][i]['period_type'],scenario_low_units=h['months'][i]['scenario_low_units'],scenario_high_units=h['months'][i]['scenario_high_units']) for i,r in enumerate(next(x for x in a['scenarios'] if x['is_central'])['months'])]:raise ValueError('Scenario mismatch')
    if [(r['month'],r['baseline_units']) for r in h['months']]!=[(r['month'],r['baseline_units']) for r in b['forecast']]:raise ValueError('Scenario baseline mismatch')
    for r in h['months']:
        if r['revised_units']-r['baseline_units']!=r['adjustment_units']:raise ValueError('Scenario arithmetic mismatch')
    if sum(r['revised_units'] for r in h['months'])!=h['experimental_revised_total_units'] or sum(r['baseline_units'] for r in h['months'])!=h['baseline_total_units'] or s['experimental_revised_total_units']!=h['experimental_revised_total_units']:raise ValueError('Scenario total mismatch')
    return h,b,a

def attach(data,workbook,*,replay=False):
    """Only identical original workbook, target, model, raw outputs, metrics and model members qualify."""
    h,b,a=bundle(); r=data['report']; current=read(Path(data['path'])/'Baseline_Handoff.json')
    if sha(workbook)!=b['request']['workbook_sha256']:return False
    fields=('schema','version','target','request','model','selected_approach','total_units','holdout_metrics','common_x_variables','economic_assessment_sha256','industry_adjustment_applied','production_approved')
    if any(current.get(k)!=b.get(k) for k in fields):return False
    if len(current['forecast'])!=len(b['forecast']):return False
    for x,y in zip(current['forecast'],b['forecast']):
        if {k:v for k,v in x.items() if k!='promotion_gate'}!={k:v for k,v in y.items() if k!='promotion_gate'}:return False
    for k in ('method','members','weights','tuning_metrics','holdout_metrics'):
        if current['ensemble_selection'].get(k)!=b['ensemble_selection'].get(k):return False
    data['industry']={'handoff':h,'assumptions':a,'replay':replay}
    return True

def replay(load_result,workbook):
    data=load_result(ROOT/'baseline','Activa')
    if not attach(data,workbook,replay=True):raise ValueError('Stored pilot does not match dataset')
    return data
