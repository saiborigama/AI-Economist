"""Deterministic offline retrieval pilot. No verification, external calls or numerical impacts."""
import argparse, collections, datetime as dt, hashlib, json, os, re, sqlite3, sys
from pathlib import Path
from market_proxy import facts as market_facts
from industry_scenario import infer_sector
VERSION='4.2.0-sector-context'
SECTORS={
 'TWO WHEELERS':r'\b(?:two[ -]wheelers?|2w|motorcycles?|scooters?|mopeds?)\b',
 'PASSENGER VEHICLES':r'\b(?:passenger vehicles?|passenger cars?|pvs?|suvs?|hatchbacks?|sedans?|mpvs?)\b',
 'TRACTORS':r'\b(?:tractors?|farm mechanisation|farm mechanization|agricultural machinery)\b',
 'CONSTRUCTION EQUIPMENT':r'\b(?:construction equipment|excavators?|backhoes?|earthmov\w*|wheel loaders?|cranes?|compactors?)\b'}
PROFILES={
 'ACTIVA':('TWO WHEELERS',r'\bactiva\b',r'\b(?:honda|hmsi|jupiter|access 125|ntorq|pleasure|destini|dio|scooters?)\b'),
 'PASSION':('TWO WHEELERS',r'\b(?:hero(?: motocorp)?\s+passion|passion\s+(?:pro|plus|xpro|motorcycle))\b',r'\b(?:hero motocorp|hero motorcorp|splendor|commuter motorcycles?|110\s*cc|100\s*cc)\b'),
 'SWIFT':('PASSENGER VEHICLES',r'\b(?:maruti(?: suzuki)?\s+swift|suzuki\s+swift|swift\s+hatchback)\b',r'\b(?:maruti|suzuki|hatchbacks?|baleno|grand i10|tiago)\b'),
 **{s:(s,p,'') for s,p in SECTORS.items()}}
SHARED={'AUTO OEMS','AUTO COMPONENTS','BANK AND FINANCIERS','DEALERS','EVS','TYRE INDUSTRY'}
CROSS=r'\b(?:vehicle loans?|auto loans?|auto finance|vehicle finance|automotive|motor vehicles?|automobile\w*|fuel prices?|petrol prices?|diesel prices?|vehicle tax|road tax|vehicle registration|auto industry|vehicle demand|vehicle sales)\b'
DRIVERS=r'\b(?:rural income|farm income|crop prices?|rainfall|monsoon|harvest|rural demand|consumer confidence|household income|interest rates?|repo rate|infrastructure spending|road construction|capital expenditure|mining activity|construction activity|gst|inflation)\b'
PROMPT=re.compile(r'\b(?:you are (?:an?|the) |your task is|system prompt|master prompt|ignore previous instructions|output format|mandatory research|daily prompt)\b',re.I)
def dump(path,obj):
 tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(path)
