"""Offline contracts for explicit site-discovery routes. No DNS or HTTP calls."""
import unittest
from unittest.mock import patch

from research_service.native_platforms import PLATFORM_IDS
from research_service.native_site_routes import (
    SITE_DISCOVERY_IDS, SiteRouteError, build_site_queries, matches_site_url,
    prepare_site_search, resolve_site_route, site_route_status,
)


class NativeSiteRoutesTests(unittest.TestCase):
    def test_registry_identity_and_honest_access_mode(self):
        self.assertTrue(set(SITE_DISCOVERY_IDS).issubset(PLATFORM_IDS))
        for platform in ('gov_cn', 'miit', 'ndrc', 'most', 'eu_commission', 'caict', 'sec', 'cninfo', 'sse', 'szse', 'hkex', 'nbs', 'customs', 'world_bank', 'oecd', 'eurostat', 'un_comtrade', 'ccgp', 'ggzy', 'ted', 'sam_gov'):
            row = site_route_status(platform)
            self.assertEqual(row['access_mode'], 'site_discovery')
            self.assertEqual(row['state'], 'ready_unverified')
            self.assertFalse(row['native_search'])
            self.assertFalse(row['comprehensive_search'])
            self.assertFalse(row['verified'])
            self.assertFalse(row['network_checked'])
            self.assertFalse(row['official_data_api'])

    def test_exact_and_dot_boundary_only(self):
        for url in ('https://www.gov.cn/policy.html', 'http://www.gov.cn:80/policy.html', 'https://english.www.gov.cn/a', 'https://WWW.GOV.CN:443/a?q=b#x'):
            self.assertTrue(matches_site_url('gov_cn', url), url)
        for url in ('https://gov.cn/a', 'https://miit.gov.cn/a', 'https://www.gov.cn.evil.example/a', 'https://evil-www.gov.cn/a', 'https://wwwgov.cn/a', 'https://www.gov.cn./a'):
            self.assertFalse(matches_site_url('gov_cn', url), url)
        self.assertTrue(matches_site_url('miit', 'https://www.miit.gov.cn/a'))
        self.assertTrue(matches_site_url('hkex', 'https://www1.hkexnews.hk/a'))

    def test_scheme_credentials_ports_and_parser_ambiguity(self):
        for url in ('javascript:alert(1)', 'file:///www.gov.cn/a', '//www.gov.cn/a', 'ftp://www.gov.cn/a',
                    'https://user@www.gov.cn/a', 'https://www.gov.cn@evil.example/a', 'https://www.gov.cn:444/a',
                    'https://evil\\@www.gov.cn/a', 'https://www.gov.cn%2eevil.example/a',
                    ' https://www.gov.cn/a', 'https://www.gov.cn/a\n', 'https://127.0.0.1/a', None, True):
            self.assertFalse(matches_site_url('gov_cn', url), url)

    def test_dynamic_scope_never_guessed(self):
        for platform in ('company_ir', 'industry_associations', 'product_docs', 'other_government', 'local_statistics'):
            self.assertEqual(site_route_status(platform)['state'], 'unconfigured')
            self.assertFalse(matches_site_url(platform, 'https://example.com/a'))
            with self.assertRaises(SiteRouteError) as raised:
                build_site_queries(platform, 'research')
            self.assertEqual(raised.exception.code, 'unconfigured')
            self.assertTrue(matches_site_url(platform, 'https://ir.example.com/a', ['example.com']))
            self.assertFalse(matches_site_url(platform, 'https://other.com/a', ['example.com']))

    def test_dynamic_scope_validation_is_explicit(self):
        for domains in ('example.com', ['https://example.com'], ['*.example.com'], ['example.com/path'], ['example.com:443'],
                        ['localhost'], ['127.0.0.1'], ['::1'], ['foo.local'], ['example.com@evil.com'], ['com.cn'], ['gov.cn'], ['co.uk']):
            with self.assertRaises(SiteRouteError):
                resolve_site_route('company_ir', domains)
        row = resolve_site_route('product_docs', ['Example.COM', 'example.com', 'docs.example.org'])
        self.assertEqual(row.domains, ('example.com', 'docs.example.org'))
        with self.assertRaises(SiteRouteError):
            resolve_site_route('gov_cn', ['evil.example'])

    def test_queries_preserve_topic_and_reject_scope_override(self):
        self.assertEqual(build_site_queries('gov_cn', '  机器人 产业 政策  '), ['site:www.gov.cn 机器人 产业 政策'])
        self.assertEqual(len(build_site_queries('eu_commission', 'robotics policy')), 2)
        self.assertEqual(build_site_queries('company_ir', 'annual report', ['example.com', 'example.org']), ['site:example.com annual report', 'site:example.org annual report'])
        for query in ('', ' ', 'a\nb', 'a\x00b', 'site:evil.example robotics', 'OR (SITE:evil.example)', 'inurl:secret robotics', 'a' * 1801, None):
            with self.assertRaises(SiteRouteError):
                build_site_queries('gov_cn', query)

    def test_no_native_search_substitution_or_network(self):
        for platform in ('cnki', 'arxiv', 'bilibili', 'x', 'google_patents', 'unknown'):
            with self.assertRaises(SiteRouteError) as raised:
                prepare_site_search(platform, 'query')
            self.assertEqual(raised.exception.code, 'unsupported_platform')
        with patch('socket.getaddrinfo', side_effect=AssertionError('No DNS allowed')), patch('urllib.request.urlopen', side_effect=AssertionError('No HTTP allowed')):
            row = prepare_site_search('sec', 'annual report')
            self.assertEqual(row['queries'], ['site:sec.gov annual report'])
            self.assertTrue(matches_site_url('sec', 'https://www.sec.gov/Archives/report.html'))

    def test_statistics_and_procurement_remain_scoped_web_discovery(self):
        examples = {'nbs': 'https://data.stats.gov.cn/a', 'customs': 'http://www.customs.gov.cn/a',
                    'world_bank': 'https://data.worldbank.org/indicator/a', 'oecd': 'https://data-explorer.oecd.org/a',
                    'eurostat': 'https://ec.europa.eu/eurostat/databrowser/a', 'un_comtrade': 'https://comtradeplus.un.org/a',
                    'ccgp': 'http://www.ccgp.gov.cn/a', 'ggzy': 'http://www.ggzy.gov.cn/a',
                    'ted': 'https://ted.europa.eu/en/a', 'sam_gov': 'https://sam.gov/a'}
        for platform, url in examples.items():
            self.assertTrue(matches_site_url(platform, url), platform)
            self.assertFalse(matches_site_url(platform, 'https://unrelated.example/a'), platform)
            self.assertEqual(prepare_site_search(platform, 'public data')['access_mode'], 'site_discovery')
        self.assertFalse(matches_site_url('world_bank', 'https://unrelated.worldbank.org/a'))
        self.assertFalse(matches_site_url('eurostat', 'https://ec.europa.eu/commission/a'))
        self.assertFalse(matches_site_url('eurostat', 'https://ec.europa.eu/eurostat-elsewhere/a'))
        for path in ('/eurostat/../commission/a', '/eurostat/%2e%2e/commission/a', '/eurostat/%252e%252e/commission/a', '/eurostat/%2f..%2fcommission/a'):
            self.assertFalse(matches_site_url('eurostat', 'https://ec.europa.eu' + path), path)
        self.assertEqual(build_site_queries('eurostat', 'robotics employment'), ['site:ec.europa.eu/eurostat robotics employment'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
