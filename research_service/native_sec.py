"""SEC submissions and XBRL facts for explicitly mapped companies, not global search.
Official contract: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
Configuration lives only on this machine. No ticker universe, keys, filing writes,
historical pagination, full-report claims or paid fallback.
"""
import asyncio
import copy
from datetime import date
import inspect
import json
import math
import os
from pathlib import Path
import re
import time
from urllib.parse import quote
import httpx
from .bilibili import SourceError
from .storage import now


def configuration():
    try:
        filename = Path(os.environ.get('RESEARCH_SEC_CONFIG', ''))
        if not filename.is_absolute() or not filename.is_file() or filename.stat().st_size > 65536:
            raise ValueError()
        data = json.loads(filename.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict) or set(data) != {'user_agent', 'companies'}:
            raise ValueError()
        ua = data['user_agent']
        if not isinstance(ua, str) or not 10 <= len(ua) <= 250 or not all(32 <= ord(c) < 127 for c in ua) or not re.search(r'[^\s@]+@[^\s@]+\.[a-zA-Z]{2,}', ua):
            raise ValueError()
        if not isinstance(data['companies'], list) or not 1 <= len(data['companies']) <= 30:
            raise ValueError()
        seen = set()
        for row in data['companies']:
            if not isinstance(row, dict) or set(row) != {'cik', 'name', 'queries'}:
                raise ValueError()
            if not isinstance(row['cik'], str) or not re.fullmatch(r'\d{10}', row['cik']) or int(row['cik']) == 0 or row['cik'] in seen:
                raise ValueError()
            seen.add(row['cik'])
            if not isinstance(row['name'], str) or not row['name'].strip() or len(row['name']) > 200:
                raise ValueError()
            if not isinstance(row['queries'], list) or not 1 <= len(row['queries']) <= 20 or any(not isinstance(q, str) or len(q.strip()) < 2 or len(q) > 200 or any(ord(c) < 32 for c in q) for q in row['queries']):
                raise ValueError()
        return data
    except (OSError, ValueError, TypeError, KeyError):
        raise SourceError('unconfigured', 'Configure a local SEC user-agent contact and explicit company-to-CIK mappings; values withheld.') from None


def configuration_status():
    try:
        config = configuration()
        state, count = 'unverified', len(config['companies'])
    except SourceError:
        state, count = 'unconfigured', 0
    return {'status': state, 'verified': False, 'network_checked': False, 'configured_company_count': count,
            'access_mode': 'official_data_api', 'native_search': False,
            'capabilities': {'mapped_company_filings': True, 'xbrl_facts': True, 'global_company_search': False, 'full_report': False},
            'site_discovery_available_separately': True}


def _date(value):
    try:
        return date.fromisoformat(value).isoformat() if isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value) else None
    except ValueError:
        return None


