"""USFS V3 expanded statistical pilot; legacy V1 engine remains unchanged.
Forecast origin information only; tuning and holdout are non-overlapping.
No API, external data, industry adjustments or production approval.
"""
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
    os.environ[k]='1'
import argparse, csv, hashlib, json, math, platform, re, sys, subprocess, warnings
from pathlib import Path
from Checkpoint_Run import Journal, Paused, add_args, atomic, read as checkpoint_read
from collections import Counter
from Integrated_X_Gate import gate as integrated_gate, projection_summary
import Progressive_Search as PS
from Future_X_Models import choose as choose_future_x, approach
from importlib.metadata import version
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, f as f_distribution
from scipy.optimize import nnls
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, LinearRegression, Lasso, ElasticNet, QuantileRegressor
from sklearn.feature_selection import mutual_info_regression, RFE
from sklearn.inspection import permutation_importance
from sklearn.decomposition import PCA
from sklearn.cross_decomposition import PLSRegression
from sklearn.tree import DecisionTreeRegressor
from sklearn.ensemble import RandomForestRegressor, ExtraTreesRegressor, GradientBoostingRegressor
from sklearn.svm import SVR
from sklearn.neighbors import KNeighborsRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, WhiteKernel
from sklearn.exceptions import ConvergenceWarning
from xgboost import XGBRegressor
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.statespace.structural import UnobservedComponents
from statsmodels.tsa.statespace.dynamic_factor import DynamicFactor
from statsmodels.tsa.exponential_smoothing.ets import ETSModel
from statsmodels.tsa.forecasting.theta import ThetaModel
from statsmodels.tsa.ar_model import AutoReg
from statsmodels.tsa.seasonal import STL, seasonal_decompose
from statsmodels.tsa.ardl import ARDL, UECM
from statsmodels.tsa.api import VAR
from statsmodels.tsa.vector_ar.vecm import VECM, coint_johansen
from statsmodels.tsa.stattools import adfuller, kpss, coint, grangercausalitytests
from statsmodels.stats.diagnostic import acorr_ljungbox, acorr_breusch_godfrey, linear_reset
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.regression.linear_model import OLS
from statsmodels.tools.tools import add_constant
from threadpoolctl import threadpool_limits, threadpool_info
from Forecast_By_Name import extract, load_rows, norm
from Universal_Forecasting_Engine import read_input, ms, rounded, sha, require
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parent
C=json.loads((ROOT/'Expanded_Config.json').read_text())
SEASON_FEATURES=[f'month_{m:02d}' for m in range(2,13)]
THEMES=json.loads((ROOT/'Economic_Themes.json').read_text())
CAT=json.loads((ROOT/'Expanded_Model_Catalog.json').read_text())
BYID={r['id']:r for r in CAT}
BYKEY={r['key']:r for r in CAT}
TLOOK={norm(n):k for k,ns in THEMES['themes'].items() for n in ns}
DIRECT=set('OLS PCR PLS QUANTILE RIDGE_LOG RIDGE_DIRECT RIDGE_ANNUAL RIDGE_YOYLOG LASSO ELASTIC TREE RF EXTRATREES GB XGB LGB CAT SVR KNN GP'.split())
RIDGES=set('RIDGE_PROJECTED RIDGE_LOG RIDGE_DIRECT RIDGE_ANNUAL RIDGE_YOYLOG RIDGE_BLEND RIDGE_REC'.split())
SMALL_X={'OLS':2,'DLM':2,'ARDL':2,'NARDL':1,'ECM':1,'ARIMAX':1,'SARIMAX':1,'VAR':1,'VARX':2,'VECM':1,'DFM':2,'QUANTILE':2}
NO_X_ALLOWED=set('RIDGE_PROJECTED RIDGE_LOG RIDGE_DIRECT RIDGE_ANNUAL RIDGE_YOYLOG RIDGE_REC LASSO ELASTIC TREE RF EXTRATREES GB XGB LGB CAT SVR KNN GP'.split())
BENCH=['LAST','SEASONAL','RECENT']
def dump(p,v): Path(p).write_text(json.dumps(clean(v),indent=2,allow_nan=False)+'\n',encoding='utf-8')
def clean(v):
    if isinstance(v,dict):return {str(k):clean(x) for k,x in v.items()}
    if isinstance(v,(list,tuple,np.ndarray)):return [clean(x) for x in v]
    if isinstance(v,(np.integer,)):return int(v)
    if isinstance(v,(np.bool_,)):return bool(v)
    if isinstance(v,(np.floating,float)):return float(v) if math.isfinite(v) else None
    return v
def csvout(p,rows,fields):
    with Path(p).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore',lineterminator='\n');w.writeheader()
        w.writerows(clean(rows))
def base_name(n):return re.sub(r' \[col \d+\]$','',n).strip()
def theme(n):return TLOOK.get(norm(base_name(n)),'Unmapped')
def corr(a,b):
    if len(a)<3 or np.ptp(a)==0 or np.ptp(b)==0:return 0.
    v=float(np.corrcoef(a,b)[0,1]);return abs(v) if np.isfinite(v) else 0.
def rank_score(a,b,method):
    if method=='SPEARMAN':
        if np.ptp(a)==0 or np.ptp(b)==0:return 0.
        v=float(spearmanr(a,b).statistic);return abs(v) if np.isfinite(v) else 0.
    if method=='MUTUAL_INFO':
        if len(a)<6 or np.ptp(a)==0:return 0.
        return float(mutual_info_regression(a.reshape(-1,1),b,random_state=C['seed'],n_neighbors=3)[0])
    return corr(a,b)
