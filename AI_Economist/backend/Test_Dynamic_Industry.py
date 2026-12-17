"""Local regression test. Real database and stored Activa baseline; mock reasoning only, no live API."""
import argparse,copy,io,json,os,re,threading,tempfile,urllib.request,uuid
from pathlib import Path
from http.server import ThreadingHTTPServer
from openpyxl import load_workbook
import server,dynamic_industry as di
from client_files import export_forecast
ROOT=Path(__file__).resolve().parent

def mock(system,facts):
 if 'question' in facts:return {'answer':'The market evidence is considered separately from the statistical estimate. Additional changes depend on the strength and timing of the evidence.'}
 return {'assessments':[{'id':e['id'],'quote':e['excerpt'][:180].strip(),'relevance':'INDIRECT','driver':'OTHER','scope':'UNKNOWN','direction':'UNKNOWN','overlap':'UNKNOWN','reason':'Mock economic interpretation for software testing only.','assumption':'No numerical effect asserted in this test.','event_key':e['id'],'observation_date':'','quantitative_support':False,'effects':{m:[0,0,0] for m in facts['context']['months']}} for e in facts['evidence']]}

def run(root):
 d=server.load_result(ROOT/'industry'/'baseline','Activa');d['display_model']='Equal-weight ensemble';d['display_members']=['LightGBM','Random forest','Additive ETS'];d['source_name']='Historical dataset';stop=threading.Event();beat=lambda:None
 statuses={}
 with tempfile.TemporaryDirectory() as td:
  tmp=Path(td)
  for t in server.workbook_targets(server.WORKBOOK):
   # Actual Activa baseline; other target names are adapter fixtures, not new forecasts.
   data=copy.deepcopy(d);data['report']['request']['category']=t
   result=di.assess(data,tmp,stop,beat,call=mock,root=root,as_of='2026-12-15',authorized=True)
   assert result['status']=='COMPLETE',result;assert result['retrieval']['candidates_scanned']==7084;assert result['assessed']==24;assert result['revised_total_units']==data['report']['total_units'];assert len(result['retrieval']['categories_scanned'])==13
   again=di.assess(data,tmp,stop,beat,call=lambda *_: (_ for _ in ()).throw(AssertionError('Cache should be reused')),root=root,as_of='2026-12-15',authorized=True)
   assert again['status']=='COMPLETE' and again['calls']==0
   statuses[t]={'scanned':result['retrieval']['candidates_scanned'],'reviewed_mock':result['assessed'],'categories_selected':result['retrieval']['selected_category_counts'],'cache_reused':True,'forecast_fixture':t!='Activa'}
   if t=='Activa':activa=result
  # Non-zero arithmetic fixture, explicitly synthetic; test duplicate driver, duplicate event and caps.
  months=[f['month'] for f in d['report']['forecast']];ex='November 2026 sales increased 10% nationally.';items=[{'id':'T1','category':'TWO WHEELERS','title':'Fixture','report_date':'2026-11-20','source_links':[],'excerpt':ex}]
  raw={'assessments':[{'id':'T1','quote':ex,'relevance':'SECTOR','driver':'DEMAND','scope':'NATIONAL','direction':'POSITIVE','overlap':'NO','reason':'Synthetic test only.','assumption':'Assumed transfer for test.','event_key':'fixture event','observation_date':'2026-11-20','quantitative_support':True,'effects':{m:[.5,1,1.5] for m in months}}]}
  row=di.validate(raw,items,months,'2026-12-15')[0];assert row['eligible'];dup=dict(row,id='T2');other=dict(row,id='T3',event_key='different event');out,chosen,used=di.aggregate([row,dup,other],d['report']['forecast']);assert all(x['adjustment_pct_unrounded']==1 for x in out) and used=={'T1'}
  bad=copy.deepcopy(raw);bad['assessments'][0]['quote']='invented 100%';
  try:di.validate(bad,items,months,'2026-12-15');raise AssertionError('Quote check failed')
  except ValueError:pass
  bad=copy.deepcopy(raw);bad['assessments'][0]['overlap']='POSSIBLE';assert not di.validate(bad,items,months,'2026-12-15')[0]['eligible']
  bad=copy.deepcopy(raw);bad['assessments'][0]['scope']='LOCAL';assert not di.validate(bad,items,months,'2026-12-15')[0]['eligible']
  bad=copy.deepcopy(raw);bad['assessments'][0]['observation_date']='2027-01-01'
  try:di.validate(bad,items,months,'2026-12-15');raise AssertionError('Future date accepted')
  except ValueError:pass
  assert di.assess(d,tmp,stop,beat,authorized=False)['status']=='LOCAL_ONLY'
  d['dynamic_industry']=activa;answer=di.narrative(d,'Why revise?',stop,beat,call=mock,authorized=True);assert answer and 'market evidence' in answer.lower()
  assert di.narrative(d,'Why revise?',stop,beat,call=lambda *_:{'answer':'Invented sales increased 99%.'},authorized=True) is None
  assert di.narrative(d,'Why revise?',stop,beat,call=lambda *_:{'answer':'Gemini supplied this.'},authorized=True) is None
  d['client_narrative']=answer;f=tmp/'forecast.xlsx';export_forecast(d,f);w=load_workbook(f,data_only=True);assert w['Forecast']['B8'].value==750675 and w['Industry outlook']['E5'].value==750675 and 'Industry evidence' in w.sheetnames;w.close()
  assert 'Industry information and demand implications' in server.explain(d) and 'Why these revisions?' in server.explain(d)
  # Actual HTTP adapter with mocked statistical runner and external provider. No fresh V3.9 execution here.
  old_execute=server.execute;old_assess=di.assess;old_narrative=di.narrative;old_allowed=di.allowed;old_runtime=server.RUNTIME
  try:
   server.RUNTIME=tmp/'http';server.execute=lambda *a,**k:copy.deepcopy(d);di.allowed=lambda:True;di.assess=lambda *a,**k:copy.deepcopy(activa);di.narrative=lambda *a,**k:answer
   http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);threading.Thread(target=http.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{http.server_port}'
   def chat(q):
    req=urllib.request.Request(url+'/api/chat',data=json.dumps({'chat_id':'dynamic-test','job_id':uuid.uuid4().hex,'messages':[{'content':q}],'mode':'auto'}).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as res:return [json.loads(line) for line in res]
   try:
    events=chat('Forecast Activa sales for the next 3 months');assert events[0]['type']=='partial' and events[-1]['type']=='final';assert 'Industry information' in events[-1]['text'] and 'Why these revisions?' in events[-1]['text'];assert '750,675' in events[-1]['text'];assert 'Gemini' not in events[-1]['text'];
    with urllib.request.urlopen(url+events[-1]['download']['url'],timeout=15) as res:w=load_workbook(io.BytesIO(res.read()),data_only=True);assert 'Industry outlook' in w.sheetnames;w.close()
    assert 'market evidence' in chat('Why is the industry adjustment zero?')[-1]['text'].lower()
   finally:http.shutdown();http.server_close()
  finally:server.execute=old_execute;di.assess=old_assess;di.narrative=old_narrative;di.allowed=old_allowed;server.RUNTIME=old_runtime
  stop.set()
  try:di.interruptible(mock,'test',{},stop,beat);raise AssertionError('Cancellation not honoured')
  except InterruptedError:pass
 return {'status':'PASS_MOCK_INTEGRATION','targets':statuses,'actual_corpus':True,'stored_activa_baseline':True,'fresh_forecasts':False,'live_api':False,'nonzero_arithmetic_fixture':'PASS','invalid_quote_date_overlap_local_scope':'PASS','cache_and_consent':'PASS','narrative_validation':'PASS','excel_http_and_partial_sequence':'PASS','stop_response_discard':'PASS'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--out',type=Path);a=p.parse_args();r=run(a.root);print(json.dumps(r,indent=2));
 if a.out:di.atomic(a.out,r)
