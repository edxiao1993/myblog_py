import json
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask
from flask_login import LoginManager, UserMixin
from routes.news import bp
from services.news_feed import SHANGHAI, SOURCES, SOURCE_LIMIT, atomic_json, collect, fetch_special, load_feed, parse_feed
from services.news_scheduler import NewsScheduler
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
        self.assertNotIn('huxiu', ids)
        self.assertTrue({'github', 'huggingface', 'arxiv_ai', 'arxiv_cl', 'deepmind',
                         'sec', 'fred', 'substack', 'xueqiu', 'youzhiyouxing',
                         'ft', 'wsj', 'bloomberg', 'yahoo', 'seekingalpha'} <= ids)
        with patch('services.news_feed.fetch', return_value=b'<h2><a href="/owner/repo">repo</a></h2><a href="/not/trending">no</a>'):
            items = fetch_special('github', NOW)
        self.assertEqual(len(items), 1)
        self.assertIsNone(items[0]['published_at'])
        self.assertEqual(items[0]['kind'], 'ranking')
        with patch('services.news_feed.fetch', return_value=json.dumps([{'paper': {
                'id': '2612.01234', 'title': 'A paper', 'summary': 'Original abstract',
                'publishedAt': '2026-12-07T00:00:00Z'}}]).encode()):
            self.assertEqual(fetch_special('huggingface', NOW)[0]['summary'], 'Original abstract')

    def test_empty_native_collectors_use_discovery(self):
        for source_id in ('github', 'huggingface'):
            with self.subTest(source=source_id), tempfile.TemporaryDirectory() as directory:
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
                return dict(source_id=source, title='Title', summary='', url=f'https://example.com/{source}/{index}',
                            published_at=NOW.isoformat(), collected_at=NOW.isoformat())
            old = [item('huxiu', 0)] + [item('openai', i) for i in range(50)] + [item('anthropic', 0)]
            atomic_json(Path(directory) / 'latest.json', dict(items=old, sources=[]))
            with patch('services.news_feed.fetch', side_effect=OSError):
                result = collect(config, NOW)
            self.assertFalse(any(i['source_id'] == 'huxiu' for i in result['items']))
            self.assertEqual(sum(i['source_id'] == 'openai' for i in result['items']), SOURCE_LIMIT)
            self.assertTrue(any(i['source_id'] == 'anthropic' for i in result['items']))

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
                {'source_id': 'test', 'title': '<script>alert(1)</script>', 'summary': '<img src=x>',
                 'url': 'https://example.com', 'published_at': NOW.isoformat()}]})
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
            self.assertIn('&lt;script&gt;', response)
            self.assertNotIn('<img src=x>', response)
            self.assertIn('Original', parse_feed(RSS, 'test', NOW)[0]['summary'])


if __name__ == '__main__':
    unittest.main()
