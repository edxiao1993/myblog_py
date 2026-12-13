import secrets
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Blueprint, abort, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select

from database import db
from services import english_learning as learning
from utils.i18n import translate

bp = Blueprint('english_learning', __name__, url_prefix='/learn/english')


@bp.before_request
@login_required
def protect():
    if request.method == 'POST':
        token = session.get('english_csrf')
        if not token or not secrets.compare_digest(token.encode(), request.form.get('csrf_token', '').encode()):
            abort(400, translate('Reload the page and try again.'))


def _render_hub(active_tab='everyday', prompt_key=None):
    session.setdefault('english_csrf', secrets.token_hex(32))
    user_id = current_user.id
    enrollment = db.session.get(learning.Enrollment, user_id)

    options = learning.IELTS_PROMPTS
    ielts_attempt = learning.IeltsAttempt
    latest_ids = (select(func.max(ielts_attempt.id)).where(ielts_attempt.user_id == user_id,
                                                           ielts_attempt.prompt_key.in_(options))
                  .group_by(ielts_attempt.prompt_key))
    attempts = {row.prompt_key: row for row in ielts_attempt.query.filter(ielts_attempt.id.in_(latest_ids))}

    context = {
        'active_tab': active_tab,
        'ielts_url': url_for('.ielts_speaking'),
        'enrollment': enrollment,
        'options': options,
        'attempts': attempts,
        'prompt_key': prompt_key,
        'word_available': enrollment is not None,
        'word': learning.current_word(user_id),
    }

    if enrollment is None:
        context.update(questions=learning.QUESTIONS, writing_prompt=learning.WRITING_PROMPT)
        return render_template('english_learning.html', **context)

    history = learning.Lesson.query.filter_by(user_id=user_id).order_by(
        learning.Lesson.position.desc()).all()
    today = learning.local_now(enrollment).date()
    days, streak = learning.progress((item.completed_date for item in history if item.completed_date), today)
    total = len(learning.COURSE[enrollment.level])
    lesson = None
    selected = request.args.get('lesson')
    if selected is not None:
        lesson = owned_lesson()
    elif history and history[0].completed_date is None:
        lesson = history[0]
    attempt = (learning.Attempt.query.filter_by(lesson_id=lesson.id)
               .order_by(learning.Attempt.id.desc()).first() if lesson else None)
    context.update(lesson=lesson, attempt=attempt, history=history, days=days, streak=streak, total=total)
    return render_template('english_learning.html', **context)


@bp.get('')
def page():
    tab = request.args.get('tab', 'everyday')
    if tab not in ('everyday', 'ielts', 'vocabulary') or request.args.get('lesson') is not None:
        tab = 'everyday'
    return _render_hub(active_tab=tab)


def schedule():
    zone = request.form.get('zone', '').strip()
    hour = request.form.get('hour', type=int)
    try:
        if not zone or len(zone) > 64 or hour not in range(24):
            raise ValueError
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        abort(400, translate('Enter a valid time zone and lesson hour.'))
    return zone, hour


@bp.post('/place')
def place():
    if db.session.get(learning.Enrollment, current_user.id) is None:
        zone, hour = schedule()
        answers = [request.form.get(f'q{i}') for i in range(len(learning.QUESTIONS))]
        writing = request.form.get('writing', '').strip()
        if any(answer not in ('0', '1', '2') for answer in answers) or not 1 <= len(writing) <= 1200:
            abort(400, translate('Answer every question and write a short reply before continuing.'))
        learning.place(current_user.id, answers, writing, zone, hour)
    return redirect(url_for('.page'))


@bp.post('/schedule')
def change_schedule():
    enrollment = db.get_or_404(learning.Enrollment, current_user.id)
    enrollment.zone, enrollment.hour = schedule()
    db.session.commit()
    return redirect(url_for('.page'))


@bp.post('/prepare')
def prepare():
    enrollment = db.get_or_404(learning.Enrollment, current_user.id)
    learning.prepare(enrollment, first_on_demand=True)
    return redirect(url_for('.page'))


