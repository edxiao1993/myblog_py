"""Per-learner IELTS practice sets and background generation."""
from datetime import datetime, timedelta, timezone
from threading import Thread

from flask import current_app
from sqlalchemy.exc import IntegrityError

from database import db
from models.english_learning import IeltsTest
from services import english_learning as learning
from services.ielts_reading import CHOICE, EXPLANATIONS, FACTS, MATCH, PASSAGES, VIEWS, WORD, reading_test


TASK = '''Create one original IELTS Academic practice test in English. Avoid the supplied recent topics.
Return {"speaking": [["short topic", "question?"], ...], "reading": [passage, passage, passage]}.
Exactly four speaking pairs: two personal interview questions, then two broader discussion questions.
Each passage is an object with keys title, text, identify, complete, choice, explanations. Use three distinct general
academic topics of increasing difficulty, the last presenting an argument. Write 8 substantial paragraphs
of 95-105 words EACH per passage (760-840 words per passage, 2280-2520 total). Separate paragraphs with
blank lines. Do not include titles in text. All answers must be JSON strings, including "TRUE" and "FALSE".
identify: array of [statement, answer] pairs. Passage 1: 5 factual statements with TRUE, FALSE or NOT GIVEN.
Passage 2: label its eight paragraphs A through H; give 5 descriptions of information to locate with a
single paragraph letter A-H as answer. Passage 3: 6 statements about author views with YES, NO or NOT GIVEN.
complete: 4 [sentence with one ___ blank, answer] pairs per passage; each answer must be ONE word copied from the text.
choice: 4 [question, correct letter A-D, [option A, option B, option C, option D]] arrays per passage.
No option letter prefixes. Verify every key, use varied answers and no ambiguous or duplicate questions.
explanations: array of 13, 13 and 14 short English strings respectively, one per question in identify,
complete, choice order. Explain each answer using passage evidence. No markdown or additional fields.'''


def _string(value, limit):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise ValueError('Invalid IELTS text')
    return value.strip()


def _rows(value, size):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError('Invalid IELTS item count')
    return value


def validate_test(data):
    """Use fixed instructions and choice formats; render model-provided content as plain text."""
    speaking = []
    seen = set()
    for row in _rows(data['speaking'], 4):
        title, prompt = _rows(row, 2)
        speaking.append((_string(title, 100), _string(prompt, 500)))
        seen.add(prompt.strip().casefold())
    passages = []
    explanations = []
    formats = [(FACTS, ('TRUE', 'FALSE', 'NOT GIVEN')), (MATCH, tuple('ABCDEFGH')),
               (VIEWS, ('YES', 'NO', 'NOT GIVEN'))]
    for index, passage in enumerate(_rows(data['reading'], 3)):
        title = _string(passage['title'], 140)
        text = _string(passage['text'], 12000).replace('\r\n', '\n')
        words = text.split()
        vocabulary = {word.strip('.,;:!?()“”‘’"').casefold() for word in words}
        if not 600 <= len(words) <= 1050:
            raise ValueError('Invalid passage length')
        instruction, choices = formats[index]
        if instruction == MATCH:
            paragraphs = text.split('\n\n')
            if len(paragraphs) != 8 or any(not p.lstrip().startswith(c) for p, c in zip(paragraphs, choices)):
                raise ValueError('Missing paragraph labels')
        groups = []
        for name, count, label, values in [('identify', 6 if index == 2 else 5, instruction, choices),
                                          ('complete', 4, WORD, ()), ('choice', 4, CHOICE, ())]:
            questions = []
            for row in _rows(passage[name], count):
                prompt, key, *extra = _rows(row, 3 if name == 'choice' else 2)
                prompt = _string(prompt, 500)
                key = _string(key, 80)
                seen.add(prompt.casefold())
                if name == 'complete':
                    if prompt.count('___') != 1 or not key.isalpha() or key.casefold() not in vocabulary:
                        raise ValueError('Invalid completion')
                else:
                    key = key.upper()
                    if key not in (values or tuple('ABCD')):
                        raise ValueError('Invalid answer')
                if extra:
                    options = [_string(option, 300) for option in _rows(extra[0], 4)]
                    if len(set(options)) != 4:
                        raise ValueError('Duplicate options')
                    extra = [options]
                questions.append((prompt, key, *extra))
            groups.append((label, values, questions))
        explanations.extend(_string(reason, 500) for reason in _rows(passage['explanations'], 14 if index == 2 else 13))
        passages.append((title, text, groups))
    if len(seen) != 44 or len({p[0].casefold() for p in passages}) != 3:
        raise ValueError('Duplicate questions or topics')
    if not 2150 <= sum(len(p[1].split()) for p in passages) <= 2750:
        raise ValueError('Invalid total length')
    return {'speaking': speaking, 'passages': passages, 'explanations': explanations}


