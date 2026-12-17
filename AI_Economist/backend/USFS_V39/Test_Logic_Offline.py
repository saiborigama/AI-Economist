"""Offline regression checks. No Gemini requests or real forecasting claims."""
import json, os, tempfile, urllib.error
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import Economic_Intelligence_Agent as a
import V37_Forecast as v
ROOT=Path(__file__).resolve().parent
work=ROOT/'DATA FILE.xlsx'
primary=a.RULES['model'];alternate=a.RULES['fallback_models'][0]

def answer(items):
    return {'assessments':[dict(column_id=r['column_id'],relevance='UNKNOWN',driver='Unknown',mechanism='Mock hypothesis only',direction='UNKNOWN',lag_months=None,caveat='Synthetic test') for r in items]}
def err(code):return urllib.error.HTTPError('https://example.invalid',code,'synthetic',{},None)

def main():
    with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{'GEMINI_API_KEY':'OFFLINE_TEST_ONLY'}):
        root=Path(td);calls=[];delays=[]
        def partial(target,items,key,model):
            calls.append((target['target'],items[0]['column_id'],model))
            if items[0]['column_id']>=12:raise err(503)
            return answer(items)
        r=a.assess(work,'Passenger Vehicles',root,request_fn=partial,sleep_fn=delays.append)
        assert not r['assessments'] and r['error_type']=='HTTP 503' and r['batches_saved']==1
        assert len(calls)==9 and delays==[2,4,8,2,4,8]
        p=root/'Economic_Assessments/Passenger_Vehicles.pending.json';assert p.is_file()
        assert a.assess(work,'Passenger Vehicles',root,cached_only=True)['status']=='UNAVAILABLE_NO_COMPLETE_CACHE'
        calls.clear();delays.clear()
        def recover(target,items,key,model):
            calls.append((target['target'],items[0]['column_id'],model))
            if items[0]['column_id']==12 and model==primary:raise err(503)
            return answer(items)
        r=a.assess(work,'Passenger Vehicles',root,request_fn=recover,sleep_fn=delays.append)
        assert r['status']=='LIVE' and len(r['assessments'])==93 and r['model']=='MIXED' and r['batch_models'][1]==alternate
        assert len(calls)==13 and not p.exists() and all(c[1]>=12 for c in calls)
        before=len(calls)
        assert a.assess(work,'Passenger Vehicles',root,request_fn=recover)['status']=='CACHED'
        assert len(calls)==before
        assert a.assess(work,'Activa',root,cached_only=True)['status']=='UNAVAILABLE_NO_COMPLETE_CACHE'
        assert a.assess(work,'Passion',root,offline=True)['status']=='DISABLED'
        a.assess(work,'Activa',root,request_fn=recover,sleep_fn=delays.append)
        assert (root/'Economic_Assessments/Activa.json').is_file()
        assert all(c[0]=='Activa' for c in calls[before:])
        # Invalid response is rejected and retried; never sent to the engine.
        r=a.assess(work,'Swift',root,request_fn=lambda *args:{'assessments':[]},sleep_fn=lambda s:None)
        assert not r['assessments'] and r['error_type']=='ValueError'
        attempts=[]
        def forbidden(*args):attempts.append(1);raise err(403)
        r=a.assess(work,'Swift',root,request_fn=forbidden,sleep_fn=lambda s:None)
        assert len(attempts)==1 and r['error_type']=='HTTP 403'
        # Failure logs persist independently of the temporary run folder.
        run=root/'temp_run';(run/'baseline').mkdir(parents=True);(run/'execution_audit').mkdir()
        (run/'baseline/legacy_console.log').write_text('synthetic child error')
        (run/'execution_audit/0002_baseline.stderr.txt').write_text('synthetic outer error')
        failure=root/'Failure_Logs/Passenger_Vehicles.json'
        with patch.object(v.subprocess,'run',return_value=SimpleNamespace(returncode=1)):
            try:v.qualify(run,work,'Passenger Vehicles','test','hash',{},False,3,failure)
            except ValueError:pass
            else:raise AssertionError('Expected qualification failure')
        assert json.loads(failure.read_text())['logs']['baseline/legacy_console.log']=='synthetic child error'
    print('PASS: 503 bounded retry; partial resume; fallback model provenance; 93-column validation; cache isolation; cache-only; invalid response; 403 stop; failure evidence')
if __name__=='__main__':main()
