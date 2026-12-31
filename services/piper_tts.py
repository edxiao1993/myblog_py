"""Local Piper TTS converter wrapper and bounded single-worker synthesis queue."""
import json
import logging
import os
from pathlib import Path
import queue
import re
import subprocess
from threading import Lock, Thread
import uuid

from flask import current_app

from services import ielts_voices

logger = logging.getLogger(__name__)

MAX_TOTAL_CHARS = 12000
MAX_UTTERANCE_CHARS = 400
MAX_PAUSE_SECONDS = 10.0
DEFAULT_TIMEOUT = 180
MEDIA_KEY_RE = re.compile(r'^[a-zA-Z0-9_-]{1,72}\.mp3$')

_worker_lock = Lock()
_job_queue = queue.Queue(maxsize=8)
_worker_started = False


def _ensure_worker():
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        Thread(target=_worker_loop, name='piper-tts-worker', daemon=True).start()
        _worker_started = True


def _worker_loop():
    while True:
        fn, args = _job_queue.get()
        try:
            fn(*args)
        except Exception as error:
            logger.error('Piper synthesis job failed (%s)', type(error).__name__)
        finally:
            _job_queue.task_done()


def enqueue_job(fn, *args):
    """Queue a synthesis job on the single serialized worker. Returns False if full."""
    _ensure_worker()
    try:
        _job_queue.put_nowait((fn, args))
        return True
    except queue.Full:
        return False


def piper_paths(config=None):
    cfg = config or current_app.config
    home = Path(cfg.get('PIPER_HOME') or os.environ.get('PIPER_HOME', '/opt/piper')).resolve()
    python_bin = home / 'venv' / 'bin' / 'python'
    convert_py = Path(ielts_voices.__file__).resolve()
    return home, python_bin, convert_py


def is_available(config=None):
    home, python_bin, convert_py = piper_paths(config)
    models = home / 'models'
    required = (convert_py, models / 'config.json', models / ielts_voices.MODEL,
                models / (ielts_voices.MODEL + '.json'))
    return (python_bin.is_file() and os.access(python_bin, os.X_OK)
            and all(path.is_file() and os.access(path, os.R_OK) for path in required))


def audio_dir(config=None):
    cfg = config or current_app.config
    raw = cfg.get('IELTS_AUDIO_DIR') or os.environ.get('IELTS_AUDIO_DIR')
    if raw:
        directory = Path(raw).resolve()
    else:
        directory = Path(current_app.root_path, 'data', 'ielts-audio').resolve()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def resolve_media_path(media_key, config=None):
    """Safely resolve a server-generated media key inside IELTS_AUDIO_DIR."""
    if not isinstance(media_key, str) or not MEDIA_KEY_RE.fullmatch(media_key):
        return None
    base = audio_dir(config)
    candidate = (base / media_key).resolve()
    if candidate.parent != base:
        return None
    return candidate


def format_dialogue(script):
    """Format validated script entries into Piper stdin text.

    Entries are dicts of either:
      - {'speaker': 'F' | 'M', 'text': '...'}
      - {'pause': float}  (0..10 seconds)
    """
    lines = []
    for entry in script:
        if 'pause' in entry:
            pause = float(entry['pause'])
            if not 0.0 <= pause <= MAX_PAUSE_SECONDS:
                raise ValueError('Invalid pause duration')
            lines.append(f'[PAUSE:{pause:g}]')
            continue
        speaker = entry.get('speaker')
        if speaker not in ('F', 'M'):
            raise ValueError('Invalid speaker')
        text = ' '.join(str(entry.get('text', '')).split())
        if not 1 <= len(text) <= MAX_UTTERANCE_CHARS:
            raise ValueError('Invalid utterance length')
        lines.append(f'{speaker}: {text}')
    payload = '\n'.join(lines)
    if not payload or len(payload) > MAX_TOTAL_CHARS:
        raise ValueError('Invalid dialogue length')
    return payload


def synthesize(script, *, media_key=None, speed=None, pause=None, timeout=DEFAULT_TIMEOUT, config=None):
    """Run the local Piper converter and return (media_key, duration) or None on error."""
    home, python_bin, convert_py = piper_paths(config)
    if not is_available(config):
        logger.warning('Piper converter unavailable at %s', home)
        return None

    try:
        stdin_text = format_dialogue(script)
    except (TypeError, ValueError) as error:
        logger.warning('Invalid Piper dialogue input (%s)', error)
        return None

    key = media_key or f'ielts-{uuid.uuid4().hex}.mp3'
    target = resolve_media_path(key, config)
    if target is None:
        logger.warning('Rejected invalid media key')
        return None
    try:
        target.relative_to(home)
        logger.error('IELTS_AUDIO_DIR must be outside PIPER_HOME')
        return None
    except ValueError:
        pass

    tmp_path = target.with_name(f'.tmp-{uuid.uuid4().hex}.mp3')
    # Isolated mode keeps services/piper_tts.py from shadowing Piper's installed package.
    args = [str(python_bin), '-I', str(convert_py), '--models', str(home / 'models'), '--output', str(tmp_path)]
    if speed is not None:
        if not 0.5 <= float(speed) <= 2.0:
            raise ValueError('speed must be between 0.5 and 2.0')
        args += ['--speed', str(speed)]
    if pause is not None:
        if not 0.0 <= float(pause) <= MAX_PAUSE_SECONDS:
            raise ValueError('pause must be between 0 and 10')
        args += ['--pause', str(pause)]

    try:
        completed = subprocess.run(
            args,
            input=stdin_text.encode('utf-8'),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        if completed.returncode != 0:
            stderr_text = completed.stderr.decode('utf-8', errors='replace').strip()[:1000]
            logger.warning('Piper converter failed (exit=%s): %s', completed.returncode, stderr_text)
            return None
        result = json.loads(completed.stdout.decode('utf-8'))
        if not isinstance(result, dict) or result.get('success') is not True:
            logger.warning('Piper converter returned unsuccessful JSON')
            return None
        duration = float(result.get('duration', 0.0))
        if not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            logger.warning('Piper converter did not produce an MP3 file')
            return None
        os.replace(tmp_path, target)
        return key, round(duration, 2)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError) as error:
        logger.warning('Piper synthesis error (%s)', type(error).__name__)
        return None
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
