"""Twice-daily Shanghai wall-clock schedule with same-host worker locking."""
import atexit
from datetime import datetime, timedelta
import fcntl
import logging
import os
import threading

from services.news_feed import SHANGHAI, atomic_json, collect, root

_start_lock = threading.Lock()


class NewsScheduler:
    def __init__(self, config):
        self.config = dict(config)
        self.pid = os.getpid()
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._run, name='news-scheduler', daemon=True)

    def run_due(self, now=None):
        now = (now or datetime.now(SHANGHAI)).astimezone(SHANGHAI)
        morning = now.replace(hour=8, minute=10, second=0, microsecond=0)
        evening = morning.replace(hour=20)
        slot = evening if now >= evening else morning if now >= morning else evening - timedelta(days=1)
        folder = root(self.config)
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / '.schedule.lock').open('a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            stamp = folder / '.last-slot.json'
            if self.stopped.is_set() or (stamp.exists() and stamp.read_text().strip() == '"' + slot.isoformat() + '"'):
                return False
            collect(self.config, now, self.stopped)
            if self.stopped.is_set():
                return False
            atomic_json(stamp, slot.isoformat())
            return True

    def _run(self):
        while not self.stopped.is_set():
            try:
                self.run_due()
            except InterruptedError:
                break
            except Exception as error:
                logging.getLogger(__name__).error('News collection failed (%s)', type(error).__name__)
            self.stopped.wait(60)

    def stop(self):
        self.stopped.set()
        if self.thread.is_alive():
            self.thread.join(timeout=5)


def start_news_scheduler(app):
    if app.testing or not app.config.get('NEWS_ENABLED', False):
        return None
    with _start_lock:
        scheduler = app.extensions.get('news_scheduler')
        if scheduler is None or scheduler.pid != os.getpid():
            scheduler = NewsScheduler(app.config)
            app.extensions['news_scheduler'] = scheduler
            scheduler.thread.start()
            atexit.register(scheduler.stop)
        return scheduler


def stop_news_scheduler(app):
    scheduler = app.extensions.get('news_scheduler')
    if scheduler and scheduler.pid == os.getpid():
        scheduler.stop()
