"""Gemini logical assessment; no numeric data transmission and no new dependencies."""
import csv, hashlib, json, os, re, urllib.request, urllib.error, time, socket
from pathlib import Path
from Checkpoint_Run import atomic
ROOT=Path(__file__).resolve().parent
RULES=json.loads((ROOT/'Economic_Rules.json').read_text())
PROMPT=(ROOT/'Economic_Agent_Prompt.txt').read_text(encoding='utf-8')
FIELDS={'column_id','relevance','driver','mechanism','direction','lag_months','caveat'}
RELEVANCE={'HIGH','MEDIUM','LOW','UNKNOWN'}
DIRECTIONS={'POSITIVE','NEGATIVE','CONDITIONAL','UNKNOWN'}
def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def csvrows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def metadata(workbook,target):
    from openpyxl import load_workbook
    wb=load_workbook(workbook,read_only=True,data_only=True)
    try:heads=[str(v).strip() if v is not None else '' for v in next(wb['X-VARIABLES'].values)[1:]]
    finally:wb.close()
    while heads and not heads[-1]:heads.pop()
    if not all(heads):raise ValueError('Blank X header')
    dictionary={int(r['column']):r for r in csvrows(ROOT/'metadata/Data_Dictionary.csv') if r['sheet']=='X-VARIABLES'}
    target_row=next((r for r in csvrows(ROOT/'metadata/Target_Definitions.csv') if r['target']==target),{'target':target,'metadata_status':'UNCONFIRMED'})
    items=[]
    for j,name in enumerate(heads,2):
        row=dictionary.get(j,{})
        if row.get('original_name')!=name:
            matches=[r for r in dictionary.values() if r.get('original_name')==name]
            row=matches[0] if len(matches)==1 and heads.count(name)==1 else {}
        items.append({'column_id':j,'name':name,**{k:row.get(k,'UNKNOWN') for k in ('definition','unit','frequency','source','geography','publication_lag','economic_theme','metadata_status')}})
    return {'target':target_row,'variables':items}
def validate(obj,items):
    if not isinstance(obj,dict) or set(obj)!={'assessments'} or not isinstance(obj['assessments'],list):raise ValueError('Invalid response root')
    ids={r['column_id'] for r in items};seen=set();out=[]
    for r in obj['assessments']:
        if not isinstance(r,dict) or set(r)!=FIELDS:raise ValueError('Invalid assessment fields')
        j=r['column_id'];lag=r['lag_months']
        if type(j) is not int or j not in ids or j in seen:raise ValueError('Missing, unknown or duplicated column ID')
        if r['relevance'] not in RELEVANCE or r['direction'] not in DIRECTIONS:raise ValueError('Invalid relevance or direction')
        if lag is not None and (type(lag) is not int or not 0<=lag<=12):raise ValueError('Invalid lag')
        for k in ('driver','mechanism','caveat'):
            if not isinstance(r[k],str) or not r[k].strip() or len(r[k])>1000:raise ValueError('Invalid explanation')
        seen.add(j);out.append(r)
    if seen!=ids:raise ValueError('Incomplete assessments')
    return sorted(out,key=lambda r:r['column_id'])
def schema():
    properties={'column_id':{'type':'integer'},'relevance':{'type':'string','enum':sorted(RELEVANCE)},'driver':{'type':'string'},'mechanism':{'type':'string'},'direction':{'type':'string','enum':sorted(DIRECTIONS)},'lag_months':{'anyOf':[{'type':'integer'},{'type':'null'}]},'caveat':{'type':'string'}}
    return {'type':'object','properties':{'assessments':{'type':'array','items':{'type':'object','properties':properties,'required':sorted(FIELDS),'additionalProperties':False}}},'required':['assessments'],'additionalProperties':False}
