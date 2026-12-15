import json
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from flask import Flask
from flask_login import LoginManager, UserMixin
from routes.news import bp
from services.google_news import resolve_article
from services.news_feed import SHANGHAI, SOURCES, SOURCE_LIMIT, atomic_json, collect, fetch_special, load_feed, parse_feed
from services.news_scheduler import NewsScheduler, collection_running, start_manual_collection
from utils.i18n import init_i18n

NOW = datetime(2026, 12, 8, 8, 10, tzinfo=SHANGHAI)
RSS = b'''<rss><channel><item><title>&lt;script&gt;test&lt;/script&gt;</title>
<link>https://example.com/new</link><pubDate>Tue, 08 Dec 2026 00:01:00 GMT</pubDate>
<description>Original text</description></item><item><title>Old</title>
<link>https://example.com/old</link><pubDate>Tue, 01 Dec 2026 00:01:00 GMT</pubDate>
</item></channel></rss>'''


class NewsTests(unittest.TestCase):
    def test_recent_dates_and_safe_urls(self):
        items = parse_feed(RSS, 'test', NOW)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['summary'], 'Original text')
        self.assertEqual(parse_feed(RSS.replace(b'https://example.com/new', b'javascript:alert(1)'), 'test', NOW), [])

    def test_36kr_rss_accepts_publisher_timestamp(self):
        payload = RSS.replace(b'Tue, 08 Dec 2026 00:01:00 GMT', b'2026-12-08 08:01:00  +0800')
        self.assertEqual(parse_feed(payload, '36kr', NOW)[0]['published_at'], '2026-12-08T08:01:00+08:00')

    def test_collection_failure_retains_items_and_writes_daily_file(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {'NEWS_DATA_DIR': directory}
            with patch('services.news_feed.fetch', return_value=RSS):
                result = collect(config, NOW)
            self.assertTrue(result['items'])
            with patch('services.news_feed.fetch', side_effect=OSError):
                result = collect(config, NOW)
            self.assertTrue(result['items'])
            self.assertTrue(all(s['status'] == 'failed' for s in result['sources']))
            self.assertTrue((Path(directory) / '2026-12-08.json').exists())
            self.assertEqual(load_feed(config), result)

    def test_new_sources_and_native_collectors(self):
        ids = {source[0] for source in SOURCES}
        self.assertEqual(ids, {'36kr', 'infoq', 'openai', 'anthropic', 'deepmind',
                               'cnfin', 'ft', 'bloomberg', 'wsj', 'github', 'huggingface',
                               'arxiv_ai', 'arxiv_cl', 'fred', 'stcn', 'yahoo'})
        with patch('services.news_feed.fetch', return_value=b'<h2><a href="/owner/repo">repo</a></h2><a href="/not/trending">no</a>'):
            items = fetch_special('github', NOW)
        self.assertEqual(len(items), 1)
        self.assertIsNone(items[0]['published_at'])
        self.assertEqual(items[0]['kind'], 'ranking')
        with patch('services.news_feed.fetch', return_value=json.dumps([{'paper': {
                'id': '2612.01234', 'title': 'A paper', 'summary': 'Original abstract',
                'publishedAt': '2026-12-07T00:00:00Z'}}]).encode()):
            self.assertEqual(fetch_special('huggingface', NOW)[0]['summary'], 'Original abstract')

    def test_empty_huggingface_feed_uses_discovery(self):
        source_id = 'huggingface'
        with tempfile.TemporaryDirectory() as directory:
            source = next(s for s in SOURCES if s[0] == source_id)
            with patch('services.news_feed.SOURCES', [source]), \
                 patch('services.news_feed.fetch_special', return_value=[]) as native, \
                 patch('services.news_feed.fetch', return_value=RSS) as discovery:
                result = collect({'NEWS_DATA_DIR': directory}, NOW)
            native.assert_called_once_with(source_id, NOW)
            discovery.assert_called_once()
            self.assertTrue(discovery.call_args.args[0].startswith('https://news.google.com/rss/search?'))
            self.assertEqual(result['sources'][0]['method'], 'search')
            self.assertEqual(result['sources'][0]['status'], 'ok')
            self.assertEqual(result['items'][0]['source_id'], source_id)
    def test_empty_primary_feed_and_unavailable_discovery(self):
        for source_id in ('deepmind', 'github'):
            source = next(s for s in SOURCES if s[0] == source_id)
            with tempfile.TemporaryDirectory() as directory, patch('services.news_feed.SOURCES', [source]), \
                    patch('services.news_feed.fetch', side_effect=[b'<rss/>', OSError]) as fetch:
                result = collect({'NEWS_DATA_DIR': directory}, NOW)
                self.assertEqual(result['sources'][0]['status'], 'empty')
                self.assertEqual(fetch.call_count, 1 if source_id == 'github' else 2)

    def test_google_links_are_replaced_and_cached_across_collections(self):
        wrapper = 'https://news.google.com/rss/articles/example'
        publisher = 'https://36kr.com/p/example'
        discovery = RSS.replace(b'https://example.com/new', wrapper.encode())
        direct = RSS.replace(b'https://example.com/new', publisher.encode())
        source = next(source for source in SOURCES if source[0] == '36kr')
        with tempfile.TemporaryDirectory() as directory, patch('services.news_feed.SOURCES', [source]):
            config = {'NEWS_DATA_DIR': directory}
            with patch('services.news_feed.fetch', side_effect=[OSError, discovery]), \
                 patch('services.news_feed.resolve_google_news', return_value={}):
                self.assertEqual(collect(config, NOW)['items'][0]['url'], wrapper)
            with patch('services.news_feed.fetch', return_value=direct), \
                 patch('services.news_feed.resolve_google_news', return_value={wrapper: publisher}) as resolver:
                result = collect(config, NOW)
            resolver.assert_called_once_with([wrapper])
            self.assertEqual([item['url'] for item in result['items']], [publisher])
            self.assertEqual(load_feed(config), result)
            with patch('services.news_feed.fetch', side_effect=[OSError, discovery]), \
                 patch('services.news_feed.resolve_google_news') as resolver:
                self.assertEqual([item['url'] for item in collect(config, NOW)['items']], [publisher])
            resolver.assert_not_called()

    def test_google_article_lookup_reads_the_publisher_url(self):
        publisher = 'https://36kr.com/p/example'

        def google(request):
            self.assertEqual(request.url.host, 'news.google.com')
            if request.method == 'GET':
                self.assertEqual(request.url.path, '/rss/articles/example')
                self.assertEqual(request.url.params['hl'], 'zh-CN')
                return httpx.Response(200, text='<div data-n-a-sg="signature" data-n-a-ts="123"></div>')
            self.assertEqual(request.url.path, '/_/DotsSplashUi/data/batchexecute')
            rows = [['wrb.fr', 'Fbv4je', json.dumps(['garturlres', publisher])]]
            return httpx.Response(200, text=")]}'\n\n" + json.dumps(rows))

        with httpx.Client(transport=httpx.MockTransport(google)) as client:
            self.assertEqual(
                resolve_article(client, 'https://news.google.com/read/example?hl=zh-CN'),
                publisher,
            )

    def test_arxiv_rdf_and_headline_only_results(self):
        payload = b'''<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
            xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
            <item><title>Paper title</title><link>https://arxiv.org/abs/2612.01234</link>
            <description>Paper abstract</description><dc:date>2026-12-07T12:00:00Z</dc:date></item></rdf:RDF>'''
        self.assertEqual(parse_feed(payload, 'arxiv_ai', NOW)[0]['summary'], 'Paper abstract')
        repeated = RSS.replace(b'Original text', b'test')
        self.assertEqual(parse_feed(repeated, 'test', NOW)[0]['summary'], '')

    def test_caps_and_removed_sources(self):
        self.assertEqual(SOURCE_LIMIT, 3)
        with tempfile.TemporaryDirectory() as directory:
            config = {'NEWS_DATA_DIR': directory}
            def item(source, index):
                return dict(source_id=source, title=f'{source} {index}', summary='', url=f'https://example.com/{source}/{index}',
                            published_at=NOW.isoformat(), collected_at=NOW.isoformat())
            old = [item('huxiu', 0)] + [item('openai', i) for i in range(50)] + [item('anthropic', 0)]
            atomic_json(Path(directory) / 'latest.json', dict(items=old, sources=[]))
            with patch('services.news_feed.fetch', side_effect=OSError):
                result = collect(config, NOW)
            self.assertFalse(any(i['source_id'] == 'huxiu' for i in result['items']))
            self.assertEqual(sum(i['source_id'] == 'openai' for i in result['items']), 2)
            self.assertTrue(any(i['source_id'] == 'anthropic' for i in result['items']))

    def test_briefing_quality_and_limits(self):
        from services.news_feed import curate
        def story(source, title, hour=8, summary=''):
            return dict(source_id=source, title=title, url=f'https://example.org/{source}/{title}',
                        published_at=NOW.replace(hour=hour).isoformat(), summary=summary)
        items = [story('ft', 'Daily column'), story('wsj', 'Fed rate decision - WSJ', 7,
                 'Fed rate decision  WSJ'), story('ft', 'Fed rate decision - Financial Times', 6),
                 story('openai', 'Login'), story('anthropic', 'Social Media Disclosure - Anthropic'),
                 story('github', 'Flix - GitHub - GitHub'), story('aws', 'Cloud news')]
        result = curate(items)
        self.assertEqual([i['title'] for i in result], ['Fed rate decision - WSJ', 'Daily column'])
        self.assertEqual(result[0]['summary'], '')
        full = curate([dict(story(s[0], f'{s[0]} update {n}'), kind='ranking') for s in SOURCES for n in range(5)])
        self.assertEqual(len(full), 44)

    def test_slots_shared_across_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {'NEWS_DATA_DIR': directory}
            a, b = NewsScheduler(config), NewsScheduler(config)
            with patch('services.news_scheduler.collect') as job:
                self.assertTrue(a.run_due(NOW.replace(minute=9)))  # catch up previous evening
                self.assertTrue(a.run_due(NOW))
                self.assertFalse(b.run_due(NOW))
                self.assertFalse(a.run_due(NOW.replace(hour=20, minute=9)))
                self.assertTrue(b.run_due(NOW.replace(hour=20)))
                self.assertEqual(job.call_count, 3)

    def test_auth_locales_and_escaping(self):
        class User(UserMixin):
            id = '1'
        with tempfile.TemporaryDirectory() as directory:
            app = Flask(__name__, template_folder='../templates', static_folder='../static')
            app.config.update(SECRET_KEY='test', TESTING=True, NEWS_DATA_DIR=directory)
            login = LoginManager(app)
            login.user_loader(lambda uid: User())
            init_i18n(app)
            app.register_blueprint(bp)
            # Render standalone news template without the application's navigation routes.
            from jinja2 import ChoiceLoader, DictLoader
            app.jinja_loader = ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}), app.jinja_loader])
            client = app.test_client()
            self.assertEqual(client.get('/news').status_code, 401)
            self.assertEqual(client.get('/news/download').status_code, 401)
            with client.session_transaction() as session:
                session['_user_id'] = '1'
                session['_fresh'] = True
            self.assertIn(b'News Feed', client.get('/news').data)
            self.assertEqual(client.get('/news/download').status_code, 404)
            atomic_json(Path(directory) / 'latest.json', {'updated_at': NOW.isoformat(), 'sources': [], 'items': [
                {'source_id': 'infoq', 'title': '<script>alert(1)</script>', 'summary': '<img src=x>',
                 'url': 'https://example.com', 'published_at': NOW.isoformat()},
                {'source_id': 'infoq', 'title': 'Discovery', 'summary': '',
                 'url': 'https://news.google.com/rss/articles/example', 'published_at': NOW.isoformat()}]})
            download = client.get('/news/download')
            self.assertEqual(download.status_code, 200)
            self.assertIn('attachment;', download.headers['Content-Disposition'])
            self.assertEqual(download.headers['Cache-Control'], 'private, no-store')
            self.assertIn(b'example.com', download.data)
            download.close()
            client.set_cookie('language', 'zh-CN')
            response = client.get('/news').get_data(as_text=True)
            self.assertIn('下载资讯 JSON', response)
            self.assertIn('资讯动态', response)
            self.assertIn('在 Google 新闻中打开', response)
            self.assertIn('&lt;script&gt;', response)
            self.assertNotIn('<img src=x>', response)
            self.assertIn('Original', parse_feed(RSS, 'test', NOW)[0]['summary'])

    def test_categories_formatted_timestamps_and_source_health_summary(self):
        class User(UserMixin):
            id = '1'
        with tempfile.TemporaryDirectory() as directory:
            app = Flask(__name__, template_folder='../templates', static_folder='../static')
            app.config.update(SECRET_KEY='test', TESTING=True, NEWS_DATA_DIR=directory)
            login = LoginManager(app)
            login.user_loader(lambda uid: User())
            init_i18n(app)
            app.register_blueprint(bp)
            from jinja2 import ChoiceLoader, DictLoader
            app.jinja_loader = ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}), app.jinja_loader])
            atomic_json(Path(directory) / 'latest.json', {
                'updated_at': NOW.isoformat(),
                'sources': [
                    {'id': 'openai', 'name': 'OpenAI', 'status': 'ok', 'method': 'rss', 'last_success': NOW.isoformat()},
                    {'id': 'wsj', 'name': 'WSJ', 'status': 'failed', 'last_success': None},
                ],
                'items': [
                    {'source_id': 'openai', 'title': 'Model Release', 'summary': 'Details',
                     'url': 'https://www.openai.com/news/model', 'published_at': NOW.isoformat(), 'collected_at': NOW.isoformat()},
                    {'source_id': 'openai', 'title': 'Second OpenAI Post', 'summary': 'More',
                     'url': 'https://www.openai.com/news/second', 'published_at': NOW.isoformat(), 'collected_at': NOW.isoformat()},
                    {'source_id': 'arxiv_ai', 'title': 'Research paper', 'url': 'https://arxiv.org/abs/1',
                     'published_at': NOW.isoformat()},
                    {'source_id': 'sec', 'title': 'Removed article', 'url': 'https://sec.gov/1',
                     'published_at': NOW.isoformat()},
                    {'source_id': 'wsj', 'title': 'Markets Update', 'summary': '',
                     'url': 'https://www.wsj.com/markets', 'published_at': NOW.isoformat(), 'collected_at': NOW.isoformat()},
                ],
            })
            client = app.test_client()
            with client.session_transaction() as session:
                session['_user_id'] = '1'
                session['_fresh'] = True
            html = client.get('/news').get_data(as_text=True)
            self.assertEqual(html.count('data-news-item'), 3)
            self.assertNotIn('Research paper', html)
            self.assertNotIn('Removed article', html)
            self.assertIn('Research &amp; investing', html)
            extra = client.get('/news?tab=research').get_data(as_text=True)
            self.assertIn('Research paper', extra)
            self.assertNotIn('Markets Update', extra)
            self.assertNotIn('Removed article', extra)
            self.assertIn("Feed details", html)
            self.assertEqual(html.count('href="https://www.wsj.com/markets"'), 1)
            self.assertNotIn("Summary unavailable", html)
            self.assertIn('data-bs-target="#newsSourceStatusModal"', html)
            self.assertIn('id="newsSourceStatusModal"', html)
            self.assertIn('data-filter-cat="ai"', html)
            self.assertIn('data-filter-cat="economy"', html)
            self.assertIn('1 OK', html)
            self.assertIn('1 failed', html)
            self.assertIn('2026-12-08 08:10', html)
            self.assertIn('openai.com', html)
            self.assertIn('id="news-source-filter"', html)
            self.assertIn('id="news-search-input"', html)
            self.assertIn('id="news-refresh-btn"', html)
            self.assertIn('Collect now', html)
            client.set_cookie('language', 'zh-CN')
            self.assertIn('资讯详情', client.get('/news').get_data(as_text=True))
            self.assertIn('研究与投资', client.get('/news?tab=research').get_data(as_text=True))
            self.assertIn('立即采集', client.get('/news').get_data(as_text=True))

    def test_manual_collection_lock_and_routes(self):
        class User(UserMixin):
            id = '1'
        with tempfile.TemporaryDirectory() as directory:
            config = {'NEWS_DATA_DIR': directory}
            import fcntl
            (Path(directory) / '.schedule.lock').parent.mkdir(parents=True, exist_ok=True)
            with (Path(directory) / '.schedule.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertTrue(collection_running(config))
                self.assertFalse(start_manual_collection(config))
            self.assertFalse(collection_running(config))

            class InlineThread:
                def __init__(self, target, **kwargs):
                    self.target = target
                def start(self):
                    self.target()

            with patch('services.news_scheduler.threading.Thread', InlineThread), \
                 patch('services.news_scheduler.collect') as run_collect:
                self.assertFalse(start_manual_collection({**config, 'NEWS_ENABLED': False}))
                run_collect.assert_not_called()
                self.assertTrue(start_manual_collection(config))
                run_collect.assert_called_once_with(config)
            self.assertFalse(collection_running(config))

            app = Flask(__name__, template_folder='../templates', static_folder='../static')
            app.config.update(SECRET_KEY='test', TESTING=True, NEWS_DATA_DIR=directory)
            login = LoginManager(app)
            login.user_loader(lambda uid: User())
            init_i18n(app)
            app.register_blueprint(bp)
            from jinja2 import ChoiceLoader, DictLoader
            app.jinja_loader = ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}), app.jinja_loader])
            client = app.test_client()
            self.assertEqual(client.get('/news/status').status_code, 401)
            self.assertEqual(client.post('/news/refresh').status_code, 401)
            with client.session_transaction() as session:
                session['_user_id'] = '1'
                session['_fresh'] = True
            client.get('/news')
            with client.session_transaction() as session:
                token = session['news_csrf']
            self.assertEqual(client.post('/news/refresh', json={}).status_code, 403)
            with patch('routes.news.start_manual_collection', return_value=True) as start:
                resp = client.post('/news/refresh', json={'csrf_token': token})
                self.assertEqual(resp.status_code, 202)
                self.assertEqual(resp.json, {'running': True, 'started': True})
                start.assert_called_once()
            app.config['NEWS_ENABLED'] = False
            disabled_resp = client.post('/news/refresh', json={'csrf_token': token})
            self.assertEqual(disabled_resp.status_code, 409)
            self.assertEqual(disabled_resp.json, {'running': False, 'started': False, 'disabled': True})
            self.assertEqual(client.get('/news/status').json, {'running': False})


if __name__ == '__main__':
    unittest.main()
