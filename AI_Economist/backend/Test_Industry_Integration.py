"""Local HTTP replay and safety tests using the actual supplied pilot; not a fresh forecast."""
import io,json,os,shutil,tempfile,threading,urllib.request,uuid,zipfile
from pathlib import Path
from openpyxl import load_workbook
import server,industry_bridge
from http.server import ThreadingHTTPServer

def main():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);server.RUNTIME=root/'workspace'
        original=industry_bridge.ROOT
        external=root/'external'; dest=external/'05_Test_Results/Step08B/ACTIVA/2026-12-15';shutil.copytree(original/'pilot',dest)
        old=os.environ.get('INDUSTRY_INTELLIGENCE_ROOT');os.environ['INDUSTRY_INTELLIGENCE_ROOT']=str(external)
        try:
            h,b,a=industry_bridge.bundle();assert h['experimental_revised_total_units']==745125
            d=industry_bridge.replay(server.load_result,server.WORKBOOK)
            wrong=root/'wrong.xlsx';wrong.write_bytes(b'not the original workbook');assert not industry_bridge.attach(d,wrong)
            base=root/'changed';shutil.copytree(original/'baseline',base);p=base/'Baseline_Handoff.json';v=json.loads(p.read_text());v['forecast'][0]['raw_units']+=.1;p.write_text(json.dumps(v));d['path']=str(base);assert not industry_bridge.attach(d,server.WORKBOOK)
            p=dest/'Industry_Revision_Handoff.json';saved=p.read_bytes();p.write_bytes(saved+b' ')
            try:industry_bridge.bundle()
            except ValueError:pass
            else:raise AssertionError('Modified external file accepted')
            p.write_bytes(saved)
            http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);threading.Thread(target=http.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{http.server_port}'
            def chat(text):
                req=urllib.request.Request(url+'/api/chat',data=json.dumps({'chat_id':'pilot-test','job_id':uuid.uuid4().hex,'messages':[{'content':text}],'mode':'statistical'}).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req,timeout=15) as response:result=[json.loads(line) for line in response]
                assert result[-1]['type']=='final',result
                return result[-1]
            try:
                result=chat('Show saved Activa industry outlook');assert '745,125' in result['text'] and '750,675' in result['text'] and 'not a new forecast run' in result['text']
                with urllib.request.urlopen(url+result['download']['url'],timeout=15) as response:w=load_workbook(io.BytesIO(response.read()))
                assert w['Forecast']['B8'].value==750675 and w['Industry scenario']['E5'].value==745125
                assert 'experimental' in chat('Why the industry adjustment?')['text'].lower()
                assert 'historical holdout' in chat('What is the accuracy?')['text'].lower()
            finally:http.shutdown();http.server_close()
        finally:
            if old is None:os.environ.pop('INDUSTRY_INTELLIGENCE_ROOT',None)
            else:os.environ['INDUSTRY_INTELLIGENCE_ROOT']=old
    print('PASS: external connection, changed input rejection, HTTP chat, Excel download and follow-ups')
if __name__=='__main__':main()
