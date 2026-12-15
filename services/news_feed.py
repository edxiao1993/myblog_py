"""Shared file-only news collection. No model-generated or translated source text."""
import json
import os
from difflib import SequenceMatcher
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from http.client import IncompleteRead
from pathlib import Path
import re
import tempfile
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
from services.google_news import HOST as GOOGLE_NEWS_HOST, resolve_google_news

SHANGHAI = ZoneInfo('Asia/Shanghai')
# Google News discovery is a fallback, not a guarantee of access from China.
SOURCES = [
    ('36kr', '36氪', '36kr.com', 'https://www.36kr.com/feed'),
    ('huggingface', 'Hugging Face Daily Papers', 'huggingface.co/papers', None),
    ('arxiv_ai', 'arXiv cs.AI', 'arxiv.org', 'https://rss.arxiv.org/rss/cs.AI'),
    ('arxiv_cl', 'arXiv cs.CL', 'arxiv.org', 'https://rss.arxiv.org/rss/cs.CL'),
    ('github', 'GitHub Trending', 'github.com/trending', None),
    ('deepmind', 'Google DeepMind', 'deepmind.google', 'https://deepmind.google/blog/rss.xml'),
    ('infoq', 'InfoQ', 'infoq.com', 'https://feed.infoq.com/'),
    ('openai', 'OpenAI', 'openai.com', 'https://openai.com/news/rss.xml'),
    ('anthropic', 'Anthropic', 'anthropic.com', None),
    ('stcn', '证券时报', 'stcn.com', None),
    ('cnfin', '中国金融信息网', 'cnfin.com', None),
    ('yahoo', 'Yahoo Finance', 'finance.yahoo.com', 'https://finance.yahoo.com/news/rssindex'),
    ('fred', 'FRED', 'fred.stlouisfed.org', 'https://fred.stlouisfed.org/feeds/releases.xml'),
    ('ft', 'Financial Times', 'ft.com', 'https://www.ft.com/rss/home'),
    ('bloomberg', 'Bloomberg', 'bloomberg.com', None),
    ('wsj', 'WSJ', 'wsj.com', 'https://feeds.content.dowjones.io/public/rss/RSSMarketsMain'),
]
SOURCE_LIMIT = 3
BRIEFING_LIMITS = {
    'openai': 2, 'anthropic': 2, 'deepmind': 2, '36kr': 3, 'infoq': 3,
    'bloomberg': 3, 'ft': 3, 'cnfin': 3, 'wsj': 2,
}
AI_SOURCES = {'36kr', 'huggingface', 'arxiv_ai', 'arxiv_cl', 'github', 'deepmind',
              'infoq', 'openai', 'anthropic'}
SOURCE_CATEGORIES = {
    source_id: ('ai' if source_id in AI_SOURCES else 'economy')
    for source_id, _, _, _ in SOURCES
}
DISCOVERY_QUERIES = {
    '36kr': 'site:36kr.com ("8点1氪" OR AI OR 智能体 OR 经济)',
    'anthropic': 'site:anthropic.com/news OR site:anthropic.com/research',
}
PRIORITY = re.compile(
    r'\b(fed|inflation|tariffs?|gdp|central bank|monetary policy|launches|introducing|'
    r'open.sources?|ai agents?|new model)\b|央行|降息|经济工作会议|大模型|智能体|发布|关税', re.I)
LOW_PRIORITY = re.compile(r'\b(sponsored|webinar|giveaway|holiday|shares (rise|fall))\b|涨停|跌停|促销', re.I)


def rank_time(item):
    title = item['title']
    hours = -12 if LOW_PRIORITY.search(title) else 6 if PRIORITY.search(title) else 0
    return datetime.fromisoformat(item_date(item)) + timedelta(hours=hours)


def curate(items):
    """Apply the same reading rules to newly collected and previously cached snapshots."""
    selected = []
    counts = {}
    seen = set()
    headlines = []
    for item in sorted(items, key=rank_time, reverse=True):
        source = item['source_id']
        if source not in SOURCE_CATEGORIES or counts.get(source, 0) >= BRIEFING_LIMITS.get(source, SOURCE_LIMIT):
            continue
        url = urlsplit(item['url'])
        title = item['title'].strip()
        if (re.match(r'^(login|sign in|social media disclosure|directory listing|讨论详情)(?:$| - )', title, re.I)
                or re.search(r'/(login|signin|profiles?|authors?|discussions?)(/|$)', url.path, re.I)
                or (source == 'github' and item.get('kind') != 'ranking')):
            continue
        summary = item.get('summary') or ''
        if re.sub(r'[\s-]+', '', summary.casefold()) == re.sub(r'[\s-]+', '', title.casefold()):
            summary = ''
        headline = re.sub(r'\W+', '', re.sub(
            r' - (Financial Times|WSJ|Bloomberg(?:\.com)?|Yahoo Finance|36Kr|中国金融信息网|证券时报网?)$',
            '', title, flags=re.I).casefold())
        key = url._replace(fragment='').geturl()
        if key in seen or any(headline == old or (
                len(headline) >= 24 and re.findall(r'\d+', headline) == re.findall(r'\d+', old)
                and SequenceMatcher(None, headline, old).ratio() >= 0.92) for old in headlines):
            continue
        seen.add(key)
        headlines.append(headline)
        selected.append(dict(item, summary=summary))
        counts[source] = counts.get(source, 0) + 1
    return selected


