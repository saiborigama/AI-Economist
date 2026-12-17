import hashlib, json, datetime as dt, sys
from industry_mysql import build_databases

def row(doc,a,position,headline,body,date,article_hash):
    return {'document_id':doc,'relative_path':f'TWO WHEELERS/Test/doc{doc}.docx','category':'TWO WHEELERS','sub_category':'Test','version_id':doc,'version_no':1,'file_sha256':str(doc)*64,'document_title':'Test report','report_date':dt.date.fromisoformat(date),'verified_through':'Not specified','verified_at_ist':None,'article_id':a,'position_no':position,'headline':headline,'body':body,'article_sha256':article_hash}

def source(a,label,url):return {'article_id':a,'position_no':1,'source_id':a,'source_label':label,'source_url':url}
a=[row(1,1,1,'Passion registrations','Hero Passion sales 100 units','2026-11-01','a'*64),row(2,2,1,'Passion registrations','Hero Passion sales 100 units','2026-11-02','a'*64),row(1,3,2,'[CONTEXT] Market coverage','Market information','2026-11-01','b'*64),row(2,4,2,'Unlinked','Passion sales 100 units','2026-11-02','c'*64),row(3,5,1,'Future','Passion sales 200 units','2027-01-01','d'*64)]
s=[source(1,'A','https://example.com/a'),source(2,'A','https://example.com/a'),source(4,'No URL',None),source(5,'B','https://example.com/b')]
kb,db=build_databases(a,s)
r=[dict(x) for x in db.execute('SELECT * FROM candidates ORDER BY id')];assert len(r)==4
assert r[0]['duplicate_of'] is None and r[1]['duplicate_of']==r[0]['id'];assert r[2]['status']=='REVIEW_REQUIRED';assert json.loads(r[0]['source_links'])==['https://example.com/a'];assert len(list(db.execute('SELECT * FROM coverage')))==1
fp=hashlib.sha256()
for d in kb.execute("SELECT path,file_sha256,text_sha256 FROM documents WHERE status='OK' ORDER BY path"):fp.update(json.dumps(list(d),ensure_ascii=False).encode())
assert dict(db.execute('SELECT key,value FROM metadata'))['input_fingerprint']==fp.hexdigest()
lookup={(r['document_path'],r['position']):r['role'] for r in db.execute('SELECT document_path,position,role FROM coverage WHERE candidate_id IS NULL')}
rows=list(kb.execute('SELECT d.path,d.category,d.report_date_candidate,p.position,p.text,p.source_links FROM paragraphs p JOIN documents d ON d.id=p.document_id ORDER BY d.path,p.position'));assert len(rows)==1 and len(lookup)==1
kb.close();db.close()
# Verify differing original source content changes fingerprint.
kb2,db2=build_databases(a,[dict(q,source_url='https://example.com/changed') if q['article_id']==1 else q for q in s]);assert dict(db2.execute('SELECT key,value FROM metadata'))['input_fingerprint']!=fp.hexdigest();kb2.close();db2.close()
print('SYNTHETIC ADAPTER TEST PASSED: exact duplicate, missing source, context, fingerprint, coverage')
