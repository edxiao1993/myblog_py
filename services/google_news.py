"""Resolve Google News article URLs during collection."""
from concurrent.futures import ThreadPoolExecutor
import json
import re
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx


HOST = 'news.google.com'
BASE = 'https://' + HOST
# Google News expects this client context with its article lookup RPC.
CLIENT_CONTEXT = [
    ['X', 'X', ['X', 'X'], None, None, 1, 1, 'US:en', None, 1, None, None, None, None, None, 0, 1],
    'X', 'X', 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0,
]


def publisher_url(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme in ('http', 'https') and parsed.hostname
                and not parsed.username and parsed.hostname not in (
                    HOST, 'google.com', 'www.google.com', 'consent.google.com')):
            return url
    except ValueError:
        pass
    return None


def resolve_article(client, url):
    try:
        parsed = urlsplit(url)
        article = re.fullmatch(r'/(?:rss/articles|articles|read)/([\w-]+)', parsed.path)
        if parsed.hostname != HOST or not article:
            return None
        article_id = article[1]
        query = parse_qs(parsed.query)
        locale = {key: query.get(key, [default])[0] for key, default in (
            ('hl', 'en-US'), ('gl', 'US'), ('ceid', 'US:en'),
        )}
        page = client.get(f'{BASE}/rss/articles/{article_id}', params=locale)
        if page.is_redirect:
            target = urljoin(str(page.url), page.headers.get('location', ''))
            direct = publisher_url(target)
            if direct:
                return direct
            if urlsplit(target).hostname == HOST and urlsplit(target).scheme == 'https':
                page = client.get(target)
        page.raise_for_status()
        signature = re.search(r'data-n-a-sg="([^"]+)"', page.text)
        timestamp = re.search(r'data-n-a-ts="([0-9]+)"', page.text)
        if not signature or not timestamp:
            return None
        request = ['garturlreq', CLIENT_CONTEXT, article_id, int(timestamp[1]), signature[1]]
        response = client.post(
            f'{BASE}/_/DotsSplashUi/data/batchexecute',
            data={'f.req': json.dumps([[['Fbv4je', json.dumps(request), None, 'generic']]])},
        )
        response.raise_for_status()
        # The response prefixes JSON frames with an anti-XSSI line and byte counts.
        for line in response.text.splitlines():
            if not line.startswith('[['):
                continue
            for row in json.loads(line):
                if len(row) >= 3 and row[:2] == ['wrb.fr', 'Fbv4je'] and isinstance(row[2], str):
                    payload = json.loads(row[2])
                    if payload[:1] == ['garturlres'] and len(payload) >= 2:
                        return publisher_url(payload[1])
    except (httpx.HTTPError, ValueError, TypeError):
        pass
    return None


def resolve_google_news(urls):
    with httpx.Client(http2=True, timeout=5) as client, ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(urls, pool.map(lambda url: resolve_article(client, url), urls)))
