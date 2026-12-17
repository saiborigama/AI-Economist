"""Compact, factual qualification evidence, stored with the run and reused on refits."""
import csv,json,math,os
from pathlib import Path
import numpy as np

def collect_qualification(run,names,y,x,dates,target):
    base=run/'baseline'
    def read(p,default):
        return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else default
    audit=read(base/'data_audit.json',{})
    # Descriptive correlations only, using the first tuning origin's known prefix.
    from Universal_Forecasting_Engine import ms
    origins=audit.get('tuning_origins',[])
    lookup={ms(d):i for i,d in enumerate(dates)}
    cutoff=lookup.get(origins[0],0) if origins else 0
    variables=[{'variable':n,'column':i+2,'tested_sets':0,'qualified_sets':0,'reasons':{},'best_set':None,'examples':[]} for i,n in enumerate(names)]
    for lab,p in [('Expanded',base),('Legacy',base/'legacy_42_results')]:
        gate=read(p/'x_gate_decisions.json',{});baseline=gate.get('best_y_only_WAPE_pct')
        for row in read(p/'x_gate_variants.json',[]):
            mapping=row.get('fixed_set') or {}
            ids=sorted({j for js in mapping.values() for j in js})
            status=row.get('status');wm=(row.get('metrics') or {}).get('WAPE_pct')
            if status in ('DUPLICATE_FIXED_SET','NOT_APPLICABLE_MINIMUM_X'):continue
            if status=='SCREENED_OUT':reason='Progressive screen: not shortlisted'
            elif status=='ELIGIBLE_FIXED_X':reason='Passed fixed-set tuning and future-X checks'
            elif not row.get('complete'):reason='Incomplete tuning cases or model fit failure'
            elif row.get('future_x_pass') is False:reason='Future-X projection failed seasonal benchmark'
            elif wm is not None and baseline is not None and wm>=baseline-1e-8:reason='Did not improve on historical-sales tuning benchmark'
            else:reason='Fixed-set qualification unsuccessful'
            for j in ids:
                if not 0<=j<len(variables):continue
                v=variables[j];v['tested_sets']+=1;v['qualified_sets']+=int(status=='ELIGIBLE_FIXED_X');v['reasons'][reason]=v['reasons'].get(reason,0)+1
                example={'engine':lab,'candidate':row.get('candidate'),'variant':row.get('variant'),'status':status,'reason':reason,'tuning_WAPE_pct':wm,'Y_only_WAPE_pct':baseline,'future_x_pass':row.get('future_x_pass'),'errors':(row.get('errors') or [])[:1]}
                if len(v['examples'])<4:v['examples'].append(example)
                if wm is not None and (v['best_set'] is None or wm<v['best_set']['tuning_WAPE_pct']):v['best_set']=example
    guidance=json.loads(os.getenv('USFS_LOGIC_GUIDANCE','{}'))
    required=os.getenv('USFS_REQUIRE_LOGICAL_X')=='1'
    for j,v in enumerate(variables):
        xx=x[:max(0,cutoff),j]
        v['logical_relevance']=guidance.get(str(j+2),'NOT_ASSESSED')
        if required and v['logical_relevance'] not in ('HIGH','MEDIUM'):v['screen_reason']='Economic relevance not HIGH or MEDIUM'
        elif names[j].split(' [col ')[0].strip().casefold()==target.casefold():v['screen_reason']='Exact target-name leakage risk'
        elif len(xx) and not np.isfinite(xx).all():v['screen_reason']='Missing/nonfinite values in first tuning known history'
        elif len(xx) and np.ptp(xx)==0:v['screen_reason']='Constant in first tuning known history'
        else:v['screen_reason']=None
        # Lagged descriptive correlations are not fitted lag choices or causal estimates.
        best=None
        for lag in (1,2,3):
            for transform in ('Level','Annual unit change','Annual percentage change'):
                t=np.arange(12+lag,cutoff+1);a=np.asarray(x[t-lag,j],float);b=np.asarray(y[t],float)
                if transform!='Level':
                    prior=np.asarray(x[t-lag-12,j],float);yp=np.asarray(y[t-12],float)
                    if transform=='Annual percentage change':
                        if np.any(prior==0) or np.any(yp==0):continue
                        a=(a-prior)/prior;b=(b-yp)/yp
                    else:a=a-prior;b=b-yp
                if len(a)<12 or not np.isfinite(a).all() or not np.isfinite(b).all() or np.ptp(a)==0 or np.ptp(b)==0:continue
                c=float(np.corrcoef(a,b)[0,1])
                if math.isfinite(c) and (best is None or abs(c)>abs(best['correlation'])):best={'lag_months':lag,'transformation':transform,'correlation':round(c,4),'observations':len(a)}
        v['descriptive_relationship']=best
    return {'scope':'Qualification-time fixed-set diagnostics; descriptive correlations are past-only and not model coefficients or fitted lag choices. Set outcomes cannot establish independent variable effects.',
        'tuning_start':origins[0] if origins else None,'variables':variables}
