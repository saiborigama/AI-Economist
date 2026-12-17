"""Share only completed qualification artifacts for the default workbook across chats.
No shared chat outputs, uploaded documents, credentials or industry research results.
Engine validation remains authoritative; copies are only candidate reuse inputs.
"""
import hashlib,json,os,threading,tempfile
from pathlib import Path
from contextlib import contextmanager
_LOCKS=[threading.Lock() for _ in range(64)]
def key_for(workbook_hash,target,horizon,mode,authorized,package_hash):
    payload=[workbook_hash,target,horizon,mode,bool(authorized),package_hash]
    return hashlib.sha256(json.dumps(payload,separators=(',',':')).encode()).hexdigest()
def atomic_copy(src,dst):
    data=src.read_bytes()
    # Parse before copying malformed/truncated state.
    json.loads(data)
    dst.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.qualification-',dir=dst.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data)
        os.replace(tmp,dst)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def files(target):
    import re
    stem=re.sub(r'[^A-Za-z0-9]+','_',target)
    return [Path('Qualified_Models')/(stem+'.json'),Path('Economic_Assessments')/(stem+'.json')]
@contextmanager
def shared_slot(root,key,stop,heartbeat):
    lock=_LOCKS[int(key[:8],16)%len(_LOCKS)]
    while not lock.acquire(timeout=.5):
        if stop and stop.is_set():raise InterruptedError('Stopped')
        heartbeat()
    try:
        if stop and stop.is_set():raise InterruptedError('Stopped')
        yield root/key
    finally:lock.release()
def restore(slot,runtime,target):
    copied=[]
    for rel in files(target):
        p=slot/rel;dest=runtime/rel
        if p.is_file() and not dest.exists():
            try:atomic_copy(p,dest);copied.append(rel.parent.name)
            except (ValueError,OSError):pass
    return copied
def publish(slot,runtime,target,report):
    # Only valid completed model state with a healthy reusable qualification.
    for rel in files(target):
        if rel.parent.name=='Qualified_Models' and report.get('reusable_qualification') is not True:continue
        if rel.parent.name=='Economic_Assessments' and report.get('economic_intelligence',{}).get('status') not in ('LIVE','CACHED'):continue
        p=runtime/rel
        if not p.is_file():continue
        try:atomic_copy(p,slot/rel)
        except (ValueError,OSError):pass
