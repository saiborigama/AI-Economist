"""Conservative public market scenarios and explicit comparable reported observations."""
from datetime import date
import calendar,re,math
from source_names import source_name,safe_url
SECTORS={
 'TWO WHEELERS':r'\b(?:two[ -]wheelers?|motorcycles?|motorbikes?|scooters?)\b',
 'PASSENGER VEHICLES':r'\b(?:passenger vehicles?|passenger cars?|SUVs?)\b',
 'TRACTORS':r'\btractors?\b',
 'CONSTRUCTION EQUIPMENT':r'\b(?:construction equipment|excavators?|backhoe loaders?)\b',
}
# Explicit names, not a default classification for unfamiliar models.
KNOWN={'activa':'TWO WHEELERS','passion':'TWO WHEELERS','shine 125':'TWO WHEELERS','honda shine 125':'TWO WHEELERS','shine':'TWO WHEELERS','splendor':'TWO WHEELERS','splendor plus':'TWO WHEELERS','swift':'PASSENGER VEHICLES','two wheelers':'TWO WHEELERS','passenger vehicles':'PASSENGER VEHICLES','tractors':'TRACTORS','construction equipment':'CONSTRUCTION EQUIPMENT'}
def norm(s):return ' '.join(re.sub(r'[^a-z0-9]+',' ',str(s).lower()).split())
def target_in(t,target):return bool(re.search(r'(?<![a-z0-9])'+re.escape(norm(target))+r'(?![a-z0-9])',norm(t))) if norm(target) else False
def infer_sector(target,rows=()):
    k=norm(target)
    if k in KNOWN:return KNOWN[k]
    # Only direct grounded claims that name the target and one unambiguous segment.
    matches=set()
    for r in rows:
        q=r.get('quote','')
        if r.get('relevance')=='DIRECT' and target_in(q,target) and r.get('source_links'):
            for s,p in SECTORS.items():
                if re.search(p,q,re.I):matches.add(s)
    return next(iter(matches)) if len(matches)==1 else None
def month_in(text,month):
    y,m=map(int,month.split('-'))
    return month in text or bool(re.search(r'\b(?:'+calendar.month_name[m]+'|'+calendar.month_abbr[m]+r')\.?\s+[, ]*'+str(y)+r'\b',text,re.I))
def geography(text):
    t=norm(text)
    return 'India' if re.search(r'\b(india|indian|pan india|nationwide india)\b',t) else None
def measure(text):
    t=norm(text)
    found=set()
    if re.search(r'\b(retail|retails)\b',t):found.add('retail')
    if re.search(r'\b(registration|registrations|registered)\b',t):found.add('registrations')
    if re.search(r'\b(wholesale|wholesales|dispatch|dispatches|dispatched)\b',t):found.add('wholesale')
    if found=={'retail','registrations'}:return 'registrations'
    return next(iter(found)) if len(found)==1 else None
def dataset_measure(s):
    if not s or 'unknown' in norm(s) or 'unconfirmed' in norm(s):return None
    return measure(s)
def observed_sales(data,rows,as_of):
    """Reported closed-month exact target volume; comparability required before using in any outlook."""
    r=data['report'];req=r['request'];target=req['category'];out=[]
    for f in r['forecast']:
        m=f['month']
        if m>=as_of[:7]:continue
        found=[]
        for a in rows:
            q=a.get('quote','')
            if a.get('relevance')!='DIRECT' or not target_in(q,target) or not month_in(q,m) or not geography(q) or not measure(q):continue
            # Require a single explicit units count adjacent to sales/dispatch/registration language.
            vals=re.findall(r'(?<![\d.,])([1-9]\d{0,2}(?:,\d{2,3})+|[1-9]\d{2,})(?![\d.,])\s+(?:units|vehicles|motorcycles|registrations)\b',q,re.I)
            if len(vals)!=1 or not a.get('source_links') or not a.get('date_supported'):continue
            v=int(vals[0].replace(',',''))
            if not 0<v<100_000_000:continue
            refs=[{'name':source_name(u,(a.get('source_names') or {}).get(u)),'url':u} for u in a['source_links'] if safe_url(u)]
            if refs:found.append((v,measure(q),refs,q))
        if not found:continue
        pairs={(v,me) for v,me,_,_ in found}
        if len(pairs)!=1:
            out.append({'month':m,'comparable':False,'reason':'Conflicting reported volumes or sales measures; not used.'});continue
        v,me,_,q=found[0];refs=list({a['url']:a for _,_,ss,_ in found for a in ss}.values())
        same_geo=norm(req.get('geography','')) in ('india','all india','pan india','national india')
        same_me=dataset_measure(req.get('sales_definition'))==me
        # Require concordant distinct publisher hosts; a single report remains context.
        from urllib.parse import urlsplit
        corroborated=len({(urlsplit(s['url']).hostname or '').removeprefix('www.') for s in refs})>=2
        comparable=same_geo and same_me and corroborated
        why='Matching geography and sales measure; reported volume supported by two publication domains (not inserted into source workbook).' if comparable else 'Reported volume retained as context: dataset geography / sales measure or multiple publication domains not confirmed.'
        out.append({'month':m,'units':v,'measure':me,'geography':'India','sources':refs,'comparable':comparable,'reason':why,'quote':q})
    return out

