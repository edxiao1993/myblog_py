"""On-demand shared RSS cache, independent of scheduled news discovery."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import threading

from services.news_feed import SHANGHAI, atomic_json, fetch, item_date, parse_feed, root

CATALOG = Path(__file__).resolve().parents[1] / 'config/rss-feeds.tsv'


def sources():
    result = []
    for line in CATALOG.read_text(encoding='utf-8').splitlines():
        category, name, url = line.split('\t')
        result.append(dict(id=hashlib.sha256(url.encode()).hexdigest()[:16],
                           category=category, name=name, url=url))
    return result


def directory(config):
    folder = root(config) / 'rss'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def cached(config, source_id):
    try:
        return json.loads((directory(config) / (source_id + '.json')).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return dict(items=[], status='never', last_attempt=None, last_success=None)


def stream(config):
    return [dict(source, **cached(config, source['id'])) for source in sources()]


def refresh_source(config, source):
    old = cached(config, source['id'])
    now = datetime.now(SHANGHAI)
    result = dict(old, last_attempt=now.isoformat())
    try:
        entries = parse_feed(fetch(source['url']), source['id'], now, max_age_days=None)
        entries = {item['url']: item for item in entries}
        result.update(items=sorted(entries.values(), key=item_date, reverse=True)[:3],
                      status='ok' if entries else 'empty', last_success=now.isoformat())
    except Exception:
        result['status'] = 'failed'
    atomic_json(directory(config) / (source['id'] + '.json'), result)


def running(config):
    with (directory(config) / '.refresh.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def start_refresh(config, source_id=None):
    selected = [source for source in sources() if source_id is None or source['id'] == source_id]
    if not selected:
        raise ValueError('Unknown RSS source')
    config = dict(config)
    lock = (directory(config) / '.refresh.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return False

    def run():
        try:
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda source: refresh_source(config, source), selected))
        finally:
            lock.close()

    try:
        threading.Thread(target=run, name='rss-refresh', daemon=True).start()
    except Exception:
        lock.close()
        raise
    return True
