"""One synthetic logical assessment to check Gemini access and schema."""
import os
import urllib.error
from Economic_Intelligence_Agent import RULES, retry_batch

def main():
    key=os.environ.get('GEMINI_API_KEY')
    if not key:
        print('BLOCKED_NO_KEY: set GEMINI_API_KEY in this PowerShell session.')
        return 1
    items=[{'column_id':2,'name':'Synthetic household income index','definition':'Illustrative household income index, not real data','unit':'index','frequency':'monthly'}]
    try:
        _,model=retry_batch({'target':'Synthetic vehicle demand'},items,key)
        print('PASS_GEMINI_CONNECTION: '+model+'; structured response validated.')
        return 0
    except Exception as exc:
        reason=f'HTTP {exc.code}' if isinstance(exc,urllib.error.HTTPError) else type(exc).__name__
        print('BLOCKED_GEMINI_CONNECTION: '+reason+'; check AI Studio access, model quota or network.')
        return 1
if __name__=='__main__':raise SystemExit(main())
