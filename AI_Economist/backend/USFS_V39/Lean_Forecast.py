"""Local full statistical run, temporary working files, latest results only."""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from Forecast import parse_prompt
ROOT=Path(__file__).resolve().parent
KEEP=('Forecast_Report.txt','Forecast_Report.json','Forecast_Months.csv','Used_Variables.csv','Historical_Used_Data.csv','Used_Variable_Definitions.csv','Forecast_Request.json','Forecasted_X.csv','Approach_Comparison.csv','Top_30_Model_Forecasts.csv')

def publish(run,dest):
    source=run/'results'
    if json.loads((run/'status.json').read_text())['status']!='PASS_EXECUTION_PILOT':
        raise ValueError('No completed pilot to publish')
    for n in KEEP:
        if not (source/n).is_file():raise ValueError('Missing required result: '+n)
    dest.mkdir(parents=True,exist_ok=True)
    # Replace only known result files. Do not delete user-created files.
    for n in (*KEEP,*(n for n in ('All_Model_Comparison.csv','Eligible_Model_Forecasts.csv','Ensemble_Comparison.csv','Model_Weights.csv') if (source/n).is_file())):
        fd,p=tempfile.mkstemp(prefix='.'+n+'.',dir=dest);os.close(fd)
        try:shutil.copyfile(source/n,p);os.replace(p,dest/n)
        finally:
            if os.path.exists(p):os.unlink(p)

def watch(run,stop):
    last=None
    while not stop.wait(5):
        messages=[]
        for label,p in [('Expanded',run/'baseline/progress.json'),('Legacy',run/'baseline/legacy_42_results/progress.json')]:
            if not p.exists():continue
            try:
                d=json.loads(p.read_text());messages.append(f"{label}: {d['tuning_configurations_completed']}/{d['tuning_configurations_planned']} tuning configurations; {d['x_gate_origins_saved']} X-validation origins; {d['status']}")
            except (OSError,ValueError,KeyError):continue
        msg=' | '.join(messages)
        if msg and msg!=last:print(msg,flush=True);last=msg

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('prompt',nargs='?');p.add_argument('--workbook',default=str(ROOT/'DATA FILE.xlsx'));p.add_argument('--expected-input-sha256');a=p.parse_args()
    try:
        prompt=a.prompt or input('Forecast request: ');work=Path(a.workbook).resolve();target=parse_prompt(prompt,work)
        dest=ROOT/'results'/re.sub(r'[^A-Za-z0-9]+','_',target)
        env=dict(os.environ,USFS_LOCAL_LEAN='1',PYTHONUNBUFFERED='1');env.pop('GROQ_API_KEY',None);env.pop('OPENAI_API_KEY',None);env.pop('GEMINI_API_KEY',None)
        print('Running full statistical baseline. Only the latest final results will be saved.',flush=True)
        with tempfile.TemporaryDirectory(prefix='usfs_v35_') as tmp:
            run=Path(tmp)/'run';cmd=[sys.executable,str(ROOT/'Run_Baseline.py'),'--target',target,'--workbook',str(work),'--out',str(run),'--mode','fresh','--max-seconds','0','--prompt',prompt]
            if a.expected_input_sha256:cmd+=['--expected-input-sha256',a.expected_input_sha256]
            stop=threading.Event();worker=threading.Thread(target=watch,args=(run,stop),daemon=True);worker.start()
            start=time.monotonic()
            try:rc=subprocess.run(cmd,env=env).returncode
            finally:stop.set();worker.join()
            if rc!=0:
                for log in sorted((run/'execution_audit').glob('*.stderr.txt')):
                    tail=log.read_text(encoding='utf-8',errors='replace').strip().splitlines()[-8:]
                    if tail:print('\n'.join(tail))
                for f in (run/'status.json',run/'baseline/status.json'):
                    if f.is_file():print(f.read_text())
                print('No new forecast saved. Any previous completed result is unchanged.');return rc
            publish(run,dest)
            print((dest/'Forecast_Report.txt').read_text(encoding='utf-8'))
            print(f'Completed in {time.monotonic()-start:.1f} seconds. Results: {dest}')
        return 0
    except KeyboardInterrupt:
        print('\nCancelled. Start a new run next time; lean mode has no resume files.');return 130
    except (OSError,ValueError) as e:print('BLOCKED_OR_FAILED:',e);return 1
if __name__=='__main__':raise SystemExit(main())
