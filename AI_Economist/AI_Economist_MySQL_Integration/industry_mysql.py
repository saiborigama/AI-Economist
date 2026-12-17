"""Read-only MySQL adapter for the existing V4.0 research retrieval interface.

The two SQLite connections returned here are transient in-memory representations,
not persistent files or copies of the old SQLite research database.
"""
import collections
import datetime as dt
import hashlib
import json
import os
import sqlite3
from urllib.parse import urlsplit

VERSION = 'mysql-adapter-1.0.0'
PREFIXES = ('[CONTEXT] ', '[COVERAGE] ', '[NO NEW DEVELOPMENT] ', '[DOCUMENT SOURCES] ')
LATEST = '''FROM documents d
JOIN sub_categories sc ON sc.sub_category_id=d.sub_category_id
JOIN categories c ON c.category_id=sc.category_id
JOIN document_versions v ON v.document_id=d.document_id
 AND v.version_no=(SELECT MAX(v2.version_no) FROM document_versions v2 WHERE v2.document_id=d.document_id)
JOIN articles a ON a.version_id=v.version_id'''
ARTICLES_SQL = '''SELECT d.document_id,d.relative_path,c.name category,sc.name sub_category,
 v.version_id,v.version_no,v.file_sha256,v.title document_title,v.report_date,v.verified_through,
 v.verified_at_ist,a.article_id,a.position_no,a.headline,a.body,a.article_sha256 ''' + LATEST + '''
 ORDER BY d.relative_path,a.position_no,a.article_id'''
SOURCES_SQL = '''SELECT s.article_id,s.position_no,s.source_id,s.source_label,s.source_url ''' + LATEST + '''
 JOIN article_sources s ON s.article_id=a.article_id ORDER BY s.article_id,s.position_no,s.source_id'''


def canonical(o):
    return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str)


def digest(o):
    return hashlib.sha256(canonical(o).encode('utf-8')).hexdigest()


def valid_url(value):
    if not isinstance(value,str):return False
    try:
        p=urlsplit(value.strip());return p.scheme.lower() in ('http','https') and bool(p.hostname) and not p.username and not p.password
    except ValueError:return False


def config():
    password=os.getenv('AI_ECONOMIST_MYSQL_PASSWORD')
    if not password:raise ValueError('MySQL password missing: set AI_ECONOMIST_MYSQL_PASSWORD in the current process.')
    try:port=int(os.getenv('AI_ECONOMIST_MYSQL_PORT','3306'))
    except ValueError:raise ValueError('Invalid MySQL port') from None
    if not 1<=port<=65535:raise ValueError('Invalid MySQL port')
    return dict(host=os.getenv('AI_ECONOMIST_MYSQL_HOST','localhost'),port=port,
                user=os.getenv('AI_ECONOMIST_MYSQL_USER','industry_user'),password=password,
                database='industry_intelligence',connection_timeout=15,autocommit=False)


def snapshot():
    try:import mysql.connector as connector
    except ImportError:raise ValueError('mysql-connector-python is not installed in the backend Python environment.') from None
    cn=None
    try:
        cn=connector.connect(**config())
        cn.start_transaction(consistent_snapshot=True,isolation_level='REPEATABLE READ',readonly=True)
        with cn.cursor(dictionary=True) as cur:
            cur.execute('SELECT COUNT(*) AS documents FROM documents');expected=cur.fetchone()['documents']
            cur.execute(ARTICLES_SQL);articles=cur.fetchall()
            cur.execute(SOURCES_SQL);sources=cur.fetchall()
        if len({a['document_id'] for a in articles})!=expected:
            raise ValueError('One or more documents have no latest version or stored articles.')
        return articles,sources
    except connector.Error as exc:
        # Do not print credentials, connection strings, query values or raw exceptions.
        raise ValueError('MySQL read-only retrieval failed; error code '+str(exc.errno or 'unknown')) from None
    finally:
        if cn is not None:
            try:cn.rollback()
            finally:cn.close()


