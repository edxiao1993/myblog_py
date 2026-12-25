"""Per-learner IELTS Listening practice sets, grading, and Piper TTS synthesis."""
from datetime import datetime, timedelta, timezone
from threading import Lock

from flask import current_app
from sqlalchemy.exc import IntegrityError

from database import db
from models.english_learning import IeltsListeningTest
from services import english_learning as learning, piper_tts

NOTE = 'Complete each note with ONE WORD AND/OR A NUMBER from the recording.'
CHOICE = 'Choose the correct letter, A, B, or C.'
DEFAULT_MEDIA_KEY = 'ielts-listening-default.mp3'

_audio_lock = Lock()
_audio_jobs = {}  # (user_id, test_id) -> 'pending' | 'failed'
_active_gen_lock = Lock()
_active_gen_ids = set()

# Original IELTS Listening Part 1 dialogue (F = Amy, M = Ryan).
DEFAULT_LISTENING = {
    'title': 'Booking a weekend bicycle repair workshop',
    'part': 1,
    'script': [
        {'speaker': 'F', 'text': 'Good morning, Northbridge Community Centre. This is Amy speaking. How can I help you?'},
        {'speaker': 'M', 'text': 'Hi Amy. My name is Ryan. I saw a poster about your weekend bicycle repair workshop and I would like to book a place.'},
        {'speaker': 'F', 'text': 'Of course. Our next session is on Saturday the fourteenth of May. It starts at nine thirty in the morning and finishes at twelve thirty.'},
        {'speaker': 'M', 'text': 'Nine thirty is great. Where exactly at the centre does it take place?'},
        {'speaker': 'F', 'text': 'We hold it in the courtyard behind the main library. Just follow the blue signs from the car park.'},
        {'pause': 1.2},
        {'speaker': 'M', 'text': 'Got it. And how much is the fee for the morning?'},
        {'speaker': 'F', 'text': 'The standard fee is eighteen pounds, which covers all spare cables and patches. If you live in the local postcode, there is a discount to fifteen pounds.'},
        {'speaker': 'M', 'text': 'I moved to Northbridge last month, so I live locally. Do I need to bring my own tools?'},
        {'speaker': 'F', 'text': 'No, we provide all the tools and work stands. We only ask participants to bring a pair of gloves because chain grease can be messy.'},
        {'speaker': 'M', 'text': 'That makes sense. Should I bring my own bicycle as well?'},
        {'speaker': 'F', 'text': 'Yes, please bring the bike you ride most often. If you have a flat tyre, you can even wheel it in and fix it during the first hour.'},
        {'pause': 1.2},
        {'speaker': 'M', 'text': 'What topics will the instructor cover? I have never adjusted brakes before.'},
        {'speaker': 'F', 'text': 'The first hour focuses on repairing punctures and checking tyre pressure. After a short tea break, the instructor demonstrates how to adjust gears and tighten brakes.'},
        {'speaker': 'M', 'text': 'That sounds exactly what I need. How many people are in each group?'},
        {'speaker': 'F', 'text': 'We keep the class small so everyone gets hands-on help. There is a maximum of eight people, and we currently have two spots left.'},
        {'speaker': 'M', 'text': 'Please reserve one for me. Can I pay on the day?'},
        {'speaker': 'F', 'text': 'We ask people to pay online at least two days before the workshop, because last-minute cancellations make it hard to offer places to the waiting list.'},
        {'speaker': 'M', 'text': 'No problem at all. And what if it rains on Saturday morning?'},
        {'speaker': 'F', 'text': 'If the weather is wet, we move everything into the studio on the ground floor, so the workshop always goes ahead.'},
    ],
    'groups': [
        (NOTE, (), [
            ('Workshop date: Saturday, ___ May', '14'),
            ('Start time: ___ a.m.', '9:30'),
            ('Location: the ___ behind the main library', 'courtyard'),
            ('Discounted fee for local residents: ___ pounds', '15'),
            ('Item participants should bring: a pair of ___', 'gloves'),
            ('Maximum group size: ___ people', '8'),
        ]),
        (CHOICE, (), [
            ('What is covered during the first hour of the workshop?', 'B', (
                'Adjusting bicycle gears',
                'Fixing punctures and checking tyres',
                'Replacing brake cables',
            )),
            ('How many places are still available?', 'A', (
                'Two',
                'Six',
                'Eight',
            )),
            ('Why must participants pay online in advance?', 'C', (
                'The centre has no card reader.',
                'Tools must be ordered beforehand.',
                'It helps manage the waiting list.',
            )),
            ('What happens if it rains on Saturday?', 'B', (
                'The workshop is postponed by a week.',
                'It moves indoors to the ground-floor studio.',
                'Participants attend an online demonstration.',
            )),
        ]),
    ],
    'explanations': [
        'Amy says the next session is on Saturday the fourteenth of May.',
        'The workshop starts at nine thirty in the morning.',
        'Amy explains it is held in the courtyard behind the main library.',
        'Local residents receive a discounted fee of fifteen pounds.',
        'Participants only need to bring a pair of gloves because of chain grease.',
        'Classes are limited to a maximum of eight people.',
        'Amy says the first hour focuses on repairing punctures and checking tyre pressure.',
        'Amy mentions there are currently two spots left.',
        'Advance payment prevents last-minute cancellations from blocking the waiting list.',
        'If it rains, the workshop moves into the ground-floor studio.',
    ],
}

