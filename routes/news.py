from datetime import datetime
import secrets
from urllib.parse import urlsplit
from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file, session
from flask_login import login_required
from services.news_feed import SOURCE_CATEGORIES, SOURCES, load_feed, root
from services.news_scheduler import collection_running, start_manual_collection
from services import rss_stream

bp = Blueprint('news', __name__)


@bp.app_template_filter('news_time')
def format_news_time(value):
    """Format an ISO-8601 timestamp into a readable local-style string."""
    if not value or not isinstance(value, str):
        return ''
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return dt.strftime('%Y-%m-%d %H:%M')
    except ValueError:
        return value


@bp.app_template_filter('news_host')
def format_news_host(url):
    """Extract a clean hostname for display on article cards."""
    if not url or not isinstance(url, str):
        return ''
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith('www.') else host


def _build_rss_context():
    sources = rss_stream.stream(current_app.config)
    categories = []
    cat_counts = {}
    grouped_map = {}
    for source in sources:
        cat = source['category']
        if cat not in grouped_map:
            categories.append(cat)
            cat_counts[cat] = 0
            grouped_map[cat] = []
        cat_counts[cat] += 1
        grouped_map[cat].append(source)
    grouped_sources = [(cat, grouped_map[cat]) for cat in categories]
    rss_counts = {
        'total': len(sources),
        'with_items': sum(1 for source in sources if source.get('items')),
        'failed': sum(1 for source in sources if source.get('status') == 'failed'),
    }
    return sources, grouped_sources, categories, cat_counts, rss_counts


@bp.get('/news')
@login_required
def index():
    if request.args.get('tab') == 'rss':
        csrf = session.setdefault('rss_csrf', secrets.token_hex(32))
        sources, grouped_sources, categories, cat_counts, rss_counts = _build_rss_context()
        return render_template(
            'rss_stream.html',
            sources=sources,
            grouped_sources=grouped_sources,
            categories=categories,
            cat_counts=cat_counts,
            rss_counts=rss_counts,
            refreshing=rss_stream.running(current_app.config),
            csrf=csrf,
        ), {'Cache-Control': 'private, no-store'}

    feed = load_feed(current_app.config)
    source_names = {source_id: name for source_id, name, _, _ in SOURCES}
    source_names.update({source['id']: source['name'] for source in feed['sources']})
    items = feed.get('items', [])
    sources = feed.get('sources', [])

    grouped_items = {}
    for item in items:
        source_id = item.get('source_id', '')
        if source_id not in grouped_items:
            grouped_items[source_id] = {
                'source_id': source_id,
                'source_name': source_names.get(source_id, source_id),
                'category': SOURCE_CATEGORIES.get(source_id, 'other'),
                'items': [],
            }
        grouped_items[source_id]['items'].append(item)
    source_groups = list(grouped_items.values())

    category_counts = {
        'all': len(source_groups),
        'ai': sum(1 for group in source_groups if group['category'] == 'ai'),
        'economy': sum(1 for group in source_groups if group['category'] == 'economy'),
    }
    source_counts = {
        'ok': sum(1 for source in sources if source.get('status') == 'ok'),
        'empty': sum(1 for source in sources if source.get('status') == 'empty'),
        'failed': sum(1 for source in sources if source.get('status') == 'failed'),
    }
    csrf = session.setdefault('news_csrf', secrets.token_hex(32))
    return render_template(
        'news.html',
        feed=feed,
        source_groups=source_groups,
        source_names=source_names,
        source_categories=SOURCE_CATEGORIES,
        category_counts=category_counts,
        source_counts=source_counts,
        news_enabled=current_app.config.get('NEWS_ENABLED', True),
        collecting=collection_running(current_app.config),
        csrf=csrf,
    ), {'Cache-Control': 'private, no-store'}


def _parse_csrf_json(session_key):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        abort(400)
    expected = session.get(session_key, '')
    token = data.get('csrf_token')
    if not expected or not isinstance(token, str) or not secrets.compare_digest(expected, token):
        abort(403)
    return data


@bp.get('/news/status')
@login_required
def status():
    response = jsonify(running=collection_running(current_app.config))
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@bp.post('/news/refresh')
@login_required
def refresh():
    _parse_csrf_json('news_csrf')
    if not current_app.config.get('NEWS_ENABLED', True):
        return jsonify(running=False, started=False, disabled=True), 409
    started = start_manual_collection(current_app.config)
    return jsonify(running=True, started=started), 202


@bp.get('/news/rss/status')
@login_required
def rss_status():
    response = jsonify(running=rss_stream.running(current_app.config))
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@bp.get('/news/rss/fragment')
@login_required
def rss_fragment():
    source_id = request.args.get('source_id')
    sources = rss_stream.stream(current_app.config)
    if source_id is not None:
        selected = [source for source in sources if source['id'] == source_id]
        if not selected:
            abort(400)
    else:
        selected = sources
    cards = {
        source['id']: render_template('rss_source_card.html', source=source)
        for source in selected
    }
    counts = {
        'with_items': sum(1 for source in sources if source.get('items')),
        'failed': sum(1 for source in sources if source.get('status') == 'failed'),
    }
    response = jsonify(cards=cards, counts=counts)
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@bp.post('/news/rss/refresh')
@login_required
def rss_refresh():
    data = _parse_csrf_json('rss_csrf')
    source_id = data.get('source_id')
    if source_id is not None and (not isinstance(source_id, str) or not any(
            source['id'] == source_id for source in rss_stream.sources())):
        abort(400)
    started = rss_stream.start_refresh(current_app.config, source_id)
    return jsonify(running=True, started=started), 202


@bp.get('/news/download')
@login_required
def download():
    path = root(current_app.config) / 'latest.json'
    if not path.is_file():
        abort(404)
    response = send_file(path, as_attachment=True, download_name='news-latest.json',
                         mimetype='application/octet-stream', conditional=True)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Cache-Control'] = 'private, no-store'
    return response
