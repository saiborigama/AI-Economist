"""Offline client citation contracts. Synthetic URLs and results, never live web calls."""
from source_names import source_name, named_markdown, client_reason, safe_url
from public_research import render_response
from server import industry_event_summary

def main():
    u='https://www.autopunditz.com/synthetic-test'
    v='https://www.livemint.com/synthetic-test'
    assert source_name(u,'Source 1')=='Auto Punditz'
    assert source_name(v,'Reference 2')=='Mint'
    assert source_name('https://unknown-example.test/a','Source 9')=='unknown-example.test'
    assert not safe_url('https://autopunditz.com@fake.test/a')
    assert not safe_url('javascript:alert(1)')
    assert named_markdown('[Source 1]('+u+') [Source 2]')=='[Auto Punditz]('+u+') '
    assert 'Source 2' not in client_reason('[Source 1]('+u+') Source 2')
    body='Synthetic demand observation. [Source 1]('+u+') [Source 2] [Invalid](https://unapproved.test/a)'
    raw={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':body}]},'groundingMetadata':{'groundingChunks':[{'web':{'uri':u,'title':'Source 1'}}],'groundingSupports':[{'segment':{'text':'Synthetic demand observation.','endIndex':29},'groundingChunkIndices':[0]}]}}]}
    got=render_response(raw)
    assert got and '[Auto Punditz]('+u+')' in got and 'Source 1' not in got and 'Source 2' not in got and 'unapproved.test' not in got
    a={'id':'1','event_key':'demand','quote':'Synthetic quote','source_links':[u],'driver':'DEMAND'}
    b={**a,'id':'2','source_links':[v]}
    out=industry_event_summary({'selected_ids':['1'],'assessments':[a,b]})
    assert len(out)==1 and out[0]['applied'] and {x['name'] for x in out[0]['sources']}=={'Auto Punditz','Mint'}
    print('PASS_NAMED_PUBLICATIONS: grounded citation labels, unknown-domain fallback, URL safety, event deduplication')
if __name__=='__main__':main()
