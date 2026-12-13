import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask
from flask_login import LoginManager, UserMixin
from jinja2 import ChoiceLoader, DictLoader

from routes.news import bp
from services import rss_stream
from utils.i18n import init_i18n

RSS = b'''<rss><channel><item><title>Original &lt;script&gt; title</title>
<link>https://example.com/article</link><pubDate>Tue, 01 Dec 2020 00:00:00 GMT</pubDate>
<description>Original summary</description></item></channel></rss>'''


class RSSStreamTests(unittest.TestCase):
    def test_catalog(self):
        sources = rss_stream.sources()
        self.assertEqual(len({s['id'] for s in sources}), len(sources))
        self.assertIn('虎嗅', {s['name'] for s in sources})

    def test_cache_retains_failed_sources_and_accepts_old_posts(self):
        with tempfile.TemporaryDirectory() as folder:
            config = {'NEWS_DATA_DIR': folder}
            source = rss_stream.sources()[0]
            with patch('services.rss_stream.fetch', return_value=RSS):
                rss_stream.refresh_source(config, source)
            original = rss_stream.cached(config, source['id'])
            self.assertEqual(original['items'][0]['summary'], 'Original summary')
            with patch('services.rss_stream.fetch', side_effect=OSError):
                rss_stream.refresh_source(config, source)
            failed = rss_stream.cached(config, source['id'])
            self.assertEqual(failed['items'], original['items'])
            self.assertEqual(failed['last_success'], original['last_success'])
            self.assertEqual(failed['status'], 'failed')
            self.assertFalse((Path(folder) / 'latest.json').exists())

    def test_lock_and_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            config = {'NEWS_DATA_DIR': folder}
            import fcntl
            with (rss_stream.directory(config) / '.refresh.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertTrue(rss_stream.running(config))
                self.assertFalse(rss_stream.start_refresh(config))
            self.assertFalse(rss_stream.running(config))
            with self.assertRaises(ValueError):
                rss_stream.start_refresh(config, '../../bad')
            # Execute background jobs inline to check both single-source and all-source targeting.
            class InlineThread:
                def __init__(self, target, **kwargs):
                    self.target = target
                def start(self):
                    self.target()
            class InlinePool:
                def __init__(self, **kwargs):
                    pass
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    pass
                def map(self, function, entries):
                    return map(function, entries)
            with patch('services.rss_stream.threading.Thread', InlineThread), \
                 patch('services.rss_stream.ThreadPoolExecutor', InlinePool), \
                 patch('services.rss_stream.refresh_source') as refresh:
                source = rss_stream.sources()[0]
                self.assertTrue(rss_stream.start_refresh(config, source['id']))
                refresh.assert_called_once_with(config, source)
                refresh.reset_mock()
                self.assertTrue(rss_stream.start_refresh(config))
                self.assertEqual(refresh.call_count, len(rss_stream.sources()))
            self.assertFalse(rss_stream.running(config))

    def test_routes_auth_csrf_cache_and_locales(self):
        class User(UserMixin):
            id = '1'
        with tempfile.TemporaryDirectory() as folder:
            app = Flask(__name__, template_folder=str(Path('templates').resolve()))
            app.config.update(TESTING=True, SECRET_KEY='test', NEWS_DATA_DIR=folder)
            login = LoginManager(app)
            login.user_loader(lambda uid: User())
            app.register_blueprint(bp)
            init_i18n(app)
            app.jinja_loader = ChoiceLoader([DictLoader({'base.html': '{% block content %}{% endblock %}'}), app.jinja_loader])
            client = app.test_client()
            self.assertEqual(client.get('/news?tab=rss').status_code, 401)
            self.assertEqual(client.post('/news/rss/refresh').status_code, 401)
            self.assertEqual(client.get('/news/rss/status').status_code, 401)
            self.assertEqual(client.get('/news/rss/fragment').status_code, 401)
            with client.session_transaction() as session:
                session['_user_id'] = '1'
                session['_fresh'] = True
            with patch('services.rss_stream.fetch') as fetch:
                body = client.get('/news?tab=rss').get_data(as_text=True)
                fetch.assert_not_called()
            self.assertIn('RSS feeds stream', body)
            self.assertIn('Refresh all sources', body)
            self.assertEqual(client.post('/news/rss/refresh', json={}).status_code, 403)
            with client.session_transaction() as session:
                token = session['rss_csrf']
            with patch('services.rss_stream.start_refresh', return_value=True) as start:
                self.assertEqual(client.post('/news/rss/refresh', json={'csrf_token': token}).status_code, 202)
                start.assert_called_once()
                source_id = rss_stream.sources()[0]['id']
                self.assertEqual(client.post('/news/rss/refresh', json={'csrf_token': token, 'source_id': source_id}).status_code, 202)
                self.assertEqual(start.call_args.args[1], source_id)
                self.assertEqual(client.post('/news/rss/refresh', json={'csrf_token': token, 'source_id': 'invalid'}).status_code, 400)
            with patch('services.rss_stream.fetch', return_value=RSS):
                rss_stream.refresh_source(app.config, rss_stream.sources()[0])
            client.set_cookie('language', 'zh-CN')
            body = client.get('/news?tab=rss').get_data(as_text=True)
            self.assertIn('RSS 订阅流', body)
            self.assertIn('人工智能', body)
            self.assertIn('Simon Willison', body)
            self.assertIn('Original  title', body)
            self.assertNotIn('Original <script> title', body)
            self.assertIn('Original summary', body)
            self.assertIn('data-rss-cat="Artificial Intelligence"', body)
            self.assertIn('id="rss-status-filter"', body)
            self.assertIn('id="rss-search-input"', body)
            self.assertIn('2020-12-01', body)
            self.assertIn('data-fragment-url="/news/rss/fragment"', body)
            fragment = client.get('/news/rss/fragment', query_string={'source_id': source_id})
            self.assertEqual(fragment.headers['Cache-Control'], 'private, no-store')
            self.assertEqual(list(fragment.json['cards']), [source_id])
            self.assertEqual(fragment.json['counts'], {'with_items': 1, 'failed': 0})
            card = fragment.json['cards'][source_id]
            self.assertIn('刷新此来源', card)
            self.assertIn('Original summary', card)
            self.assertNotIn('Original <script> title', card)
            self.assertIn(card, body)
            self.assertEqual(set(client.get('/news/rss/fragment').json['cards']),
                             {source['id'] for source in rss_stream.sources()})
            self.assertEqual(client.get('/news/rss/fragment?source_id=invalid').status_code, 400)
            self.assertEqual(client.get('/news/rss/status').json, {'running': False})


if __name__ == '__main__':
    unittest.main()