def owned_lesson():
    values = request.args if request.method == 'GET' else request.form
    key = 'lesson' if request.method == 'GET' else 'lesson_id'
    return learning.Lesson.query.filter_by(id=values.get(key, type=int),
                                           user_id=current_user.id).first_or_404()


@bp.post('/answer')
def answer():
    lesson = owned_lesson()
    if lesson.completed_date is None:
        answer = request.form.get('answer', '').strip()
        if not 1 <= len(answer) <= 1200:
            abort(400, translate('Write an answer of up to 1,200 characters.'))
        attempt = learning.Attempt(lesson_id=lesson.id, answer=answer)
        db.session.add(attempt)
        db.session.commit()
        learning.check_answer(attempt)
    return redirect(url_for('.page'))


@bp.post('/feedback')
def feedback():
    lesson = owned_lesson()
    attempt = learning.Attempt.query.filter_by(
        id=request.form.get('attempt_id', type=int), lesson_id=lesson.id).first_or_404()
    if attempt.feedback is None:
        learning.check_answer(attempt)
    return redirect(url_for('.page', lesson=lesson.id))


@bp.post('/finish')
def finish():
    lesson = owned_lesson()
    enrollment = db.get_or_404(learning.Enrollment, current_user.id)
    if lesson.completed_date is None:
        if learning.Attempt.query.filter_by(lesson_id=lesson.id).first() is None:
            abort(400, translate('Submit a practice answer before finishing the lesson.'))
        learning.finish(enrollment, lesson)
    return redirect(url_for('.page'))


@bp.route('/ielts-speaking', methods=['GET', 'POST'])
def ielts_speaking():
    options = learning.IELTS_PROMPTS
    values = request.form if request.method == 'POST' else request.args
    prompt_key = values.get('prompt')
    if (prompt_key is not None or request.method == 'POST') and prompt_key not in options:
        abort(404)
    if request.method == 'POST':
        answer = request.form.get('answer', '').strip()
        if not 1 <= len(answer) <= 3000:
            abort(400, translate('Write an answer of up to 3,000 characters.'))
        attempt = learning.IeltsAttempt(user_id=current_user.id, prompt_key=prompt_key, answer=answer)
        db.session.add(attempt)
        db.session.commit()
        learning.check_ielts_answer(attempt)
        return redirect(url_for('.ielts_speaking', prompt=prompt_key, _anchor='ielts-' + prompt_key))

    tab = 'vocabulary' if request.args.get('tab') == 'vocabulary' else 'ielts'
    return _render_hub(active_tab=tab, prompt_key=prompt_key)


@bp.post('/ielts-speaking/feedback')
def ielts_feedback():
    attempt = learning.IeltsAttempt.query.filter_by(id=request.form.get('attempt_id', type=int),
                                                   user_id=current_user.id).first_or_404()
    prompt_key = attempt.prompt_key
    if attempt.feedback is None:
        learning.check_ielts_answer(attempt)
    return redirect(url_for('.ielts_speaking', prompt=prompt_key, _anchor='ielts-' + prompt_key))


@bp.post('/vocabulary/next')
def next_word():
    enrollment = db.get_or_404(learning.Enrollment, current_user.id)
    current = learning.current_word(enrollment.user_id)
    current_id = current.id if current else None
    if request.form.get('word_id', type=int) == current_id:
        if not learning.next_word(enrollment, current):
            return redirect(url_for('.page', tab='vocabulary', word_status='unavailable', _anchor='ielts-vocabulary'))
    return redirect(url_for('.page', tab='vocabulary', _anchor='ielts-vocabulary'))


@bp.post('/vocabulary/check')
def check_word():
    word = learning.VocabularyWord.query.filter_by(
        user_id=current_user.id, id=request.form.get('word_id', type=int)).first_or_404()
    answer = request.form.get('answer', '').strip()
    if not 1 <= len(answer) <= 32:
        abort(400, translate('Enter one word of up to 32 characters.'))
    if answer.casefold() == word.word:
        word.completed = True
        db.session.commit()
    return redirect(url_for('.page',
                            tab='vocabulary',
                            word_status=None if word.completed else 'retry',
                            _anchor='ielts-vocabulary'))
