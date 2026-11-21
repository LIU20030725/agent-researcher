"""Experimental X reads: explicit credentials, preparation and single-page calls.

No CLI/auth/client imports, browser access, retries, ID refresh or media fetching.
Every public async network method uses <=1 HTTP request; reserve each separately.
Installed pure helpers run isolated with sockets blocked. No live verification.
"""
import asyncio
import json
import os
import re
from datetime import timezone
from email.utils import parsedate_to_datetime

import httpx
from .bilibili import SourceError
from .storage import now

BACKEND_VERSION = 'twitter-cli 0.8.5 / xclienttransaction 1.0.3 bounded'
MAX_BYTES = 2_000_000

# No credentials ever reach this subprocess. The selected existing interpreter
# must contain the exact distributions; no implicit install or global sys.path.
HELPER = r'''
import sys,json,socket,importlib.metadata
def deny(*a,**k): raise RuntimeError('network forbidden in pure helper')
socket.socket.connect=deny
socket.socket.connect_ex=deny
socket.create_connection=deny
socket.getaddrinfo=deny
try:
 assert importlib.metadata.version('twitter-cli')=='0.8.5'
 assert importlib.metadata.version('xclienttransaction')=='1.0.3'
 p=json.load(sys.stdin)
 if p['action']=='home':
  from bs4 import BeautifulSoup
  from x_client_transaction.utils import get_ondemand_file_url
  out={'script_url':get_ondemand_file_url(BeautifulSoup(p['home'],'html.parser'))}
 elif p['action']=='sign':
  from bs4 import BeautifulSoup
  from x_client_transaction import ClientTransaction
  from twitter_cli.constants import BEARER_TOKEN
  from twitter_cli.graphql import FALLBACK_QUERY_IDS,FEATURES
  qid=FALLBACK_QUERY_IDS[p['operation']]
  path='/i/api/graphql/'+qid+'/'+p['operation']
  ct=ClientTransaction(BeautifulSoup(p['home'],'html.parser'),p['script'])
  out={'path':path,'transaction':ct.generate_transaction_id(method='GET',path=path),'features':FEATURES,'bearer':BEARER_TOKEN}
 elif p['action']=='parse':
  from twitter_cli.parser import parse_tweet_result
  from twitter_cli.serialization import tweet_to_dict
  out=[]
  for item in p['items']:
   tweet=parse_tweet_result(item)
   out.append(tweet_to_dict(tweet) if tweet else None)
 else: raise ValueError('action')
 print(json.dumps({'ok':True,'data':out}))
except Exception:
 print(json.dumps({'ok':False}))
 sys.exit(1)
'''


def _date(value):
    try:
        d = parsedate_to_datetime(value)
        return d.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z') if d.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def _items(payload):
    """Only timeline tweet_results wrappers, not recursively quoted posts."""
    found, cursors = [], []
    def walk(node, depth=0):
        if depth > 40:
            return
        if isinstance(node, dict):
            if node.get('cursorType') == 'Bottom' and isinstance(node.get('value'), str):
                cursors.append(node['value'])
            result = node.get('tweet_results')
            if isinstance(result, dict) and isinstance(result.get('result'), dict):
                found.append(result['result'])
                return
            for value in node.values():
                walk(value, depth + 1)
        elif isinstance(node, list):
            for value in node:
                walk(value, depth + 1)
    walk(payload)
    return found[:100], cursors[-1] if cursors else None


def normalize(raw, parsed, query=''):
    if not isinstance(parsed, dict):
        return None
    actual = raw.get('tweet', raw)
    legacy = actual.get('legacy') or {}
    identifier = actual.get('rest_id') or legacy.get('id_str')
    if not isinstance(identifier, str) or not re.fullmatch(r'\d{1,25}', identifier):
        return None
    # Reposts are wrappers with their own ID/date/author. The upstream parser
    # unwraps their text: retain this distinction explicitly, never misattribute.
    repost = legacy.get('retweeted_status_result')
    is_repost = isinstance(repost, dict)
    author = parsed.get('author') or {}
    text = parsed.get('text') if isinstance(parsed.get('text'), str) else ''
    note = actual
    for key in ('note_tweet','note_tweet_results','result'):
        note = note.get(key) if isinstance(note, dict) else None
    note = note if isinstance(note, dict) else {}
    partial = legacy.get('truncated') is True and not note.get('text')
    return dict(document_id='x:' + identifier, platform='x', original_id=identifier,
                url='https://x.com/i/status/' + identifier, title=text[:120], description=text,
                author=parsed.get('retweetedBy', '') if is_repost else author.get('screenName', ''), published_at=_date(legacy.get('created_at')),
                fetched_at=now(), query=query, backend_version=BACKEND_VERSION,
                read_depth='reposted_text' if is_repost else 'partial_post' if partial else 'post_text' if text else 'metadata',
                is_repost=is_repost, content_author=author.get('screenName', ''),
                content_id=parsed.get('id'), content_published_at=_date(parsed.get('createdAt')),
                in_reply_to_id=legacy.get('in_reply_to_status_id_str'),
                quoted_post=parsed.get('quotedTweet'), article_status='not_requested',
                media_status='not_read', subtitle_status='not_requested',
                metrics={key: legacy.get(field) for key, field in [('likes','favorite_count'),('reposts','retweet_count'),('replies','reply_count')]},
                raw={'tweet': raw})


