"""Synthetic workbook regression, optionally including a real end-to-end forecast. No API calls."""
import argparse, datetime as dt, hashlib, io, json, tempfile, threading, urllib.request, uuid, subprocess, sys
from pathlib import Path
from http.server import ThreadingHTTPServer
from openpyxl import Workbook, load_workbook
import server
from Dataset_Validation import sha, targets, validate, minimum_history
from Forecast import parse_prompt
from Forecast_By_Name import extract
from Output_Report import lookup_target
from Economic_Intelligence_Agent import metadata
from Universal_Forecasting_Engine import read_input
from industry_retrieval import target_from, relevance
from market_proxy import facts


def workbook(path):
    w=Workbook(); y=w.active; y.title='Y-VARIABLE'; x=w.create_sheet('X-VARIABLES')
    y.append(['Month','Existing Synthetic Model','Synthetic New Model','Short History'])
    x.append(['Month','Synthetic New Economic Indicator'])
    for i in range(70):
        d=dt.date(2020+i//12,i%12+1,1)
        y.append([d,10000+i*30+250*((i%12)-6),None if i<12 else 9000+i*23+190*((i%12)-6),300 if i>=65 else None])
        x.append([d,100+i*.4+(i%12)*.3])
    w.save(path);w.close()


def changed(path,fn,out):
    w=load_workbook(path);fn(w);w.save(out);w.close();return out


def rejects(fn,phrase):
    try:fn()
    except ValueError as e:assert phrase.lower() in str(e).lower(),str(e)
    else:raise AssertionError('Expected rejection: '+phrase)


def preflight(p,expected=None):
    cmd=[sys.executable,str(server.ENGINE/'Verify_Baseline_Package.py'),'--workbook',str(p),'--target','Synthetic New Model','--horizon','3']
    if expected:cmd+=['--expected-input-sha256',expected]
    r=subprocess.run(cmd,capture_output=True,text=True,check=False)
    return r.returncode,json.loads(r.stdout)


def run(full):
    with tempfile.TemporaryDirectory(prefix='ai_econ_dynamic_test_') as d:
        root=Path(d); p=root/'DATA FILE.xlsx';workbook(p);original=sha(p)
        assert targets(p)==['Existing Synthetic Model','Synthetic New Model','Short History']
        a=validate(p,'Synthetic New Model',3);assert a['observations']==58 and a['economic_indicators']==1 and a['minimum_history']==49
        assert minimum_history(12)==68
        assert parse_prompt('Forecast Synthetic New Model sales for the next 3 months',p)=='Synthetic New Model'
        assert server.targets_in('Forecast Synthetic New Model sales for the next 3 months',targets(p))==['Synthetic New Model']
        assert not server.targets_in('Forecast Synthetic New Model Plus sales for the next 3 months',targets(p))
        rejects(lambda:validate(p,'Short History',3),'months available')
        rejects(lambda:validate(p,'Synthetic New Model',12),'months available')
        rejects(lambda:validate(p,'Missing',3),'Target not found')
        assert lookup_target('Synthetic New Model')['metadata_status']=='UNCONFIRMED'
        assert metadata(p,'Synthetic New Model')['variables'][0]['metadata_status']=='UNKNOWN'
        stage=root/'selected.xlsx';extract(p,'Synthetic New Model',stage)
        y,x,names,dates,info=read_input(stage);assert len(y)==58 and names==['Synthetic New Economic Indicator'] and info['first_month']=='2021-01'
        assert target_from('Forecast Synthetic New Model sales for the next 3 months')=='SYNTHETIC NEW MODEL'
        assert relevance('SYNTHETIC NEW MODEL','TWO WHEELERS','Synthetic New Model vehicle sales increased.')[0]>0
        assert relevance('SYNTHETIC NEW MODEL','TWO WHEELERS','Motorcycle sales increased.')[0]==0
        assert facts('SYNTHETIC NEW MODEL','TWO WHEELERS','',None,[],'2026-12-16') is None
        def append(w):
            d=dt.date(2025,11,1);w['Y-VARIABLE'].append([d,12400,10234,300]);w['X-VARIABLES'].append([d,135.6])
            w['Y-VARIABLE'].cell(1,5,'Another Synthetic Model');w['Y-VARIABLE'].cell(72,5,1)
        updated=changed(p,append,root/'updated.xlsx');newsha=sha(updated);assert newsha!=original
        assert 'Another Synthetic Model' in targets(updated) and validate(updated,'Synthetic New Model',3)['observations']==59
        assert preflight(p,original)[0]==0
        rc,report=preflight(updated,newsha);assert rc==0 and report['workbook_identity']=='MATCH'
        rc,report=preflight(updated,original);assert rc!=0 and 'Workbook SHA-256 mismatch' in report['errors']
        gap=changed(p,lambda w:setattr(w['Y-VARIABLE']['C25'],'value',None),root/'gap.xlsx');rejects(lambda:validate(gap,'Synthetic New Model',3),'missing months')
        neg=changed(p,lambda w:setattr(w['Y-VARIABLE']['C25'],'value',-1),root/'negative.xlsx');rejects(lambda:validate(neg,'Synthetic New Model',3),'nonnegative')
        duplicate=changed(p,lambda w:setattr(w['Y-VARIABLE']['A25'],'value',w['Y-VARIABLE']['A24'].value),root/'duplicate.xlsx');rejects(lambda:validate(duplicate,'Synthetic New Model',3),'duplicate monthly date')
        colliding=changed(p,lambda w:setattr(w['Y-VARIABLE']['D1'],'value','Synthetic-New-Model'),root/'collision.xlsx');rejects(lambda:targets(colliding),'conflicting sales target')
        oldwork,oldruntime=server.WORKBOOK,server.RUNTIME
        server.WORKBOOK=p;server.RUNTIME=root/'workspace';http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);threading.Thread(target=http.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{http.server_port}'
        def chat(text,upload=None):
            payload={'chat_id':'dataset-test','job_id':uuid.uuid4().hex,'messages':[{'content':text}],'mode':'statistical'}
            if upload:payload['upload_id']=upload
            req=urllib.request.Request(url+'/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=180) as response:events=[json.loads(line) for line in response]
            assert events[-1]['type']=='final',events[-3:];return events[-1]
        try:
            assert 'Synthetic New Model' in chat('List available sales targets')['text']
            assert 'months available' in chat('Forecast Short History sales for the next 3 months')['text']
            if full:
                final=chat('Forecast Synthetic New Model sales for the next 3 months');assert final.get('download') and final.get('chart'),final
                dest=server.RUNTIME/'results'/'Synthetic_New_Model';report=server.load_result(dest,'Synthetic New Model')['report']
                assert report['request']['workbook_sha256']==original and len(report['forecast'])==3 and report['request']['history_end']=='2025-10'
                assert (server.RUNTIME/'dataset_versions'/original/'Synthetic_New_Model_3m.json').is_file()
                with urllib.request.urlopen(url+final['download']['url'],timeout=20) as response:w=load_workbook(io.BytesIO(response.read()),read_only=True)
                assert 'Forecast' in w.sheetnames;w.close()
                print('PASS: full 3-month HTTP forecast, model qualification, chart, Excel export and exact input identity (synthetic data)',flush=True)
                assert 'Please specify' in chat('Forecast Missing Model sales for the next 3 months')['text']
            p.write_bytes(updated.read_bytes());assert 'Another Synthetic Model' in chat('List available sales targets')['text']
            assert 'months available' in chat('Forecast Another Synthetic Model sales for the next 3 months')['text']
            # New workbook content detected immediately; no server restart or old result reused.
            assert server.CONTEXT.get('dataset-test') is None
            req=urllib.request.Request(url+'/api/upload',data=p.read_bytes(),headers={'Content-Type':'application/octet-stream','X-File-Name':'Updated.xlsx'})
            with urllib.request.urlopen(req,timeout=20) as response:uid=json.load(response)['id']
            assert 'Another Synthetic Model' in chat('List available sales targets',uid)['text']
        finally:
            http.shutdown();http.server_close();server.WORKBOOK=oldwork;server.RUNTIME=oldruntime
    print('PASS: dynamic target/indicator discovery, late starts, changed workbook and old-hash rejection, history/duplicate/gap checks, unknown metadata, industry exact-name rules, live target refresh and uploaded workbook routing',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--full-forecast',action='store_true');run(p.parse_args().full_forecast)
