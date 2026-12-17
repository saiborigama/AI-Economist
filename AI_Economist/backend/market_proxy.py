"""Conservative, reproducible market-proxy scenario; not an estimated causal coefficient."""
import datetime as dt, hashlib, re, math
from pathlib import Path
from decimal import Decimal
from industry_scenario import infer_sector
SECTOR={'ACTIVA':'TWO WHEELERS','PASSION':'TWO WHEELERS','TWO WHEELERS':'TWO WHEELERS','SWIFT':'PASSENGER VEHICLES','PASSENGER VEHICLES':'PASSENGER VEHICLES','TRACTORS':'TRACTORS','CONSTRUCTION EQUIPMENT':'CONSTRUCTION EQUIPMENT'}
PAT={'TWO WHEELERS':r'two[ -]wheeler(?:s)?','PASSENGER VEHICLES':r'passenger[ -]vehicles?','TRACTORS':r'tractors?','CONSTRUCTION EQUIPMENT':r'wheeled construction[ -]equipment'}
NUM=r'([\d,]+)'
def number(v):return int(v.replace(',',''))
def facts(target,category,text,date,source_links,as_of):
    """Extract exact comparable volumes from the reported release, never forecast effects from text."""
    sector=SECTOR.get(target) or infer_sector(target)
    if not sector:return None
    t=text.replace('–','-').replace('—','-')
    if category!=sector or not date or date>as_of or not any('fada.in/' in s.lower() for s in source_links):return None
    # Match the specifically documented festive release, including period and comparison year.
    if not re.search(r'\bFADA\b',t,re.I) or not re.search(r'\b11 October\s*(?:-|to)\s*21 November\b',t,re.I) or not re.search(r'\b23 November\b',t,re.I):return None
    y=int(date[:4]);m=f'{y}-11';release=f'{y}-11-23'
    if date<release or release>as_of or not re.search(r'\b'+str(y)+r'\b',t):return None
    sector_pat=PAT[sector]
    # Exact units, not rounded lakh counts; use only the body and nearby comparison clause.
    for match in re.finditer(r'(?<![\d,.])'+NUM+r'\s+'+sector_pat+r'\s+(?:retail\s+)?registrations\b',t,re.I):
        # Exclude electric-only metrics for total segment.
        if re.search(r'electric\s*$',t[max(0,match.start()-15):match.start()],re.I):continue
        cur=number(match.group(1));tail=t[match.end():match.end()+250]
        previous=re.search(r'\b(?:from|against|compared with)\s+'+NUM+r'\s+in\s+(?:the\s+)?[^.;]{0,65}?\b'+str(y-1)+r'\b',tail,re.I)
        if not previous:continue
        prev=number(previous.group(1));
        if min(cur,prev)<=0:continue
        growth=100*(cur/prev-1);kind='segment festive retail registrations';ev=None
        if sector=='TWO WHEELERS' and target!='TWO WHEELERS':
            # For conventional model series, derive the non-electric comparison rather than all 2W.
            e=re.search(r'Electric two[ -]wheelers (?:increased|rose)\s+(\d+(?:\.\d+)?)%\s+to\s+'+NUM+r'\s+registrations',t,re.I)
            if not e:continue
            ecur=number(e.group(2));erate=float(e.group(1));eprior=ecur/(1+erate/100)
            if not 0<ecur<cur or not 0<eprior<prev:continue
            growth=100*((cur-ecur)/(prev-eprior)-1);kind='non-electric two-wheeler festive retail registrations';ev={'current':ecur,'prior_estimated':eprior,'growth_pct':erate}
        return {'metric':kind,'current_total':cur,'prior_total':prev,'growth_pct':growth,'electric':ev,'market_month':m,'release_date':release,'window':f'11 October to 21 November {y}'}
    return None

def scenario(record,data,as_of,workbook):
    if not record:return None
    r=data['report'];req=r['request'];target=req['category'];f=r['forecast'];p=record['proxy'];anchor=f[0]['month']
    if p['market_month']!=anchor or as_of[:7]<anchor or req['history_end']>=anchor:return None
    if any(f[i]['month']!=f'{(int(anchor[:4])*12+int(anchor[5:])-1+i)//12:04d}-{(int(anchor[:4])*12+int(anchor[5:])-1+i)%12+1:02d}' for i in range(len(f))):return None
    if not workbook.is_file() or hashlib.sha256(workbook.read_bytes()).hexdigest()!=req.get('workbook_sha256'):return None
    from openpyxl import load_workbook
    w=load_workbook(workbook,read_only=True,data_only=True);prior=None
    try:
        rows=w['Y-VARIABLE'].values;headers=next(rows);idx=[i for i,v in enumerate(headers) if str(v).strip()==target]
        if len(idx)!=1:return None
        prevmonth=f'{int(anchor[:4])-1:04d}-{anchor[5:]}'
        for row in rows:
            if isinstance(row[0],dt.datetime) and row[0].strftime('%Y-%m')==prevmonth:prior=row[idx[0]];break
    finally:w.close()
    if not isinstance(prior,(int,float)) or not math.isfinite(prior) or prior<=0 or f[0]['baseline_units']<=0:return None
    expected=prior*(1+p['growth_pct']/100);gap=100*(expected/f[0]['baseline_units']-1)
    # Previously used transfer/persistence hypothesis, within current per-driver 2 pp limit.
    effects={};decay=[1,.5,.25]
    for i,v in enumerate(f):effects[v['month']]=sorted(max(-2.,min(2.,gap*w*decay[i])) for w in (0,.2,.4))
    direction='POSITIVE' if gap>0 else 'NEGATIVE' if gap<0 else 'NEUTRAL'
    quote=record['evidence_text'].split('\nSources')[0].strip()
    assumption='Assume 20% of the difference between the market-implied level and the statistical estimate transfers to the first month, with half and one-quarter persistence thereafter; individual revisions limited to two percentage points. The range uses zero to 40% transfer. These are illustrative assumptions, not fitted elasticities.'
    limitation='Festive retail is a multi-week registration measure, not monthly model sales. Calendar alignment and geography/measurement definitions may differ.'
    if target=='CONSTRUCTION EQUIPMENT':limitation+=' Covers registered wheeled equipment, not the entire equipment market.'
    if target=='TRACTORS':limitation+=' Telangana registrations are unavailable in the reported series.'
    if target=='SWIFT':limitation+=' Overall passenger-vehicle registrations are not Swift-specific.'
    reason=f"Reported {p['metric']} changed {p['growth_pct']:+.2f}% year on year. The first-month sales level implied by applying that market growth to the prior-year target sales is {expected:,.0f} units, versus the statistical estimate of {f[0]['baseline_units']:,}. This suggests a {direction.lower()} scenario, rather than a measured change in target demand. {limitation}"
    return {'id':record['id'],'retrieval_rank':record['rank'],'category':record['category'],'report_date':record['report_date_candidate'],'title':record['title'],'source_links':record['source_links'],'quote':quote,'relevance':'SECTOR','driver':'DEMAND','scope':'NATIONAL','direction':direction,'overlap':'POSSIBLE','reason':reason,'assumption':assumption,'event_key':'fada_festive_proxy_'+anchor,'observation_date':p['release_date'],'date_supported':True,'eligible':True,'effects':effects,'scenario_only':True,'proxy_details':dict(p,prior_target_sales=prior,market_implied_units=expected,proxy_gap_pct=gap,limitation=limitation)}
