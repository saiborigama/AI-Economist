"""V3.3 advisory predictive validation using the unchanged V3.2 direct Ridge design.
No industry input, selection gate, or forecast revision. All scoring uses origin-only training.
"""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from Expanded_Forecast_By_Name import Pilot, C, theme, metrics, ms, read_input, sha, dump, csvout, origins, threadpool_limits, extract, require

class FixedPilot(Pilot):
    def qualify(self,u,b,o,selection,limit,final=False,annual=True):
        js=self.fixed
        require(np.isfinite(self.x[:o-self.lag+1,js]).all(),'Fixed X missing at origin')
        return js, {'selection':'FIXED_DIAGNOSTIC','selected':[{'variable':self.names[j],'source_column':j+2,'theme':theme(self.names[j])} for j in js]}

def run(workbook,target,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    selected=out/'diagnostic_input.xlsx'
    extract(Path(workbook),target,selected)
    y,x,names,dates,info=read_input(selected)
    H=3;lag=C['predictor_availability_lag_months']; tune,ev=origins(len(y),H)
    p=Pilot(y,x,names,dates,target,H,lag)
    fixed=FixedPilot(y,x,names,dates,target,H,lag)
    # Use the original model design, scaler, and alpha; only X list is held fixed.
    def select(o,h):
        _,_,_,_,qa,_=p.design(o,h,'RIDGE_ANNUAL','THEME',False)
        return [r['source_column']-2 for r in qa['selected']]
    anchor={h:select(tune[0],h) for h in range(1,H+1)}
    final={h:select(len(y)-1,h) for h in range(1,H+1)}
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import Ridge
    def pred(o,h,js):
        fixed.fixed=js
        A,b,q,_,_,_=fixed.design(o,h,'RIDGE_ANNUAL','THEME',False)
        sc=StandardScaler().fit(A);m=Ridge(alpha=C['ridge_alpha'],solver='svd').fit(sc.transform(A),b)
        return max(0.,float(m.predict(sc.transform(q[None,:]))[0]+y[o+h-12]))
    cases=[];stability=[];projections=[];errors=[]
    for win,oset in [('TUNING',tune),('EVALUATION',ev)]:
        for o in oset:
            union=set()
            for h in range(1,H+1):
                js=select(o,h);union.update(js)
                fset=anchor[h]
                for j in sorted(set(js)|set(fset)|set(final[h])):
                    stability.append({'window':win,'origin':ms(dates[o]),'horizon':h,'source_column':j+2,'variable':names[j],'theme':theme(names[j]),'adaptive_selected':j in js,'anchor_selected':j in fset,'final_selected':j in final[h]})
                # Holdout is diagnostic only, never used to choose/drop variables or models.
                variants=[('Y_ONLY','',[]),('ADAPTIVE_X','',js),('FIXED_ANCHOR_X','',fset)]
                variants += [('DROP_VARIABLE',names[j],[k for k in fset if k!=j]) for j in fset]
                variants += [('DROP_THEME',th,[j for j in fset if theme(names[j])!=th]) for th in sorted({theme(names[j]) for j in fset})]
                for kind,item,cols in variants:
                    try: value=pred(o,h,cols)
                    except Exception as e:
                        errors.append({'window':win,'origin':ms(dates[o]),'horizon':h,'variant':kind,'item':item,'error':type(e).__name__+': '+str(e)});continue
                    cases.append({'window':win,'origin':ms(dates[o]),'target':ms(dates[o+h]),'horizon':h,'variant':kind,'item':item,'actual':float(y[o+h]),'forecast':value})
            # Forecast the delayed X required by a projected model; score unknown X only.
            known=o-lag
            for j in sorted(union):
                for h in range(1,H+1):
                    pos=o+h-lag
                    if pos<=known or not np.isfinite(x[pos,j]):continue
                    try: estimate=float(p.projected(o,[j],[pos])[0,0]); seasonal=float(x[pos-12,j])
                    except Exception as e:
                        errors.append({'window':win,'origin':ms(dates[o]),'horizon':h,'variant':'FUTURE_X','item':names[j],'error':type(e).__name__+': '+str(e)});continue
                    projections.append({'window':win,'origin':ms(dates[o]),'x_month':ms(dates[pos]),'horizon':h,'variable':names[j],'theme':theme(names[j]),'actual':float(x[pos,j]),'forecast':estimate,'seasonal_naive':seasonal})
    summary=[]
    for win,oset in [('TUNING',tune),('EVALUATION',ev)]:
        for h in range(1,H+1):
            group=[r for r in cases if r['window']==win and r['horizon']==h]
            baseline=[r for r in group if r['variant']=='FIXED_ANCHOR_X'];bm=metrics(baseline)['WAPE_pct']
            for kind,item in sorted({(r['variant'],r['item']) for r in group}):
                rr=[r for r in group if (r['variant'],r['item'])==(kind,item)];m=metrics(rr)
                delta=m['WAPE_pct']-bm if len(rr)==len(baseline)==len(oset) and bm is not None and m['WAPE_pct'] is not None else None
                summary.append({'window':win,'horizon':h,'variant':kind,'item':item,'expected_cases':len(oset),'complete':len(rr)==len(oset),**m,'wape_delta_vs_fixed_x_pp':delta})
    xs=[]
    for win,name,h in sorted({(r['window'],r['variable'],r['horizon']) for r in projections}):
        rr=[r for r in projections if (r['window'],r['variable'],r['horizon'])==(win,name,h)]
        a=np.array([r['actual'] for r in rr]); f=np.array([r['forecast'] for r in rr]); s=np.array([r['seasonal_naive'] for r in rr]);d=np.abs(a).sum()
        xs.append({'window':win,'variable':name,'horizon':h,'cases':len(rr),'MAE':float(np.abs(f-a).mean()),'RMSE':float(np.sqrt(np.mean((f-a)**2))),'normalized_absolute_error_pct':float(100*np.abs(f-a).sum()/d) if d else None,'seasonal_MAE':float(np.abs(s-a).mean())})
    for name,rows in [('x_validation_cases',cases),('x_contribution_metrics',summary),('x_stability',stability),('future_x_cases',projections),('future_x_metrics',xs),('x_validation_errors',errors)]:
        fields=list(rows[0]) if rows else ['status'];csvout(out/(name+'.csv'),rows,fields)
    report={'status':'PASS_DIAGNOSTIC_EXECUTION' if not errors else 'DIAGNOSTIC_PARTIAL','advisory_only':True,'production_approved':False,'target':target,'workbook_sha256':sha(workbook),'anchor_origin':ms(dates[tune[0]]),'final_origin':ms(dates[-1]),'fixed_anchor_sets':{h:[names[j] for j in js] for h,js in anchor.items()},'final_reference_sets':{h:[names[j] for j in js] for h,js in final.items()},'tuning_origins':[ms(dates[o]) for o in tune],'evaluation_origins':[ms(dates[o]) for o in ev],'cases':len(cases),'projection_cases':len(projections),'errors':len(errors),'scope':'Reference RIDGE_ANNUAL/THEME only; not a gate or all-model ablation. Anchor selected at first tuning origin. Final-list overlap descriptive only. X projections tested on adaptively selected reference indicators, not every model input. Historical vintages unknown.'}
    dump(out/'x_validation_status.json',report);print(json.dumps(report,indent=2));return 0 if not errors else 2

def main():
    a=argparse.ArgumentParser();a.add_argument('--workbook',required=True);a.add_argument('--target',required=True);a.add_argument('--out',required=True);v=a.parse_args()
    with threadpool_limits(limits=1):return run(v.workbook,v.target,v.out)
if __name__=='__main__':raise SystemExit(main())
