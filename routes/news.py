import secrets
from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file, session
from flask_login import login_required
from services.news_feed import load_feed, root
from services import rss_stream

bp = Blueprint('news', __name__)


@bp.get('/news')
@login_required
def index():
    if request.args.get('tab') == 'rss':
        csrf = session.setdefault('rss_csrf', secrets.token_hex(32))
        return render_template('rss_stream.html', sources=rss_stream.stream(current_app.config),
                               refreshing=rss_stream.running(current_app.config), csrf=csrf), {
                                   'Cache-Control': 'private, no-store'}
    feed = load_feed(current_app.config)
    return render_template('news.html', feed=feed,
                           source_names={source['id']: source['name'] for source in feed['sources']})


@bp.get('/news/rss/status')
@login_required
def rss_status():
    response = jsonify(running=rss_stream.running(current_app.config))
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@bp.post('/news/rss/refresh')
@login_required
def rss_refresh():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        abort(400)
    expected = session.get('rss_csrf', '')
    token = data.get('csrf_token')
    if not expected or not isinstance(token, str) or not secrets.compare_digest(expected, token):
        abort(403)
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