def request(target,items,key,model=None):
    payload={'systemInstruction':{'parts':[{'text':PROMPT}]},'contents':[{'role':'user','parts':[{'text':json.dumps({'target':target,'variables':items},ensure_ascii=False)}]}], 'generationConfig':{'maxOutputTokens':8192,'responseMimeType':'application/json','responseJsonSchema':schema()}}
    model=model or RULES['model']
    if model not in [RULES['model'],*RULES['fallback_models']]:raise ValueError('Unsupported model')
    endpoint='https://generativelanguage.googleapis.com/v1beta/models/'+model+':generateContent'
    req=urllib.request.Request(endpoint,data=json.dumps(payload).encode(),headers={'x-goog-api-key':key,'Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(req,timeout=RULES['timeout_seconds']) as res:result=json.load(res)
    candidates=result.get('candidates',[])
    if len(candidates)!=1 or candidates[0].get('finishReason')!='STOP':raise ValueError('API response incomplete or blocked')
    parts=candidates[0]['content']['parts']
    text=''.join(p['text'] for p in parts if 'text' in p and not p.get('thought',False))
    return json.loads(text)

def error_type(exc):
    return f'HTTP {exc.code}' if isinstance(exc,urllib.error.HTTPError) else type(exc).__name__

def retry_batch(target,items,key,request_fn=request,sleep_fn=time.sleep):
    models=[RULES['model'],*RULES['fallback_models']]
    for model in models:
        for attempt in range(len(RULES['retry_delays_seconds'])+1):
            try:
                rows=validate(request_fn(target,items,key,model),items)
                return rows,model
            except Exception as exc:
                reason=error_type(exc)
                print(f'Gemini {model} attempt {attempt+1}: {reason}',flush=True)
                code=exc.code if isinstance(exc,urllib.error.HTTPError) else None
                transient=code in (408,500,502,503,504) or isinstance(exc,(TimeoutError, socket.timeout, urllib.error.URLError)) and code is None
                invalid=isinstance(exc,(ValueError,KeyError,TypeError))
                # Authentication, malformed requests and forbidden access: no retry storm.
                if code in (400,401,403):raise
                if transient and attempt<len(RULES['retry_delays_seconds']):
                    sleep_fn(RULES['retry_delays_seconds'][attempt]);continue
                if invalid and attempt==0:
                    sleep_fn(RULES['retry_delays_seconds'][0]);continue
                # Quota and unavailable model: try the configured alternative once instead of repeated requests.
                if model!=models[-1] and (transient or invalid or code in (404,429)):
                    print('Trying configured alternate Gemini model.',flush=True);break
                raise

def assess(workbook,target,root,refresh=False,offline=False,request_fn=request,cached_only=False,sleep_fn=time.sleep):
    data=metadata(workbook,target);fp=fingerprint({'input':data,'rules':RULES,'prompt':PROMPT,'schema':schema()});items=data['variables'];path=Path(root)/'Economic_Assessments'/(re.sub(r'[^A-Za-z0-9]+','_',target)+'.json');pending=path.with_suffix('.pending.json')
    def unavailable(status,**kw):return {'status':status,'target':target,'fingerprint':fp,'assessments':[],**kw}
    if offline:return unavailable('DISABLED')
    if not refresh and path.is_file():
        try:
            old=json.loads(path.read_text(encoding='utf-8'))
            if old['fingerprint']==fp and old['target']==target:
                rows=validate({'assessments':old['assessments']},items)
                if old['assessment_sha256']!=fingerprint(rows):raise ValueError('Cache digest mismatch')
                return {**old,'status':'CACHED'}
        except (ValueError,KeyError,TypeError,OSError):pass
    if cached_only:return unavailable('UNAVAILABLE_NO_COMPLETE_CACHE')
    key=os.environ.get('GEMINI_API_KEY')
    if not key:return unavailable('UNAVAILABLE_NO_KEY')
    n=RULES['batch_size'];batches=[items[i:i+n] for i in range(0,len(items),n)];saved={}
    if pending.is_file():
        try:
            old=json.loads(pending.read_text(encoding='utf-8'))
            if old['fingerprint']==fp and old['target']==target:
                for k,v in old['batches'].items():
                    i=int(k)
                    if str(i)!=k or not 0<=i<len(batches):raise ValueError('Invalid batch ID')
                    rows=validate({'assessments':v['rows']},batches[i]);model=v['model']
                    if model not in [RULES['model'],*RULES['fallback_models']] or fingerprint(rows)!=v['sha256']:raise ValueError('Invalid batch record')
                    saved[k]=v
        except (ValueError,KeyError,TypeError,OSError):saved={}
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        for i,batch in enumerate(batches):
            k=str(i)
            if k in saved:
                print(f'Economic logic assessment: batch {i+1}/{len(batches)} reused',flush=True);continue
            print(f'Economic logic assessment: columns {i*n+1}-{min((i+1)*n,len(items))} of {len(items)}',flush=True)
            rows,model=retry_batch(data['target'],batch,key,request_fn,sleep_fn)
            saved[k]={'rows':rows,'model':model,'sha256':fingerprint(rows)}
            atomic(pending,{'target':target,'fingerprint':fp,'batches':saved})
        rows=validate({'assessments':[r for i in range(len(batches)) for r in saved[str(i)]['rows']]},items)
        models=[saved[str(i)]['model'] for i in range(len(batches))]
        result={'status':'LIVE','target':target,'provider':RULES['provider'],'model':models[0] if len(set(models))==1 else 'MIXED','batch_models':models,'fingerprint':fp,'assessment_sha256':fingerprint(rows),'metadata':data,'assessments':rows,'review_status':'UNREVIEWED_ECONOMIC_HYPOTHESES'}
        atomic(path,result);pending.unlink(missing_ok=True);return result
    except Exception as exc:
        reason=error_type(exc);print(f'Economic logic unavailable: {reason}; {len(saved)}/{len(batches)} batches preserved',flush=True)
        return unavailable('UNAVAILABLE_API_OR_VALIDATION_ERROR',error_type=reason,batches_saved=len(saved),batches_total=len(batches))