def jsonl(path,rows):
 tmp=path.with_suffix(path.suffix+'.tmp');
 with tmp.open('w',encoding='utf-8') as f:
  for r in rows:f.write(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n')
 tmp.replace(path)
def read_db(p):
 if not p.is_file():raise ValueError('Missing database: '+str(p))
 c=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row;c.execute('BEGIN')
 if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Integrity failure: '+str(p))
 return c
def target_from(q):
 exact=re.fullmatch(r'Forecast (.+) sales for the next 3 months',q.strip(),re.I)
 if exact:
  target=exact[1].strip().upper()
  if target in PROFILES:return target
  if re.fullmatch(r'[A-Z0-9][A-Z0-9 ._+()&-]{0,99}',target):return target
 q=re.sub(r'\s+',' ',q.strip()).upper().replace('-',' ')
 aliases={'ACTIVA':r'\bACTIVA\b','PASSION':r'\bPASSION\b','SWIFT':r'\bSWIFT\b','TWO WHEELERS':r'\b(?:TWO WHEELERS?|2W)\b','PASSENGER VEHICLES':r'\b(?:PASSENGER VEHICLES?|PV)\b','TRACTORS':r'\bTRACTORS?\b','CONSTRUCTION EQUIPMENT':r'\bCONSTRUCTION EQUIPMENT\b'}
 hits=[k for k,p in aliases.items() if re.search(p,q)]
 if len(hits)!=1:raise ValueError('Request exactly one supported target: '+', '.join(PROFILES))
 return hits[0]
def matches(text,pat):return bool(pat and re.search(pat,text,re.I))
def relevance(target,category,text,title=''):
 if target not in PROFILES:
  if len(target)<3:return (0,'NO_RULE_MATCH')
  direct=r'(?<!\w)'+re.escape(target)+r'(?!\w)'
  context=matches(text,CROSS) or any(matches(text,p) for p in SECTORS.values()) or category in SHARED
  if matches(text,direct) and context:return (100+15*matches(title,direct),'DIRECT_TARGET_MENTION')
  sector=infer_sector(target)
  if sector and matches(text,SECTORS[sector]):return (60+10*(category==sector),'SECTOR_MENTION')
  if sector and category==sector:return (45+5*matches(text,DRIVERS),'TARGET_CATEGORY_CONTEXT')
  if sector and matches(text,CROSS):return (30+5*(category in SHARED),'CROSS_INDUSTRY_CONTEXT')
  return (0,'NO_RULE_MATCH')
 sector,direct,adj=PROFILES[target]; direct_match=matches(text,direct); sector_match=matches(text,SECTORS[sector]); near=matches(text,adj); cross=matches(text,CROSS); macro=matches(text,DRIVERS)
 # Swift/Passion isolated names require sector or maker context, rather than generic English matches.
 if target in ('SWIFT','PASSION') and matches(text,r'\b'+target+r'\b') and (sector_match or near):direct_match=True
 if direct_match:return (100+15*matches(title,direct)+5*(category==sector),'DIRECT_TARGET_MENTION')
 if near and (sector_match or category==sector or category in SHARED):return (75+10*(category==sector),'RELATED_PRODUCT_OR_MAKER')
 if sector_match:return (60+10*(category==sector),'SECTOR_MENTION')
 if category==sector:return (45+5*macro,'TARGET_CATEGORY_CONTEXT')
 if cross:return (30+5*(category in SHARED)+5*macro,'CROSS_INDUSTRY_CONTEXT')
 if macro:return (15+5*(category in SHARED),'BROAD_ECONOMIC_CONTEXT')
 return (0,'NO_RULE_MATCH')
def date_status(v,cutoff):
 if not v:return 'REPORT_DATE_UNKNOWN'
 try:d=dt.date.fromisoformat(v)
 except ValueError:return 'REPORT_DATE_UNKNOWN'
 return 'REPORT_DATE_AFTER_CUTOFF' if d>cutoff else 'REPORT_DATE_NOT_AFTER_CUTOFF_UNVERIFIED'
def retrieve(root,query,cutoff,limit,output_root=None):
 target=target_from(query); cut=dt.date.fromisoformat(cutoff)
 if not 1<=limit<=200:raise ValueError('limit must be 1 to 200')
 mode=os.getenv('AI_ECONOMIST_RESEARCH_SOURCE','sqlite').strip().lower()
 if mode not in ('sqlite','mysql'):raise ValueError('Unknown AI_ECONOMIST_RESEARCH_SOURCE')
 mysql_mode=mode=='mysql'
 if mysql_mode:
  from industry_mysql import load_databases
  kb,db=load_databases()
 else:
  kb=read_db(root/'02_Knowledge_Base'/'Industry_Knowledge.db');db=read_db(root/'03_Industry_Events'/'Industry_Event_Candidates.db')
 try:
  meta=dict(db.execute('SELECT key,value FROM metadata'));fp=hashlib.sha256()
  for d in kb.execute("SELECT path,file_sha256,text_sha256 FROM documents WHERE status='OK' ORDER BY path"):fp.update(json.dumps(list(d),ensure_ascii=False).encode())
  if meta.get('input_fingerprint')!=fp.hexdigest():raise ValueError('Step 2/3 database fingerprint mismatch; rebuild Step 3')
  rows=[];details={};cats=collections.Counter();counts=collections.Counter()
  for r in db.execute('SELECT * FROM candidates ORDER BY id'):
   r=dict(r);s,t=relevance(target,r['category'],r['evidence_text'],r['title'] or ''); flags=json.loads(r['flags']);ds=date_status(r['report_date_candidate'],cut); reasons=[]
   if not s:reasons.append('NO_RULE_MATCH')
   if ds!='REPORT_DATE_NOT_AFTER_CUTOFF_UNVERIFIED':reasons.append(ds)
   if r['duplicate_of']:reasons.append('EXACT_TEXT_DUPLICATE')
   if r['status']=='REVIEW_REQUIRED' or PROMPT.search(r['evidence_text']):reasons.append('MANUAL_CONTENT_REVIEW')
   item={'id':r['id'],'category':r['category'],'document_path':r['document_path'],'document_sha256':r['document_sha256'],'paragraphs':[r['start_position'],r['end_position']],'title':r['title'],'score':s,'match_type':t,'report_date_candidate':r['report_date_candidate'],'date_status':ds,'source_links':json.loads(r['source_links']),'driver_tags':json.loads(r['driver_tags']),'flags':flags,'duplicate_of':r['duplicate_of'],'queue_status':'WITHHELD' if reasons else 'REVIEW_CANDIDATE','withheld_reasons':reasons,'verified':False,'adjustment_eligible':False}
   if mysql_mode:
    item.update({'source_mode':'mysql','paragraphs':[None,None],'article_position':r['start_position'],'article_sha256':r['article_sha256'],'version_no':r['version_no'],'sub_category':r['sub_category'],'source_records':json.loads(r['source_records'])})
    if 'NO_USABLE_HTTP_SOURCE_URL' in flags:item['withheld_reasons'].append('NO_USABLE_HTTP_SOURCE_URL');item['queue_status']='WITHHELD'
   rows.append(item);details[r['id']]=r['evidence_text'];cats[r['category']]+=1;counts[t]+=1
  rows.sort(key=lambda r:(-r['score'],r['id']));eligible=[r for r in rows if r['queue_status']=='REVIEW_CANDIDATE'];selected=[]; selected_ids=set()
  def add(r):
   if len(selected)<limit and r['id'] not in selected_ids:selected.append(r);selected_ids.add(r['id'])
  # Preserve direct mentions first, then reserve part of the review sample for cross-category coverage.
  for r in eligible:
   if len(selected)>=max(1,limit//2):break
   if r['match_type']=='DIRECT_TARGET_MENTION':add(r)
  if len(selected)<limit:
   first_by_category={}
   for r in eligible:
    if r['category'] not in first_by_category and r['category'] in SHARED|{PROFILES.get(target,('', '', ''))[0]}:first_by_category[r['category']]=r
   for r in first_by_category.values():add(r)
  for r in eligible:add(r)
  # Reserve a quantitative realised-market signal if available, instead of relying only on target mentions.
  proxies=[]
  for r in eligible:
   p=market_facts(target,r['category'],details[r['id']],r['report_date_candidate'],r['source_links'],cutoff)
   if p:proxies.append((r,p))
  # A conflicting report is not silently resolved. Compare exact counts and calculated growth.
  distinct={(p['current_total'],p['prior_total'],round(p['growth_pct'],4),p['market_month']) for _,p in proxies}
  proxy=None
  if proxies and len(distinct)==1:
   r,p=proxies[0];proxy=dict(r,evidence_text=details[r['id']],proxy=p)
   if r['id'] not in selected_ids:
    if len(selected)>=limit:
     dropped=selected.pop();selected_ids.remove(dropped['id'])
    selected.append(r);selected_ids.add(r['id'])
  # Full corpus ledger retains all ranks, including no-match and withheld rows.
  for i,r in enumerate(rows,1):r['rank']=i
  if proxy:proxy['rank']=next(r['rank'] for r in rows if r['id']==proxy['id'])
  # Search uncovered paragraphs separately; metadata/source fragments are not promoted to evidence.
  lookup={(r['document_path'],r['position']):r['role'] for r in db.execute('SELECT document_path,position,role FROM coverage WHERE candidate_id IS NULL')};found=[];seen=0
  for r in kb.execute('SELECT d.path,d.category,d.report_date_candidate,p.position,p.text,p.source_links FROM paragraphs p JOIN documents d ON d.id=p.document_id ORDER BY d.path,p.position'):
   role=lookup.get((r['path'],r['position']))
   if role is None:continue
   seen+=1;s,t=relevance(target,r['category'],r['text'])
   if s>=60 and role!='EXACT_DUPLICATE_DOCUMENT':found.append({'document_path':r['path'],'category':r['category'],'position':r['position'],'role':role,'text':r['text'],'source_links':json.loads(r['source_links']),'score':s,'match_type':t,'date_status':date_status(r['report_date_candidate'],cut),'status':'MANUAL_REVIEW_ONLY'})
  if seen!=len(lookup):raise ValueError('Unassigned paragraph coverage mismatch')
  if mysql_mode:
   for r in found:r['position_kind']='ARTICLE_POSITION_NOT_WORD_PARAGRAPH'
  found.sort(key=lambda r:(-r['score'],r['document_path'],r['position']))
  out=(output_root if output_root is not None else root/'05_Test_Results'/('Step04_MySQL' if mysql_mode else 'Step04'))/target.replace(' ','_')/cutoff;out.mkdir(parents=True,exist_ok=True)
  jsonl(out/'Ranked_Candidate_Register.jsonl',rows);dump(out/'Evidence_Review_Queue.json',[dict(r,evidence_text=details[r['id']]) for r in selected]);dump(out/'Supplementary_Paragraph_Review.json',found)
  dump(out/'Market_Proxy_Candidate.json',proxy)
  summary={'status':'PASS_RETRIEVAL_PILOT','version':VERSION,'query':query,'target':target,'requested_as_of':cutoff,'input_fingerprint':fp.hexdigest(),'candidates_scanned':len(rows),'categories_scanned':dict(cats),'match_type_counts':dict(counts),'positive_score_candidates':sum(r['score']>0 for r in rows),'direct_mentions':counts['DIRECT_TARGET_MENTION'],'review_queue_pool':len(eligible),'review_queue_limit':limit,'selection_rule':'Direct mentions, category diversity, global score and one explicit realised-market proxy where available','market_proxy_matches':len(proxies),'market_proxy_conflict':len(distinct)>1,'market_proxy_selected':proxy['id'] if proxy else None,'review_queue_selected':len(selected),'review_queue_remaining':len(eligible)-len(selected),'selected_category_counts':dict(collections.Counter(r['category'] for r in selected)),'withheld_reason_counts':dict(collections.Counter(x for r in rows for x in r['withheld_reasons'])),'unassigned_paragraphs_scanned':seen,'supplementary_matches_for_review':len(found),'verified_events':0,'numerical_adjustments':0,'api_calls':0,'limitations':['Rule-based ranking only; relevance/recall not independently measured.','Report date is not source publication date; no cutoff eligibility established.','Queue is a bounded review sample, not the complete relevant evidence set.','Related-event deduplication, independent source verification and impact calibration pending.','No external transmission; prompt-like text withheld from queue but detection is imperfect.']}
  if mysql_mode:
   summary.update({'source_mode':'mysql','current_document_count':kb.execute('SELECT COUNT(*) FROM documents').fetchone()[0],'context_records_scanned':seen,'supplementary_context_matches_for_review':len(found),'unassigned_paragraphs_scanned':0,'supplementary_matches_for_review':0})
   summary['limitations'].extend(['Latest imported document versions only; earlier Word paragraph positions are not stored.','Context remains manual-review only. Exact article hash duplicates and evidence without usable HTTP(S) URLs are withheld. Original source labels remain in the audit record.','Structured article boundaries differ from historical SQLite candidate boundaries; replay with SQLite for like-for-like historical comparison.','No independent source publication-date or accuracy verification is performed by the adapter.'])
  dump(out/'Step04_Summary.json',summary);print(json.dumps(summary,indent=2));return summary
 finally:kb.close();db.close()
def main():
 p=argparse.ArgumentParser();p.add_argument('query');p.add_argument('--as-of',required=True);p.add_argument('--limit',type=int,default=40);p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent);a=p.parse_args();retrieve(a.root,a.query,a.as_of,a.limit)
if __name__=='__main__':
 try:main()
 except (ValueError,sqlite3.Error,OSError) as e:print('BLOCKED:',e,file=sys.stderr);sys.exit(1)