def yoy_growth(q):
    # Use only explicit YoY and unambiguous growth direction in same phrase.
    patterns=[(1,r'\b(?:rose|grew|increased|expanded|up)\s+(?:by\s+)?(\d+(?:\.\d+)?)\s*%\s*(?:year[ -]on[ -]year|YoY)\b'),(-1,r'\b(?:declined|fell|dropped|decreased|down|contracted)\s+(?:by\s+)?(\d+(?:\.\d+)?)\s*%\s*(?:year[ -]on[ -]year|YoY)\b')]
    vals=[sign*float(v) for sign,p in patterns for v in re.findall(p,q,re.I)]
    return vals[0] if len(vals)==1 and -100<vals[0]<=100 else None

def proxy(data,rows,as_of):
    """Match national segment month and YoY growth, apply the existing 20% gap/decay hypothesis."""
    r=data['report'];req=r['request'];fs=r['forecast'];target=req['category'];anchor=fs[0]['month']
    if len(fs)!=3 or anchor>=as_of[:7] or req['history_end']>=anchor:return None
    sector=infer_sector(target,rows)
    if not sector:return None
    # Do not mix explicitly different geography/measurement. Unknown is a conditional proxy, never actual.
    geo=norm(req.get('geography',''))
    if geo and 'unknown' not in geo and geo not in ('india','all india','pan india','national india'):return None
    year,mo=map(int,anchor.split('-'));prior_month=f'{year-1:04d}-{mo:02d}'
    prior=next((x.get('actual_sales') for x in data.get('history',[]) if x.get('month')==prior_month),None)
    try:prior=float(prior);baseline=float(fs[0]['baseline_units'])
    except (ValueError,TypeError):return None
    if not math.isfinite(prior) or prior<=0 or baseline<=0:return None
    possible=[]
    for a in rows:
        q=a.get('quote','')
        if a.get('relevance')!='SECTOR' or a.get('scope')!='NATIONAL' or a.get('driver')!='DEMAND' or not a.get('date_supported') or not a.get('source_links'):continue
        if not geography(q) or not month_in(q,anchor) or not re.search(SECTORS[sector],q,re.I) or target_in(q,target) and norm(target)!=norm(sector):continue
        if re.search(r'\b(?:electric|EV|premium|luxury|exports?|festive|weekly|quarter|year.to.date)\b',q,re.I):continue
        me=measure(q);expected=dataset_measure(req.get('sales_definition'))
        if not me or (expected and expected!=me) or a.get('overlap')!='NO':continue
        gr=yoy_growth(q)
        if gr is not None:possible.append((gr,me,a))
    # Conflicting numbers or measures: no proxy; one dated, comparable grounded claim suffices for a bounded scenario.
    if not possible or len({(v,m) for v,m,_ in possible})!=1:return None
    gr,me,a=possible[0];implied=prior*(1+gr/100);gap=100*(implied/baseline-1)
    if abs(gap)<.0001:return None
    effects={f['month']:sorted(max(-2.,min(2.,gap*w*d)) for w in (0,.2,.4)) for f,d in zip(fs,(1,.5,.25))}
    assumption='Assume 20% of the national segment growth-implied gap transfers to the first month; half and one-quarter persistence thereafter. Range assumes 0–40% transfer, capped at 2 percentage points per month. This is not a fitted elasticity.'
    limitation='Market '+me+' may differ from model sales; dataset geography and measure remain unconfirmed unless explicitly matched.'
    reason=f'{sector.title()} {me} changed {gr:+.2f}% YoY in {anchor}. Applying this to the target’s prior-year volume gives {implied:,.0f} units versus {baseline:,.0f} statistical units. {limitation}'
    return {**a,'eligible':True,'direction':'POSITIVE' if gap>0 else 'NEGATIVE','effects':effects,'scenario_only':True,'reason':reason,'assumption':assumption,'qualification_reasons':['Selected under bounded sector proxy policy; not a causal or observed model-sales effect.'],'proxy_details':{'metric':sector+' monthly '+me,'growth_pct':gr,'market_implied_units':implied,'prior_target_sales':prior,'proxy_gap_pct':gap,'limitation':limitation}}
