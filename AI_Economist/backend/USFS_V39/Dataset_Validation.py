"""Validate mutable input workbooks independently of immutable engine files."""
import hashlib, math, re, json, zipfile
from datetime import date, datetime
from pathlib import Path
from openpyxl import load_workbook

ROOT=Path(__file__).resolve().parent

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def norm(v): return str(v).strip().casefold() if v is not None else ''
def slug(v): return re.sub(r'[^A-Za-z0-9]+','_',v)
def month(v):
    if isinstance(v,(date,datetime)): return v.year*12+v.month-1
    for fmt in ('%Y-%m','%Y-%m-%d','%b-%y','%b-%Y'):
        try:
            d=datetime.strptime(str(v).strip(),fmt);return d.year*12+d.month-1
        except ValueError: pass
    raise ValueError('Invalid monthly date: '+repr(v))

def _read(path,full=True):
    path=Path(path)
    if path.stat().st_size>20*1024*1024: raise ValueError('Workbook exceeds 20 MB.')
    with zipfile.ZipFile(path) as z:
        if len(z.infolist())>3000 or sum(i.file_size for i in z.infolist())>150*1024*1024 or any('vbaproject' in i.filename.lower() for i in z.infolist()): raise ValueError('Unsupported workbook size or macro content.')
    w=load_workbook(path,read_only=True,data_only=True,keep_links=False)
    try:
        result={}; cells=0
        for name in ('Y-VARIABLE','X-VARIABLES'):
            if name not in w.sheetnames:raise ValueError('Missing worksheet '+name)
            ws=w[name];ws.reset_dimensions();it=iter(ws.values);head=list(next(it,()))
            while head and head[-1] is None:head.pop()
            if len(head)<2 or len(head)>300:raise ValueError(name+': expected date column and 1–299 data columns')
            headers=[str(v).strip() if isinstance(v,str) else '' for v in head[1:]]
            if not all(headers):raise ValueError(name+': blank or non-text data header')
            if name=='Y-VARIABLE':
                keys=[slug(v).casefold() for v in headers]
                if len(set(map(norm,headers)))!=len(headers) or len(set(keys))!=len(keys):raise ValueError('Duplicate or conflicting sales target names')
                for v,k in zip(headers,keys):
                    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._+()&-]{0,99}',v) or v.endswith('.') or re.fullmatch(r'(?:con|prn|aux|nul|com[1-9]|lpt[1-9])',k):raise ValueError('Unsupported sales target name: '+v)
            if name=='X-VARIABLES':
                canonical=[f'{v} [col {j+2}]' if headers.count(v)>1 else v for j,v in enumerate(headers)]
                if len(set(canonical))!=len(canonical):raise ValueError('Ambiguous economic indicator names after column disambiguation')
            if not full:result[name]=(headers,{});continue
            rows={}
            for row in it:
                cells+=max(len(row),len(head))
                if cells>500000:raise ValueError('Workbook exceeds 500,000 cells')
                if not any(v is not None for v in row):continue
                if any(v is not None for v in row[len(head):]):raise ValueError(name+': data beyond header columns')
                m=month(row[0]);
                if m in rows:raise ValueError(name+': duplicate monthly date')
                rows[m]=list(row[1:len(head)])+[None]*max(0,len(head)-len(row))
            if not rows:raise ValueError(name+': no dated records')
            result[name]=(headers,rows)
        return result
    finally:w.close()

def targets(path):return _read(path,False)['Y-VARIABLE'][0]

def minimum_history(horizon):
    c=json.loads((ROOT/'Expanded_Config.json').read_text()); H=horizon
    if not 1<=H<=12:raise ValueError('Forecast horizon must be 1–12 months')
    for n in range(1,501):
        ev=min(c['evaluation_origins'],max(3,n-c['minimum_origin_index']-c['tuning_origins_min']-2*H))
        end=n-1-H; start=end-ev+1; te=start-H
        ts=max(c['minimum_origin_index'],te-c['tuning_origins_max']+1,12+H+c['predictor_availability_lag_months']+11)
        if te-ts+1>=c['tuning_origins_min']:return n
    raise ValueError('Invalid history configuration')

def validate(path,target=None,horizon=3):
    data=_read(path); names,rows=data['Y-VARIABLE']; xn,xrows=data['X-VARIABLES']; result={'targets':names,'economic_indicators':len(xn)}
    if target is None:return result
    matches=[i for i,v in enumerate(names) if norm(v)==norm(target)]
    if len(matches)!=1:raise ValueError('Target not found: '+target)
    i=matches[0]; obs={m:r[i] for m,r in rows.items() if r[i] is not None}
    if any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) or v<0 or v!=int(v) for v in obs.values()):raise ValueError(target+': sales must be nonnegative whole numbers; use values or recalculated Excel formulas.')
    if not obs:raise ValueError(target+': no historical sales values.')
    dates=sorted(obs)
    if dates!=list(range(dates[0],dates[-1]+1)):raise ValueError(target+': missing months or blank sales within history. Leading/trailing blanks are allowed.')
    need=minimum_history(horizon)
    if len(dates)<need:raise ValueError(f'{target}: {len(dates)} months available; at least {need} consecutive months needed for the {horizon}-month tuning/holdout design.')
    if sum(obs.values())<=0:raise ValueError(target+': all historical sales are zero; WAPE qualification is undefined.')
    def valid_x(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
    missing=[sum(not valid_x(xrows.get(m,[None]*len(xn))[j]) for m in dates) for j in range(len(xn))]
    result.update(economic_indicators_with_missing_history=sum(v>0 for v in missing),missing_or_invalid_x_cells=sum(missing),economic_indicator_policy='Missing/non-numeric X observations are not imputed by validation; the existing statistical qualification gates decide eligibility.',target=names[i],observations=len(dates),minimum_history=need,history_start=f'{dates[0]//12:04d}-{dates[0]%12+1:02d}',history_end=f'{dates[-1]//12:04d}-{dates[-1]%12+1:02d}')
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workbook',default=str(ROOT/'DATA FILE.xlsx'))
    p.add_argument('--target');p.add_argument('--horizon',type=int,default=3)
    a=p.parse_args()
    try:
        before=sha(a.workbook);audit=validate(a.workbook,a.target,a.horizon)
        if sha(a.workbook)!=before:raise ValueError('Workbook changed while validating; save and retry.')
        print(json.dumps({'status':'PASS_DATASET_VALIDATION','workbook_sha256':before,**audit},indent=2))
    except Exception as e:
        print(json.dumps({'status':'BLOCKED_DATASET_VALIDATION','error':str(e)},indent=2));raise SystemExit(1)
