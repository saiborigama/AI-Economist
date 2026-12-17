"""Local integration and contract tests for the Core 20 upgrade; no network services."""
import copy, json, os, tempfile, threading, urllib.request, uuid, zipfile
from pathlib import Path
from http.server import ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
import server
import public_research
from model_display import model_name
from attachment_reader import inspect
from Dataset_Validation import sha
from Integrated_X_Gate import common_anchor, logical_variants

def run():
    profile=json.loads((server.ENGINE/'Automobile_Model_Profile.json').read_text())
    catalog={r['id']:r for r in json.loads((server.ENGINE/'Expanded_Model_Catalog.json').read_text())}
    ids=profile['model_ids'];assert len(ids)==len(set(ids))==20
    assert sum(catalog[i]['uses_x'] for i in ids)==15
    assert all(catalog[i]['mode'] in ('IMPLEMENTED','OPTIONAL') for i in ids)
    assert 'SARIMAX' in model_name('M26|SARIMAX|THEME')
    assert 'Selected forecasting model' not in model_name('LEGACY|RIDGE_RECURSIVE_Y|annual_change|10|False')
    assert model_name('M42|ELASTIC|PEARSON')!=model_name('M42|ELASTIC|THEME')
    assert 'ensemble' in model_name('ADAPTIVE|SIMPLE_AVERAGE').lower()
    raw={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':'Public report shows a demand change.'}]},'groundingMetadata':{'groundingChunks':[{'web':{'uri':'https://example.org/report','title':'Test source'}}],'groundingSupports':[{'segment':{'endIndex':36},'groundingChunkIndices':[0]}]}}]}
    assert 'https://example.org/report' in public_research.render_response(raw)
    bad=copy.deepcopy(raw);bad['candidates'][0].pop('groundingMetadata');assert public_research.render_response(bad) is None
    # Logical gate: a complete economic assessment may reject a statistically
    # correlated variable. Unassessed predictors never qualify in economic mode.
    old=os.environ.get('USFS_LOGIC_GUIDANCE')
    os.environ['USFS_LOGIC_GUIDANCE']=json.dumps({'2':'HIGH','3':'LOW','4':'MEDIUM'})
    try:
        variants=list(logical_variants({'slot':[0,1,2]},lambda _:1))
        assert variants and all(1 not in m['slot'] for _,m in variants)
    finally:
        if old is None:os.environ.pop('USFS_LOGIC_GUIDANCE',None)
        else:os.environ['USFS_LOGIC_GUIDANCE']=old
    with tempfile.TemporaryDirectory(prefix='core20_tests_') as td:
        tmp=Path(td)
        csvfile=tmp/'sample.csv';csvfile.write_text('Month,Sales\nJan,10\nFeb,20\n',encoding='utf-8')
        record=inspect(csvfile);assert record['sheets'][0]['columns'][1]['sum']==30
        txt=tmp/'sample.txt';txt.write_text('Rural credit supports affordability. Other information.',encoding='utf-8')
        assert inspect(txt)['kind']=='document'
        doc=tmp/'sample.docx'
        with zipfile.ZipFile(doc,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Document test</w:t></w:r></w:p></w:body></w:document>')
        assert inspect(doc)['text']=='Document test'
        # Run two same-target requests against real HTTP handlers concurrently,
        # with a stored historical result substituted for expensive numerical fits.
        fixture=server.load_result(server.ROOT/'industry'/'baseline','Activa')
        fixture['report']['request']['workbook_sha256']=sha(server.WORKBOOK)
        fixture['display_model']=model_name(fixture['report']['pilot_model'])
        fixture['display_members']=[model_name(m) for m in fixture['report'].get('ensemble_selection',{}).get('selected',{}).get('members',[])]
        fixture['source_name']='Historical fixture for software test'
        barrier=threading.Barrier(2); paths=[]; old_execute=server.execute; old_runtime=server.RUNTIME
        old_assess=server.dynamic_industry.assess
        server.RUNTIME=tmp/'workspace'
        def fake(target,text,emit,mode,workbook,runtime,stop,source_name,horizon):
            paths.append(runtime);barrier.wait(timeout=15)
            assert target=='Activa' and horizon==3
            return copy.deepcopy(fixture)
        server.execute=fake
        server.dynamic_industry.assess=lambda *a,**kw:{'status':'LOCAL_ONLY','message':'Test fixture only.'}
        http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{http.server_port}'
        def post(chat,question,uid=None,job=None):
            data={'chat_id':chat,'job_id':job or uuid.uuid4().hex,'messages':[{'role':'user','content':question}],'mode':'statistical','upload_id':uid}
            request=urllib.request.Request(url+'/api/chat',data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(request,timeout=30) as resp:return [json.loads(l) for l in resp.read().splitlines()]
        try:
            with ThreadPoolExecutor(2) as pool:
                a=pool.submit(post,'testA','Forecast Activa sales for the next 3 months')
                b=pool.submit(post,'testB','Forecast Activa sales for the next 3 months')
                aa=a.result();bb=b.result()
            assert len(paths)==2 and len(set(paths))==2
            assert all(any(x['type']=='final' and x.get('download') for x in out) for out in (aa,bb)),(aa,bb)
            assert aa[-1]['download']['url']!=bb[-1]['download']['url']
            request=urllib.request.Request(url+'/api/upload',data=csvfile.read_bytes(),headers={'Content-Type':'application/octet-stream','X-File-Name':'sample.csv'})
            with urllib.request.urlopen(request,timeout=10) as resp:uid=json.load(resp)['id']
            out=post('fileChat','Show Sales total',uid)
            assert '30.00' in out[-1]['text'] and out[-1]['type']=='final'
            request=urllib.request.Request(url+'/api/upload',data=txt.read_bytes(),headers={'Content-Type':'application/octet-stream','X-File-Name':'sample.txt'})
            with urllib.request.urlopen(request,timeout=10) as resp:uid=json.load(resp)['id']
            out=post('docChat','What does rural credit support?',uid)
            assert 'Rural credit supports affordability' in out[-1]['text']
        finally:
            http.shutdown();http.server_close();server.RUNTIME=old_runtime;server.execute=old_execute;server.dynamic_industry.assess=old_assess
            server.CONTEXT.clear();server.CHAT_UPLOAD.clear()
    print('PASS_CORE20: catalog, distinct display labels, logical variants, citation validation, CSV/Word/text, concurrent same-target HTTP requests and separate downloads')
if __name__=='__main__':run()