def build_databases(articles,sources):
    """Map actual report/article rows to the existing deterministic retrieval contract."""
    if not articles:raise ValueError('MySQL contains no current research articles.')
    by_source=collections.defaultdict(list)
    seen_ids=set()
    for a in articles:
        if a['article_id'] in seen_ids:raise ValueError('Duplicate latest article ID')
        seen_ids.add(a['article_id'])
    for s in sources:
        if s['article_id'] not in seen_ids:raise ValueError('Source without matching latest article')
        by_source[s['article_id']].append({'position_no':s['position_no'],'source_label':s['source_label'],'source_url':s['source_url']})
    # Keep all latest documents and all rows, including context, in the input fingerprint.
    docs={};path_ids={};grouped=collections.defaultdict(list)
    for a in articles:
        meta={k:a[k] for k in ('document_id','relative_path','category','sub_category','version_id','version_no','file_sha256','document_title','report_date','verified_through','verified_at_ist')}
        did=a['document_id'];path=a['relative_path']
        if did in docs and docs[did]!=meta:raise ValueError('Multiple latest versions for a document')
        if path in path_ids and path_ids[path]!=did:raise ValueError('Duplicate current document path')
        if not isinstance(a['position_no'],int) or a['position_no']<1:raise ValueError('Invalid article position')
        if not a['headline'] or not a['body'] or not a['article_sha256']:raise ValueError('Incomplete stored article')
        docs[did]=meta;path_ids[path]=did;grouped[did].append(a)
    kb=sqlite3.connect(':memory:');db=sqlite3.connect(':memory:')
    kb.row_factory=db.row_factory=sqlite3.Row
    try:
        kb.executescript('''CREATE TABLE documents(id INTEGER PRIMARY KEY,path TEXT,category TEXT,report_date_candidate TEXT,file_sha256 TEXT,text_sha256 TEXT,status TEXT);
        CREATE TABLE paragraphs(document_id INTEGER,position INTEGER,text TEXT,source_links TEXT,PRIMARY KEY(document_id,position));''')
        db.executescript('''CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE candidates(id TEXT PRIMARY KEY,category TEXT,document_path TEXT,document_sha256 TEXT,start_position INTEGER,end_position INTEGER,title TEXT,evidence_text TEXT,flags TEXT,report_date_candidate TEXT,duplicate_of TEXT,status TEXT,source_links TEXT,driver_tags TEXT,article_sha256 TEXT,version_no INTEGER,sub_category TEXT,source_records TEXT);
        CREATE TABLE coverage(document_path TEXT,position INTEGER,role TEXT,candidate_id TEXT,PRIMARY KEY(document_path,position));''')
        for did,meta in sorted(docs.items(),key=lambda kv:kv[1]['relative_path']):
            group=sorted(grouped[did],key=lambda a:(a['position_no'],a['article_id']))
            if len({a['position_no'] for a in group})!=len(group):raise ValueError('Duplicate article position in latest document')
            h=digest({'adapter':VERSION,'metadata':meta,'articles':[dict(a,sources=by_source[a['article_id']]) for a in group]})
            date=meta['report_date'];date=date.isoformat() if isinstance(date,dt.date) else str(date or '')
            kb.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?)',(did,meta['relative_path'],meta['category'],date,meta['file_sha256'],h,'OK'))
        duplicates={}
        # Earliest dated, source-bearing copy is the canonical exact duplicate. No future copy supersedes an earlier report.
        def context(a):return next((p[1:-2] for p in PREFIXES if a['headline'].startswith(p)),None)
        def links(a):return list(dict.fromkeys(s['source_url'].strip() for s in by_source[a['article_id']] if valid_url(s['source_url'])))
        def date_str(a):
            date=a['report_date'];return date.isoformat() if isinstance(date,dt.date) else str(date or '')
        for a in sorted(articles,key=lambda a:(not bool(links(a)),date_str(a) or '9999-12-31',a['relative_path'],a['position_no'],a['article_id'])):
            url=links(a);role=context(a);pos=a['position_no'];date=date_str(a)
            txt=a['headline']+'\n'+a['body'];path=a['relative_path']
            if role:
                kb.execute('INSERT INTO paragraphs VALUES(?,?,?,?)',(a['document_id'],pos,txt,canonical(url)))
                db.execute('INSERT INTO coverage VALUES(?,?,?,NULL)',(path,pos,'MYSQL_'+role.replace(' ','_')))
                continue
            eid='MYSQL-A'+str(a['article_id']).zfill(20)
            # Canonical exact-content hash matches the importer's normalized headline/body digest.
            key=a['article_sha256'];duplicate=duplicates.get(key);flags=['MYSQL_ARTICLE_POSITION_NOT_WORD_PARAGRAPH','SOURCE_PUBLICATION_DATE_UNVERIFIED','DRIVER_TAGS_NOT_EXTRACTED']
            if not url:flags.append('NO_USABLE_HTTP_SOURCE_URL')
            elif key not in duplicates:duplicates[key]=eid
            db.execute('INSERT INTO candidates VALUES('+','.join('?'*18)+')',(
                eid,a['category'],path,a['file_sha256'],pos,pos,a['headline'],txt,canonical(flags),date,duplicate,
                'REVIEW_REQUIRED' if not url else 'OK',canonical(url),'[]',a['article_sha256'],a['version_no'],a['sub_category'],canonical(by_source[a['article_id']])) )
        fp=hashlib.sha256()
        for d in kb.execute("SELECT path,file_sha256,text_sha256 FROM documents WHERE status='OK' ORDER BY path"):
            fp.update(json.dumps(list(d),ensure_ascii=False).encode())
        db.execute('INSERT INTO metadata VALUES(?,?)',('input_fingerprint',fp.hexdigest()))
        kb.commit();db.commit();return kb,db
    except BaseException:
        kb.close();db.close();raise


def load_databases():
    return build_databases(*snapshot())