def latest(user_id):
    return IeltsTest.query.filter_by(user_id=user_id).filter(IeltsTest.content.isnot(None)).order_by(
        IeltsTest.id.desc()).first()


def owned_test(user_id, test_id):
    return IeltsTest.query.filter_by(user_id=user_id, id=test_id).filter(IeltsTest.content.isnot(None)).first()


def reading_sections(test, passage, answers=None):
    explanations = test.content.get('explanations') if test else EXPLANATIONS
    return reading_test(answers, passages(test), passage, explanations)


def prompts(test):
    if not test:
        return learning.IELTS_PROMPTS
    return {f'test-{test.id}-{i}': (1 if i < 2 else 3, title, question, ())
            for i, (title, question) in enumerate(test.content['speaking'])}


def passages(test):
    return test.content['passages'] if test else PASSAGES


def _generate(app, test_id, started, topics):
    with app.app_context():
        content = None
        try:
            result = learning.ask_ai(TASK, {'recent_topics': topics}, None, timeout=300)
            if result:
                candidate = validate_test(result)
                if any(title in topics for title, _, _ in candidate['passages']):
                    raise ValueError('Repeated reading topic')
                content = candidate
        except Exception as error:
            app.logger.warning('IELTS generation failed (%s)', type(error).__name__)
        finally:
            # Release any stale DB session before persisting the result after a long AI call.
            db.session.remove()
            try:
                IeltsTest.query.filter_by(id=test_id, started_at=started).update(
                    {'content': content, 'started_at': None})
                db.session.commit()
            except Exception as error:
                db.session.rollback()
                app.logger.error('IELTS generation save failed (%s)', type(error).__name__)
            finally:
                db.session.remove()


def request_test(user_id, previous, mode):
    """One pending successor per test, even across workers and concurrent tabs."""
    current = latest(user_id)
    current_id = current.id if current else 0
    if previous != current_id:
        return 'ready', current
    now = datetime.now(timezone.utc)
    today = now.date()
    pending = IeltsTest.query.filter_by(user_id=user_id, previous_id=current_id).first()
    # Use whole UTC seconds for databases which truncate datetime fractions.
    started = now.replace(tzinfo=None, microsecond=0)
    if pending:
        if pending.content:
            return 'ready', pending
        if pending.started_at and pending.started_at > started - timedelta(minutes=6):
            return 'pending', None
        if mode != 'manual':
            return 'failed', None
        claimed = IeltsTest.query.filter_by(id=pending.id, started_at=pending.started_at,
                                            content=None).update({'started_at': started, 'issue_date': today})
        if not claimed:
            db.session.rollback()
            return 'pending', None
    elif mode != 'manual':
        return 'failed', None
    else:
        pending = IeltsTest(user_id=user_id, previous_id=current_id, issue_date=today, started_at=started)
        db.session.add(pending)
    topics = [p[1] for p in prompts(current).values()] + [p[0] for p in passages(current)]
    try:
        db.session.flush()
        test_id = pending.id
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return 'pending', None
    Thread(target=_generate, args=(current_app._get_current_object(), test_id, started, topics),
           name='ielts-generation', daemon=True).start()
    return 'pending', None
