"""V3.7 small, deterministic X-only forecasting contest; input is a known prefix.
Each historical cutoff uses only earlier X observations. No Y or later X is read.
"""
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

METHODS=('SEASONAL_NAIVE','LAST_VALUE','SEASONAL_RECENT_CHANGE','DRIFT','HOLT_DAMPED_FIXED','RIDGE_AR_1_12')

def path(a,steps,method):
    a=np.asarray(a,dtype=float); n=len(a)
    if n<18 or not np.isfinite(a).all() or not 1<=steps<=12:raise ValueError('Invalid X prefix or horizon')
    if method=='SEASONAL_NAIVE':v=a[n-12:n-12+steps]
    elif method=='LAST_VALUE':v=np.repeat(a[-1],steps)
    elif method=='SEASONAL_RECENT_CHANGE':v=a[n-12:n-12+steps]+np.median(a[-6:]-a[-18:-12])
    elif method=='DRIFT':v=a[-1]+np.arange(1,steps+1)*(a[-1]-a[0])/(n-1)
    elif method=='HOLT_DAMPED_FIXED':
        level=a[0];trend=a[1]-a[0];alpha,beta,phi=.3,.1,.9
        for x in a[1:]:
            old=level;level=alpha*x+(1-alpha)*(level+phi*trend);trend=beta*(level-old)+(1-beta)*phi*trend
        v=level+trend*np.cumsum(phi**np.arange(1,steps+1))
    elif method=='RIDGE_AR_1_12':
        idx=np.arange(12,n);A=np.column_stack([a[idx-1],a[idx-12]]);sc=StandardScaler().fit(A);m=Ridge(alpha=10,solver='svd').fit(sc.transform(A),a[idx]);hist=list(a);v=[]
        for _ in range(steps):
            z=float(m.predict(sc.transform([[hist[-1],hist[-12]]]))[0]);hist.append(z);v.append(z)
    else:raise ValueError('Unknown X model')
    v=np.asarray(v,dtype=float)
    if not np.isfinite(v).all() or len(v)!=steps:raise ValueError('Invalid X projection')
    return v

def choose(a,steps):
    a=np.asarray(a,dtype=float);n=len(a)
    # Up to six recent rolling X origins; all realized targets <= the supplied cutoff.
    ends=list(range(max(18,n-steps-5),n-steps+1))
    if len(ends)<3:raise ValueError('Insufficient inner X validation origins')
    scores=[]
    for method in METHODS:
        try:
            err=[abs(p-v) for end in ends for p,v in zip(path(a[:end],steps,method),a[end:end+steps])]
            scores.append((float(np.mean(err)),METHODS.index(method),method))
        except (ValueError,ArithmeticError,np.linalg.LinAlgError):continue
    if not scores:raise ValueError('No valid X model')
    score,_,method=min(scores)
    return path(a,steps,method),{'method':method,'inner_MAE':score,'inner_cases':len(ends)*steps,'seasonal_naive_inner_MAE':next(s for s,_,m in scores if m=='SEASONAL_NAIVE'),'candidate_MAE':{m:s for s,_,m in scores},'known_observations':n,'first_inner_training_length':ends[0],'last_inner_training_length':ends[-1]}

FUTURE_KEYS={'RIDGE_FUTURE_X','ETS_FUTURE_X','RIDGE_PROJECTED','RIDGE_REC','DLM','ECM','ARIMAX','SARIMAX','VAR','VARX','VECM','DFM'}
def approach(key,selection,ardl_mode='KNOWN_ONLY'):
    if selection=='NONE':return 'Y_ONLY'
    if key in FUTURE_KEYS or (key in ('ARDL','NARDL') and ardl_mode=='PROJECTED'):return 'FORECASTED_X'
    return 'HISTORICAL_X'