def stationarity(a):
    a=np.asarray(a,float)
    if len(a)<24 or np.ptp(a)==0:return {'classification':'UNDETERMINED','reason':'short or constant'}
    def test(v):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            try:
                return {'ADF_p':float(adfuller(v,maxlag=min(3,len(v)//8),autolag='AIC')[1]),
                        'KPSS_p':float(kpss(v,regression='c',nlags='auto')[1])}
            except Exception as e:return {'error':str(e)}
    lev=test(a);dif=test(np.diff(a))
    def stationary(d):return d.get('ADF_p',1)<.05 and d.get('KPSS_p',0)>=.05
    cls='I0_SUPPORTED' if stationary(lev) else 'I1_SUPPORTED' if lev.get('ADF_p',0)>=.05 and stationary(dif) else 'UNDETERMINED'
    return {'classification':cls,'level':lev,'first_difference':dif}
def stat_fit(f):
    with warnings.catch_warnings(record=True) as ws:
        warnings.simplefilter('always')
        m=f()
    bad=[str(w.message) for w in ws if isinstance(w.message,ConvergenceWarning) or 'convergence' in str(w.message).lower() or 'failed to converge' in str(w.message).lower()]
    require(not bad,'Convergence warning: '+ '; '.join(bad))
    if hasattr(m,'mle_retvals'):require(m.mle_retvals.get('converged',True),'Optimizer did not converge')
    return m,[str(w.message) for w in ws]
def fit_info(m):
    return {k:clean(getattr(m,k)) for k in ('coef_','intercept_','params') if hasattr(m,k)}
def scalar(v):return float(np.asarray(v).reshape(-1)[0])
def metrics(rows):
    if not rows:return {'cases':0,'WAPE_pct':None,'MAPE_pct':None,'MAPE_cases':0,'MAE_units':None,'RMSE_units':None,'bias_units':None}
    a=np.array([r['actual'] for r in rows]);p=np.array([r['forecast'] for r in rows]);e=p-a
    return {'cases':len(a),'WAPE_pct':float(100*np.abs(e).sum()/a.sum()) if a.sum()>0 else None,'MAPE_pct':float(100*np.mean(np.abs(e[a>0]/a[a>0]))) if np.any(a>0) else None,'MAPE_cases':int((a>0).sum()),'MAE_units':float(np.mean(np.abs(e))),'RMSE_units':float(np.sqrt(np.mean(e**2))),'bias_units':float(e.mean())}
def cal(t,dates):
    m=(np.asarray(t)+dates[0])%12
    return np.eye(12,dtype=float)[m,1:]
def build_ml(key):
    if key=='TREE':return DecisionTreeRegressor(max_depth=2,min_samples_leaf=5,random_state=42)
    if key=='RF':return RandomForestRegressor(n_estimators=100,max_depth=3,min_samples_leaf=5,random_state=42,n_jobs=1)
    if key=='EXTRATREES':return ExtraTreesRegressor(n_estimators=100,max_depth=3,min_samples_leaf=5,random_state=42,n_jobs=1)
    if key=='GB':return GradientBoostingRegressor(n_estimators=60,max_depth=2,learning_rate=.05,random_state=42,loss='squared_error')
    if key=='XGB':return XGBRegressor(n_estimators=100,max_depth=2,learning_rate=.05,subsample=1,colsample_bytree=1,random_state=42,n_jobs=1,tree_method='hist',objective='reg:squarederror',verbosity=0)
    if key=='LGB':
        from lightgbm import LGBMRegressor
        return LGBMRegressor(n_estimators=60,max_depth=2,num_leaves=4,min_child_samples=5,learning_rate=.05,random_state=42,n_jobs=1,deterministic=True,force_col_wise=True,verbosity=-1)
    if key=='CAT':
        from catboost import CatBoostRegressor
        return CatBoostRegressor(iterations=60,depth=2,learning_rate=.05,random_seed=42,thread_count=1,verbose=False,allow_writing_files=False)
    if key=='SVR':return SVR(C=1.,epsilon=.1,gamma='scale')
    if key=='KNN':return KNeighborsRegressor(n_neighbors=5,weights='uniform',n_jobs=1)
    if key=='GP':return GaussianProcessRegressor(kernel=RBF(1.)+WhiteKernel(.1),optimizer=None,alpha=1e-6,normalize_y=False,random_state=42)
    raise ValueError('Unknown ML key '+key)
class Pilot:
    def __init__(self,y,x,names,dates,target,H=3,lag=1,ardl_mode='KNOWN_ONLY'):
        self.y,self.x,self.names,self.dates,self.target,self.H,self.lag=y,x,names,dates,target,H,lag
        self.cache={};self.future_x_cache={};self.ardl_mode=ardl_mode
    def qualify(self,u,b,o,selection,limit,final=False,annual=True,forced_selected=None):
        """Rank within historical training pairs; availability screening uses only known X."""
        x,names=self.x,self.names;known=o-self.lag
        u=np.asarray(u,int);b=np.asarray(b,float)
        require(len(u)==len(b) and len(u)>=12 and u.min()>=0 and u.max()<=known,'Invalid training anchors')
        if selection=='NONE':return [],{'selection':'NONE','eligible':0,'selected':[],'qualification':[] if final else None}
        if annual:require(u.min()>=12,'Annual X history missing')
        report=[];accepted=[];seen={}
        logic_required=os.getenv('USFS_REQUIRE_LOGICAL_X')=='1';guidance=json.loads(os.getenv('USFS_LOGIC_GUIDANCE','{}')) if logic_required else {}
        for j,name in enumerate(names):
            v=x[u,j];d=v-x[u-12,j] if annual else v
            hist=x[:known+1,j];th=theme(name)
            rec={'source_column':j+2,'variable':name,'theme':th,'status':'ELIGIBLE','reason':'','score':None}
            if logic_required and guidance.get(str(j+2)) not in ('HIGH','MEDIUM'):
                rec.update(status='REJECTED',reason='Economic relevance not HIGH or MEDIUM')
            elif norm(base_name(name))==norm(self.target):
                rec.update(status='REJECTED',reason='Exact target-name leakage risk')
            elif not np.isfinite(hist).all():
                rec.update(status='REJECTED',reason='Missing/nonfinite X in known history; no silent imputation')
            elif np.ptp(v)==0:
                rec.update(status='REJECTED',reason='Constant on training anchors')
            else:
                token=tuple(x[:int(u.max())+1,j].tolist())
                if token in seen:rec.update(status='REJECTED',reason='Exact duplicate of '+seen[token])
                else:
                    seen[token]=name
                    method=selection if selection in ('SPEARMAN','MUTUAL_INFO') else 'PEARSON'
                    s=max(rank_score(v,b,method),rank_score(d,b,method))
                    if selection=='LAG_CORR':
                        # Screen with up to three historical months; forecast features still use locked lag.
                        s=max([s]+[corr(x[u-k,j],b) for k in (1,2) if u.min()>=k])
                    rec['score']=round(s,12)
                    med=np.median(v);mad=np.median(np.abs(v-med))
                    rec['robust_outlier_count']=int(np.sum(np.abs(v-med)>5*1.4826*mad)) if mad>0 else 0
                    accepted.append((j,rec))
            report.append(rec)
        if selection in ('LASSO','ELASTIC') and accepted:
            js=[j for j,_ in accepted];A=x[np.ix_(u,js)]
            sc=StandardScaler().fit(A);bb=(b-b.mean())/max(b.std(),1e-10)
            m=Lasso(alpha=.05,max_iter=20000,tol=1e-7,selection='cyclic') if selection=='LASSO' else ElasticNet(alpha=.05,l1_ratio=.5,max_iter=20000,tol=1e-7,selection='cyclic')
            m,_=stat_fit(lambda:m.fit(sc.transform(A),bb))
            for (_,rec),coef in zip(accepted,m.coef_):rec['score']=round(abs(float(coef)),12)
            accepted=[(j,r) for j,r in accepted if r['score']>0]
        if selection in ('FORWARD','BACKWARD','RFE','RF_IMPORTANCE','XGB_IMPORTANCE','PERMUTATION') and accepted:
            # Use a deterministic pre-screen of <=15 to limit high-dimensional search.
            short=sorted(accepted,key=lambda a:(-a[1]['score'],a[0]))[:15]
            jj=[j for j,_ in short];A=StandardScaler().fit_transform(x[np.ix_(u,jj)])
            yb=(b-b.mean())/max(float(b.std()),1e-10)
            k=min(limit,len(jj))
            if selection in ('FORWARD','BACKWARD'):
                # Chronological inner split, independent of outer held-out outcomes.
                cut=max(8,int(.7*len(yb)));require(len(yb)-cut>=3,'Insufficient inner selection rows')
                def err(cols):
                    if not cols:return float(np.mean(np.abs(yb[cut:]-yb[:cut].mean())))
                    tr=StandardScaler().fit(x[np.ix_(u[:cut],[jj[c] for c in cols])])
                    m=Ridge(alpha=100,solver='svd').fit(tr.transform(x[np.ix_(u[:cut],[jj[c] for c in cols])]),yb[:cut])
                    return float(np.mean(np.abs(m.predict(tr.transform(x[np.ix_(u[cut:],[jj[c] for c in cols])]))-yb[cut:])))
                if selection=='FORWARD':
                    cols=[]
                    while len(cols)<k:
                        cols.append(min((c for c in range(len(jj)) if c not in cols),key=lambda c:(err(cols+[c]),c)))
                else:
                    cols=list(range(len(jj)))
                    while len(cols)>k:cols.remove(min(cols,key=lambda c:(err([v for v in cols if v!=c]),c)))
                scores=[1. if i in cols else 0. for i in range(len(jj))]
            elif selection=='RFE':
                m=RFE(Ridge(alpha=100,solver='svd'),n_features_to_select=k,step=1).fit(A,yb);scores=[1./v for v in m.ranking_]
            else:
                if selection=='PERMUTATION':
                    cut=max(8,int(.7*len(yb)));require(len(yb)-cut>=3,'Insufficient inner permutation rows')
                    # Permute held-out inner validation columns; outer evaluation never used.
                    tr=StandardScaler().fit(x[np.ix_(u[:cut],jj)])
                    m=Ridge(alpha=100,solver='svd').fit(tr.transform(x[np.ix_(u[:cut],jj)]),yb[:cut])
                    scores=permutation_importance(m,tr.transform(x[np.ix_(u[cut:],jj)]),yb[cut:],n_repeats=3,random_state=42,n_jobs=1,scoring='neg_mean_absolute_error').importances_mean
                else:
                    m=build_ml('RF' if selection=='RF_IMPORTANCE' else 'XGB').fit(A,yb);scores=m.feature_importances_
            for (_,r),v in zip(short,scores):r['score']=round(float(v),12)
            accepted=short
        ranked=sorted(accepted,key=lambda a:(-a[1]['score'],a[0]))
        if forced_selected is not None:
            chosen=list(forced_selected);require(len(chosen)<=limit and set(chosen).issubset({j for j,_ in ranked}),'Fixed X failed original eligibility screen')
        elif selection=='ALL':
            require(len(ranked)<=limit,'ALL exceeds model-specific dimension limit')
            chosen=[j for j,_ in sorted(ranked)]
        elif selection=='FIXED15':
            require(limit>=15,'Fixed 15 set exceeds model-specific dimension limit')
            chosen=[]
            for n in THEMES['fixed15']:
                match=[j for j,_ in ranked if norm(base_name(names[j]))==norm(n)]
                require(len(match)==1,'Fixed X unavailable/ambiguous: '+n);chosen.append(match[0])
        elif selection=='THEME':
            valid=[(j,r) for j,r in ranked if r['theme']!='Unmapped']
            chosen=[]
            # One strongest variable from each theme, then fill from remaining mapped X.
            # For small models, rank theme representatives by training score.
            reps=[]
            for th in THEMES['theme_priority']:
                match=[(j,r) for j,r in valid if r['theme']==th]
                if match:reps.append(match[0])
            reps.sort(key=lambda a:(-a[1]['score'],a[0]))
            chosen=[j for j,_ in reps[:limit]]
            chosen += [j for j,_ in valid if j not in chosen][:max(0,limit-len(chosen))]
        else:chosen=[j for j,_ in ranked[:limit]]
        require(chosen or forced_selected is not None,'No qualified predictors for '+selection)
        for r in report:
            if r['source_column']-2 in chosen:r['status']='SELECTED'
            elif r['status']=='ELIGIBLE':r.update(status='NOT_SELECTED',reason='Selection rule/cap')
        audit={'selection':selection,'eligible':len(accepted),'selected':[{'variable':names[j],'source_column':j+2,'theme':theme(names[j])} for j in chosen],
               'known_x_through':ms(self.dates[known]),'training_x_through':ms(self.dates[int(u.max())]),
               'reason_counts':dict(Counter(r['status']+':'+r['reason'] for r in report))}
        if final:
            yt=self.y[:known+1]
            ystation=stationarity(yt)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                for j in chosen:
                    r=report[j];xx=x[:known+1,j];v=x[u,j]
                    r.update(stationarity(xx))
                    r['Pearson_abs']=corr(v,b);r['Spearman_abs']=rank_score(v,b,'SPEARMAN')
                    r['Mutual_information']=rank_score(v,b,'MUTUAL_INFO')
                    try:
                        r['Granger_lag1_p']=float(grangercausalitytests(np.c_[b,v],maxlag=[1],verbose=False)[1][0]['ssr_ftest'][1])
                    except Exception as e:r['Granger_status']='NOT_TESTED: '+str(e)
                    # Fixed midpoint Chow diagnostic of single-predictor relationship.
                    try:
                        Z=np.c_[np.ones(len(v)),v];mid=len(v)//2
                        r0=OLS(b,Z).fit().ssr;ra=OLS(b[:mid],Z[:mid]).fit().ssr;rb=OLS(b[mid:],Z[mid:]).fit().ssr
                        den=(ra+rb)/(len(b)-4)
                        if den>0:r['midpoint_Chow_p']=float(f_distribution.sf(max(0,(r0-ra-rb)/2/den),2,len(b)-4))
                    except Exception as e:r['Chow_status']='NOT_TESTED: '+str(e)
                    if r['classification']==ystation['classification']=='I1_SUPPORTED':
                        try:
                            r['Engle_Granger_p']=float(coint(yt,xx,maxlag=2,autolag='AIC')[1])
                            jo=coint_johansen(np.c_[yt,xx],det_order=0,k_ar_diff=1)
                            r['Johansen_trace_rank0']=float(jo.lr1[0]);r['Johansen_95pct_rank0']=float(jo.cvt[0,1])
                        except Exception as e:r['cointegration_status']='NOT_TESTED: '+str(e)
                    else:r['cointegration_status']='NOT_TESTED: I(1) evidence not established'
                if chosen and len(chosen)<len(u)-1:
                    Z=StandardScaler().fit_transform(x[np.ix_(u,chosen)]);Z=np.c_[np.ones(len(Z)),Z]
                    for col,j in enumerate(chosen,1):
                        try:report[j]['VIF']=clean(variance_inflation_factor(Z,col))
                        except Exception as e:report[j]['VIF_status']='NOT_TESTED: '+str(e)
                else:
                    for j in chosen:report[j]['VIF_status']='NOT_TESTED: underdetermined design'
            audit['qualification']=report
            audit['Y_stationarity']=ystation
            audit['diagnostic_note']='Advisory tests, not universal p-value pass/fail gates. No automatic causation, no multiple-testing correction.'
        return chosen,audit
    def projected(self,o,js,positions):
        """Only X <= o-lag may be read. Project later rows from seasonal history."""
        known=o-self.lag
        positions=np.asarray(positions,int)
        if not js:return np.empty((len(positions),0))
        require(known>=17,'Not enough X history for seasonal projection')
        hist=self.x[:known+1,js]
        require(np.isfinite(hist).all(),'Projection input missing')
        shift=np.median(hist[-6:]-hist[-18:-12],axis=0)
        result=[]
        for i in positions:
            if i<=known:result.append(hist[i])
            else:
                require(i-12>=0 and i-12<=known,'Future projection outside seasonal history')
                result.append(hist[i-12]+shift)
        return np.asarray(result)
    def x_limit(self,key,selection):
        if key in SMALL_X:return SMALL_X[key]
        if key in ('PCR','PLS') or key in RIDGES or key in ('LASSO','ELASTIC') or key in DIRECT:
            return C['max_all_predictors'] if selection=='ALL' else C['max_predictors']
        return C['max_predictors']
    def design(self,o,h,key,selection,final):
        y=self.y;t=np.arange(12+h+self.lag,o+1);k=t-h;u=k-self.lag
        require(len(t)>=C['minimum_fit_rows'],'Insufficient direct training rows')
        target_kind='level' if key in ('RIDGE_DIRECT','OLS','QUANTILE') else 'log1p' if key=='RIDGE_LOG' else 'annual_log' if key=='RIDGE_YOYLOG' else 'annual_change'
        if target_kind=='annual_log':require(np.all(y[:o+1]>0),'Annual log growth requires positive Y')
        b=y[t] if target_kind=='level' else np.log1p(y[t]) if target_kind=='log1p' else np.log(y[t]/y[t-12]) if target_kind=='annual_log' else y[t]-y[t-12]
        js,qa=self.qualify(u,b,o,selection,self.x_limit(key,selection),final)
        A=np.column_stack([y[k],y[k]-y[k-12],y[t-12],cal(t,self.dates)])
        q=np.r_[y[o],y[o]-y[o-12],y[o+h-12],cal([o+h],self.dates)[0]]
        names=['Y_origin','Y_origin_annual_change','Y_target_prior_year',*SEASON_FEATURES]
        if key=='OLS':
            A=y[t-12,None];q=np.array([y[o+h-12]]);names=['Y_target_prior_year']
            if js:
                A=np.column_stack([A,self.x[np.ix_(u,js)]]);q=np.r_[q,self.x[o-self.lag,js]]
                names += [self.names[j]+'__level' for j in js]
            return A,b,q,names,qa,target_kind
        if js:
            A=np.column_stack([A,self.x[np.ix_(u,js)],self.x[np.ix_(u,js)]-self.x[np.ix_(u-12,js)]])
            uo=o-self.lag;q=np.r_[q,self.x[uo,js],self.x[uo,js]-self.x[uo-12,js]]
            names += [self.names[j]+'__level' for j in js]+[self.names[j]+'__annual_change' for j in js]
        return A,b,q,names,qa,target_kind
    def fit_direct(self,o,key,selection,final=False):
        raw=[];details=[]
        for h in range(1,self.H+1):
            A,b,q,features,qa,kind=self.design(o,h,key,selection,final)
            sc=StandardScaler().fit(A);Z=sc.transform(A);Q=sc.transform(q[None,:])
            bm=float(b.mean());bs=max(float(b.std()),1e-10);bb=(b-bm)/bs;ws=[];extra={}
            if key=='OLS':
                require(len(b)>=C['minimum_obs_per_parameter']*(A.shape[1]+1),'OLS observations per parameter gate')
                require(np.linalg.matrix_rank(np.column_stack([np.ones(len(Z)),Z]))==Z.shape[1]+1,'OLS rank deficient')
                m=LinearRegression().fit(Z,b);v=scalar(m.predict(Q))
            elif key=='QUANTILE':
                m=QuantileRegressor(quantile=.5,alpha=.05,solver='highs').fit(Z,bb);v=scalar(m.predict(Q))*bs+bm
                extra.update(target_mean=bm,target_scale=bs)
            elif key in ('PCR','PLS'):
                if key=='PCR':
                    pc=PCA(n_components=min(3,Z.shape[1],len(b)-1),svd_solver='full').fit(Z)
                    m=LinearRegression().fit(pc.transform(Z),b);v=scalar(m.predict(pc.transform(Q)))
                    extra={'components':pc.components_.tolist(),'explained_variance_ratio':pc.explained_variance_ratio_.tolist()}
                else:
                    m,ws=stat_fit(lambda:PLSRegression(n_components=min(2,Z.shape[1]),scale=False).fit(Z,b))
                    v=scalar(m.predict(Q))
            elif key.startswith('RIDGE_'):
                alpha=C['ridge_annual_log_alpha'] if key=='RIDGE_YOYLOG' else C['ridge_alpha']
                m=Ridge(alpha=alpha,solver='svd').fit(Z,b);v=scalar(m.predict(Q));extra={'alpha':alpha}
            elif key in ('LASSO','ELASTIC'):
                m=Lasso(alpha=.05,max_iter=20000,tol=1e-7,selection='cyclic') if key=='LASSO' else ElasticNet(alpha=.05,l1_ratio=.5,max_iter=20000,tol=1e-7,selection='cyclic')
                m,ws=stat_fit(lambda:m.fit(Z,bb));v=scalar(m.predict(Q))*bs+bm;extra={'alpha':.05,'target_mean':bm,'target_scale':bs}
            else:
                m=build_ml(key);m,ws=stat_fit(lambda:m.fit(Z,bb));v=scalar(m.predict(Q))*bs+bm
                extra={'target_mean':bm,'target_scale':bs}
                if hasattr(m,'feature_importances_'):extra['feature_importances']=m.feature_importances_.tolist()
            target=o+h
            value=v if kind=='level' else np.expm1(v) if kind=='log1p' else self.y[target-12]*np.exp(v) if kind=='annual_log' else self.y[target-12]+v
            raw.append(float(value))
            d={'horizon':h,'training_rows':len(b),'target_transform':kind,'features':features,'qualification':qa,
               'scaler_mean':sc.mean_.tolist(),'scaler_scale':sc.scale_.tolist(),'warnings':ws,**fit_info(m),**extra}
            details.append(d)
        return raw,details
    def fit_projected_ridge(self,o,key,selection,final):
        y=self.y;L=self.lag;t=np.arange(13+L,o+1);u=t-L
        require(len(t)>=C['minimum_fit_rows'],'Insufficient projected/recursive training rows')
        js,qa=self.qualify(u,y[t],o,selection,self.x_limit(key,selection),final)
        A=np.column_stack([cal(t,self.dates),self.x[np.ix_(u,js)]])
        features=SEASON_FEATURES+[self.names[j] for j in js]
        rec=key=='RIDGE_REC'
        if rec:A=np.column_stack([A,np.log1p(y[t-1]),np.log1p(y[t-12])]);features+=['log1p_Y_lag1','log1p_Y_lag12']
        b=np.log1p(y[t]) if rec else y[t];sc=StandardScaler().fit(A);m=Ridge(alpha=C['ridge_alpha'],solver='svd').fit(sc.transform(A),b)
        Xf=self.projected(o,js,np.arange(o+1,o+1+self.H)-L)
        raw=[];hist=list(y[:o+1])
        for h in range(1,self.H+1):
            idx=o+h;q=np.r_[cal([idx],self.dates)[0],Xf[h-1]]
            if rec:q=np.r_[q,np.log1p(hist[idx-1]),np.log1p(hist[idx-12])]
            v=scalar(m.predict(sc.transform(q[None,:])));v=float(np.expm1(v)) if rec else v
            raw.append(v);hist.append(max(0,v))
        return raw,[{'horizon':'ALL','training_rows':len(t),'features':features,'qualification':qa,'target_transform':'log1p' if rec else 'level','future_X_rule':'Known delayed X or prior-year X plus median of last 6 known annual changes','future_X':Xf.tolist(),'future_X_dates':[ms(self.dates[0]+i-L) for i in range(o+1,o+1+self.H)],'alpha':C['ridge_alpha'],'scaler_mean':sc.mean_.tolist(),'scaler_scale':sc.scale_.tolist(),**fit_info(m)}]
    def fit_future_x(self,o,selection,final):
        # Same-target-month X, observed only during training; estimated out of sample.
        y=self.y;known=o-self.lag;steps=self.H+self.lag
        t0=np.arange(12+self.H,known+1)
        require(len(t0)>=C['minimum_fit_rows'],'Insufficient future-X training rows')
        js,qa=self.qualify(t0,y[t0]-y[t0-12],o,selection,self.x_limit('RIDGE_FUTURE_X',selection),final)
        require(bool(js),'Future-X model requires at least one X')
        paths=[];audits=[]
        for j in js:
            token=(known,j,steps)
            if token not in self.future_x_cache:self.future_x_cache[token]=choose_future_x(self.x[:known+1,j],steps)
            v,d=self.future_x_cache[token];paths.append(v[self.lag:self.lag+self.H]);audits.append(dict(source_column=j+2,variable=self.names[j],known_x_through=ms(self.dates[known]),**d))
        Xf=np.column_stack(paths);raw=[];fits=[]
        for h in range(1,self.H+1):
            t=np.arange(12+h,known+1);k=t-h;b=y[t]-y[t-12]
            A=np.column_stack([y[k],y[k]-y[k-12],y[t-12],cal(t,self.dates),self.x[np.ix_(t,js)],self.x[np.ix_(t,js)]-self.x[np.ix_(t-12,js)]])
            q=np.r_[y[o],y[o]-y[o-12],y[o+h-12],cal([o+h],self.dates)[0],Xf[h-1],Xf[h-1]-self.x[o+h-12,js]]
            sc=StandardScaler().fit(A);m=Ridge(alpha=C['ridge_alpha'],solver='svd').fit(sc.transform(A),b)
            raw.append(float(y[o+h-12]+scalar(m.predict(sc.transform(q[None,:])))))
            if final:fits.append(dict(horizon=h,training_rows=len(t),training_through=ms(self.dates[known]),scaler_mean=sc.mean_.tolist(),scaler_scale=sc.scale_.tolist(),**fit_info(m)))
        return raw,[{'horizon':'ALL','qualification':qa,'features':['Y_origin','Y_origin_annual_change','Y_target_prior_year',*SEASON_FEATURES]+[self.names[j]+'__level' for j in js]+[self.names[j]+'__annual_change' for j in js],'future_X':Xf.tolist(),'future_X_dates':[ms(self.dates[0]+o+h) for h in range(1,self.H+1)],'ARDL_X_delay_months':0,'future_X_rule':'V37 same-target-month X; X-only rolling model selection on known prefix','future_X_models':audits,'future_X_annual_changes':(Xf-self.x[np.ix_(np.arange(o+1,o+1+self.H)-12,js)]).tolist(),'target_transform':'annual_change','alpha':C['ridge_alpha'],'horizon_fits':fits}]
    def ardl_fit(self,o,key,selection,final):
        L=self.lag+self.H if self.ardl_mode=='KNOWN_ONLY' else self.lag
        t=np.arange(L,o+1);u=t-L
        js,qa=self.qualify(u,self.y[t],o,selection,SMALL_X[key],final,annual=False)
        X=self.x[np.ix_(u,js)];F=self.projected(o,js,np.arange(o+1,o+1+self.H)-L);Y=self.y[t]
        require(len(js)>=1,'No ARDL X')
        if key=='NARDL':
            v=np.diff(np.r_[X[:,0],F[:,0]],prepend=X[0,0]);xx=np.column_stack([np.cumsum(np.maximum(v,0)),np.cumsum(np.minimum(v,0))]);X,F=xx[:len(Y)],xx[len(Y):]
        sc=StandardScaler().fit(X);require(np.all(np.std(X,axis=0)>0),'Constant ARDL regressor')
        A=sc.transform(X);Q=sc.transform(F);sy=max(float(Y.std()),1.);my=float(Y.mean());b=(Y-my)/sy
        model=ARDL(b,lags=1,exog=A,order=1,trend='c')
        require(len(model._y)>=C['minimum_obs_per_parameter']*(2+2*A.shape[1]),'ARDL observations per parameter gate')
        require(np.linalg.matrix_rank(model._x)==model._x.shape[1],'ARDL design rank deficient')
        res,ws=stat_fit(model.fit)
        v=np.asarray(res.predict(start=len(Y),end=len(Y)+self.H-1,exog_oos=Q))*sy+my
        d={'horizon':'ALL','training_rows':int(res.nobs),'qualification':qa,'features':list(model.exog_names),
           'ARDL_order':[1]+[1]*A.shape[1],'target_mean':my,'target_scale':sy,'x_mean':sc.mean_.tolist(),'x_scale':sc.scale_.tolist(),'params':res.params.tolist(),
           'ARDL_X_delay_months':L,'ARDL_mode':self.ardl_mode,
           'future_X_rule':'All delayed X known at origin' if self.ardl_mode=='KNOWN_ONLY' else 'Delayed X projected only when unavailable','future_X_model_inputs':F.tolist(),'warnings':ws}
        if final:
            diagnostics={'Y':stationarity(Y),'X':{self.names[j]:stationarity(self.x[:o-L+1,j]) for j in js}}
            # Conservative interpretation: only run conventional bounds if all series classify I0/I1.
            if key=='ARDL' and all(v['classification']!='UNDETERMINED' for v in [diagnostics['Y'],*diagnostics['X'].values()]):
                try:
                    uecm=UECM.from_ardl(model).fit();bound=uecm.bounds_test(case=3)
                    diagnostics['bounds']={'status':'TESTED_ASYMPTOTIC','statistic':float(bound.stat),'p_values':{str(k):float(v) for k,v in bound.p_values.items()},'critical_values':bound.crit_vals.to_dict(),'interpretation':'Long-run test only; not a forecast accuracy gate. Finite-sample and vintage caveats apply.'}
                except Exception as e:diagnostics['bounds']={'status':'NOT_TESTED','reason':str(e)}
            else:diagnostics['bounds']={'status':'NOT_TESTED','reason':'NARDL or integration order uncertain; I(2) not ruled out'}
            try:
                ols=OLS(model._y,model._x).fit();lm=acorr_breusch_godfrey(ols,nlags=2);rr=linear_reset(ols,power=2,use_f=True)
                diagnostics['Breusch_Godfrey_p']=float(lm[1]);diagnostics['Ramsey_RESET_p']=float(rr.pvalue)
                diagnostics['VIF']=[clean(variance_inflation_factor(model._x,j)) for j in range(1,model._x.shape[1])]
            except Exception as e:diagnostics['regression_diagnostic_error']=str(e)
            d['diagnostics']=diagnostics
        return v.tolist(),[d]
    def econometric(self,o,key,selection,final):
        L=self.lag;t=np.arange(L,o+1);u=t-L;Y=self.y[t]
        js,qa=self.qualify(u,Y,o,selection,SMALL_X[key],final,annual=False)
        require(len(js)>= (2 if key=='VARX' else 1),'Required number of X unavailable')
        X=self.x[np.ix_(u,js)];F=self.projected(o,js,np.arange(o+1,o+1+self.H)-L)
        d={'horizon':'ALL','training_rows':len(Y),'qualification':qa,'features':[self.names[j] for j in js],
           'future_X_rule':'Delayed X; seasonal projection only for unavailable exogenous values','future_X':F.tolist()}
        if key=='DLM':
            A=np.column_stack([X[1:],X[:-1]]);b=Y[1:];sc=StandardScaler().fit(A);Z=sc.transform(A)
            require(len(b)>=5*(Z.shape[1]+1),'DLM observations per parameter gate')
            require(np.linalg.matrix_rank(np.c_[np.ones(len(Z)),Z])==Z.shape[1]+1,'DLM rank deficient')
            m=LinearRegression().fit(Z,b);Q=np.column_stack([F,np.vstack([X[-1:],F[:-1]])]);v=m.predict(sc.transform(Q))
            d.update(fit_info(m),x_mean=sc.mean_.tolist(),x_scale=sc.scale_.tolist())
        elif key in ('ARIMAX','SARIMAX'):
            sc=StandardScaler().fit(X);s=max(Y.std(),1.);mean=Y.mean()
            order=(1,1,0) if key=='ARIMAX' else (0,1,1);season=(0,0,0,0) if key=='ARIMAX' else (0,1,1,12)
            m,ws=stat_fit(lambda:SARIMAX((Y-mean)/s,exog=sc.transform(X),order=order,seasonal_order=season,enforce_stationarity=True,enforce_invertibility=True).fit(disp=False,maxiter=150))
            v=m.forecast(self.H,exog=sc.transform(F))*s+mean;d.update(params=m.params.tolist(),warnings=ws,target_mean=mean,target_scale=s,x_mean=sc.mean_.tolist(),x_scale=sc.scale_.tolist())
        elif key in ('ECM','VECM'):
            x1=X[:,0];sy=stationarity(Y);sx=stationarity(x1);d['stationarity']={'Y':sy,'X':sx}
            require(sy['classification']==sx['classification']=='I1_SUPPORTED','ECM/VECM require evidence of I(1) for both series')
            cp=float(coint(Y,x1,trend='c',maxlag=2,autolag='AIC')[1]);d['Engle_Granger_p']=cp
            require(cp<.05,'Cointegration not supported')
            if key=='ECM':
                lr=LinearRegression().fit(x1[:,None],Y);resid=Y-lr.predict(x1[:,None]);A=np.column_stack([resid[:-1],np.diff(x1)])
                m=LinearRegression().fit(A,np.diff(Y));require(-2<float(m.coef_[0])<0,'Unstable/nonnegative error correction coefficient')
                value=float(Y[-1]);last=float(x1[-1]);v=[]
                for xx in F[:,0]:
                    gap=value-scalar(lr.predict([[last]]));value+=scalar(m.predict([[gap,xx-last]]));v.append(value);last=xx
                d.update(long_run=fit_info(lr),short_run=fit_info(m))
            else:
                Z=np.c_[Y,x1];sc=StandardScaler().fit(Z);m=VECM(sc.transform(Z),k_ar_diff=1,coint_rank=1,deterministic='ci').fit()
                joint=sc.inverse_transform(m.predict(self.H));v=joint[:,0];d['joint_x_forecasts']=joint[:,1:].tolist();d.update(alpha=m.alpha.tolist(),beta=m.beta.tolist(),gamma=m.gamma.tolist(),x_rule='Joint Y/delayed-X forecast; projected X not used')
        elif key in ('VAR','VARX','DFM'):
            Z=np.column_stack([Y,X[:,:1] if key in ('VAR','VARX') else X]);D=np.diff(Z,axis=0);sc=StandardScaler().fit(D);A=sc.transform(D)
            require(len(A)>=24,'Too few multivariate rows')
            if key=='DFM':
                m,ws=stat_fit(lambda:DynamicFactor(A,k_factors=1,factor_order=1).fit(disp=False,maxiter=100));pred=np.asarray(m.forecast(self.H));d.update(warnings=ws,params=m.params.tolist())
            else:
                ex=None;ef=None
                if key=='VARX':
                    ex0=np.diff(X[:,1:2],axis=0);xs=StandardScaler().fit(ex0);ex=xs.transform(ex0);ef=xs.transform(np.diff(np.vstack([X[-1:,1:2],F[:,1:2]]),axis=0))
                m=VAR(A,exog=ex).fit(1,trend='c');require(m.is_stable(verbose=False),'VAR not stable')
                pred=m.forecast(A[-1:],steps=self.H,exog_future=ef);d.update(params=m.params.tolist(),x_rule='Joint difference forecast; projected X used only as VARX second exogenous series')
            v=Y[-1]+np.cumsum(sc.inverse_transform(pred)[:,0]);joint=Z[-1]+np.cumsum(sc.inverse_transform(pred),axis=0);d['joint_x_forecasts']=joint[:,1:].tolist()
        else:raise ValueError('Unknown econometric model')
        return list(map(float,v)),[d]
    def univariate(self,o,key):
        Y=self.y[:o+1];H=self.H;ws=[];params={};require(len(Y)>=24,'Insufficient univariate history')
        if key=='LAST':v=np.repeat(Y[-1],H)
        elif key=='SEASONAL':v=[self.y[o+h-12] for h in range(1,H+1)]
        elif key=='RECENT':v=[self.y[o+h-12]+np.median(Y[-6:]-Y[-18:-12]) for h in range(1,H+1)]
        elif key=='MA':v=np.repeat(Y[-3:].mean(),H)
        elif key=='DRIFT':v=Y[-1]+np.arange(1,H+1)*(Y[-1]-Y[0])/(len(Y)-1)
        elif key=='AR':
            m=AutoReg(Y,lags=2,trend='c',old_names=False).fit();v=m.forecast(H);params=fit_info(m)
        elif key in ('MA1','ARMA','ARIMA','SARIMA','STRUCTURAL','HARMONIC'):
            mean=Y.mean();scale=max(Y.std(),1.);A=(Y-mean)/scale
            if key=='STRUCTURAL':m,ws=stat_fit(lambda:UnobservedComponents(A,level='local linear trend',seasonal=12).fit(disp=False,maxiter=150));v=m.forecast(H)
            elif key=='HARMONIC':
                idx=np.arange(len(Y));ex=np.column_stack([idx/12,cal(idx,self.dates)]);F=np.column_stack([np.arange(len(Y),len(Y)+H)/12,cal(np.arange(len(Y),len(Y)+H),self.dates)])
                m,ws=stat_fit(lambda:SARIMAX(A,exog=ex,order=(1,0,0),trend='c',enforce_stationarity=True).fit(disp=False,maxiter=150));v=m.forecast(H,exog=F)
            else:
                order={'MA1':(0,0,1),'ARMA':(1,0,1),'ARIMA':(1,1,1),'SARIMA':(0,1,1)}[key];season=(0,1,1,12) if key=='SARIMA' else (0,0,0,0)
                m,ws=stat_fit(lambda:SARIMAX(A,order=order,seasonal_order=season,trend='c' if key in ('MA1','ARMA') else 'n',enforce_stationarity=True,enforce_invertibility=True).fit(disp=False,maxiter=150));v=m.forecast(H)
            v=np.asarray(v)*scale+mean;params={'params':m.params.tolist(),'target_mean':mean,'target_scale':scale}
        elif key in ('SES','HOLT','DAMPED','HWA','HWM','ETS','THETA'):
            if key=='THETA':
                require(np.all(Y>0),'Theta pilot requires positive sales');m,ws=stat_fit(lambda:ThetaModel(Y,period=12).fit());v=m.forecast(H)
            elif key=='ETS':
                m,ws=stat_fit(lambda:ETSModel(Y,error='add',trend='add',seasonal='add',seasonal_periods=12).fit(disp=False,maxiter=200));v=m.forecast(H)
            else:
                if key=='HWM':require(np.all(Y>0),'Multiplicative seasonality requires positive Y')
                m,ws=stat_fit(lambda:ExponentialSmoothing(Y,trend=None if key=='SES' else 'add',damped_trend=key=='DAMPED',seasonal=('mul' if key=='HWM' else 'add') if key in ('HWA','HWM') else None,seasonal_periods=12 if key in ('HWA','HWM') else None,initialization_method='estimated').fit(optimized=True,use_brute=False));v=m.forecast(H)
            if hasattr(m,'params'):
                raw_params=m.params
                params={'params':clean(raw_params) if isinstance(raw_params,(dict,list,tuple,np.ndarray)) else str(raw_params)}
        elif key in ('CLASSICAL_A','CLASSICAL_M','STL_ETS','STL_ARIMA','STL_RIDGE','STL_XGB'):
            require(len(Y)>=36,'Three seasonal cycles required for decomposition')
            mul=key=='CLASSICAL_M'
            if mul:require(np.all(Y>0),'Multiplicative decomposition requires positive Y')
            d=seasonal_decompose(Y,model='multiplicative' if mul else 'additive',period=12,extrapolate_trend='freq') if key.startswith('CLASSICAL_') else STL(Y,period=12,robust=True).fit()
            S=np.asarray(d.seasonal);A=Y/S if mul else Y-S
            if key in ('STL_RIDGE','STL_XGB'):
                t=np.arange(3,len(A));Z=np.column_stack([A[t-1],A[t-2],A[t-3]]);sc=StandardScaler().fit(Z)
                model=Ridge(alpha=100,solver='svd') if key=='STL_RIDGE' else build_ml('XGB')
                model.fit(sc.transform(Z),A[t]);hist=list(A);f=[]
                for h in range(H):
                    value=scalar(model.predict(sc.transform([[hist[-1],hist[-2],hist[-3]]])));hist.append(value);f.append(value)
            elif key=='STL_ARIMA':
                m,ws=stat_fit(lambda:SARIMAX(A,order=(1,1,0),enforce_stationarity=True).fit(disp=False,maxiter=150));f=m.forecast(H)
            elif key=='STL_ETS':
                m,ws=stat_fit(lambda:ETSModel(A,error='add',trend='add').fit(disp=False,maxiter=200));f=m.forecast(H)
            else:
                m,ws=stat_fit(lambda:ExponentialSmoothing(A,trend='add',initialization_method='estimated').fit(optimized=True,use_brute=False));f=m.forecast(H)
            future_season=np.resize(S[-12:],H);v=np.asarray(f)*future_season if mul else np.asarray(f)+future_season;params={'future_seasonal':future_season.tolist(),'seasonal_method':'classical' if key.startswith('CLASSICAL_') else 'STL robust'}
        else:raise ValueError('Univariate candidate not implemented: '+key)
        return list(map(float,v)),[{'horizon':'ALL','training_rows':len(Y),'features':['Y history'],'qualification':{'selection':'NONE','selected':[]},'warnings':ws,**params}]
    def predict(self,key,o,selection,final=False):
        if not final and (key,o,selection) in self.cache:return self.cache[key,o,selection]
        require(o>=24 and o+self.H-12<=o,'Unsupported origin/horizon')
        rec=BYKEY[key]
        require(rec['mode']!='DEFERRED','Deferred: '+rec['method'])
        if key=='PROPHET':raise ValueError('Deferred pending exact Prophet dependency approval')
        if key in ('LGB','CAT'):
            package=rec['optional_package'];require(version(package)==C['optional_packages'][package],'Optional package version mismatch')
        if selection=='NONE' and rec['uses_x'] and key not in NO_X_ALLOWED:raise ValueError('This candidate requires X')
        if key in DIRECT:v,d=self.fit_direct(o,key,selection,final)
        elif key in ('RIDGE_PROJECTED','RIDGE_REC'):v,d=self.fit_projected_ridge(o,key,selection,final)
        elif key=='RIDGE_FUTURE_X':v,d=self.fit_future_x(o,selection,final)
        elif key in ('ARDL','NARDL'):v,d=self.ardl_fit(o,key,selection,final)
        elif key in ('DLM','ECM','ARIMAX','SARIMAX','VAR','VARX','VECM','DFM'):v,d=self.econometric(o,key,selection,final)
        elif key in ('RIDGE_BLEND','ARIMA_RIDGE','ARIMA_XGB','ETS_RIDGE','SARIMA_ML','EQUAL','WEIGHTED','STACK','ETS_FUTURE_X'):
            pairs={
                'RIDGE_BLEND':[('RIDGE_ANNUAL',selection),('RIDGE_YOYLOG','NONE')],
                'ARIMA_RIDGE':[('ARIMA','NONE'),('RIDGE_ANNUAL',selection)],
                'ARIMA_XGB':[('ARIMA','NONE'),('XGB',selection)],
                'ETS_RIDGE':[('ETS','NONE'),('RIDGE_ANNUAL',selection)],
                'ETS_FUTURE_X':[('ETS','NONE'),('RIDGE_FUTURE_X',selection)],
                'SARIMA_ML':[('SARIMA','NONE'),('RF',selection)]
            }.get(key,[('SEASONAL','NONE'),('RIDGE_ANNUAL',selection),('ETS','NONE')])
            W=np.repeat(1/len(pairs),len(pairs));inner=[]
            if key in ('WEIGHTED','STACK'):
                preds=[];actual=[]
                for io in range(o-self.H-2,o-self.H+1):
                    mat=np.column_stack([self.predict(k,io,s)[0] for k,s in pairs]);preds.append(mat);actual.extend(self.y[io+1:io+1+self.H]);inner.append(ms(self.dates[io]))
                P=np.vstack(preds);a=np.array(actual)
                if key=='WEIGHTED':
                    err=np.abs(P-a[:,None]).sum(axis=0)/max(a.sum(),1.);w=1/np.maximum(err,1e-9)
                else:w=nnls(P/max(a.mean(),1),a/max(a.mean(),1))[0]
                require(w.sum()>0,'No valid inner ensemble weights');W=w/w.sum()
            components=[self.predict(k,o,s,final) for k,s in pairs];v=np.column_stack([p[0] for p in components])@W
            d=[{'horizon':'ALL','weights':W.tolist(),'inner_origins':inner,'components':[{'key':k,'selection':s,'details':p[1]} for (k,s),p in zip(pairs,components)]}]
        else:v,d=self.univariate(o,key)
        require(len(v)==self.H and np.isfinite(v).all(),'Invalid forecast vector')
        result=([max(0,float(x)) for x in v],d,[float(x) for x in v])
        if not final:self.cache[key,o,selection]=result
        return result

class IntegratedPilot(Pilot):
    """Fixed X sets selected at the first tuning origin. Earlier ensemble inner
    origins retain their original adaptive selection; no future anchor is used."""
    def __init__(self,*args,mapping,anchor_index,**kw):
        super().__init__(*args,**kw);self.mapping=mapping;self.anchor_index=anchor_index;self.stack=[]
    def predict(self,key,o,selection,final=False):
        self.stack.append((key,selection))
        try:return super().predict(key,o,selection,final)
        finally:self.stack.pop()
    def qualify(self,u,b,o,selection,limit,final=False,annual=True):
        key,sel=self.stack[-1]
        if selection=='NONE' or o<self.anchor_index:return super().qualify(u,b,o,selection,limit,final,annual)
        slot=key+'|'+sel+'|'+str(o-self.lag-int(max(u)) if key in DIRECT else 'ALL')
        require(slot in self.mapping,'Missing fixed X slot: '+slot)
        js=self.mapping[slot];known=o-self.lag
        require(len(js)<=limit,'Fixed X exceeds original dimension limit')
        require(len(u)>=12 and min(u)>=0 and max(u)<=known,'Invalid fixed X training anchors')
        seen=set()
        for j in js:
            hist=self.x[:known+1,j];v=self.x[u,j]
            require(norm(base_name(self.names[j]))!=norm(self.target),'Fixed X target leakage')
            require(np.isfinite(hist).all() and np.ptp(v)>0,'Fixed X missing or constant at origin')
            token=tuple(self.x[:int(max(u))+1,j].tolist());require(token not in seen,'Fixed X duplicate');seen.add(token)
        if final:
            _,qa=super().qualify(u,b,o,'PEARSON',limit,final=True,annual=annual,forced_selected=js)
            qa.update(selection='HISTORICALLY_QUALIFIED_FIXED_X',anchor_origin=ms(self.dates[self.anchor_index]))
            return js,qa
        return js,{'selection':'HISTORICALLY_QUALIFIED_FIXED_X','selected':[{'variable':self.names[j],'source_column':j+2,'theme':theme(self.names[j])} for j in js], 'anchor_origin':ms(self.dates[self.anchor_index]),'known_x_through':ms(self.dates[known]),'training_x_through':ms(self.dates[int(max(u))]),'qualification':[] if final else None}

def fixed_mapping(key,sel,details):
    result={}
    for d in details:
        if 'components' in d:
            for co in d['components']:result.update(fixed_mapping(co['key'],co['selection'],co['details']))
        elif sel!='NONE' and BYKEY[key]['uses_x']:
            result[key+'|'+sel+'|'+str(d.get('horizon','ALL'))]=[v['source_column']-2 for v in d.get('qualification',{}).get('selected',[])]
    return result

def minimum_fixed(slot):
    key=slot.split('|')[0]
    if key=='VARX':return 2
    return 0 if key in NO_X_ALLOWED else 1

def future_x_records(p,key,details,o,component='MAIN'):
    """Score only the X values actually forecast/used by the model, after prediction.
    Joint endogenous X forecasts are scored separately from exogenous projections."""
    records=[]
    def number(v):return float(v) if np.isfinite(v) else None
    for d in details:
        if 'components' in d:
            for co in d['components']:records.extend(future_x_records(p,co['key'],co['details'],o,co['key']))
            continue
        js=[v['source_column']-2 for v in d.get('qualification',{}).get('selected',[])]
        if not js:continue
        L=d.get('ARDL_X_delay_months',p.lag);known=o-p.lag
        projected=d.get('future_X',d.get('future_X_model_inputs'))
        # NARDL stores decomposed X model inputs; recover the original series projection.
        if key=='NARDL' and projected is not None:projected=p.projected(o,js,np.arange(o+1,o+1+p.H)-L)
        joint=d.get('joint_x_forecasts')
        if key in ('VAR','VARX','VECM','DFM'):require(joint is not None,'Missing joint X forecast evidence')
        if key in ('RIDGE_PROJECTED','RIDGE_REC','ARDL','NARDL','DLM','ECM','ARIMAX','SARIMAX','VARX','RIDGE_FUTURE_X'):require(projected is not None,'Missing model-specific X forecast evidence')
        for h in range(1,p.H+1):
            pos=o+h-L
            if pos<=known:continue
            for k,j in enumerate(js):
                if joint is not None and k<len(joint[h-1]):value=joint[h-1][k];method='JOINT'
                elif key in ('VAR','VECM','DFM'):continue
                elif projected is not None and (key!='VARX' or k==1):value=projected[h-1][k];method='EXOGENOUS'
                else:continue
                records.append(dict(component=component+'/'+key+'/'+method,x_model=(d.get('future_X_models') or [{} for _ in js])[k].get('method','EXISTING_MODEL_PROJECTION'),origin=ms(p.dates[o]),horizon=h,x_month=ms(p.dates[pos]),variable=p.names[j],actual=number(p.x[pos,j]),forecast=number(value),seasonal_naive=number(p.x[pos-12,j])))
    return records

def origins(n,H):
    # Retain at least the configured minimum tuning origins for longer forecasts.
    evaluation_n=min(C['evaluation_origins'],max(3,n-C['minimum_origin_index']-C['tuning_origins_min']-2*H))
    end=n-1-H;start=end-evaluation_n+1;tu_end=start-H
    tu_start=max(C['minimum_origin_index'],tu_end-C['tuning_origins_max']+1,12+H+C['predictor_availability_lag_months']+11)
    tune=list(range(tu_start,tu_end+1));ev=list(range(start,end+1))
    require(len(tune)>=C['tuning_origins_min'],'Insufficient history for nonoverlapping tuning/holdout')
    return tune,ev
def check_integrity():
    m=json.loads((ROOT/'Engine_Manifest.json').read_text())
    for name,v in m.items():require(sha(ROOT/name)==v['sha256'] and (ROOT/name).stat().st_size==v['bytes'],'Legacy integrity mismatch: '+name)
    m=json.loads((ROOT/'Expanded_Engine_Hashes.json').read_text())
    for name,v in m.items():require(sha(ROOT/name)==v['sha256'] and (ROOT/name).stat().st_size==v['bytes'],'Expanded integrity mismatch: '+name)
def optional_status(row):
    if row['key']=='PROPHET':return 'DEFERRED_DEPENDENCY_NOT_LOCKED'
    if row['mode']=='DEFERRED':return 'DEFERRED_NOT_IMPLEMENTED'
    if row['mode']=='OPTIONAL':
        try:return 'ELIGIBLE_TO_TEST' if version(row['optional_package'])==C['optional_packages'][row['optional_package']] else 'BLOCKED_OPTIONAL_VERSION'
        except Exception:return 'BLOCKED_OPTIONAL_PACKAGE'
    return 'ELIGIBLE_TO_TEST'
def spec_id(k,s):return BYKEY[k]['id']+'|'+k+'|'+s
def flatten_details(details,component=''):
    result=[]
    for d in details:
        if 'components' in d:
            for co in d['components']:result.extend(flatten_details(co['details'],component+'/'+co['key']))
        else:
            qa=d.get('qualification',{})
            for s in qa.get('selected',[]):result.append({'component':component or 'MAIN','horizon':d.get('horizon','ALL'),**s})
    return result
def run(a,out,journal):
    check_integrity()
    env={'python':platform.python_version(),'platform':platform.platform(),'packages':{k:version(k) for k in C['packages']},'threadpools':threadpool_info()}
    dump(out/'environment.json',env);require(env['python']==C['python'] and env['packages']==C['packages'],'Locked base runtime mismatch')
    source=Path(a.workbook).resolve();source_hash=sha(source)
    if a.expected_input_sha256:require(source_hash==a.expected_input_sha256,'Source workbook hash mismatch')
    target=a.target.strip()
    w=load_workbook(source,read_only=True,data_only=True)
    try:headers=load_rows(w,'Y-VARIABLE')[0][1:]
    finally:w.close()
    if not any(norm(v)==norm(target) for v in headers) and target.lower().endswith(' sales'):target=target[:-6].strip()
    selected=out/'selected_input.xlsx';auditpath=out/'selection_audit.json'
    if auditpath.exists():
        audit=checkpoint_read(auditpath);require(audit['source_sha256']==source_hash and sha(selected)==audit['selected_input_sha256'],'Staged workbook identity mismatch')
    else:
        require(not any(journal.records.glob('*.json')),'Staging audit missing after backtests started');audit=extract(source,target,selected);atomic(auditpath,audit)
    y,x,names,dates,info=read_input(selected);H=a.horizon;require(1<=H<=12,'Forecast horizon must be from 1 to 12 months')
    tune,ev=origins(len(y),H);info.update({'source_sha256':source_hash,'selected_input_sha256':sha(selected),'tuning_origins':[ms(dates[o]) for o in tune],'evaluation_origins':[ms(dates[o]) for o in ev],'predictor_availability_lag_months':C['predictor_availability_lag_months'],'vintage_status':'UNKNOWN; historical revised values may differ from real-time releases'})
    dump(out/'data_audit.json',info);p=Pilot(y,x,names,dates,target,H,C['predictor_availability_lag_months'],a.ardl_mode)
    ids=[r['id'] for r in CAT] if a.model.upper()=='ALL' else [q.strip().upper() for q in a.model.split(',')]
    require(len(ids)==len(set(ids)) and all(i in BYID for i in ids),'Unknown/duplicate model ID')
    candidates=[];catalog_status=[]
    for row in CAT:
        requested=row['id'] in ids;st=optional_status(row) if requested else 'NOT_REQUESTED'
        catalog_status.append({'id':row['id'],'key':row['key'],'name':row['name'],'status':st,'requested':requested})
        if not requested or st!='ELIGIBLE_TO_TEST':continue
        key=row['key']
        if not row['uses_x']:sels=['NONE']
        elif a.selection!='AUTO':sels=[a.selection]
        elif key in ('RIDGE_DIRECT','RIDGE_ANNUAL','RIDGE_YOYLOG','RIDGE_LOG','RIDGE_PROJECTED'):
            sels=['THEME','PEARSON','SPEARMAN','MUTUAL_INFO','LASSO','ELASTIC','LAG_CORR','FIXED15','ALL','NONE']
        elif key in NO_X_ALLOWED:sels=['THEME','PEARSON','NONE']
        else:sels=['THEME','PEARSON']
        candidates += [(key,s) for s in sels]
    dump(out/'catalog_status.json',catalog_status)
    if not PS.enabled():journal.set_plan({'candidates':[spec_id(k,s) for k,s in candidates],'tuning_origins':[ms(dates[o]) for o in tune],'evaluation_origins':[ms(dates[o]) for o in ev]})
    ledger=[];ranks=[];failures=[];fitlog=[];eligible=[];qualified_sets={};fixed_predictors={}
    def selected_predict(key,selection,o,final=False):
        cid=spec_id(key,selection)
        if cid not in qualified_sets:return p.predict(key,o,selection,final)
        item=qualified_sets[cid]
        if cid not in fixed_predictors:
            fixed_predictors[cid]=IntegratedPilot(y,x,names,dates,target,H,p.lag,a.ardl_mode,mapping=item['mapping'],anchor_index=item['anchor_index']);fixed_predictors[cid].future_x_cache=p.future_x_cache
        return fixed_predictors[cid].predict(key,o,selection,final)
    def assess(key,selection,window,oset):
        cases=[];failed=False;cid=spec_id(key,selection)
        for o in oset:
            def compute():
                try:
                    pred,details,pre=(p.predict(key,o,selection) if window in ('TUNING','SCREEN') else selected_predict(key,selection,o))
                    fit={'window':window,'candidate':cid,'origin':ms(dates[o]),'selected_variables':flatten_details(details),'details':details if window=='EVALUATION' else None}
                    rows=[{'window':window,'candidate':cid,'origin':ms(dates[o]),'target':ms(dates[o+h]),'horizon':h,'actual':float(y[o+h]),'forecast':v,'preclip_forecast':pre[h-1]} for h,v in enumerate(pred,1)]
                    return clean({'rows':rows,'fit':fit,'error':None})
                except Exception as e:return {'rows':[],'fit':None,'error':{'window':window,'candidate':cid,'origin':ms(dates[o]),'error':type(e).__name__+': '+str(e)}}
            rec=journal.get(window,cid,ms(dates[o]),compute)
            cases.extend(rec['rows'])
            if rec['fit'] is not None:fitlog.append(rec['fit'])
            if rec['error'] is not None:failed=True;failures.append(rec['error'])
        ledger.extend(cases);m=metrics(cases);ok=not failed and len(cases)==len(oset)*H and m['WAPE_pct'] is not None
        ranks.append({'window':window,'candidate':cid,'eligible':ok,**m})
        return m if ok else None
    full_candidates=candidates
    if PS.enabled():
        shortlist_file=out/'progressive_screen.json'
        if shortlist_file.is_file():
            prior=checkpoint_read(shortlist_file);by_id={spec_id(*z):z for z in full_candidates}
            candidates=[by_id[r['candidate']] for r in prior.get('candidates',[]) if r.get('shortlisted') and r.get('candidate') in by_id]
            require(bool(candidates),'Saved progressive shortlist is empty or incompatible')
            print(f'Resuming saved progressive shortlist: {len(candidates)} finalists',flush=True)
        else:
            candidates=PS.shortlist(candidates,tune,lambda z,oo:assess(*z,'SCREEN',oo),lambda z:spec_id(*z),lambda z:z[0],lambda z:BYKEY[z[0]]['uses_x'] and z[1]!='NONE',lambda z:z[0] in BENCH,out)
        journal.set_plan({'candidates':[spec_id(k,s) for k,s in candidates],'tuning_origins':[ms(dates[o]) for o in tune],'evaluation_origins':[ms(dates[o]) for o in ev]})
    for k,s in candidates:
        m=assess(k,s,'TUNING',tune)
        if m is not None:eligible.append((k,s,m))
        journal.progress('RUNNING')
    fit_index={(r['candidate'],r['origin']):r['selected_variables'] for r in fitlog if r['window']=='TUNING'}
    def anchor_for(spec,o):
        k,sel=spec;result={}
        for r in fit_index[(spec_id(k,sel),ms(dates[o]))]:
            key=k if r['component']=='MAIN' else r['component'].split('/')[-1]
            slot=key+'|'+sel+'|'+str(r['horizon']);result.setdefault(slot,[]).append(r['source_column']-2)
        return result
    def make_predict(spec,mapping,anchor):
        k,s=spec;fp=IntegratedPilot(y,x,names,dates,target,H,p.lag,a.ardl_mode,mapping=mapping,anchor_index=anchor);fp.future_x_cache=p.future_x_cache
        def predict(o,final):
            vals,details,pre=fp.predict(k,o,s,final);return vals,details,pre,future_x_records(fp,k,details,o)
        predict.y=y;return predict
    effective,qualified_sets=integrated_gate(eligible=[((k,s),m) for k,s,m in eligible],all_candidates=candidates,labels=lambda z:spec_id(*z),is_x=lambda z:BYKEY[z[0]]['uses_x'] and z[1]!='NONE',original_rows=ledger,tune=tune,dates=dates,ms=ms,H=H,names=names,theme=theme,anchor_for=anchor_for,minimum=minimum_fixed,make_predict=make_predict,journal=journal,out=out,metrics=metrics,matched=lambda z:(z[0],'NONE') if (z[0],'NONE') in candidates else None)
    eligible=[(k,s,m) for (k,s),m in effective]
    incumbent=None
    # Keep the required legacy benchmark; its own progressive shortlist now
    # limits full tuning to the strongest candidates too.
    compare=a.compare_legacy or a.model.upper()=='ALL'
    if compare:
        legacyout=out/'legacy_42_results'
        cmd=[sys.executable,str(ROOT/'Universal_Forecasting_Engine.py'),'--workbook',str(selected),'--horizon',str(H),'--out',str(legacyout),'--expected-input-sha256',sha(selected)]
        journal.check()
        cmd+=['--resume']
        if a.max_seconds:cmd+=['--max-seconds',str(max(.001,journal.remaining()))]
        if a.max_new_origins:cmd+=['--max-new-origins',str(max(1,a.max_new_origins-journal.new))]
        dump(out/'legacy_command.json',cmd);env2=os.environ.copy();env2.pop('GEMINI_API_KEY',None);env2.pop('GROQ_API_KEY',None)
        proc=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',errors='replace',env=env2)
        with (out/'legacy_console.log').open('a',encoding='utf-8') as log:log.write(proc.stdout+proc.stderr)
        if proc.returncode==75:raise Paused('Incumbent comparison paused; resume same run')
        require(proc.returncode==0,'Legacy engine comparison failed; see legacy_console.log')
        incumbent=json.loads((legacyout/'forecast.json').read_text());require(incumbent['data_audit']['tuning_origins']==info['tuning_origins'] and incumbent['data_audit']['evaluation_origins']==info['evaluation_origins'],'Legacy/expanded split mismatch')
    def save():
        csvout(out/'validation.csv',ledger,['window','candidate','origin','target','horizon','actual','forecast','preclip_forecast'])
        csvout(out/'candidate_metrics.csv',ranks,['window','candidate','eligible','cases','WAPE_pct','MAPE_pct','MAPE_cases','MAE_units','RMSE_units','bias_units'])
        csvout(out/'candidate_failures.csv',failures,['window','candidate','origin','error']);dump(out/'fit_audit.json',fitlog)
    save()
    require(eligible or (incumbent and a.model.upper()=='ALL'),'No requested candidate completed all tuning cases')
    # Lock the existing-model incumbent and new same-month challenger on tuning
    # before reading holdout outcomes. Reject a failed challenger without downgrading
    # a previously qualified existing historical-X model to legacy Y-only.
    new_keys={'RIDGE_FUTURE_X','ETS_FUTURE_X'};tol=C['tie_wape_percentage_points']
    def winner(pool):
        low=min((z[2]['WAPE_pct'] for z in pool),default=float('inf'))
        return next((z for z in pool if z[2]['WAPE_pct']<=low+tol),None)
    old_top=winner([z for z in eligible if z[0] not in new_keys]);future_top=winner([z for z in eligible if z[0] in new_keys])
    eval_by_candidate={}
    def evaluate(kk,ss):
        ci=spec_id(kk,ss)
        if ci not in eval_by_candidate:eval_by_candidate[ci]=assess(kk,ss,'EVALUATION',ev)
        return eval_by_candidate[ci]
    bmetrics={bk:evaluate(bk,'NONE') for bk in BENCH};bw=[m['WAPE_pct'] for m in bmetrics.values() if m is not None]
    old_eval=evaluate(old_top[0],old_top[1]) if old_top else None
    old_legacy_wins=bool(incumbent and a.model.upper()=='ALL' and (old_top is None or incumbent['tuning_metrics']['WAPE_pct']<=old_top[2]['WAPE_pct']+tol or old_eval is None))
    old_accepted=old_top is not None and old_eval is not None and not old_legacy_wins and len(bw)==3 and old_eval['WAPE_pct']<min(bw)-tol and (not incumbent or (old_eval['WAPE_pct']<incumbent['evaluation_metrics']['WAPE_pct']-tol and old_top[2]['WAPE_pct']<incumbent['tuning_metrics']['WAPE_pct']-tol))
    old_reference=(old_top[2],old_eval,spec_id(*old_top[:2])) if old_accepted or (not incumbent and old_eval is not None) else (incumbent['tuning_metrics'],incumbent['evaluation_metrics'],'LEGACY|'+incumbent['selected_candidate']) if incumbent else (None,None,None)
    selected_new=old_top;future_holdout_metrics=[];future_holdout_ok=True
    future_decision={'status':'NO_QUALIFIED_SAME_MONTH_CHALLENGER','candidate':None,'reference_candidate':old_reference[2]}
    if future_top:
        fk,fs,ft=future_top;fc=spec_id(fk,fs)
        future_decision.update(candidate=fc,tuning_WAPE_pct=ft['WAPE_pct'],status='REJECTED_TUNING_NOT_BETTER')
        # Only the predeclared tuning winner may challenge the existing reference.
        old_tuning=min([z for z in (old_top[2]['WAPE_pct'] if old_top else None,incumbent['tuning_metrics']['WAPE_pct'] if incumbent else None) if z is not None],default=float('inf'))
        if ft['WAPE_pct']<old_tuning-tol:
            fe=evaluate(fk,fs);future_decision['holdout_WAPE_pct']=fe['WAPE_pct'] if fe else None
            if fe:
                future_holdout=[]
                for o in ev:
                    _,dd,_=selected_predict(fk,fs,o);future_holdout.extend(future_x_records(p,fk,dd,o))
                future_holdout_metrics=projection_summary(future_holdout)
                future_holdout_ok=bool(future_holdout_metrics) and all(r['passed'] for r in future_holdout_metrics)
                future_decision['x_holdout_pass']=future_holdout_ok
                if not future_holdout_ok:future_decision['status']='REJECTED_X_HOLDOUT'
                elif len(bw)!=3 or fe['WAPE_pct']>=min(bw)-tol or (old_reference[1] and fe['WAPE_pct']>=old_reference[1]['WAPE_pct']-tol):future_decision['status']='REJECTED_Y_HOLDOUT'
                else:selected_new=future_top;future_decision['status']='PROMOTED_FUTURE_X'
            else:future_decision['status']='REJECTED_HOLDOUT_FAILED'
    if selected_new is not None:
        k,s,tuning=selected_new;cid=spec_id(k,s);eval_metrics=evaluate(k,s)
    else:k=s=cid=None;tuning=eval_metrics=None
    legacy_wins=bool(incumbent and a.model.upper()=='ALL' and (selected_new is None or incumbent['tuning_metrics']['WAPE_pct']<=tuning['WAPE_pct']+tol or eval_metrics is None))
    challenger_failed=selected_new is not None and eval_metrics is None
    save()
    if legacy_wins:
        chosen='LEGACY|'+incumbent['selected_candidate'];frows=incumbent['forecast'];details=incumbent['fit_details'];tm=incumbent['tuning_metrics'];em=incumbent['evaluation_metrics']
        gate='NO_UPGRADE_HOLDOUT_FAILED' if challenger_failed else 'INCUMBENT_RETAINED_BY_TUNING';new_vs_old=None
        # Normalize legacy variable names for the final Excel-friendly variable register.
        vars_rows=[{'component':'LEGACY','horizon':d.get('horizon','ALL'),'variable':n,'theme':theme(n),'source_column':names.index(n)+2 if n in names else None} for d in details for n in d.get('predictors',[])]
    else:
        require(eval_metrics is not None,'Tuning-selected candidate failed independent evaluation; no substitution')
        chosen=cid;tm=tuning;em=eval_metrics
        raw,details,pre=journal.get('FINAL',cid,ms(dates[-1]),lambda:clean(selected_predict(k,s,len(y)-1,True)))
        frows=[{'month':ms(dates[-1]+h),'horizon':h,'raw_units':raw[h-1],'preclip_units':pre[h-1],'baseline_units':rounded(raw[h-1])} for h in range(1,H+1)]
        vars_rows=flatten_details(details);new_vs_old=None
        if incumbent:
            iw=incumbent['evaluation_metrics']['WAPE_pct'];new_vs_old=(iw-em['WAPE_pct'])/iw*100 if iw>0 else None
        b=[v['WAPE_pct'] for v in bmetrics.values() if v is not None]
        lower_benchmark=len(b)==3 and em['WAPE_pct']<min(b)-C['tie_wape_percentage_points']
        lower_legacy=incumbent is None or (new_vs_old is not None and new_vs_old>C['minimum_holdout_relative_improvement_pct'] and tm['WAPE_pct']<incumbent['tuning_metrics']['WAPE_pct']-C['tie_wape_percentage_points'])
        gate='PASS_LOWER_HOLDOUT_ERROR_PILOT' if lower_benchmark and lower_legacy else 'NO_UPGRADE_HOLDOUT'
    approach_comparison=[]
    for ap in ('Y_ONLY','HISTORICAL_X','FORECASTED_X'):
        pool=[(spec_id(kk,ss),mm) for kk,ss,mm in eligible if approach(kk,ss,a.ardl_mode)==ap]
        if incumbent:
            ik=incumbent['selected_candidate'];iap='HISTORICAL_X' if incumbent.get('selected_fixed_x') else 'Y_ONLY'
            if iap==ap:pool.append(('LEGACY|'+ik,incumbent['tuning_metrics']))
        if not pool:approach_comparison.append({'approach':ap,'status':'NO_QUALIFIED_CANDIDATE','candidate':None,'tuning_WAPE_pct':None,'holdout_WAPE_pct':None});continue
        ac,am=min(pool,key=lambda z:(z[1]['WAPE_pct'],z[0]));ae=incumbent['evaluation_metrics'] if incumbent and ac=='LEGACY|'+incumbent['selected_candidate'] else eval_by_candidate.get(ac)
        approach_comparison.append({'approach':ap,'status':'QUALIFIED_TUNING','candidate':ac,'tuning_WAPE_pct':am['WAPE_pct'],'tuning_cases':am['cases'],'holdout_WAPE_pct':ae['WAPE_pct'] if ae else None,'holdout_cases':ae['cases'] if ae else None})
    result={'version':'3.7-future-x-pilot','approach_comparison':approach_comparison,'challenger_future_x_holdout_metrics':future_holdout_metrics,'challenger_future_x_holdout_pass':future_holdout_ok if future_holdout_metrics else None,'future_x_challenger_decision':future_decision,'status':'STATISTICAL_PILOT_ONLY','selected_candidate':chosen,'selection_basis':'Integrated fixed X gate and tuning WAPE only, predeclared order tie-break, legacy wins ties','x_gate_policy':'V35_COMMON_X_COUNT_TUNING_GATE','selected_fixed_x':incumbent.get('selected_fixed_x') if legacy_wins else qualified_sets.get(cid),'new_candidate_fixed_x':qualified_sets.get(cid),
        'tuning_metrics':tm,'evaluation_metrics':em,'evaluation_benchmarks':bmetrics,'legacy_selected_candidate':incumbent['selected_candidate'] if incumbent else None,
        'legacy_evaluation_metrics':incumbent['evaluation_metrics'] if incumbent else None,'new_candidate_tuning_winner':cid,'new_candidate_tuning_metrics':tuning,'new_candidate_holdout_metrics':eval_metrics,
        'holdout_relative_improvement_vs_legacy_pct':new_vs_old,'promotion_gate':gate,'forecast':frows,'total_baseline_units':sum(r['baseline_units'] for r in frows),
        'requested_designs':len(ids),'expanded_candidate_configurations_attempted':len(candidates),'expanded_configurations_screened':len(full_candidates),'search_policy':'V37_PROGRESSIVE_2' if PS.enabled() else 'V37_FULL_BOUNDED','expanded_eligible_configurations':len(eligible),'expanded_original_eligible_configurations':sum(r['eligible'] for r in ranks if r['window']=='TUNING'),'legacy_42_executed':compare,'fit_details':details,
        'production_approved':False,'industry_adjustment_applied':False,'data_audit':info,'ardl_mode':a.ardl_mode,
        'release_recommendation':'NO_PRODUCTION_RELEASE; candidate may proceed to review' if gate=='PASS_LOWER_HOLDOUT_ERROR_PILOT' else 'NO_UPGRADE; retain incumbent pilot, do not promote test forecast',
        'incumbent_forecast':incumbent['forecast'] if incumbent else None,'incumbent_fixed_x':incumbent.get('selected_fixed_x') if incumbent else None}
    if legacy_wins:
        with (out/'legacy_42_results'/'validation.csv').open() as f:
            er=[{**r,'actual':float(r['actual']),'forecast':float(r['forecast']),'horizon':int(r['horizon'])} for r in csv.DictReader(f) if r['window']=='EVALUATION' and r['candidate']==incumbent['selected_candidate']]
    else:er=[r for r in ledger if r['window']=='EVALUATION' and r['candidate']==cid]
    result['evaluation_by_horizon']={str(h):metrics([r for r in er if r['horizon']==h]) for h in range(1,H+1)}
    csvout(out/'selected_validation.csv',er,['window','candidate','origin','target','horizon','actual','forecast','preclip_forecast'])
    csvout(out/'selected_variables.csv',vars_rows,['component','horizon','variable','theme','source_column'])
    def qual_rows(dd,component='MAIN'):
        rows=[]
        for d in dd:
            if 'components' in d:
                for co in d['components']:rows.extend(qual_rows(co['details'],co['key']))
            else:
                for r in d.get('qualification',{}).get('qualification',[]) or []:
                    rows.append({'component':component,'horizon':d.get('horizon','ALL'),**r,'ADF_level_p':r.get('level',{}).get('ADF_p'),'KPSS_level_p':r.get('level',{}).get('KPSS_p'),'ADF_difference_p':r.get('first_difference',{}).get('ADF_p'),'KPSS_difference_p':r.get('first_difference',{}).get('KPSS_p')})
        return rows
    csvout(out/'x_qualification_final.csv',qual_rows(details),['component','horizon','source_column','variable','theme','status','reason','score','robust_outlier_count','classification','Pearson_abs','Spearman_abs','Mutual_information','ADF_level_p','KPSS_level_p','ADF_difference_p','KPSS_difference_p','Granger_lag1_p','Granger_status','VIF','VIF_status','Engle_Granger_p','Johansen_trace_rank0','Johansen_95pct_rank0','cointegration_status','midpoint_Chow_p','Chow_status'])
    csvout(out/'forecast.csv',frows,['month','horizon','raw_units','preclip_units','baseline_units'])
    require(sha(source)==source_hash,'Input workbook changed')
    dump(out/'forecast.json',result);dump(out/'status.json',{'status':'PASS_EXECUTION_PILOT','promotion_gate':gate,'production_approved':False})
    print(json.dumps(clean({'selected_candidate':chosen,'forecast':frows,'tuning_WAPE':tm['WAPE_pct'],'evaluation_WAPE':em['WAPE_pct'],'promotion_gate':gate,'output':str(out)}),indent=2))
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--target',required=True);parser.add_argument('--workbook',default='DATA FILE.xlsx');parser.add_argument('--out',required=True);parser.add_argument('--model',default='ALL',help='ALL or comma-separated M01..M75');parser.add_argument('--selection',default='THEME',choices=['AUTO',*C['selection_modes']]);parser.add_argument('--horizon',default=3,type=int);parser.add_argument('--ardl-mode',choices=['KNOWN_ONLY','PROJECTED'],default='KNOWN_ONLY');parser.add_argument('--compare-legacy',action='store_true');parser.add_argument('--expected-input-sha256')
    add_args(parser);a=parser.parse_args();out=Path(a.out).resolve();journal=Journal(a,out,ROOT,'expanded')
    try:
        atomic(out/'status.json',{'status':'RUNNING','production_approved':False})
        with threadpool_limits(limits=1):run(a,out,journal)
        journal.progress('PASS_EXECUTION_PILOT');return 0
    except Paused as e:
        journal.progress('PAUSED_RESUMABLE');atomic(out/'status.json',{'status':'PAUSED_RESUMABLE','forecast_available':False,'production_approved':False,'message':str(e)});print(str(e),flush=True);return 75
    except Exception as e:atomic(out/'status.json',{'status':'BLOCKED_OR_FAILED','error':type(e).__name__+': '+str(e),'production_approved':False});raise
if __name__=='__main__':sys.exit(main())
