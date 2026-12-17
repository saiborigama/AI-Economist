"""Atomic per-origin journal and bounded cooperative execution; no model changes."""
import hashlib,json,os,platform,time,sys,tempfile
from pathlib import Path
from importlib.metadata import version,PackageNotFoundError
class Paused(Exception): pass

def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(v):return hashlib.sha256(canonical(v)).hexdigest()
def file_sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def atomic(p,v):
    # Windows readers or filesystem scanners can briefly block replacement.
    # Keep atomic publication; never truncate or bypass a failed destination write.
    p=Path(p);tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=p.parent,
                                         prefix=p.name+'.',suffix='.tmp',delete=False) as f:
            tmp=Path(f.name)
            json.dump(v,f,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
        for attempt in range(12):
            try:
                os.replace(tmp,p)
                break
            except PermissionError as exc:
                if getattr(exc,'winerror',None) not in (5,32,33) or attempt==11:
                    raise
                time.sleep(min(0.5,0.025*(2**attempt)))
    finally:
        if tmp is not None:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass  # Do not mask the original write error.
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def require(ok,msg):
    if not ok:raise ValueError(msg)
def add_args(p):
    p.add_argument('--resume',action='store_true');p.add_argument('--max-seconds',type=float,default=0,help='Cooperative budget; 0 = unlimited. Checked between origin fits.')
    p.add_argument('--max-new-origins',type=int,default=0,help='Optional count limit per invocation; 0 = unlimited.')
def init(a,out,root,kind):
    return Journal(a,out,root,kind)
class Journal:
    def __init__(self,a,out,root,kind):
        self.a=a;self.out=Path(out);self.root=Path(root);self.start=time.monotonic();self.new=0;self.reused=0
        self.lean=os.environ.get('USFS_LOCAL_LEAN')=='1';self.payloads={};self.counts={};self.tuning=0;self.evaluation=0;self.gate_count=0;self.screen_count=0;self.last_progress=-1e9
        if self.lean:require(not a.max_seconds and not a.max_new_origins,'Local lean mode requires an uninterrupted run; use audit mode for bounded batches')
        require(a.max_seconds>=0 and a.max_new_origins>=0,'Negative batch budget')
        self.out.mkdir(parents=True,exist_ok=True)
        self.lock=(self.out/'.run.lock').open('a+b')
        try:
            if os.name=='nt':
                import msvcrt
                self.lock.seek(0,2)
                if self.lock.tell()==0:self.lock.write(b'0');self.lock.flush()
                self.lock.seek(0);msvcrt.locking(self.lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise ValueError('Another process owns this run directory') from None
        args={k:v for k,v in vars(a).items() if k not in ('out','workbook','resume','max_seconds','max_new_origins','expected_input_sha256')}
        config=read(self.root/'Universal_Config.json');names=list(config['packages'])+['lightgbm','catboost']
        packages={}
        for n in names:
            try:packages[n]=version(n)
            except PackageNotFoundError:packages[n]='NOT_INSTALLED'
        for name,expected in read(self.root/'Package_File_Hashes.json').items():
            path=self.root/name;require(path.is_file() and path.stat().st_size==expected['bytes'] and file_sha(path)==expected['sha256'],'Package integrity failure: '+name)
        self.identity={'format':1,'kind':kind,'args':args,'input_sha256':file_sha(a.workbook),'manifest_sha256':file_sha(self.root/'Package_File_Hashes.json'),'platform':platform.platform(),'machine':platform.machine(),'python':platform.python_version(),'packages':packages,'search_policy':'V37_PROGRESSIVE_2' if os.environ.get('USFS_PROGRESSIVE')=='1' else 'V35_FULL'}
        self.path=self.out/'checkpoint_identity.json'
        if self.path.exists():
            require(not self.lean,'Local lean mode cannot resume an interrupted run')
            require(a.resume,'Existing run: pass --resume');require(read(self.path)==self.identity,'Checkpoint identity mismatch: use a NEW output directory (input, settings, package or runtime changed)')
        else:
            require(not any(x.name!='.run.lock' for x in self.out.iterdir()),'Existing non-checkpoint run: choose a new output directory')
            atomic(self.path,self.identity)
        self.records=self.out/'checkpoints';self.records.mkdir(exist_ok=True)
        self.plan=None
    def set_plan(self,plan):
        self.plan=plan;path=self.out/'checkpoint_plan.json'
        if path.exists():require(read(path)==plan,'Candidate/origin plan changed')
        else:atomic(path,plan)
        self.progress('RUNNING')
    def progress(self,state):
        # Count saved tuning-origin records; distinguish completed configurations from starts.
        if self.lean:
            now=time.monotonic()
            if state=='RUNNING' and now-self.last_progress<2:return
            self.last_progress=now
            counts,tuning,evaluation,gate_count=self.counts,self.tuning,self.evaluation,self.gate_count
        else:
            counts={};tuning=0;evaluation=0;gate_count=0
            for f in self.records.glob('*.json'):
                prefix=f.name.split('_',2)
                if prefix[0]=='T':counts[prefix[1]]=counts.get(prefix[1],0)+1;tuning+=1
                elif prefix[0]=='E':evaluation+=1
                elif prefix[0]=='G':gate_count+=1
        plan=self.plan or (read(self.out/'checkpoint_plan.json') if (self.out/'checkpoint_plan.json').exists() else {})
        n=len(plan.get('tuning_origins',[]));total=len(plan.get('candidates',[]))
        atomic(self.out/'progress.json',{'status':state,'screen_origins_completed':self.screen_count,'tuning_configurations_planned':total,'tuning_configurations_completed':sum(v==n for v in counts.values()) if n else 0,'tuning_origins_saved':tuning,'tuning_origins_planned':n*total,'evaluation_origins_saved':evaluation,'x_gate_origins_saved':gate_count,'new_origins_this_invocation':self.new,'reused_origins_this_invocation':self.reused,'elapsed_seconds_this_invocation':round(time.monotonic()-self.start,3),'forecast_available':state=='PASS_EXECUTION_PILOT','production_approved':False})
    def remaining(self):return max(0,self.a.max_seconds-(time.monotonic()-self.start)) if self.a.max_seconds else 0
    def check(self):
        if (self.a.max_seconds and self.remaining()<=0) or (self.a.max_new_origins and self.new>=self.a.max_new_origins):raise Paused('Batch budget reached; resume same command and output directory')
    def get(self,window,candidate,origin,fn):
        key=[window,candidate,origin];tag='T' if window=='TUNING' else 'E' if window=='EVALUATION' else 'G' if window=='X_GATE' else 'F'
        if self.lean:
            k=tuple(key)
            if k in self.payloads:
                self.reused+=1;return json.loads(self.payloads[k])
            self.check();payload=fn();self.payloads[k]=canonical(payload);self.new+=1
            if tag=='T':self.counts[candidate]=self.counts.get(candidate,0)+1;self.tuning+=1
            elif tag=='E':self.evaluation+=1
            elif tag=='G':self.gate_count+=1
            elif window=='SCREEN':self.screen_count+=1
            if self.new%10==0:self.progress('RUNNING')
            return payload
        path=self.records/(tag+'_'+digest(candidate)[:20]+'_'+digest(key)+'.json')
        if path.exists():
            item=read(path);require(item['key']==key and item['identity_sha256']==digest(self.identity) and item['payload_sha256']==digest(item['payload']),'Checkpoint corrupted: '+path.name)
            self.reused+=1;return item['payload']
        self.check();payload=fn();atomic(path,{'key':key,'identity_sha256':digest(self.identity),'payload_sha256':digest(payload),'payload':payload});self.new+=1
        if self.new%10==0:self.progress('RUNNING')
        return payload
