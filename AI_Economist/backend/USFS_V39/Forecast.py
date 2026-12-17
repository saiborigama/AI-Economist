"""Local prompt entry point. No LLM/API. Fresh by default; explicit resume only."""
import argparse,json,re,subprocess,sys,hashlib
from datetime import datetime
from pathlib import Path
from openpyxl import load_workbook
from Forecast_By_Name import norm
from Dataset_Validation import targets, validate
ROOT=Path(__file__).resolve().parent

def parse_prompt(prompt,workbook):
    m=re.fullmatch(r'\s*forecast\s+(.+?)\s+for\s+(?:the\s+)?next\s+(\d+)\s+months?\s*[.!]?\s*',prompt,re.I)
    if not m:raise ValueError('Use: Forecast Two Wheelers sales for the next 3 months')
    horizon=int(m[2])
    if not 1<=horizon<=12:raise ValueError('Forecast horizon must be between 1 and 12 months')
    target=m[1].strip();headers=targets(workbook)
    matches=[n for n in headers if norm(n)==norm(target)]
    if not matches:
        target=re.sub(r'\s+sales$','',target,flags=re.I).strip()
        matches=[n for n in headers if norm(n)==norm(target)]
    if not matches:
        aliases={'honda activa':'Activa','hero passion':'Passion','maruti swift':'Swift'}
        target=aliases.get(norm(target),target)
        matches=[n for n in headers if norm(n)==norm(target)]
    if len(matches)!=1:raise ValueError('Target not available. Available: '+', '.join(headers))
    validate(workbook,matches[0],horizon)
    return matches[0]

def requested_horizon(prompt,default=3):
    m=re.search(r'\b(?:next|for)\s+(\d+)\s+months?\b',prompt,re.I)
    if not m:return default
    value=int(m.group(1))
    if not 1<=value<=12:raise ValueError('Forecast horizon must be between 1 and 12 months')
    return value

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('prompt',nargs='?');p.add_argument('--workbook',default=str(ROOT/'DATA FILE.xlsx'));p.add_argument('--out');p.add_argument('--resume',action='store_true');p.add_argument('--max-seconds',type=float,default=0,help='0 = full local run; positive = bounded resumable batch');p.add_argument('--expected-input-sha256');a=p.parse_args()
    try:
        prompt=a.prompt or input('Forecast request: ');work=Path(a.workbook).resolve();target=parse_prompt(prompt,work);horizon=requested_horizon(prompt)
        if a.resume and not a.out:raise ValueError('Resume requires the original --out directory')
        out=Path(a.out).resolve() if a.out else ROOT/'runs'/(re.sub(r'[^A-Za-z0-9]+','_',target)+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
        cmd=[sys.executable,str(ROOT/'Run_Baseline.py'),'--target',target,'--workbook',str(work),'--out',str(out),'--mode','resume' if a.resume else 'fresh','--max-seconds',str(a.max_seconds),'--prompt',prompt,'--horizon',str(horizon)]
        if a.expected_input_sha256:cmd+=['--expected-input-sha256',a.expected_input_sha256]
        print('Run directory:',out,flush=True);rc=subprocess.run(cmd).returncode
        if rc==0:print((out/'results/Forecast_Report.txt').read_text(encoding='utf-8'));print('Output:',out/'results')
        elif rc==75:print('Paused. Repeat the same prompt with --resume --out "'+str(out)+'"')
        else:print('BLOCKED_OR_FAILED; see',out/'execution_audit')
        return rc
    except (ValueError,OSError) as e:print('BLOCKED_OR_FAILED:',e);return 1
if __name__=='__main__':raise SystemExit(main())
