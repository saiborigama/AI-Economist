"""Offline test against the local corpus; no external calls and no forecast fitting."""
import argparse,copy,json,tempfile,threading,contextlib,io
from pathlib import Path
import dynamic_industry as di
from industry_retrieval import retrieve,PROFILES
from market_proxy import scenario
from client_industry import format_industry

def mock(system,facts):
 return {'assessments':[{'id':e['id'],'quote':e['excerpt'][:180].strip(),'relevance':'INDIRECT','driver':'OTHER','scope':'UNKNOWN','direction':'UNKNOWN','overlap':'UNKNOWN','reason':'No quantified effect in the software test.','assumption':'No numerical effect asserted in this test.','event_key':e['id'],'observation_date':'','quantitative_support':False,'effects':{m:[0,0,0] for m in facts['context']['months']}} for e in facts['evidence']]}

def main(root):
 wb=di.ROOT/'USFS_V39'/'DATA FILE.xlsx'; req={'category':'Activa','history_end':'2026-10','workbook_sha256':'ae231101a0dcfe4f4c497f877c0d472860f3e5020852e21253badd561d6074a1'}
 data={'report':{'request':req,'forecast':[{'month':m,'baseline_units':v} for m,v in zip(['2026-11','2026-12','2027-01'],[245949,185588,224502])],'total_units':656039}}
 statuses={}
 with tempfile.TemporaryDirectory() as d:
  out=Path(d)
  for target in PROFILES:
   with contextlib.redirect_stdout(io.StringIO()):s=retrieve(root,'Forecast '+target+' sales for the next 3 months','2026-12-15',24,out/'retrieval')
   assert s['candidates_scanned']==7084 and s['review_queue_selected']==24 and s['market_proxy_selected'] and not s['market_proxy_conflict']
   p=json.loads((out/'retrieval'/target.replace(' ','_')/'2026-12-15'/'Market_Proxy_Candidate.json').read_text(encoding='utf-8'))
   statuses[target]={'growth_pct':p['proxy']['growth_pct'],'candidate':p['id']}
  with contextlib.redirect_stdout(io.StringIO()):r=di.assess(data,out,threading.Event(),lambda:None,call=mock,root=root,as_of='2026-12-15',authorized=True)
  assert r['status']=='COMPLETE' and r['assessed']==24 and r['revised_total_units']==661993 and len(r['selected_ids'])==1 and r['baseline_total_units']==656039
  assert r['market_proxy'] and any(a.get('original_ai_assessment') for a in r['assessments'])
  with contextlib.redirect_stdout(io.StringIO()):again=di.assess(data,out,threading.Event(),lambda:None,call=lambda *_:(_ for _ in ()).throw(AssertionError('API should not be called')),root=root,as_of='2026-12-15',authorized=True)
  assert again['calls']==0 and again['months']==r['months']
  p=json.loads((out/'retrieval'/'ACTIVA'/'2026-12-15'/'Market_Proxy_Candidate.json').read_text(encoding='utf-8'))
  bad=copy.deepcopy(data);bad['report']['request']['workbook_sha256']='wrong';assert scenario(p,bad,'2026-12-15',wb) is None
  bad=copy.deepcopy(p);bad['proxy']['market_month']='2026-10';assert scenario(bad,data,'2026-12-15',wb) is None
  txt=format_industry({'dynamic_industry':r},lambda h,rows:str(rows),str);assert 'Why these revisions?' in txt and 'Market context' not in txt
 return {'status':'PASS_OFFLINE_PROXY_AND_MOCK_ASSESSMENT','targets':statuses,'activa_revised_total':661993,'baseline_total':656039,'live_api':False,'fresh_forecast':False,'repeat_cache':'PASS','wrong_workbook_and_month_rejected':'PASS'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);a=p.parse_args();print(json.dumps(main(a.root),indent=2))