def root(config):
    return Path(config.get('NEWS_DATA_DIR', 'data/news')).resolve()


def atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.news-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def load_feed(config):
    try:
        return json.loads((root(config) / 'latest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'items': [], 'sources': [], 'updated_at': None}


def clean(text):
    return unescape(re.sub(r'<[^>]*>', '', text or '')).strip()


def parse_feed(payload, source_id, now, max_age_days=3):
    tree = ET.fromstring(payload)
    ns = {'a': 'http://www.w3.org/2005/Atom'}
    entries = tree.findall('./channel/item') + tree.findall('a:entry', ns)
    entries += tree.findall('{http://purl.org/rss/1.0/}item')
    items = []
    for entry in entries:
        def text(rss, atom):
            return (entry.findtext(rss) or entry.findtext('a:' + atom, namespaces=ns)
                    or entry.findtext('{http://purl.org/rss/1.0/}' + rss) or '')
        link = text('link', 'link')
        if not link:
            element = entry.find('a:link', ns)
            link = element.get('href', '') if element is not None else ''
        parsed = urlsplit(link)
        if parsed.scheme not in ('http', 'https') or not parsed.netloc:
            continue
        date = (text('pubDate', 'published') or entry.findtext('a:updated', namespaces=ns)
                or entry.findtext('{http://purl.org/dc/elements/1.1/}date'))
        try:
            published = parsedate_to_datetime(date) if date else None
        except (ValueError, TypeError):
            try:
                iso_date = re.sub(r'\s+([+-]\d{4})$', r'\1', date)
                published = datetime.fromisoformat(iso_date.replace('Z', '+00:00'))
            except (ValueError, AttributeError):
                published = None
        # Unknown dates are excluded: never pass old search results off as fresh news.
        if published is None or published.tzinfo is None:
            continue
        published = published.astimezone(SHANGHAI)
        if published > now + timedelta(minutes=10) or (
                max_age_days is not None and published < now - timedelta(days=max_age_days)):
            continue
        title = clean(text('title', 'title'))
        if not title or title.startswith('- ') or title in ('预约直播', '预约直播 - 36Kr'):
            continue
        summary = clean(text('description', 'summary'))[:1500]
        if summary == title or summary.replace(' ', '') == title.replace(' ', ''):
            summary = ''
        items.append({'title': title, 'url': link, 'source_id': source_id,
                      'published_at': published.isoformat(),
                      'summary': summary,
                      'collected_at': now.isoformat()})
    return items


def fetch(url):
    request = Request(url, headers={'User-Agent': os.environ.get('NEWS_USER_AGENT', 'MyBlogNews/1.0 (RSS reader)')})
    with urlopen(request, timeout=15) as response:
        try:
            payload = response.read(2 * 1024 * 1024 + 1)
        except IncompleteRead as error:
            if urlsplit(url).hostname != GOOGLE_NEWS_HOST:
                raise
            # The XML parser still rejects a feed whose closing tags are missing.
            payload = error.partial
    if len(payload) > 2 * 1024 * 1024:
        raise ValueError('Feed too large')
    return payload


def item_date(item):
    return item.get('published_at') or item['collected_at']


class TrendingParser(HTMLParser):
    """Extract repository links only from GitHub Trending's h2 headings."""
    def __init__(self):
        super().__init__()
        self.heading = False
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == 'h2':
            self.heading = True
        if tag == 'a' and self.heading:
            href = dict(attrs).get('href', '')
            if re.fullmatch(r'/[\w.-]+/[\w.-]+', href):
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag == 'h2':
            self.heading = False


def fetch_special(source_id, now):
    if source_id == 'github':
        parser = TrendingParser()
        parser.feed(fetch('https://github.com/trending?since=daily').decode('utf-8'))
        return [{'title': path.lstrip('/'), 'url': 'https://github.com' + path,
                 'source_id': source_id, 'summary': '', 'kind': 'ranking',
                 'published_at': None, 'collected_at': now.isoformat()}
                for path in dict.fromkeys(parser.links)][:SOURCE_LIMIT]
    papers = json.loads(fetch('https://huggingface.co/api/daily_papers'))
    result = []
    for entry in papers:
        paper = entry.get('paper', {})
        identifier = paper.get('id', '')
        if not re.fullmatch(r'\d{4}\.\d{4,5}', identifier):
            continue
        try:
            published = datetime.fromisoformat(paper['publishedAt'].replace('Z', '+00:00'))
            if published.tzinfo is None or not now - timedelta(days=3) <= published <= now:
                continue
        except (ValueError, KeyError):
            continue
        result.append({'title': clean(paper.get('title')), 'url': 'https://huggingface.co/papers/' + identifier,
                       'source_id': source_id, 'summary': clean(paper.get('summary'))[:1500],
                       'published_at': published.astimezone(SHANGHAI).isoformat(),
                       'collected_at': now.isoformat()})
    return result


def collect(config, now=None, stop_event=None):
    now = now or datetime.now(SHANGHAI)
    old = load_feed(config)
    active = {source[0] for source in SOURCES}
    items = {(item['source_id'], item['url']): item for item in old['items']
             if item['source_id'] in active
             and item_date(item) >= (now - timedelta(days=3)).isoformat()}
    previous = {source['id']: source for source in old['sources']}
    statuses = []
    for source_id, name, domain, direct in SOURCES:
        if stop_event and stop_event.is_set():
            raise InterruptedError('News collection stopped')
        # For sources without public RSS, collect indexed headlines with source links.
        edition = '&hl=zh-CN&gl=CN&ceid=CN:zh-Hans' if source_id in ('36kr', 'stcn', 'cnfin') else '&hl=en-US&gl=US&ceid=US:en'
        discovery = 'https://news.google.com/rss/search?q=' + quote(DISCOVERY_QUERIES.get(source_id, 'site:' + domain) + ' when:3d') + edition
        status = {'id': source_id, 'name': name, 'last_success': previous.get(source_id, {}).get('last_success')}
        try:
            try:
                if source_id in ('huggingface', 'github'):
                    fresh = fetch_special(source_id, now)
                    method = 'api' if source_id == 'huggingface' else 'snapshot'
                else:
                    fresh = parse_feed(fetch(direct or discovery), source_id, now)
                    method = 'rss' if direct else 'search'
                if not fresh and (direct or source_id == 'huggingface'):
                    try:
                        fresh = parse_feed(fetch(discovery), source_id, now)
                        method = 'search'
                    except Exception:
                        pass  # The primary feed responded successfully with no recent items.
            except Exception:
                if not direct and source_id != 'huggingface':
                    raise
                fresh = parse_feed(fetch(discovery), source_id, now)
                method = 'search'
            status['method'] = method
            if source_id == 'github' and fresh:
                items = {key: item for key, item in items.items() if item['source_id'] != source_id}
            for item in fresh:
                key = (source_id, item['url'])
                wrapper = items.get(key, {}).get('google_news_url')
                items[key] = dict(item, google_news_url=wrapper) if wrapper else item
            status.update(status='ok' if fresh else 'empty', last_success=now.isoformat())
        except Exception:
            # Do not persist response bodies or credentials in error messages.
            status['status'] = 'failed'
        statuses.append(status)
    # Shortlist each source before making external requests, with room for duplicates.
    candidates = [
        item for source_id in sorted(active)
        for item in sorted((item for item in items.values() if item['source_id'] == source_id),
                           key=rank_time, reverse=True)[:SOURCE_LIMIT * 2]
    ]
    resolved = {item['google_news_url']: item['url'] for item in candidates if item.get('google_news_url')}
    pending = list(dict.fromkeys(
        item['url'] for item in candidates
        if urlsplit(item['url']).hostname == GOOGLE_NEWS_HOST and item['url'] not in resolved
    ))
    if pending:
        resolved.update(resolve_google_news(pending))
    selected = {}
    for item in candidates:
        source_items = selected.setdefault(item['source_id'], {})
        original = item['url']
        publisher = resolved.get(original)
        if publisher:
            item = dict(item, url=publisher, google_news_url=original)
        existing = source_items.get(item['url'])
        if existing:
            # Keep publisher feed content when a discovery result matches its URL.
            direct = item if not publisher else existing
            wrapper = item.get('google_news_url') or existing.get('google_news_url')
            source_items[item['url']] = dict(direct, google_news_url=wrapper) if wrapper else direct
        else:
            source_items[item['url']] = item
    result = {'updated_at': now.isoformat(), 'sources': statuses,
              'items': curate(item for group in selected.values() for item in group.values())}
    atomic_json(root(config) / (now.date().isoformat() + '.json'), result)
    atomic_json(root(config) / 'latest.json', result)
    return result
