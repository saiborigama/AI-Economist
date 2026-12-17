"""Offline deterministic tests; synthetic examples are never release forecasts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import math
from Adaptive_Ensemble import cases,score,plans,Fits
from Forecast_By_Name import extract
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parent

def main():
    keys=[('2024-01','2024-02',1),('2024-02','2024-03',1)]
    data={'a':{k:(100.,80. if i==0 else 120.) for i,k in enumerate(keys)},'b':{k:(100.,120. if i==0 else 80.) for i,k in enumerate(keys)},'dup':{k:(100.,80. if i==0 else 120.) for i,k in enumerate(keys)}}
    pool=[{'id':c,'family':'f1' if c=='a' else 'f2' if c=='b' else 'f3','tuning_metrics':{'WAPE_pct':20.0}} for c in data]
    pp=plans(pool,data);assert len(pp)==2 and pp[0]['members']==['a','b'];assert pp[0]['tuning_metrics']['WAPE_pct']==0 and pp[1]['tuning_metrics']['WAPE_pct']==0
    assert all(abs(sum(p['weights'])-1)<1e-12 and all(w>0 for w in p['weights']) for p in pp)
    try:score(['a','b'],[.5,.5],{**data,'b':{keys[0]:(101.,120.)}})
    except ValueError:pass
    else:raise AssertionError('Mismatched cases accepted')
    # Real workbook: same legacy and expanded forecasts at a historical origin
    # after removing all future data. Only the origin prefix can affect fitting.
    with TemporaryDirectory() as td,threadpool_limits(limits=1):
        root=Path(td);run=root/'run';(run/'baseline').mkdir(parents=True);work=run/'baseline/selected_input.xlsx';extract(ROOT/'DATA FILE.xlsx','Passenger Vehicles',work);fit=Fits(run)
        d1={'id':'LEGACY|RIDGE_DIRECT|annual_change|10|False','engine':'LEGACY','candidate':'RIDGE_DIRECT|annual_change|10|False','selected_fixed_x':None,'approach':'Y_ONLY'}
        d2={'id':'M18|STRUCTURAL|NONE','engine':'EXPANDED','candidate':'M18|STRUCTURAL|NONE','selected_fixed_x':None,'approach':'Y_ONLY'}
        from Expanded_Forecast_By_Name import BYID
        d2['candidate']='M18|'+BYID['M18']['key']+'|NONE';d2['id']=d2['candidate']
        o=len(fit.y)-4
        initial=[fit.fit(d,o)['forecast'] for d in (d1,d2)]
        from openpyxl import load_workbook
        w=load_workbook(work)
        for sheet in ('Y-VARIABLE','X-VARIABLES'):
            ws=w[sheet];ws.delete_rows(o+3,ws.max_row)
        w.save(work);short=Fits(run)
        later=[short.fit(d,o,True)['forecast'] for d in (d1,d2)]
        for a,b in zip(initial,later):assert all(abs(v['raw_units']-z['raw_units'])<1e-7 for v,z in zip(a,b))
        assert all(math.isfinite(v['raw_units']) for rr in initial for v in rr)
    print('PASS: ensemble weighting, duplicate removal, case alignment, actual legacy/expanded origin-prefix invariance')
if __name__=='__main__':main()
