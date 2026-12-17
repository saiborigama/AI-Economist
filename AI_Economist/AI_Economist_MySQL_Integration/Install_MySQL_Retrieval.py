"""Check or install the opt-in adapter while preserving the original SQLite path."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import sys


def sha(b):return hashlib.sha256(b).hexdigest()

def replace_once(s,old,new):
    if s.count(old)!=1:raise ValueError('Expected exactly one unchanged code anchor: '+old[:100])
    return s.replace(old,new,1)


def patch_retrieval(s):
    s=replace_once(s,'import argparse, collections, datetime as dt, hashlib, json, re, sqlite3, sys','import argparse, collections, datetime as dt, hashlib, json, os, re, sqlite3, sys')
    old=" kb=read_db(root/'02_Knowledge_Base'/'Industry_Knowledge.db');db=read_db(root/'03_Industry_Events'/'Industry_Event_Candidates.db')"
    new=""" mode=os.getenv('AI_ECONOMIST_RESEARCH_SOURCE','sqlite').strip().lower()
 if mode not in ('sqlite','mysql'):raise ValueError('Unknown AI_ECONOMIST_RESEARCH_SOURCE')
 mysql_mode=mode=='mysql'
 if mysql_mode:
  from industry_mysql import load_databases
  kb,db=load_databases()
 else:
  kb=read_db(root/'02_Knowledge_Base'/'Industry_Knowledge.db');db=read_db(root/'03_Industry_Events'/'Industry_Event_Candidates.db')"""
    s=replace_once(s,old,new)
    old="   rows.append(item);details[r['id']]=r['evidence_text'];cats[r['category']]+=1;counts[t]+=1"
    new="""   if mysql_mode:
    item.update({'source_mode':'mysql','paragraphs':[None,None],'article_position':r['start_position'],'article_sha256':r['article_sha256'],'version_no':r['version_no'],'sub_category':r['sub_category'],'source_records':json.loads(r['source_records'])})
    if 'NO_USABLE_HTTP_SOURCE_URL' in flags:item['withheld_reasons'].append('NO_USABLE_HTTP_SOURCE_URL');item['queue_status']='WITHHELD'
   rows.append(item);details[r['id']]=r['evidence_text'];cats[r['category']]+=1;counts[t]+=1"""
    s=replace_once(s,old,new)
    s=replace_once(s,"  found.sort(key=lambda r:(-r['score'],r['document_path'],r['position']))", "  if mysql_mode:\n   for r in found:r['position_kind']='ARTICLE_POSITION_NOT_WORD_PARAGRAPH'\n  found.sort(key=lambda r:(-r['score'],r['document_path'],r['position']))")
    s=replace_once(s,"root/'05_Test_Results'/'Step04')/target", "root/'05_Test_Results'/('Step04_MySQL' if mysql_mode else 'Step04'))/target")
    old="  dump(out/'Step04_Summary.json',summary);print(json.dumps(summary,indent=2));return summary"
    new="""  if mysql_mode:
   summary.update({'source_mode':'mysql','current_document_count':kb.execute('SELECT COUNT(*) FROM documents').fetchone()[0],'context_records_scanned':seen,'supplementary_context_matches_for_review':len(found),'unassigned_paragraphs_scanned':0,'supplementary_matches_for_review':0})
   summary['limitations'].extend(['Latest imported document versions only; earlier Word paragraph positions are not stored.','Context remains manual-review only. Exact article hash duplicates and evidence without usable HTTP(S) URLs are withheld. Original source labels remain in the audit record.','Structured article boundaries differ from historical SQLite candidate boundaries; replay with SQLite for like-for-like historical comparison.','No independent source publication-date or accuracy verification is performed by the adapter.'])
  dump(out/'Step04_Summary.json',summary);print(json.dumps(summary,indent=2));return summary"""
    return replace_once(s,old,new)


def patch_dynamic(s):
    old=" if not root.is_dir():return {'status':'NO_DATABASE','message':'Industry research is not connected for this request.'}"
    new=" if not root.is_dir() and os.getenv('AI_ECONOMIST_RESEARCH_SOURCE','sqlite').strip().lower()!='mysql':return {'status':'NO_DATABASE','message':'Industry research is not connected for this request.'}"
    return replace_once(s,old,new)


def transformed(path,patch):
    raw=path.read_bytes();bom=raw.startswith(b'\xef\xbb\xbf');s=raw.decode('utf-8-sig');crlf='\r\n' in s;s=s.replace('\r\n','\n')
    result=patch(s);compile(result,str(path),'exec');new=result.replace('\n','\r\n') if crlf else result
    return raw,new.encode('utf-8-sig' if bom else 'utf-8')


def main():
    p=argparse.ArgumentParser();p.add_argument('--backend',type=Path,required=True);mode=p.add_mutually_exclusive_group(required=True);mode.add_argument('--check',action='store_true');mode.add_argument('--install',action='store_true');args=p.parse_args()
    root=args.backend.resolve();src=Path(__file__).resolve().parent
    if not (root/'server.py').is_file() or not (root/'USFS_V39').is_dir():raise ValueError('Not the expected AI Economist backend directory')
    planned=[]
    for name,patch in [('industry_retrieval.py',patch_retrieval),('dynamic_industry.py',patch_dynamic)]:
        path=root/name;raw,new=transformed(path,patch);backup=path.with_name(path.name+'.before_mysql.bak')
        if backup.exists():raise ValueError('Existing backup found; stop to avoid replacing a previous integration: '+backup.name)
        planned.append((path,raw,new,backup));print('Compatible:',name,'SHA256:',sha(raw))
    added={name:(src/name).read_bytes() for name in ('industry_mysql.py','Test_MySQL_Retrieval.py')}
    for name,raw in added.items():
        compile(raw,name,'exec')
        if (root/name).exists():raise ValueError('Target file already exists: '+name)
    if args.check:
        try:
            import mysql.connector
            print('Backend MySQL connector:',mysql.connector.__version__)
        except ImportError:print('Backend MySQL connector: NOT INSTALLED')
        print('PATCH COMPATIBILITY PASSED; no files changed.');return
    # Verify all assumptions before writing. Preserve exact originals; rollback on a failed installation.
    made_backups=[];written=[];new_files=[]
    try:
        for path,raw,new,backup in planned:
            if path.read_bytes()!=raw:raise ValueError('Backend file changed during install')
            with backup.open('xb') as f:f.write(raw)
            made_backups.append(backup)
        for name,raw in added.items():
            path=root/name
            with path.open('xb') as f:f.write(raw)
            new_files.append(path)
        for path,raw,new,backup in planned:
            written.append((path,raw));tmp=path.with_name(path.name+'.mysql_patch.tmp')
            with tmp.open('xb') as f:f.write(new)
            os.replace(tmp,path)
        print('PATCH INSTALLED; original files backed up; SQLite remains default. No database writes.')
    except BaseException:
        for path,raw in written:path.write_bytes(raw)
        for path in new_files:path.unlink(missing_ok=True)
        for path in made_backups:path.unlink(missing_ok=True)
        raise

if __name__=='__main__':
    try:main()
    except Exception as exc:print('BLOCKED:',str(exc),file=sys.stderr);sys.exit(1)