class NativeSEC:
    manages_request_events = True
    configuration_status = staticmethod(configuration_status)

    def __init__(self, transport=None, request_event=None):
        self.config = configuration()
        self.transport, self.request_event = transport, request_event
        self.cache, self.candidates = {}, {}
        self.blocked_status = None
        self.lock = asyncio.Lock()
        self.last_request = 0.0

    def companies_for(self, query):
        if not isinstance(query, str) or not query.strip() or len(query) > 1800:
            raise SourceError('failed', 'SEC requires a bounded research query.')
        folded = query.casefold()
        def matches(alias):
            alias = alias.strip().casefold()
            return bool(re.search(r'(?<![a-z0-9])' + re.escape(alias) + r'(?![a-z0-9])', folded)) if alias.isascii() else alias in folded
        return [row for row in self.config['companies'] if any(matches(alias) for alias in row['queries'])]

    async def _get(self, path, query, operation):
        async with self.lock:
            if path in self.cache:
                return copy.deepcopy(self.cache[path])
            if self.blocked_status:
                raise SourceError(self.blocked_status, 'SEC channel stopped after authorization or rate limit response.')
            # Stay well below SEC's published ceiling; no automatic retry.
            delay = .25 - (time.monotonic() - self.last_request)
            if delay > 0:
                await asyncio.sleep(delay)
            url = 'https://data.sec.gov' + path
            if self.request_event:
                pending = self.request_event(operation=operation, query=query, url=url)
                if inspect.isawaitable(pending):
                    await pending
            self.last_request = time.monotonic()
            try:
                async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False, timeout=25) as client:
                    async with client.stream('GET', url, headers={'User-Agent': self.config['user_agent'], 'Accept': 'application/json'}) as response:
                        code = response.status_code
                        if code != 200:
                            status = 'rate_limited' if code == 429 or (code == 403 and response.headers.get('retry-after')) else 'unconfigured' if code in (401, 403) else 'no_content' if code == 404 else 'failed'
                            if status in ('rate_limited', 'unconfigured'):
                                self.blocked_status = status
                            raise SourceError(status, 'SEC returned HTTP ' + str(code) + '; no retry or fallback.')
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > (16_000_000 if '/companyfacts/' in path else 4_000_000):
                                raise SourceError('failed', 'SEC JSON exceeds the bounded response size.')
                        try:
                            data = json.loads(body)
                        except (ValueError, UnicodeError):
                            raise SourceError('failed', 'SEC returned malformed JSON.') from None
                        if not isinstance(data, dict):
                            raise SourceError('failed', 'SEC returned an unexpected JSON shape.')
            except httpx.RequestError:
                raise SourceError('network_error', 'SEC request failed; no retry.') from None
            self.cache[path] = copy.deepcopy(data)
            return data

    async def search(self, query, limit=3):
        if type(limit) is not int or not 1 <= limit <= 5:
            raise SourceError('failed', 'SEC supports 1–5 bounded filing candidates.')
        companies = self.companies_for(query)
        docs = []
        for company in companies[:3]:
            cik = company['cik']
            data = await self._get('/submissions/CIK' + cik + '.json', query, 'search')
            if str(data.get('cik', '')).zfill(10) != cik:
                raise SourceError('failed', 'SEC submissions CIK does not match the explicitly mapped company.')
            filings = data.get('filings')
            recent = filings.get('recent') if isinstance(filings, dict) else None
            if not isinstance(recent, dict) or not isinstance(recent.get('accessionNumber'), list):
                raise SourceError('failed', 'SEC recent filings are malformed.')
            for index, accession in enumerate(recent['accessionNumber'][:1000]):
                def field(name):
                    values = recent.get(name)
                    return values[index] if isinstance(values, list) and len(values) > index else None
                filename = field('primaryDocument')
                if not isinstance(accession, str) or not re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession) or not isinstance(filename, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,200}\.(?:htm|html)', filename, re.I) or filename.startswith('.'):
                    continue
                form = field('form')
                if not isinstance(form, str) or form not in ('10-K', '10-K/A', '10-Q', '10-Q/A', '20-F', '20-F/A', '40-F', '40-F/A', '8-K', '8-K/A', '6-K', '6-K/A'):
                    continue
                identity = cik + ':' + accession
                url = 'https://www.sec.gov/Archives/edgar/data/' + str(int(cik)) + '/' + accession.replace('-', '') + '/' + quote(filename)
                doc = {'platform': 'sec', 'original_id': identity, 'document_id': 'sec:' + identity, 'url': url,
                       'title': company['name'] + ' ' + form + ' ' + str(field('filingDate') or ''), 'author': (data.get('name') if isinstance(data.get('name'), str) else company['name'])[:500],
                       'published_at': _date(field('filingDate')), 'filing_date': _date(field('filingDate')), 'report_period': _date(field('reportDate')),
                       'form': form, 'cik': cik, 'accession_number': accession, 'query': query, 'fetched_at': now(),
                       'read_depth': 'metadata', 'content_kind': 'sec_filing_metadata', 'access_mode': 'official_data_api',
                       'native_search': False, 'provenance': 'sec_official_submissions_mapped_company',
                       'discovery_scope': 'Explicitly mapped company recent submissions only; no global search or historical pages.'}
                self.candidates[(identity, query)] = doc
                docs.append(doc)
                if len(docs) >= limit:
                    return docs
        return docs

    async def fetch(self, original_id, query):
        prior = self.candidates.get((original_id, query))
        if not prior:
            raise SourceError('failed', 'SEC facts must belong to a filing returned by this exact search.')
        data = await self._get('/api/xbrl/companyfacts/CIK' + prior['cik'] + '.json', query, 'read')
        if str(data.get('cik', '')).zfill(10) != prior['cik'] or not isinstance(data.get('facts'), dict):
            raise SourceError('failed', 'SEC company facts identity or shape mismatch.')
        facts = []
        matched = 0
        for taxonomy, concepts in data['facts'].items():
            if not isinstance(concepts, dict):
                continue
            for concept, detail in concepts.items():
                if not isinstance(detail, dict) or not isinstance(detail.get('units'), dict):
                    continue
                for unit, rows in detail['units'].items():
                    if not isinstance(rows, list):
                        continue
                    for row in rows:
                        if not isinstance(row, dict) or row.get('accn') != prior['accession_number']:
                            continue
                        value = row.get('val')
                        if type(value) not in (int, float) or (type(value) is float and not math.isfinite(value)):
                            continue
                        matched += 1
                        if len(facts) < 400:
                            facts.append({'taxonomy': taxonomy, 'concept': concept, 'label': str(detail.get('label') or concept)[:500],
                                          'unit': unit, 'value': value, 'period_start': _date(row.get('start')), 'period_end': _date(row.get('end')),
                                          'filed': _date(row.get('filed')), 'form': row.get('form'), 'fiscal_year': row.get('fy'),
                                          'fiscal_period': row.get('fp'), 'frame': row.get('frame'), 'accession_number': row['accn']})
        if not facts:
            raise SourceError('no_content', 'No standard company-wide XBRL facts were returned for this filing; metadata is not a report body.')
        content = json.dumps({'scope': 'SEC standard company-wide XBRL fact excerpt for this accession; not the financial report text. Units, fiscal periods and filing dates are separate.', 'filing': {'cik': prior['cik'], 'accession': prior['accession_number'], 'filed': prior['filing_date'], 'report_period': prior['report_period']}, 'facts': facts}, ensure_ascii=False)
        return {**prior, 'content': content, 'facts': facts, 'read_depth': 'data_excerpt', 'content_kind': 'sec_xbrl_facts',
                'content_truncated': matched > len(facts), 'fact_count': matched, 'facts_retained': len(facts),
                'extracted_characters': len(content), 'retained_characters': len(content), 'fetched_at': now(),
                'provenance': 'sec_official_companyfacts_exact_filing_accession', 'full_report_read': False,
                'api_url': 'https://data.sec.gov/api/xbrl/companyfacts/CIK' + prior['cik'] + '.json'}
