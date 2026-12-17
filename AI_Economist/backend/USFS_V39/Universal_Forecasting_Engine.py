"""USFS v1 pilot. Deterministic model selection; not a production approval."""
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
    os.environ[k]='1'
import argparse, csv, hashlib, json, math, platform, warnings
from pathlib import Path
from Checkpoint_Run import Journal, Paused, add_args, atomic
from Integrated_X_Gate import gate as integrated_gate, theme_lookup
import Progressive_Search as PS
import sys
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from importlib.metadata import version
import numpy as np
from openpyxl import load_workbook
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, ElasticNet
from sklearn.exceptions import ConvergenceWarning
from threadpoolctl import threadpool_limits, threadpool_info
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX
from xgboost import XGBRegressor
ROOT=Path(__file__).resolve().parent

def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def dump(p,x): p.write_text(json.dumps(x,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def table(p,rows,fields=None):
    fields=fields or list(rows[0]);
    with p.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n'); w.writeheader();w.writerows(rows)
def month(v):
    if isinstance(v,(date,datetime)): return v.year*12+v.month-1
    for fmt in ('%Y-%m','%Y-%m-%d','%b-%y','%b-%Y'):
        try:
            d=datetime.strptime(str(v).strip(),fmt);return d.year*12+d.month-1
        except ValueError: pass
    raise ValueError('Invalid month: '+repr(v))
def ms(m): return f'{m//12:04d}-{m%12+1:02d}'
def numeric(v): return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def rounded(v): return int(Decimal(str(float(v))).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
def read_input(p):
    w=load_workbook(p,read_only=True,data_only=True)
    require('Y-VARIABLE' in w.sheetnames,'Y-VARIABLE sheet required')
    def rows(s):
        w[s].reset_dimensions();return list(w[s].values)
    yr=rows('Y-VARIABLE'); require(len(yr[0])>=2,'Missing target column')
    require(not any(v is not None for r in yr for v in r[2:]),'Only one target permitted')
    ymap={}; blanks=[]
    for r in yr[1:]:
        if not any(v is not None for v in r):continue
        d=month(r[0]);require(d not in ymap and d not in blanks,'Duplicate Y month')
        if r[1] is None:blanks.append(d);continue
        require(numeric(r[1]) and r[1]>=0 and r[1]==int(r[1]),'Y must be nonnegative integer sales');ymap[d]=float(r[1])
    dates=sorted(ymap);require(dates and dates==list(range(dates[0],dates[-1]+1)),'Y month gaps or no history')
    require(all(d>dates[-1] for d in blanks),'Blank Y inside history')
    y=np.array([ymap[d] for d in dates],dtype=np.float64)
    names=[];header_map=[];xmap={};future=0;invalid=0
    if 'X-VARIABLES' in w.sheetnames:
        xr=rows('X-VARIABLES'); names=[str(v).strip() if v is not None else '' for v in xr[0][1:]]
        require(all(names),'X headers must be nonblank')
        # Stable positional disambiguation, retaining source labels.
        original=names; names=[f'{v} [col {j+2}]' if original.count(v)>1 else v for j,v in enumerate(original)]
        require(len(set(names))==len(names),'Ambiguous X headers after disambiguation')
        header_map=[{'column':j+2,'original':v,'canonical':names[j]} for j,v in enumerate(original)]
        for r in xr[1:]:
            if not any(v is not None for v in r):continue
            d=month(r[0]);require(d not in xmap,'Duplicate X month')
            v=[]
            for c in r[1:]:
                if numeric(c):v.append(float(c))
                else:v.append(float('nan'));invalid+=1
            xmap[d]=v;future+=int(d>dates[-1])
    w.close();x=np.array([xmap.get(d,[float('nan')]*len(names)) for d in dates],dtype=np.float64)
    return y,x,names,dates,{'target':str(yr[0][1]).strip(),'observations':len(y),'first_month':ms(dates[0]),'last_month':ms(dates[-1]),'x_columns':len(names),'future_x_rows_ignored':future,'invalid_or_blank_x_cells_in_source':invalid,'missing_aligned_x_cells':int(np.isnan(x).sum()),'blank_future_y_rows':len(blanks),'predictor_header_map':header_map}

def metrics(rows):
    a=np.array([r['actual'] for r in rows]);p=np.array([r['forecast'] for r in rows]);e=p-a
    return {'cases':len(a),'WAPE_pct':float(100*np.abs(e).sum()/a.sum()) if a.sum()>0 else None,'MAPE_pct':float(100*np.mean(np.abs(e[a>0]/a[a>0]))) if np.any(a>0) else None,'MAPE_cases':int((a>0).sum()),'RMSE_units':float(np.sqrt(np.mean(e**2))),'bias_units':float(e.mean())}

def run(a,c,out,journal):
    env={'python':platform.python_version(),'platform':platform.platform(),'packages':{k:version(k) for k in c['packages']},'threadpools':threadpool_info()};dump(out/'environment.json',env)
    require(env['python']==c['python'] and env['packages']==c['packages'],'Runtime version mismatch; no substitution')
    y,x,names,dates,info=read_input(a.workbook);n=len(y);H=a.horizon or c['default_horizon'];lag=c['predictor_availability_lag_months'];require(1<=H<=c['maximum_horizon'],'Unsupported horizon')
    evaluation_n=min(c['evaluation_origins'],max(3,n-c['minimum_origin_index']-c['tuning_origins_min']-2*H))
    ev_end=n-1-H;ev_start=ev_end-evaluation_n+1;tu_end=ev_start-H;tu_start=max(c['minimum_origin_index'],tu_end-c['tuning_origins_max']+1,12+H+lag+11)
    tune=list(range(tu_start,tu_end+1));ev=list(range(ev_start,ev_end+1));require(len(tune)>=c['tuning_origins_min'],'Insufficient history for nonoverlapping tuning and evaluation')
    info.update({'horizon':H,'tuning_origins':[ms(dates[i]) for i in tune],'evaluation_origins':[ms(dates[i]) for i in ev],'predictor_lag_months':lag,'input_sha256':sha(a.workbook),'config_sha256':sha(ROOT/'Universal_Config.json'),'engine_sha256':sha(__file__),'vintage_status':'UNKNOWN: historical revised values may differ from real-time releases'})
    dump(out/'data_audit.json',info)
    # Candidate order is explicit and is the tie-break priority.
    specs=[('LAST_MONTH',),('SEASONAL_NAIVE',),('SEASONAL_RECENT_CHANGE',),('ETS_ADD',),('ARIMA_110',),('SARIMA_011_011',)]
    for transform in ('annual_change','level','log1p'):
        for alpha in c['ridge_alphas']:
            for withx in (False,True) if len(names) else (False,):specs.append(('RIDGE_DIRECT',transform,alpha,withx))
    for alpha in c['ridge_alphas']:specs.append(('RIDGE_RECURSIVE_Y','log1p',alpha))
    for alpha in c['elastic_alphas']:
        for withx in (False,True) if len(names) else (False,):specs.append(('ELASTIC_DIRECT','annual_change',alpha,withx))
    for depth in c['xgb_depths']:
        for withx in (False,True) if len(names) else (False,):specs.append(('XGB_DIRECT','annual_change',depth,withx))
    def label(s):return '|'.join(map(str,s))
    def transform(t,kind):
        return y[t]-y[t-12] if kind=='annual_change' else np.log1p(y[t]) if kind=='log1p' else y[t]
    def invert(v,t,kind):return float(v+y[t-12] if kind=='annual_change' else np.expm1(v) if kind=='log1p' else v)
    def select_x(anchors,b,origin):
        # Dedup and screen on training anchors only; latest usable origin value must exist.
        chosen=[];seen=set();scores=[]
        logic_required=os.getenv('USFS_REQUIRE_LOGICAL_X')=='1';guidance=json.loads(os.getenv('USFS_LOGIC_GUIDANCE','{}')) if logic_required else {}
        for j,name in enumerate(names):
            if logic_required and guidance.get(str(j+2)) not in ('HIGH','MEDIUM'):continue
            import re
            if re.sub(r' \[col \d+\]$','',name).strip().casefold()==info['target'].casefold():continue
            lev=x[anchors,j];dif=lev-x[anchors-12,j];v=x[origin-lag,j];old=x[origin-lag-12,j]
            if not (np.isfinite(lev).all() and np.isfinite(dif).all() and np.isfinite(v) and np.isfinite(old)):continue
            key=tuple(lev.tolist()+dif.tolist())
            if key in seen:continue
            seen.add(key)
            def corr(z):
                if np.ptp(z)==0 or np.ptp(b)==0:return 0.0
                return float(abs(np.corrcoef(z,b)[0,1]))
            score=max(corr(lev),corr(dif))
            if score>0:scores.append((-round(score,12),j))
        return [j for _,j in sorted(scores)[:c['max_predictors']]]
    cache={};fixed_active=None;fixed_token=None
    def direct_design(o,h,kind,withx):
        key=(o,h,kind,withx,fixed_token)
        if key in cache:return cache[key]
        t=np.arange(12+h+lag,o+1);k=t-h;b=transform(t,kind);u=k-lag
        season=np.eye(12,dtype=float)[(dates[0]+t)%12,1:]
        season_pred=np.eye(12,dtype=float)[(dates[0]+o+h)%12,1:]
        base=np.column_stack([y[k],y[k]-y[k-12],y[t-12],season])
        pred=np.r_[y[o],y[o]-y[o-12],y[o+h-12],season_pred]
        js=(fixed_active[str(h)] if fixed_active is not None else select_x(u,b,o)) if withx else []
        if withx and fixed_active is None:require(bool(js),'No eligible X predictors')
        if fixed_active is not None:
            seen=set()
            for j in js:
                lev=x[u,j];dif=lev-x[u-12,j];token=tuple(lev.tolist()+dif.tolist())
                require(np.isfinite(lev).all() and np.isfinite(dif).all() and np.isfinite(x[o-lag,j]) and np.isfinite(x[o-lag-12,j]),'Fixed X unavailable')
                require(token not in seen and (np.ptp(lev)>0 or np.ptp(dif)>0),'Fixed X duplicate/constant');seen.add(token)
        if js:
            base=np.column_stack([base,x[np.ix_(u,js)],x[np.ix_(u,js)]-x[np.ix_(u-12,js)]])
            pred=np.r_[pred,x[o-lag,js],x[o-lag,js]-x[o-lag-12,js]]
        result=(base,b,pred,[names[j] for j in js],len(t));cache[key]=result;return result
    def predict(s,o):
        family=s[0];det=[];raw=[]
        if family=='LAST_MONTH':raw=[y[o]]*H
        elif family=='SEASONAL_NAIVE':raw=[y[o+h-12] for h in range(1,H+1)]
        elif family=='SEASONAL_RECENT_CHANGE':raw=[y[o+h-12]+np.median(y[o-5:o+1]-y[o-17:o-11]) for h in range(1,H+1)]
        elif family in ('ETS_ADD','ARIMA_110','SARIMA_011_011'):
            with warnings.catch_warnings(record=True) as ws:
                warnings.simplefilter('always')
                if family=='ETS_ADD':m=ExponentialSmoothing(y[:o+1],trend='add',seasonal='add',seasonal_periods=12,initialization_method='estimated').fit(optimized=True,use_brute=False)
                else:m=SARIMAX(y[:o+1],order=(1,1,0) if family=='ARIMA_110' else (0,1,1),seasonal_order=(0,0,0,0) if family=='ARIMA_110' else (0,1,1,12),enforce_stationarity=True,enforce_invertibility=True).fit(disp=False,maxiter=100)
                require(not any('converg' in str(w.message).lower() for w in ws),'Optimizer convergence warning')
                if hasattr(m,'mle_retvals'):require(m.mle_retvals.get('converged',True),'Optimizer not converged')
                raw=list(m.forecast(H));det=[{'training_rows':o+1,'warnings':[str(w.message) for w in ws]}]
        elif family=='RIDGE_RECURSIVE_Y':
            t=np.arange(13,o+1);k=t-1;A=np.column_stack([np.log1p(y[k]),np.log1p(y[k-1]),np.log1p(y[t-12])]);b=np.log1p(y[t]);sc=StandardScaler().fit(A);m=Ridge(alpha=s[2],solver='svd').fit(sc.transform(A),b);hist=list(y[:o+1]);
            for h in range(1,H+1):
                k=o+h;v=float(np.expm1(m.predict(sc.transform([[np.log1p(hist[k-1]),np.log1p(hist[k-2]),np.log1p(hist[k-12])]]))[0]));raw.append(v);hist.append(max(0,v))
            det=[{'training_rows':len(t),'features':['log_sales_lag1','log_sales_lag2','log_sales_lag12'],'coef':m.coef_.tolist(),'intercept':float(m.intercept_),'scaler_mean':sc.mean_.tolist(),'scaler_scale':sc.scale_.tolist()}]
        else:
            for h in range(1,H+1):
                A,b,p,js,nt=direct_design(o,h,s[1],s[3]);d={'horizon':h,'training_rows':nt,'predictors':js,'features':['sales_origin','sales_origin_yoy_units','prior_year_target_sales']+[f'month_{m:02d}' for m in range(2,13)]+[v+'__level' for v in js]+[v+'__yoy_units' for v in js]}
                if family=='XGB_DIRECT':
                    m=XGBRegressor(n_estimators=c['xgb_estimators'],max_depth=s[2],learning_rate=.05,subsample=1,colsample_bytree=1,random_state=c['seed'],n_jobs=1,tree_method='hist',objective='reg:squarederror',verbosity=0).fit(A,b);v=m.predict(p[None,:])[0]
                else:
                    sc=StandardScaler().fit(A);z=sc.transform(A);p=sc.transform(p[None,:]);
                    if family=='RIDGE_DIRECT':m=Ridge(alpha=s[2],solver='svd').fit(z,b)
                    else:
                        # Scale target for a unit-independent penalty, training only.
                        bs=max(float(np.std(b)),1.0);bm=float(np.mean(b))
                        with warnings.catch_warnings():
                            warnings.simplefilter('error',ConvergenceWarning);m=ElasticNet(alpha=s[2],l1_ratio=c['elastic_l1_ratio'],max_iter=20000,tol=1e-7,selection='cyclic',random_state=c['seed']).fit(z,(b-bm)/bs)
                    v=m.predict(p)[0];v=v*bs+bm if family=='ELASTIC_DIRECT' else v
                    d.update({'coef':m.coef_.tolist(),'intercept':float(m.intercept_),'scaler_mean':sc.mean_.tolist(),'scaler_scale':sc.scale_.tolist()})
                    if family=='ELASTIC_DIRECT':d.update({'target_mean':bm,'target_scale':bs})
                raw.append(invert(v,o+h,s[1]));det.append(d)
        require(len(raw)==H and all(math.isfinite(v) for v in raw),'Nonfinite forecast')
        return [max(0,float(v)) for v in raw],det,[float(v) for v in raw]
    ledger=[];ranks=[];errors=[];fitlog=[];eligible=[];qualified_sets={}
    def selected_predict(s,o,mapping=None,token=None):
        nonlocal fixed_active,fixed_token
        item=qualified_sets.get(label(s)) if mapping is None else None
        fixed_active=mapping if mapping is not None else item['mapping'] if item else None
        fixed_token=token if mapping is not None else item['variant']+'|'+label(s) if item else None
        try:return predict(s,o)
        finally:fixed_active=None;fixed_token=None
    refit=getattr(a,'refit_state',None)
    if refit is not None:
        winner=next((s for s in specs if label(s)==refit['selected_candidate']),None)
        require(winner is not None,'Qualified legacy model not found')
        fixed=refit.get('selected_fixed_x')
        require(bool(fixed)==(len(winner)==4 and winner[3] is True),'Legacy fixed set mismatch')
        if fixed:qualified_sets[label(winner)]=fixed
        o=getattr(a,'refit_origin',n-1);require(0<=o<n,'Invalid refit origin')
        v,details,pre=selected_predict(winner,o)
        final=[{'month':ms(dates[o]+h),'horizon':h,'raw_units':v[h-1],'preclip_units':pre[h-1],'baseline_units':rounded(v[h-1])} for h in range(1,H+1)]
        result={**refit,'forecast':final,'fit_details':details,'total_baseline_units':sum(r['baseline_units'] for r in final),'data_audit':info}
        dump(out/'forecast.json',result);return
    def assess(s,origins,window):
        result=[];failed=False
        for o in origins:
            def compute():
                try:
                    pred,details,pre=(predict(s,o) if window in ('TUNING','SCREEN') else selected_predict(s,o));fit={'window':window,'candidate':label(s),'origin':ms(dates[o]),'details':details}
                    rows=[{'window':window,'candidate':label(s),'origin':ms(dates[o]),'target':ms(dates[o+h]),'horizon':h,'actual':float(y[o+h]),'forecast':v,'preclip_forecast':pre[h-1]} for h,v in enumerate(pred,1)]
                    return {'rows':rows,'fit':fit,'error':None}
                except Exception as e:return {'rows':[],'fit':None,'error':{'window':window,'candidate':label(s),'origin':ms(dates[o]),'error':type(e).__name__+': '+str(e)}}
            rec=journal.get(window,label(s),ms(dates[o]),compute)
            result.extend(rec['rows'])
            if rec['fit'] is not None:fitlog.append(rec['fit'])
            if rec['error'] is not None:errors.append(rec['error']);failed=True
        ledger.extend(result);m=metrics(result) if result else {'cases':0,'WAPE_pct':None,'MAPE_pct':None,'MAPE_cases':0,'RMSE_units':None,'bias_units':None};ok=not failed and len(result)==len(origins)*H and m['WAPE_pct'] is not None
        ranks.append({'window':window,'candidate':label(s),'eligible':ok,**m});return m if ok else None
    full_specs=specs
    if PS.enabled():
        shortlist_file=out/'progressive_screen.json'
        if shortlist_file.is_file():
            from Checkpoint_Run import read as checkpoint_read
            prior=checkpoint_read(shortlist_file)
            by_label={label(z):z for z in full_specs}
            specs=[by_label[s['candidate']] for s in prior.get('candidates',[]) if s.get('shortlisted') and s.get('candidate') in by_label]
            require(bool(specs),'Saved progressive shortlist is empty or incompatible')
            print(f"Resuming saved progressive shortlist: {len(specs)} finalists",flush=True)
        else:
            specs=PS.shortlist(specs,tune,lambda z,oo:assess(z,oo,'SCREEN'),label,lambda z:z[0],lambda z:len(z)==4 and z[3] is True,lambda z:z[0] in ('LAST_MONTH','SEASONAL_NAIVE','SEASONAL_RECENT_CHANGE'),out)
    journal.set_plan({'candidates':[label(s) for s in specs],'tuning_origins':[ms(dates[o]) for o in tune],'evaluation_origins':[ms(dates[o]) for o in ev]})
    for i,s in enumerate(specs):
        m=assess(s,tune,'TUNING')
        if m is not None:eligible.append((i,s,m))
        journal.progress('RUNNING')
    def is_x(s):return len(s)==4 and s[3] is True
    fit_index={(r['candidate'],r['origin']):r['details'] for r in fitlog if r['window']=='TUNING'};name_index={v:j for j,v in enumerate(names)}
    def anchor_for(s,o):
        return {str(d['horizon']):[name_index[v] for v in d['predictors']] for d in fit_index[(label(s),ms(dates[o]))]}
    from Checkpoint_Run import digest
    def make_predict(s,mapping,anchor):
        def f(o,final):
            v,d,pre=selected_predict(s,o,mapping,digest(mapping));return v,d,pre,[]
        f.y=y;return f
    eff,qualified_sets=integrated_gate(eligible=[(s,m) for _,s,m in eligible],all_candidates=specs,labels=label,is_x=is_x,original_rows=ledger,tune=tune,dates=dates,ms=ms,H=H,names=names,theme=theme_lookup(),anchor_for=anchor_for,minimum=lambda slot:0,make_predict=make_predict,journal=journal,out=out,metrics=metrics,matched=lambda s:(*s[:3],False))
    eligible=[(specs.index(s),s,m) for s,m in eff]
    require(eligible,'No eligible candidate with defined tuning WAPE')
    best=min(z[2]['WAPE_pct'] for z in eligible);winner=min((z for z in eligible if z[2]['WAPE_pct']<=best+c['tie_wape_percentage_points']),key=lambda z:z[0])[1]
    # Holdout is reported, never used to change the winner. Benchmarks separately evaluated.
    evaluation={}
    for s in dict.fromkeys([winner,*specs[:3]]):evaluation[label(s)]=assess(s,ev,'EVALUATION')
    table(out/'validation.csv',ledger);table(out/'candidate_metrics.csv',ranks);dump(out/'fit_audit.json',fitlog);table(out/'candidate_failures.csv',errors,['window','candidate','origin','error'])
    require(evaluation[label(winner)] is not None,'Selected candidate failed evaluation; do not substitute')
    v,details,pre=journal.get('FINAL',label(winner),ms(dates[-1]),lambda:selected_predict(winner,n-1));final=[{'month':ms(dates[-1]+h),'horizon':h,'raw_units':v[h-1],'preclip_units':pre[h-1],'baseline_units':rounded(v[h-1])} for h in range(1,H+1)]
    bms=[evaluation[label(s)]['WAPE_pct'] for s in specs[:3] if evaluation[label(s)] is not None]
    result={'version':'3.5-common-x-legacy-pilot','x_gate_policy':'V35_COMMON_X_COUNT_TUNING_GATE','selected_fixed_x':qualified_sets.get(label(winner)),'selected_candidate':label(winner),'tuning_metrics':next(z[2] for z in eligible if z[1]==winner),'evaluation_metrics':evaluation[label(winner)],'evaluation_benchmarks':{label(s):evaluation[label(s)] for s in specs[:3]},'holdout_beats_or_matches_best_benchmark':bool(bms and evaluation[label(winner)]['WAPE_pct']<=min(bms)+c['tie_wape_percentage_points']),'candidate_count':len(specs),'configurations_screened':len(full_specs),'search_policy':'V37_PROGRESSIVE_2' if PS.enabled() else 'V35_FULL','eligible_count':len(eligible),'forecast':final,'total_baseline_units':sum(r['baseline_units'] for r in final),'fit_details':details,'production_approved':False,'data_audit':info}
    dump(out/'forecast.json',result);table(out/'forecast.csv',final);print(json.dumps({'winner':result['selected_candidate'],'forecast':final,'total':result['total_baseline_units'],'tuning_WAPE':result['tuning_metrics']['WAPE_pct'],'evaluation_WAPE':result['evaluation_metrics']['WAPE_pct'],'eligible':len(eligible),'candidates':len(specs)}))

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--workbook',required=True);ap.add_argument('--out',required=True);ap.add_argument('--horizon',type=int);ap.add_argument('--expected-input-sha256');add_args(ap);a=ap.parse_args();out=Path(a.out);journal=Journal(a,out,ROOT,'legacy')
    try:
        atomic(out/'status.json',{'status':'RUNNING','production_approved':False})
        c=json.loads((ROOT/'Universal_Config.json').read_text());require(c['threads']==1,'One thread required')
        if a.expected_input_sha256:require(sha(a.workbook)==a.expected_input_sha256,'Input SHA-256 mismatch')
        with threadpool_limits(limits=1):run(a,c,out,journal)
        atomic(out/'status.json',{'status':'PASS_EXECUTION_PILOT','production_approved':False});journal.progress('PASS_EXECUTION_PILOT');return 0
    except Paused as e:
        journal.progress('PAUSED_RESUMABLE');atomic(out/'status.json',{'status':'PAUSED_RESUMABLE','forecast_available':False,'production_approved':False,'message':str(e)});print(str(e),flush=True);return 75
    except Exception as e:
        atomic(out/'status.json',{'status':'BLOCKED_OR_FAILED','error':type(e).__name__+': '+str(e),'production_approved':False});raise
if __name__=='__main__':sys.exit(main())
