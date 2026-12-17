"""Offline transport regression using saved evidence excerpts and stored baseline. No live API."""
import copy, json, tempfile, threading, urllib.error, urllib.request, uuid, shutil
from pathlib import Path
from http.server import ThreadingHTTPServer
import dynamic_industry as di, server
from Test_Dynamic_Industry import mock
ROOT=Path(__file__).resolve().parent

def run(queue_path):
    items=di.read(queue_path)[:24]
    # Fixture preserves original retrieved evidence; no new retrieval asserted.
    data=server.load_result(ROOT/'industry'/'baseline','Activa')
    stop=threading.Event();beat=lambda:None
    old_retrieve,old_delay=di.retrieve,di.RETRY_DELAY
    def retrieve(root,query,as_of,limit,output_root):
        di.atomic(output_root/'ACTIVA'/as_of/'Evidence_Review_Queue.json',items)
        return {'input_fingerprint':'resume-test-fixture','requested_as_of':as_of,'candidates_scanned':7084}
    di.retrieve=retrieve;di.RETRY_DELAY=0
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td);runtime=tmp/'workspace';args=dict(root=tmp,as_of='2026-12-15',authorized=True)
            def original_failure(system,facts):
                if facts['evidence'][0]['id']==items[0]['id']:return mock(system,facts)
                raise urllib.error.HTTPError('https://example.invalid',429,'quota',{},None)
            first=di.assess(data,runtime,stop,beat,call=original_failure,**args)
            assert first['assessed']==6 and first['calls']==2 and first['status']=='INCOMPLETE',first
            cache=next((runtime/'industry_dynamic'/'cache').rglob('*.json'))
            saved=di.read(cache);original=copy.deepcopy(saved['batches']['0']);saved.pop('partial',None);di.atomic(cache,saved) # old cache shape
            attempts=[]
            def malformed_then_split(system,facts):
                ids=[i['id'] for i in facts['evidence']];attempts.append(ids)
                assert not set(ids)&{r['id'] for r in original['assessments']}
                result=mock(system,facts)
                if len(ids)>3 and items[6]['id'] in ids:result['assessments'][0]['quote']='invented 999%'
                return result
            second=di.assess(data,runtime,stop,beat,call=malformed_then_split,**args)
            assert second['status']=='COMPLETE' and second['assessed']==24 and second['reused']==6,second
            assert di.read(cache)['batches']['0']==original
            assert len(attempts)==6,attempts
            assert second['revised_total_units']==data['report']['total_units']
            diagnostic=di.read(runtime/'industry_dynamic'/'results'/'Activa'/'Industry_Assessment_Diagnostics.json')
            assert [x['reason'] for x in diagnostic['errors']]==['Quote mismatch','Quote mismatch']
            third=di.assess(data,runtime,stop,beat,call=lambda *_: (_ for _ in ()).throw(AssertionError('Unexpected API call')),**args)
            assert third['calls']==0 and third['reused']==24
            # Persistent singleton validation failure retains earlier successful subset, never publishes revision.
            runtime2=tmp/'workspace2'
            def bad_record(system,facts):
                result=mock(system,facts)
                for row in result['assessments']:
                    if row['id']==items[3]['id']:row['quote']='fabricated claim'
                return result
            incomplete=di.assess(data,runtime2,stop,beat,call=bad_record,**args)
            assert incomplete['status']=='INCOMPLETE' and incomplete['assessed']==3 and 'months' not in incomplete,incomplete
            resumed=di.assess(data,runtime2,stop,beat,call=mock,**args)
            assert resumed['status']=='COMPLETE' and resumed['reused']==3
            # UI retry endpoint uses saved result; fresh model execution must not be invoked.
            shutil.copytree(ROOT/'industry'/'baseline',runtime/'results'/'Activa')
            old=(server.RUNTIME,server.execute,di.allowed,di.assess,di.narrative)
            try:
                server.RUNTIME=runtime;server.execute=lambda *a,**k: (_ for _ in ()).throw(AssertionError('Statistical rerun not allowed'));di.allowed=lambda:True
                di.assess=lambda *a,**k:copy.deepcopy(second);di.narrative=lambda *a,**k:'The industry information has been considered alongside the statistical estimate.'
                http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
                try:
                    req=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/chat',data=json.dumps({'chat_id':'retry-test','job_id':uuid.uuid4().hex,'messages':[{'content':'Retry Activa industry assessment'}],'mode':'auto'}).encode(),headers={'Content-Type':'application/json'})
                    with urllib.request.urlopen(req,timeout=15) as res:events=[json.loads(l) for l in res]
                    assert events[0]['type']=='partial' and events[-1]['type']=='final',events
                    assert 'Industry information and demand implications' in events[-1]['text'] and events[-1]['download'],events
                finally:http.shutdown();http.server_close()
            finally:server.RUNTIME,server.execute,di.allowed,di.assess,di.narrative=old
            return {'status':'PASS_OFFLINE','existing_cache_shape_reused':6,'mock_split_calls':len(attempts),'all_assessed':24,'repeat_calls':0,'partial_resume_reused':3,'quote_validation_preserved':True,'quota_stop':True,'chat_retry_saved_baseline':True,'fresh_statistical_run':False,'live_api':False,'windows_test':False}
    finally:di.retrieve=old_retrieve;di.RETRY_DELAY=old_delay
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--queue',required=True,type=Path);p.add_argument('--out',type=Path);a=p.parse_args();r=run(a.queue);print(json.dumps(r,indent=2));
    if a.out:di.atomic(a.out,r)
