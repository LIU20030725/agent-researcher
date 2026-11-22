"""Offline parse only the retained 004 HTML; never fetch referenced assets."""
from pathlib import Path
from bs4 import BeautifulSoup
import json,hashlib,re,importlib.metadata
BASE=Path(__file__).resolve().parent;p=BASE/'patent-public-audit-004-detail.html.txt';raw=p.read_bytes();soup=BeautifulSoup(raw,'lxml')
clean=lambda text:re.sub(r'\s+',' ',text).strip()
meta=soup.select_one('meta[name="DC.title"]');title=clean(meta['content'])
publication=clean(soup.select_one('dd[itemprop="publicationNumber"]').get_text(' ',strip=True));assert publication=='US12438891B1'
abstract_nodes=soup.select('section[itemprop="abstract"] div.abstract');assert len(abstract_nodes)==1
abstract=clean(abstract_nodes[0].get_text(' ',strip=True))
sections=soup.select('section[itemprop="claims"]');assert len(sections)==1
claim_nodes=sections[0].select('div.claim[id][num]');declared=clean(sections[0].select_one('[itemprop="count"]').get_text())
claims=[dict(id=n.get('id'),number=n.get('num'),text=clean(n.get_text(' ',strip=True))) for n in claim_nodes]
assert len(claims)==18 and declared=='18' and [c['id'] for c in claims]==[f'CLM-{i:05d}' for i in range(1,19)]
digest=lambda text:hashlib.sha256(text.encode('utf-8')).hexdigest()
result=dict(url='https://patents.google.com/patent/US12438891B1/en',title=title,publication_number=publication,read_depth='claims',available={'title':True,'publication_number':True,'abstract':True,'claims':True},html_bytes=len(raw),html_sha256=hashlib.sha256(raw).hexdigest(),original_encoding=soup.original_encoding,parser={'beautifulsoup4':importlib.metadata.version('beautifulsoup4'),'lxml':importlib.metadata.version('lxml'),'script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},abstract={'selector':'section[itemprop="abstract"] div.abstract','nodes':1,'characters':len(abstract),'sha256':digest(abstract),'excerpt':abstract[:500],'excerpt_char_range':[0,min(500,len(abstract))]},claims={'selector':'section[itemprop="claims"] div.claim[id][num]','all_div_claim_nodes':len(sections[0].select('div.claim')),'unnumbered_wrapper_nodes':3,'declared_count':18,'actual_node_count':len(claims),'nested_claim_text_nodes':len(sections[0].select('div.claim-text')),'range':['CLM-00001','CLM-00018'],'normalization':'Each div.claim get_text once, collapse whitespace; no double-count of nested claim-text divs','items':[dict(id=c['id'],number=c['number'],characters=len(c['text']),sha256=digest(c['text'])) for c in claims],'first_claim_excerpt':claims[0]['text'][:600],'first_claim_excerpt_char_range':[0,min(600,len(claims[0]['text']))]},legal_conclusion=None,scope='This one page has actual abstract and claims text; no legal validity/scope/infringement conclusion and no coverage guarantee for other patents.')
(BASE/'patent-public-audit-004-parsed.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({k:result[k] for k in ['publication_number','title','read_depth','html_bytes','html_sha256']}));print('claims',len(claims),'abstract chars',len(abstract))