class X:
    def __init__(self, auth_token=None, ct0=None, *, helper_python=None, transport=None):
        self._auth_token, self._ct0 = auth_token, ct0
        self._helper_python = helper_python
        self._transport = transport
        self._home = self._script = self._script_url = None

    @classmethod
    def from_env(cls):
        return cls(os.environ.get('TWITTER_AUTH_TOKEN'), os.environ.get('TWITTER_CT0'),
                   helper_python=os.environ.get('X_HELPER_PYTHON'))

    def _configured(self):
        if not all(isinstance(v, str) and v and not re.search(r'[\s;\r\n]', v) for v in (self._auth_token, self._ct0)):
            raise SourceError('unconfigured', 'X requires explicitly supplied auth_token and ct0; browser extraction is disabled.')
        if not self._helper_python:
            raise SourceError('unconfigured', 'Set an explicit existing X_HELPER_PYTHON with pinned pure dependencies.')

    async def _pure(self, action, **payload):
        self._configured()
        env = {k: v for k, v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','TEMP','TMP')}
        proc = None
        try:
            proc = await asyncio.create_subprocess_exec(self._helper_python, '-I', '-c', HELPER,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, env=env)
            stdout, _ = await asyncio.wait_for(proc.communicate(json.dumps({'action': action, **payload}).encode()), 10)
            if proc.returncode or len(stdout) > MAX_BYTES * 2:
                raise ValueError()
            data = json.loads(stdout)
            if not data.get('ok'):
                raise ValueError()
            return data['data']
        except asyncio.CancelledError:
            raise
        except Exception:
            raise SourceError('unavailable', 'Pinned X pure helper failed; no fallback or installation attempted.') from None
        finally:
            if proc and proc.returncode is None:
                if os.name == 'nt':
                    # A Windows venv launcher may own an interpreter child.
                    killer = await asyncio.create_subprocess_exec('taskkill', '/PID', str(proc.pid), '/T', '/F',
                        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                    await killer.wait()
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()

    async def _request(self, url, *, headers=None, params=None):
        self._configured()
        try:
            async with asyncio.timeout(25):
                async with httpx.AsyncClient(transport=self._transport, trust_env=False, follow_redirects=False, timeout=20) as client:
                    async with client.stream('GET', url, headers=headers, params=params) as response:
                        status = response.status_code
                        if status != 200:
                            code = {401:'auth_required',403:'forbidden',429:'rate_limited',404:'endpoint_changed',422:'endpoint_changed'}.get(status,'unavailable')
                            raise SourceError(code, 'X unavailable (HTTP %s); no retry or credential extraction.' % status)
                        content = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=65536):
                            if len(content) + len(chunk) > MAX_BYTES:
                                raise SourceError('unavailable', 'X response exceeds size limit.')
                            content.extend(chunk)
                        return bytes(content)
        except SourceError:
            raise
        except (TimeoutError, httpx.TimeoutException):
            raise SourceError('timeout', 'X request timed out.') from None
        except httpx.HTTPError:
            raise SourceError('network_error', 'X request failed.') from None

    async def prepare_home(self):
        self._home = self._script = self._script_url = None
        home = (await self._request('https://x.com')).decode('utf-8', errors='replace')
        data = await self._pure('home', home=home)
        url = data.get('script_url', '')
        if not re.fullmatch(r'https://abs\.twimg\.com/responsive-web/client-web(?:-legacy)?/ondemand\.s\.[A-Za-z0-9_-]+[.]js', url):
            raise SourceError('unavailable', 'X preparation did not yield an allowed public script.')
        self._home, self._script_url = home, url
        return {'prepared':'home','http_requests':1}

    async def prepare_script(self):
        if not self._script_url:
            raise SourceError('unconfigured', 'Call budgeted prepare_home first.')
        self._script = None
        script = (await self._request(self._script_url)).decode('utf-8', errors='replace')
        await self._pure('sign', home=self._home, script=script, operation='SearchTimeline')
        self._script = script
        return {'prepared':'ready','http_requests':1}

    async def _graphql(self, operation, variables, query='', field_toggles=None):
        if not self._home or not self._script:
            raise SourceError('unconfigured', 'X requires explicit budgeted home and script preparation.')
        signed = await self._pure('sign', home=self._home, script=self._script, operation=operation)
        path = signed['path']
        if not re.fullmatch(r'/i/api/graphql/[A-Za-z0-9_-]+/(SearchTimeline|TweetDetail)', path):
            raise SourceError('unavailable', 'Invalid pinned X operation.')
        headers = {'Authorization':'Bearer '+signed['bearer'], 'Cookie':'auth_token='+self._auth_token+'; ct0='+self._ct0,
                   'X-Csrf-Token':self._ct0, 'X-Client-Transaction-Id':signed['transaction'],
                   'X-Twitter-Active-User':'yes', 'X-Twitter-Auth-Type':'OAuth2Session', 'Referer':'https://x.com/'}
        params = {'variables':json.dumps(variables), 'features':json.dumps(signed['features'])}
        if field_toggles:
            params['fieldToggles'] = json.dumps(field_toggles)
        content = await self._request('https://x.com'+path, headers=headers, params=params)
        try:
            payload = json.loads(content)
            if not isinstance(payload, dict):
                raise ValueError()
        except (ValueError, UnicodeError):
            raise SourceError('unavailable', 'X returned a non-JSON response; no challenge handling.') from None
        errors = payload.get('errors') or []
        if errors:
            codes = {e.get('code') for e in errors if isinstance(e, dict)}
            status = 'rate_limited' if 88 in codes else 'auth_required' if codes.intersection({32,89,215}) else 'unavailable'
            raise SourceError(status, 'X GraphQL request failed; no automatic retry.')
        if not isinstance(payload.get('data'), dict):
            raise SourceError('unavailable', 'X response lacks research data.')
        items, cursor = _items(payload)
        parsed = await self._pure('parse', items=items)
        documents = [doc for raw, item in zip(items, parsed) if (doc := normalize(raw, item, query))]
        unique = {doc['document_id']:doc for doc in documents}
        return {'documents':list(unique.values()), 'next_cursor':cursor, 'http_requests':1}

    async def search_page(self, query, limit=10, *, cursor=None, product='Latest'):
        if not isinstance(query,str) or not query.strip() or len(query)>500 or type(limit) is not int or not 1<=limit<=20 or product not in ('Top','Latest'):
            raise SourceError('failed', 'Provide a concise X query and limit 1–20.')
        if cursor is not None and (not isinstance(cursor,str) or len(cursor)>2000):
            raise SourceError('failed', 'Invalid X cursor.')
        variables = {'rawQuery':query,'querySource':'typed_query','product':product,'count':limit}
        if cursor:
            variables['cursor']=cursor
        page=await self._graphql('SearchTimeline',variables,query)
        page['documents']=page['documents'][:limit]
        return page

    async def search(self, query, limit=10):
        return (await self.search_page(query,limit))['documents']

    async def fetch(self, tweet_id, query=''):
        if not isinstance(tweet_id,str) or not re.fullmatch(r'\d{1,25}',tweet_id):
            raise SourceError('failed', 'X fetch requires a numeric post ID.')
        page=await self._graphql('TweetDetail', {'focalTweetId':tweet_id,'referrer':'tweet','with_rux_injections':False,
            'includePromotedContent':False,'rankingMode':'Relevance','withCommunity':True,'withQuickPromoteEligibilityTweetFields':True,
            'withBirdwatchNotes':True,'withVoice':True},query, {'withArticleRichContentState':False,'withArticlePlainText':False,'withGrokAnalyze':False,'withDisallowedReplyControls':False})
        for doc in page['documents']:
            if doc['original_id']==tweet_id:
                return doc
        raise SourceError('not_found', 'Requested X post not present in returned page; replies are not substituted.')
