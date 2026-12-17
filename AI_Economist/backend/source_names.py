"""Display publication names from actual URL host or returned grounding metadata."""
from urllib.parse import urlsplit
import re
PUBLISHERS={'autopunditz.com':'Auto Punditz','thebikejunction.com':'BikeJunction','honda2wheelersindia.com':'Honda Motorcycle & Scooter India','hdfc.bank.in':'HDFC Bank','hdfcbank.com':'HDFC Bank','heromotocorp.com':'Hero MotoCorp','autocarindia.com':'Autocar India','autocarpro.in':'Autocar Professional','rushlane.com':'RushLane','bikedekho.com':'BikeDekho','carhp.in':'CarHP','stockanalysis.com':'Stock Analysis','teluguautotalks.com':'Telugu Auto Talks','tvsmotor.com':'TVS Motor Company','bookmybike.in':'BookMyBike','siam.in':'SIAM','fada.in':'FADA','rbi.org.in':'Reserve Bank of India','pib.gov.in':'Press Information Bureau','reuters.com':'Reuters','economictimes.indiatimes.com':'The Economic Times','business-standard.com':'Business Standard','livemint.com':'Mint','thehindubusinessline.com':'The Hindu BusinessLine','vahan.parivahan.gov.in':'VAHAN'}
# Known publisher aliases are only used when matching an actual host (or grounding title).
PUBLISHERS.update({'timesofindia.indiatimes.com':'The Times of India','economictimes.com':'The Economic Times','financialexpress.com':'Financial Express','moneycontrol.com':'Moneycontrol','thehindu.com':'The Hindu','indianexpress.com':'The Indian Express','hindustantimes.com':'Hindustan Times','ndtv.com':'NDTV','carwale.com':'CarWale','bikewale.com':'BikeWale','zigwheels.com':'ZigWheels','bajajauto.com':'Bajaj Auto','tatamotors.com':'Tata Motors','marutisuzuki.com':'Maruti Suzuki','mahindra.com':'Mahindra & Mahindra','trai.gov.in':'TRAI','mospi.gov.in':'Ministry of Statistics and Programme Implementation','icra.in':'ICRA','crisil.com':'CRISIL','sbi.co.in':'State Bank of India','autocarindia.com':'Autocar India','autocarpro.in':'Autocar Professional','ackodrive.com':'ACKO Drive','carandbike.com':'car&bike','gaadiwaadi.com':'GaadiWaadi','indianautosblog.com':'Indian Autos Blog','motorbeam.com':'MotorBeam'})
GENERIC=re.compile(r'^\s*(?:(?:source|reference|citation|link|article|publisher|publication)[\s:#_\-]*(?:\d+|[ivxlcdm]+)?|\d+)\s*$',re.I)
MARKDOWN_LINK=re.compile(r'\[([^\]\n]+)\]\((https?://[^)\s]+)\)',re.I)
def safe_url(url):
    try:return isinstance(url,str) and urlsplit(url).scheme in ('http','https') and bool(urlsplit(url).hostname) and not urlsplit(url).username and not re.search(r'[\s()<>]',url)
    except ValueError:return False
def host_name(host):
    host=host.lower().removeprefix('www.')
    for domain,name in sorted(PUBLISHERS.items(),key=lambda x:-len(x[0])):
        if host==domain or host.endswith('.'+domain):return name
    return None
def source_name(url,title=None):
    try:host=(urlsplit(url).hostname or '').lower().removeprefix('www.')
    except ValueError:host=''
    known=host_name(host)
    if known:return known
    # Grounding may return a redirect URL with a publisher domain/title. Do not use numeric tags as names.
    if title:
        title=re.sub(r'[\[\]\r\n|*]',' ',str(title)).strip()[:100]
        if title and not GENERIC.fullmatch(title):
            try:
                h=(urlsplit(title).hostname or '') if '://' in title else title
                named=host_name(h)
            except ValueError:named=None
            return named or title
    if not host or host.endswith('grounding-api-redirect') or host in ('vertexaisearch.cloud.google.com','google.com'):
        return 'Publication name unavailable'
    return host
def links(urls,names=None,limit=3):
    names=names or {}
    return ' '.join(f'[{source_name(u,names.get(u))}]({u})' for u in list(dict.fromkeys(u for u in urls if safe_url(u)))[:limit])
def named_markdown(text,names=None,*,approved_only=False):
    """Resolve numbered link labels only from actual hrefs. Never assign a bare index to an arbitrary publisher."""
    names=names or {}
    def link(m):
        label,url=m.groups()
        if approved_only and url not in names:return '' if GENERIC.fullmatch(label) else label
        if safe_url(url) and (url in names or GENERIC.fullmatch(label) or re.fullmatch(r'(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+',label,re.I)):
            return f'[{source_name(url,names.get(url))}]({url})'
        return m[0]
    text=MARKDOWN_LINK.sub(link,str(text or ''))
    # Remove unsupported bracket-only numeric source markers; preserve genuine named links.
    return re.sub(r'(?i)\[(?:source|reference|citation)\s*#?\s*\d+\](?!\()', '', text)
def client_reason(text):
    # Do not display bare ordinal references inside client explanations; attached certified URLs appear separately.
    text=named_markdown(text)
    return ''.join(part if MARKDOWN_LINK.fullmatch(part) else re.sub(r'(?i)\b(?:source|reference|citation)\s*#?\s*\d+\b','the cited publication',part) for part in re.split(r'(\[[^\]\n]+\]\(https?://[^)\s]+\))',text))
