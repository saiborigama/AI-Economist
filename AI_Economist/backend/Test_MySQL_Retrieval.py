"""Offline backend retrieval test. No API calls, database writes, or forecast modifications."""
import argparse
import getpass
import json
import os
from pathlib import Path
from datetime import datetime


def main():
    p=argparse.ArgumentParser();p.add_argument('target',default='Passion',nargs='?');p.add_argument('--as-of',required=True);p.add_argument('--limit',type=int,default=24);args=p.parse_args()
    os.environ['AI_ECONOMIST_RESEARCH_SOURCE']='mysql'
    if not os.getenv('AI_ECONOMIST_MYSQL_PASSWORD'):os.environ['AI_ECONOMIST_MYSQL_PASSWORD']=getpass.getpass('MySQL password: ')
    from industry_retrieval import retrieve
    root=Path(__file__).resolve().parent
    out=root/'workspace'/'mysql_retrieval_test'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    summary=retrieve(root,f'Forecast {args.target} sales for the next 3 months',args.as_of,args.limit,output_root=out)
    if summary.get('source_mode')!='mysql' or summary.get('api_calls')!=0 or summary.get('numerical_adjustments')!=0:raise ValueError('Retrieval mode or offline test mismatch')
    if not summary['review_queue_selected']:raise ValueError('No eligible research candidates; inspect the generated register.')
    print('MYSQL RETRIEVAL PASSED; no database writes or API calls.')
    print('OUTPUT:',out)

if __name__=='__main__':main()