TASK = '''Create one original IELTS Listening practice section (Part 1 everyday two-speaker dialogue or Part 3 academic discussion) in English. Avoid the supplied recent topics.
Return {"title": "short title", "part": 1, "script": [...], "complete": [...], "choice": [...], "explanations": [...]}.
script: array of 14-24 objects, each either {"speaker": "F" or "M", "text": "spoken line under 350 chars"} or {"pause": 1.2} (0.5 to 2.0 seconds, use 1-2 pauses to separate topic shifts). Total dialogue text under 6000 characters. Do NOT include the title, question numbers, or answers in the spoken text.
complete: exactly 6 [sentence with one ___ blank, answer] pairs; each answer must be ONE word or a short number spoken in the dialogue (use digits for numbers like "15" or "9:30").
choice: exactly 4 [question, correct letter A-C, [option A, option B, option C]] arrays. No option letter prefixes.
explanations: array of 10 short English strings in complete-then-choice order explaining each answer from the dialogue.
Verify every answer against the dialogue. No markdown or additional fields.'''


def _string(value, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError('Invalid listening text')
    return value.strip()


def _rows(value, size):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError('Invalid listening item count')
    return value


def validate_listening_test(data):
    title = _string(data['title'], 140)
    part = data.get('part', 1)
    if type(part) is not int or part not in (1, 2, 3, 4):
        raise ValueError('Invalid listening part')
    raw_script = data.get('script')
    if not isinstance(raw_script, list) or not 8 <= len(raw_script) <= 40:
        raise ValueError('Invalid script length')
    script = []
    spoken_count = 0
    for entry in raw_script:
        if not isinstance(entry, dict):
            raise ValueError('Invalid script entry')
        if 'pause' in entry:
            pause = float(entry['pause'])
            if not 0.0 <= pause <= 10.0:
                raise ValueError('Invalid pause')
            script.append({'pause': round(pause, 2)})
        else:
            speaker = entry.get('speaker')
            if speaker not in ('F', 'M'):
                raise ValueError('Invalid speaker')
            text = _string(entry.get('text'), piper_tts.MAX_UTTERANCE_CHARS)
            script.append({'speaker': speaker, 'text': text})
            spoken_count += 1
    if spoken_count < 6:
        raise ValueError('Too few spoken turns')
    # Verify formatted dialogue obeys Piper length limits.
    piper_tts.format_dialogue(script)

    seen = set()
    complete_items = []
    for row in _rows(data['complete'], 6):
        prompt, key = _rows(row, 2)
        prompt = _string(prompt, 400)
        key = _string(key, 40)
        if prompt.count('___') != 1:
            raise ValueError('Invalid completion prompt')
        seen.add(prompt.casefold())
        complete_items.append((prompt, key))

    choice_items = []
    for row in _rows(data['choice'], 4):
        prompt, key, raw_options = _rows(row, 3)
        prompt = _string(prompt, 400)
        key = _string(key, 4).upper()
        if key not in ('A', 'B', 'C'):
            raise ValueError('Invalid choice answer')
        options = [_string(opt, 240) for opt in _rows(raw_options, 3)]
        if len(set(options)) != 3:
            raise ValueError('Duplicate options')
        seen.add(prompt.casefold())
        choice_items.append((prompt, key, options))

    if len(seen) != 10:
        raise ValueError('Duplicate listening questions')
    explanations = [_string(reason, 400) for reason in _rows(data['explanations'], 10)]
    return {
        'title': title,
        'part': part,
        'script': script,
        'groups': [(NOTE, (), complete_items), (CHOICE, (), choice_items)],
        'explanations': explanations,
    }


def latest(user_id):
    return (IeltsListeningTest.query
            .filter_by(user_id=user_id)
            .filter(IeltsListeningTest.content.isnot(None))
            .order_by(IeltsListeningTest.id.desc())
            .first())


def owned_test(user_id, test_id):
    return (IeltsListeningTest.query
            .filter_by(user_id=user_id, id=test_id)
            .filter(IeltsListeningTest.content.isnot(None))
            .first())


def _normalize_answer(value):
    return ' '.join(str(value or '').strip()[:80].split()).casefold()


def listening_test(answers=None, test=None):
    source = test.content if test else DEFAULT_LISTENING
    explanations = source.get('explanations') or []
    tasks = []
    number = score = 0
    for instruction, choices, questions in source['groups']:
        items = []
        for prompt, key, *options in questions:
            number += 1
            name = f'lq{number}'
            item = dict(
                number=number,
                name=name,
                prompt=prompt,
                choices=list(zip('ABC', options[0])) if options else [(c, c) for c in choices],
            )
            if answers is not None:
                answer = str(answers.get(name, '')).strip()[:80]
                correct = _normalize_answer(answer) == _normalize_answer(key)
                score += correct
                item.update(answer=answer, key=key, correct=correct)
                if number - 1 < len(explanations):
                    item['explanation'] = explanations[number - 1]
            items.append(item)
        tasks.append((instruction, items))

    result = {
        'title': source['title'],
        'part': source.get('part', 1),
        'tasks': tasks,
        'total': number,
        'script': source['script'],
    }
    return result, score if answers is not None else None


def serialize_listening_test(test_id, listening_data, *, score=None, audio_ready=False,
                             audio_url=None, duration=None, piper_available=False):
    tasks_payload = []
    for instruction, items in listening_data['tasks']:
        items_payload = []
        for item in items:
            entry = {
                'number': item['number'],
                'name': item['name'],
                'prompt': item['prompt'],
                'input_type': 'choice' if item['choices'] else 'text',
                'choices': [{'value': value, 'label': label} for value, label in item['choices']],
            }
            if score is not None:
                entry.update(
                    answer=item['answer'],
                    correct_answer=item['key'],
                    explanation=item.get('explanation'),
                    correct=item['correct'],
                )
            items_payload.append(entry)
        tasks_payload.append({
            'instruction': instruction,
            'first_question': items[0]['number'] if items else 0,
            'last_question': items[-1]['number'] if items else 0,
            'items': items_payload,
        })

    speaker_names = ('Amy', 'Ryan') if test_id == 0 else ('Speaker A', 'Speaker B')
    transcript = [
        {
            'speaker': speaker_names[0] if entry['speaker'] == 'F' else speaker_names[1],
            'text': entry['text'],
        }
        for entry in (listening_data.get('script') or [])
        if entry.get('speaker')
    ]
    payload = {
        'test_id': test_id,
        'title': listening_data['title'],
        'part': listening_data['part'],
        'total_questions': listening_data['total'],
        'audio_ready': audio_ready,
        'audio_url': audio_url if audio_ready else None,
        'duration': duration,
        'piper_available': piper_available,
        'transcript': transcript,
        'tasks': tasks_payload,
    }
    if score is not None:
        payload['score'] = score
    return payload


def audio_file_for(test):
    """Return the existing Path to the MP3 for `test` (None = default test), or None."""
    key = test.media_key if test else DEFAULT_MEDIA_KEY
    if not key:
        return None
    path = piper_tts.resolve_media_path(key)
    if path and path.is_file() and path.stat().st_size > 0:
        return path
    return None


def _synthesize_audio_job(app, job_key, user_id, test_id):
    ok = False
    try:
        with app.app_context():
            if test_id == 0:
                res = piper_tts.synthesize(DEFAULT_LISTENING['script'], media_key=DEFAULT_MEDIA_KEY)
                ok = res is not None
            else:
                test = owned_test(user_id, test_id)
                if test and test.content:
                    res = piper_tts.synthesize(test.content['script'])
                    if res:
                        media_key, duration = res
                        db.session.remove()
                        IeltsListeningTest.query.filter_by(id=test_id, user_id=user_id).update({
                            'media_key': media_key,
                            'duration': duration,
                        })
                        db.session.commit()
                        ok = True
    except Exception as error:
        app.logger.warning('IELTS listening audio prepare failed (%s)', type(error).__name__)
        db.session.rollback()
    finally:
        db.session.remove()
        with _audio_lock:
            if ok:
                _audio_jobs.pop(job_key, None)
            else:
                _audio_jobs[job_key] = 'failed'


def prepare_audio(user_id, test_id, *, start=True):
    """Return ('ready' | 'pending' | 'failed' | 'unavailable') for a test's MP3."""
    test = None if test_id == 0 else owned_test(user_id, test_id)
    if test_id != 0 and test is None:
        return 'failed'
    if audio_file_for(test) is not None:
        return 'ready'
    if not piper_tts.is_available():
        return 'unavailable'
    job_key = (0, 0) if test_id == 0 else (user_id, test_id)
    with _audio_lock:
        state = _audio_jobs.get(job_key)
        if state == 'pending':
            return 'pending'
        if not start:
            return 'failed'
        _audio_jobs[job_key] = 'pending'
    app = current_app._get_current_object()
    if not piper_tts.enqueue_job(_synthesize_audio_job, app, job_key, user_id, test_id):
        with _audio_lock:
            _audio_jobs[job_key] = 'failed'
        return 'failed'
    return 'pending'


def _generate_job(app, test_id, started, topics):
    with app.app_context():
        content = None
        media_key = None
        duration = None
        try:
            result = learning.ask_ai(TASK, {'recent_topics': topics}, None, timeout=180)
            if result:
                candidate = validate_listening_test(result)
                if candidate['title'] in topics:
                    raise ValueError('Repeated listening topic')
                synth = piper_tts.synthesize(candidate['script'])
                if not synth:
                    raise RuntimeError('Piper synthesis unavailable')
                media_key, duration = synth
                content = candidate
        except Exception as error:
            app.logger.warning('IELTS listening generation failed (%s)', type(error).__name__)
        finally:
            db.session.remove()
            updated = 0
            try:
                updated = IeltsListeningTest.query.filter_by(id=test_id, started_at=started).update({
                    'content': content,
                    'media_key': media_key,
                    'duration': duration,
                    'started_at': None,
                })
                db.session.commit()
            except Exception as error:
                db.session.rollback()
                app.logger.error('IELTS listening save failed (%s)', type(error).__name__)
            finally:
                if not updated and media_key:
                    orphan = piper_tts.resolve_media_path(media_key)
                    if orphan and orphan.is_file():
                        try:
                            orphan.unlink()
                        except OSError:
                            pass
                db.session.remove()
                with _active_gen_lock:
                    _active_gen_ids.discard(test_id)


def request_test(user_id, previous, mode):
    """Trigger or poll background generation of a new IELTS Listening test."""
    current = latest(user_id)
    current_id = current.id if current else 0
    if previous != current_id:
        return 'ready', current
    if mode == 'manual' and not piper_tts.is_available():
        return 'unavailable', None

    now = datetime.now(timezone.utc)
    today = now.date()
    started = now.replace(tzinfo=None, microsecond=0)
    pending = IeltsListeningTest.query.filter_by(user_id=user_id, previous_id=current_id).first()
    if pending:
        if pending.content:
            return 'ready', pending
        with _active_gen_lock:
            in_flight = pending.id in _active_gen_ids
        if in_flight or (pending.started_at and pending.started_at > started - timedelta(minutes=15)):
            return 'pending', None
        if mode != 'manual':
            return 'failed', None
        claimed = IeltsListeningTest.query.filter_by(
            id=pending.id, started_at=pending.started_at, content=None
        ).update({'started_at': started, 'issue_date': today})
        if not claimed:
            db.session.rollback()
            return 'pending', None
    elif mode != 'manual':
        return 'failed', None
    else:
        pending = IeltsListeningTest(
            user_id=user_id, previous_id=current_id, issue_date=today, started_at=started
        )
        db.session.add(pending)

    topics = [current.content['title']] if current else [DEFAULT_LISTENING['title']]
    try:
        db.session.flush()
        test_id = pending.id
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return 'pending', None

    with _active_gen_lock:
        _active_gen_ids.add(test_id)
    app = current_app._get_current_object()
    if not piper_tts.enqueue_job(_generate_job, app, test_id, started, topics):
        with _active_gen_lock:
            _active_gen_ids.discard(test_id)
        IeltsListeningTest.query.filter_by(id=test_id, started_at=started).update({'started_at': None})
        db.session.commit()
        return 'failed', None
    return 'pending', None
