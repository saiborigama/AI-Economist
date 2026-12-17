"""Turn recorded qualification outcomes into client-readable rows; never invent values."""
from model_display import model_name, CATALOG
import json, math
from pathlib import Path
CORE=json.loads((Path(__file__).parent/'USFS_V39'/'Automobile_Model_Profile.json').read_text())['model_ids']
def number(v):
    try:
        n=float(v)
        return n if math.isfinite(n) else None
    except (ValueError,TypeError):return None
def yes(v):return str(v).casefold()=='true'
def comparison(data):
    rows=data.get('models',[]); selected=set(data['report'].get('ensemble_selection',{}).get('selected',{}).get('members',[]))
    chosen=data['report'].get('pilot_model');selected.add(chosen)
    result=[]
    for r in rows:
        cid=r.get('model')
        if not cid:continue
        status=r.get('qualification') or 'NOT_RECORDED'
        w=number(r.get('effective_tuning_WAPE_pct'));h=number(r.get('historical_holdout_WAPE_pct'))
        if h is None:h=number(r.get('ensemble_member_holdout_WAPE_pct'))
        if h is None:h=next((number(a.get('holdout_WAPE_pct')) for a in data['report'].get('approach_alternatives',[]) if a.get('candidate')==cid),None)
        result.append({'id':cid,'model':model_name(cid),'tuning':w,'holdout':h,'status':status,'selected':cid in selected,'variables':r.get('x_variables') or '',
                       'approach':'X + Y' if r.get('x_variables') else 'Y only' if status=='Y_ONLY_ELIGIBLE' else 'Not established','failure':r.get('first_failure') or ''})
    # One row per Core20 family, including optional/unexecuted models, with actual best tuning configuration.
    all20=[]
    for mid in CORE:
        group=[r for r in result if r['id'].split('|')[0]==mid]
        ranked=sorted(group,key=lambda r:(not r['selected'],r['tuning'] is None,r['tuning'] if r['tuning'] is not None else float('inf'),r['id']))
        if ranked:all20.append(ranked[0])
        else:
            m=next(m for m in CATALOG if m['id']==mid)
            all20.append({'id':mid,'model':m['name'],'tuning':None,'holdout':None,'status':'NO_RESULT_RECORDED','selected':False,'variables':'','approach':'X capable' if m['uses_x'] else 'Y only','failure':''})
    return all20,result
def diagnostics(data):
    report=data['report']; selected=set(report.get('common_x_variables',[]));detail=report.get('qualification_detail',{})
    actual={a['variable']:a for a in detail.get('variables',[])}
    columns={a.get('column'):a['variable'] for a in actual.values()}
    logic={columns.get(a.get('column_id'),a.get('variable')):a for a in data.get('logic',{}).get('all_assessments',[])}
    result=[]
    # No fabricated reasons for old stored forecasts.
    for name in dict.fromkeys([*logic,*actual,*sorted(selected)]):
        a=logic.get(name,{});v=actual.get(name,{})
        if name in selected:status='Used';reason='Included in selected statistical model.'
        elif v.get('screen_reason'):status='Not used';reason=v['screen_reason']
        elif v.get('qualified_sets',0):status='Qualified set, not selected';reason='At least one fixed set qualified on tuning; not a member of the final selected model.'
        elif v.get('tested_sets',0):status='Not used';reason='; '.join(f'{k} ({n} sets)' for k,n in v.get('reasons',{}).items())
        elif a.get('relevance') in ('LOW','NONE') and data.get('logic',{}).get('policy')=='AUTOMOBILE_LOGIC_GATE_2':status='Not used';reason='Economic relevance below high/medium gate.'
        else:status='Not used';reason='No variable-specific fixed-set result recorded; individual rejection cause not established.'
        best=v.get('best_set') or {};rel=v.get('descriptive_relationship') or {}
        result.append({'variable':name,'status':status,'reason':reason,'relevance':a.get('relevance',v.get('logical_relevance','Not assessed')),
           'mechanism':a.get('mechanism',''),'direction':a.get('direction',''),'lag_hypothesis':a.get('lag_months'),'tested_sets':v.get('tested_sets'),
           'qualified_sets':v.get('qualified_sets'),'best_set_model':model_name(best['candidate']) if best.get('candidate') else '',
           'best_set_wape':best.get('tuning_WAPE_pct'),'benchmark_wape':best.get('Y_only_WAPE_pct'),'descriptive_correlation':rel.get('correlation'),
           'descriptive_lag':rel.get('lag_months'),'transformation':rel.get('transformation'),'examples':v.get('examples',[])})
    return result


def economic_summary(data, rows=None):
    """Count recorded economic assessments separately from final model membership.

    HIGH/MEDIUM are logical relevance hypotheses, not proof of statistical
    qualification. Missing historical diagnostics remain unknown.
    """
    rows=diagnostics(data) if rows is None else rows
    rated={'HIGH','MEDIUM','LOW','NONE'}
    assessed=[v for v in rows if str(v.get('relevance','')).upper() in rated]
    relevant=[v for v in assessed if str(v.get('relevance','')).upper() in ('HIGH','MEDIUM')]
    used=[v for v in rows if v.get('status')=='Used']
    omitted=[v for v in relevant if v.get('status')!='Used']
    return {
        'assessed_count':len(assessed),
        'relevant_count':len(relevant) if assessed else None,
        'used_count':len(used),
        'relevant_used_count':sum(v.get('status')=='Used' for v in relevant),
        'relevant_excluded_count':len(omitted),
        'lower_relevance_count':len(assessed)-len(relevant),
        'unassessed_count':len(rows)-len(assessed),
        'logical_gate_required':data.get('logic',{}).get('policy')=='AUTOMOBILE_LOGIC_GATE_2',
        'relevant':relevant,
        'used':used,
        'excluded_relevant':omitted,
    }
