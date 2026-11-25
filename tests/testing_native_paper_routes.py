"""Pure paper route/parser regressions. No real sources or credentials."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research_service.native_paper_routes import *
from offline_transport_guard import deny_external_network


def reject(fn, code):
    try:
        fn()
    except SiteRouteError as exc:
        assert exc.code == code
    else:
        raise AssertionError('Expected ' + code)


def parse(html):
    return parse_paper_html('ieee', 'https://ieeexplore.ieee.org/document/123', html)


def main():
    attempts = []
    with deny_external_network(attempts):
        assert len(PAPER_DISCOVERY_IDS) == 10
        for platform in PAPER_DISCOVERY_IDS:
            status = paper_route_status(platform)
            assert not status['native_search'] and not status['network_checked'] and not status['verified']
            if platform != 'university_ir':
                queries = build_paper_queries(platform, 'tactile sensor')
                assert queries and all(q.startswith('site:') for q in queries)
        assert paper_route_status('university_ir')['state'] == 'unconfigured'
        reject(lambda: build_paper_queries('university_ir','topic'), 'unconfigured')
        assert matches_paper_url('university_ir','https://ir.example.edu.cn/item/1',['ir.example.edu.cn'])
        assert matches_paper_url('cas_ir','https://ir.example.ac.cn/item/1',['ir.example.ac.cn'])
        for bad in [['edu.cn'], ['ac.cn'], ['127.0.0.1'], ['example.com'], ['https://ir.example.edu.cn'], ['ir.example.edu.cn@evil.com']]:
            reject(lambda bad=bad: resolve_paper_route('university_ir',bad), 'invalid_scope')
        reject(lambda: resolve_paper_route('cnki',['evil.com']), 'invalid_scope')
        for q in ['topic site:evil.com','domain:evil.com','topic\nsite:evil.com']:
            reject(lambda q=q: build_paper_queries('cnki', q), 'invalid_query')
        for url in ['https://cnki.net.evil.com/x','https://evilcnki.net/x','https://cnki.net@evil.com/x','https://cnki.net:9443/x','https://127.0.0.1/x','https://cnki.net\\@evil.com/x']:
            assert not matches_paper_url('cnki',url),url
        reject(lambda: parse_paper_html('cnki','https://evil.com',''), 'invalid_scope')
        # Citation metadata, descriptions and PDF/abstract URLs do not become usable content.
        head='<meta name="citation_title" content="Sensor paper"><meta name="citation_author" content="A"><meta name="citation_author" content="B"><meta name="citation_doi" content="https://doi.org/10.1234/ABC"><meta name="citation_publication_date" content="2024/05/10">'
        row=parse(head+'<meta name="description" content="Alleged abstract"><meta name="citation_pdf_url" content="http://127.0.0.1/secret"><meta name="citation_abstract_html_url" content="https://example.com/abstract"><main>Pay to read. Generic navigation.</main>')
        assert row['title']=='Sensor paper' and row['authors']==['A','B'] and row['doi']=='10.1234/abc'
        assert row['read_depth']=='metadata' and not row['usable_body'] and row['content']=='' and not row['pdf_read']
        row=parse(head+'<meta name="citation_abstract" content="A clearly declared abstract with results.">')
        assert row['read_depth']=='abstract' and row['usable_body'] and not row['full_text_verified']
        row=parse(head+'<meta name="citation_abstract" content="https://example.com/read">')
        assert not row['usable_body']
        # External context/URLs/citations are inert; only the page's single ScholarlyArticle is consumed.
        obj={'@context':'http://127.0.0.1/external-context','@type':'ScholarlyArticle','headline':'Sensor paper','abstract':'Explicit abstract','articleBody':'Actual article body. '*2000,'description':'Never abstract fallback','author':[{'name':'A'}],'identifier':{'propertyID':'DOI','value':'10.1234/abc'},'datePublished':'2024-05-10','citation':{'@type':'ScholarlyArticle','abstract':'Unrelated citation'}}
        row=parse('<script type="application/ld+json">'+json.dumps(obj)+'</script>')
        assert row['read_depth']=='text_excerpt' and row['content_truncated'] and row['retained_characters']==30000
        assert row['abstract']=='Explicit abstract' and row['doi']=='10.1234/abc' and 'Unrelated' not in row['content']
        assert not row['full_text_verified'] and not row['pdf_read']
        obj.pop('articleBody');obj.pop('abstract')
        row=parse('<script type="application/ld+json">'+json.dumps(obj)+'</script>')
        assert row['read_depth']=='metadata' and not row['usable_body']
        obj['abstract']='Wrong article';obj['url']='https://ieeexplore.ieee.org/document/999'
        assert not parse('<script type="application/ld+json">'+json.dumps(obj)+'</script>')['usable_body']
        obj.pop('url')
        assert not parse('<script type="application/ld+json">'+json.dumps([obj,obj])+'</script>')['usable_body']
        assert not parse(head+'<script type="application/ld+json">{invalid</script>')['usable_body']
        # Explicit body markup remains scoped to the scholarly article; no links/scripts/hidden login text.
        row=parse('<article itemscope itemtype="https://schema.org/ScholarlyArticle"><h1 itemprop="headline">Microdata paper</h1><div itemprop="abstract">Visible abstract <a href="http://127.0.0.1">Download full text</a><script>secret()</script><span hidden>Hidden text</span></div></article>')
        assert row['content']=='Visible abstract' and row['read_depth']=='abstract'
        assert not parse(head+'<div itemprop="abstract">Unscoped unrelated item</div>')['usable_body']
        assert not parse(head+'<meta name="citation_title" content="Second paper"><meta name="citation_abstract" content="Ambiguous">')['usable_body']
        reject(lambda: parse('a'*2_000_001), 'invalid_content')
    assert attempts==[],attempts
    print('PASS: 10 paper routes; explicit academic scopes; URL/query boundaries; citation/JSON-LD/microdata scopes; metadata-only remains unusable; no network/PDF/context loads.')

if __name__=='__main__': main()
