"""Check for due lessons in each learner's local time."""
import atexit
import fcntl
import os
from pathlib import Path
from threading import Event, Lock, Thread

from services.english_learning import prepare_due

_start_lock = Lock()


def _run(app, stopped):
    lockfile = Path(app.config['PI_WORKSPACE']) / '.english-schedule.lock'
    while not stopped.is_set():
        with lockfile.open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                try:
                    with app.app_context():
                        prepare_due(stopped)
                except Exception as error:
                    app.logger.error('English scheduler failed (%s)', type(error).__name__)
        stopped.wait(60)


def start_english_scheduler(app):
    if app.testing:
        return
    with _start_lock:
        existing = app.extensions.get('english_scheduler')
        if existing is not None and existing[0] == os.getpid():
            return
        stopped = Event()
        worker = Thread(target=_run, args=(app, stopped), daemon=True, name='english-scheduler')
        app.extensions['english_scheduler'] = (os.getpid(), stopped)
        atexit.register(stopped.set)
        worker.start()


def stop_english_scheduler(app):
    existing = app.extensions.get('english_scheduler')
    if existing is not None and existing[0] == os.getpid():
        existing[1].set()
