import json
import logging
from flask import Blueprint, Response, request, jsonify, send_file, url_for
from sqlalchemy import func, select
from database import db
from models.english_learning import IeltsAttempt, IeltsTest
from models.secret_moment import SecretMoment
from services import english_learning as learning, ielts_listening, ielts_tests, piper_tts
from services.ielts_listening import serialize_listening_test
from services.ielts_reading import serialize_reading_test
from utils.jwt import jwt_required

logger = logging.getLogger(__name__)

bp = Blueprint('app_api', __name__)


@bp.route('/english/ielts/reading/practice/<int:passage>', methods=['GET', 'POST'])
@jwt_required
def ielts_reading_practice(passage):
    if passage not in (1, 2, 3) or request.args.get('mode', 'practice') != 'practice':
        return jsonify(error='Select one practice passage (1–3).'), 400
    user_id = request.current_user.id
    answers = None
    if request.method == 'GET':
        test = ielts_tests.latest(user_id)
    else:
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get('mode', 'practice') != 'practice':
            return jsonify(error='Expected a practice submission.'), 400
        test_id, answers = data.get('test_id'), data.get('answers')
        if type(test_id) is not int or not 0 <= test_id <= 2147483647 or not isinstance(answers, dict):
            return jsonify(error='A test_id and answers object are required.'), 400
        if any(not isinstance(value, str) or len(value) > 80 for value in answers.values()):
            return jsonify(error='Answers must be strings of up to 80 characters.'), 400
        test = ielts_tests.owned_test(user_id, test_id) if test_id else None
        if test_id and not test:
            return jsonify(error='Test not found.'), 404

    sections, score = ielts_tests.reading_sections(test, passage, answers)
    title, paragraphs, tasks = sections[0]
    names = {item['name'] for _, items in tasks for item in items}
    if answers is not None and not names.issuperset(answers):
        return jsonify(error='Answers must belong to the selected passage.'), 400
    response = jsonify(mode='practice', test_id=test.id if test else 0, passage=passage,
                       duration_seconds=1200, title=title, paragraphs=paragraphs, total=len(names),
                       score=score, groups=[{'instruction': label, 'questions': items} for label, items in tasks])
    response.cache_control.no_store = True
    return response


@bp.route('/protected-example', methods=['GET'])
@jwt_required
def protected_example():
    """
    Example of a token-protected API endpoint.
    
    Requires:
    - X-Token: <generated_token>
    
    Response: Protected data for the authenticated user
    """
    user = request.current_user
    return jsonify({
        'message': 'This is protected data',
        'user': user.username,
        'email': user.email
    })


@bp.route('/moments', methods=['GET'])
@bp.route('/mm/<int:page>', methods=['GET'])
@jwt_required
def api_moments(page=1):
    page = request.args.get('page', page, type=int) or 1
    per_page = request.args.get('per_page', 10, type=int) or 10
    per_page = min(max(per_page, 1), 50)
    moments_pagination = SecretMoment.query.filter_by(user_id=request.current_user.id).order_by(SecretMoment.create_time.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    moments = [{
        'id': moment.id,
        'moment': moment.moment,
        'create_time': moment.create_time.strftime('%Y-%m-%d %H:%M:%S')
    } for moment in moments_pagination.items]

    response_data = {
        'moments': moments,
        'page': moments_pagination.page,
        'per_page': per_page,
        'pages': moments_pagination.pages,
        'total': moments_pagination.total,
        'has_next': moments_pagination.has_next,
        'has_prev': moments_pagination.has_prev
    }

    return Response(
        json.dumps(response_data, ensure_ascii=False),
        mimetype='application/json'
    )


@bp.route('/moments', methods=['POST'])
@jwt_required
def api_create_moment():
    """
    Create a new SecretMoment.

    Headers: Authorization: Bearer <access_token>
    Request:  {"moment": "Your secret moment content here"}
    Response: {
        "message": "Secret moment created successfully",
        "moment": {
            "id": "c1f7...",
            "moment": "Your secret moment content here",
            "create_time": "2026-09-23 19:15:00"
        }
    }
    """
    data = request.get_json(silent=True) or {}
    moment_text = (data.get('moment') or '').strip()

    if not moment_text:
        return jsonify({'error': 'moment content is required'}), 400

    new_moment = SecretMoment(moment=moment_text, user_id=request.current_user.id)
    db.session.add(new_moment)
    db.session.commit()

    logger.info("API moment created (id=%s) by user '%s'", new_moment.id, request.current_user.username)

    return jsonify({
        'message': 'Secret moment created successfully',
        'moment': {
            'id': new_moment.id,
            'moment': new_moment.moment,
            'create_time': new_moment.create_time.strftime('%Y-%m-%d %H:%M:%S')
        }
    }), 201


@bp.route('/moments/<string:moment_id>', methods=['DELETE'])
@jwt_required
def api_delete_moment(moment_id):
    """
    Delete a SecretMoment by its ID.

    Headers: Authorization: Bearer <access_token>
    Response: {"message": "Secret moment deleted successfully"}
    """
    moment = SecretMoment.query.filter_by(id=moment_id, user_id=request.current_user.id).first()
    if not moment:
        return jsonify({'error': 'Secret moment not found'}), 404

    db.session.delete(moment)
    db.session.commit()

    return jsonify({'message': 'Secret moment deleted successfully'})


def _resolve_owned_ielts_test(user_id, test_id):
    """Return (test, error_response) for an owned IELTS test ID (0 = built-in default)."""
    if isinstance(test_id, bool) or not isinstance(test_id, int) or not 0 <= test_id <= 2147483647:
        return None, (jsonify({'error': 'Invalid test_id'}), 400)
    if test_id == 0:
        return None, None
    test = IeltsTest.query.filter_by(user_id=user_id, id=test_id).filter(
        IeltsTest.content.isnot(None)).first()
    if test is None:
        return None, (jsonify({'error': 'IELTS reading test not found'}), 404)
    return test, None


def _practice_response(test, data, answers=None, generated=False):
    passage = data.get('passage', 1)
    if isinstance(passage, str) and passage in ('1', '2', '3'):
        passage = int(passage)
    if type(passage) is not int or passage not in (1, 2, 3) or (not generated and data.get('mode', 'practice') != 'practice'):
        return jsonify(error='Select one practice passage (1–3).'), 400
    sections, score = ielts_tests.reading_sections(test, passage, answers)
    payload = serialize_reading_test(test.id if test else 0, sections, passage, score)
    if generated:
        payload['status'] = 'ready'
    response = jsonify(payload)
    response.cache_control.no_store = True
    return response


@bp.route('/ielts/reading', methods=['GET'])
@jwt_required
def api_ielts_reading_get():
    """Return the authenticated user's IELTS reading test without answer keys."""
    user_id = request.current_user.id
    raw_test_id = request.args.get('test_id')
    if raw_test_id is not None:
        try:
            parsed_id = int(raw_test_id)
        except ValueError:
            return jsonify({'error': 'Invalid test_id'}), 400
        test, error = _resolve_owned_ielts_test(user_id, parsed_id)
        if error:
            return error
    else:
        test = ielts_tests.latest(user_id)

    return _practice_response(test, request.args)


@bp.route('/ielts/reading/check', methods=['POST'])
@jwt_required
def api_ielts_reading_check():
    """Grade submitted IELTS reading answers against the specified (or latest) test."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object'}), 400

    raw_answers = data.get('answers')
    if not isinstance(raw_answers, dict):
        return jsonify({'error': 'answers must be a JSON object'}), 400

    normalized_answers = {}
    for key, value in raw_answers.items():
        if not isinstance(key, str):
            return jsonify({'error': 'Answer keys must be strings'}), 400
        if value is None:
            normalized_answers[key] = ''
        elif isinstance(value, str):
            normalized_answers[key] = value
        else:
            return jsonify({'error': 'Each answer must be a string'}), 400

    user_id = request.current_user.id
    if 'test_id' in data and data['test_id'] is not None:
        test, error = _resolve_owned_ielts_test(user_id, data['test_id'])
        if error:
            return error
    else:
        test = ielts_tests.latest(user_id)

    return _practice_response(test, data, normalized_answers)


@bp.route('/ielts/reading/generate', methods=['POST'])
@jwt_required
def api_ielts_reading_generate():
    """Trigger or poll background generation of a new IELTS reading test."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object'}), 400

    mode = data.get('mode', 'manual')
    if mode not in ('manual', 'poll'):
        return jsonify({'error': 'mode must be "manual" or "poll"'}), 400

    test_id = data.get('test_id')
    if isinstance(test_id, bool) or not isinstance(test_id, int) or not 0 <= test_id <= 2147483647:
        return jsonify({'error': 'test_id must be a non-negative integer'}), 400

    status, test = ielts_tests.request_test(request.current_user.id, test_id, mode)
    if status == 'pending':
        return jsonify({'status': 'pending'}), 202
    if status != 'ready':
        return jsonify({'status': status}), 200

    return _practice_response(test, data, generated=True)


def _no_store_json(payload, status=200):
    response = jsonify(payload)
    response.status_code = status
    response.cache_control.private = True
    response.cache_control.no_store = True
    return response


def _resolve_owned_listening_test(user_id, test_id):
    if isinstance(test_id, bool) or not isinstance(test_id, int) or not 0 <= test_id <= 2147483647:
        return None, (jsonify({'error': 'Invalid test_id'}), 400)
    if test_id == 0:
        return None, None
    test = ielts_listening.owned_test(user_id, test_id)
    if test is None:
        return None, (jsonify({'error': 'IELTS listening test not found'}), 404)
    return test, None


def _resolve_speaking_prompt(user_id, key):
    if not isinstance(key, str) or not key:
        return None, None, (jsonify({'error': 'Invalid prompt_key'}), 400)
    if key in learning.IELTS_PROMPTS:
        return None, learning.IELTS_PROMPTS[key], None
    parts = key.split('-')
    if len(parts) != 3 or parts[0] != 'test' or len(parts[1]) > 10 or not parts[1].isdecimal():
        return None, None, (jsonify({'error': 'IELTS speaking prompt not found'}), 404)
    test, error = _resolve_owned_ielts_test(user_id, int(parts[1]))
    if error:
        return None, None, (jsonify({'error': 'IELTS speaking prompt not found'}), 404)
    prompts = ielts_tests.prompts(test)
    if key not in prompts:
        return None, None, (jsonify({'error': 'IELTS speaking prompt not found'}), 404)
    return test, prompts[key], None


def _speaking_attempts_map(user_id, options):
    if not options:
        return {}
    latest_ids = (
        select(func.max(IeltsAttempt.id))
        .where(IeltsAttempt.user_id == user_id, IeltsAttempt.prompt_key.in_(options))
        .group_by(IeltsAttempt.prompt_key)
    )
    return {row.prompt_key: row for row in IeltsAttempt.query.filter(IeltsAttempt.id.in_(latest_ids))}


def _serialize_speaking_attempt(attempt):
    if attempt is None:
        return None
    return {
        'id': attempt.id,
        'answer': attempt.answer,
        'feedback': attempt.feedback,
    }


def _listening_api_payload(listening_obj, answers=None, *, status=None):
    listening_data, score = ielts_listening.listening_test(answers, listening_obj)
    listening_test_id = listening_obj.id if listening_obj else 0
    audio_ready = ielts_listening.audio_file_for(listening_obj) is not None
    audio_url = url_for('app_api.api_ielts_listening_audio', test_id=listening_test_id) if audio_ready else None
    payload = serialize_listening_test(
        listening_test_id,
        listening_data,
        score=score,
        audio_ready=audio_ready,
        audio_url=audio_url,
        duration=listening_obj.duration if listening_obj else None,
        piper_available=piper_tts.is_available(),
    )
    if status is not None:
        payload['status'] = status
    return payload


@bp.route('/ielts/parts', methods=['GET'])
@jwt_required
def api_ielts_parts():
    """Return a summary of all 4 IELTS parts for the authenticated user."""
    user_id = request.current_user.id
    test = ielts_tests.latest(user_id)
    options = ielts_tests.prompts(test)
    attempts = _speaking_attempts_map(user_id, options)
    part1_keys = [k for k, v in options.items() if v[0] == 1]
    part2_keys = [k for k, v in options.items() if v[0] == 3]

    listening_obj = ielts_listening.latest(user_id)
    listening_id = listening_obj.id if listening_obj else 0
    listening_data, _ = ielts_listening.listening_test(test=listening_obj)
    listening_audio_ready = ielts_listening.audio_file_for(listening_obj) is not None

    return _no_store_json({
        'test_id': test.id if test else 0,
        'listening_test_id': listening_id,
        'parts': [
            {
                'part': 1,
                'key': 'interview',
                'title': 'Interview',
                'practiced': sum(1 for k in part1_keys if k in attempts),
                'total': len(part1_keys),
                'endpoint': '/api/ielts/speaking?part=1',
            },
            {
                'part': 2,
                'key': 'discussion',
                'title': 'Discussion',
                'practiced': sum(1 for k in part2_keys if k in attempts),
                'total': len(part2_keys),
                'endpoint': '/api/ielts/speaking?part=2',
            },
            {
                'part': 3,
                'key': 'reading',
                'title': 'Reading',
                'passages': 3,
                'endpoint': '/api/ielts/reading',
            },
            {
                'part': 4,
                'key': 'listening',
                'title': 'Listening',
                'total_questions': listening_data['total'],
                'audio_ready': listening_audio_ready,
                'endpoint': '/api/ielts/listening',
            },
        ],
    })


@bp.route('/ielts/speaking', methods=['GET'])
@jwt_required
def api_ielts_speaking_get():
    """Return IELTS Part 1 (Interview) and/or Part 2 (Discussion) prompts and latest attempts."""
    user_id = request.current_user.id
    raw_test_id = request.args.get('test_id')
    if raw_test_id is not None:
        try:
            parsed_id = int(raw_test_id)
        except ValueError:
            return jsonify({'error': 'Invalid test_id'}), 400
        test, error = _resolve_owned_ielts_test(user_id, parsed_id)
        if error:
            return error
    else:
        test = ielts_tests.latest(user_id)

    raw_part = request.args.get('part')
    if raw_part is not None:
        if raw_part not in ('1', '2'):
            return jsonify({'error': 'part must be 1 or 2'}), 400
        selected_parts = (int(raw_part),)
    else:
        selected_parts = (1, 2)

    options = ielts_tests.prompts(test)
    attempts = _speaking_attempts_map(user_id, options)
    part_meta = {1: ('interview', 'Interview', 1), 2: ('discussion', 'Discussion', 3)}
    parts_payload = []
    for part_num in selected_parts:
        key_name, title, speaking_part = part_meta[part_num]
        prompts_list = []
        for prompt_key, (prompt_part, prompt_title, question, cues) in options.items():
            if prompt_part != speaking_part:
                continue
            prompts_list.append({
                'prompt_key': prompt_key,
                'part': part_num,
                'title': prompt_title,
                'question': question,
                'cues': list(cues),
                'attempt': _serialize_speaking_attempt(attempts.get(prompt_key)),
            })
        parts_payload.append({
            'part': part_num,
            'key': key_name,
            'title': title,
            'prompts': prompts_list,
        })

    return _no_store_json({
        'test_id': test.id if test else 0,
        'parts': parts_payload,
    })


@bp.route('/ielts/speaking/answer', methods=['POST'])
@jwt_required
def api_ielts_speaking_answer():
    """Submit a typed answer for an IELTS Interview (Part 1) or Discussion (Part 2) prompt."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object'}), 400

    prompt_key = data.get('prompt_key')
    _, question, error = _resolve_speaking_prompt(request.current_user.id, prompt_key)
    if error:
        return error

    raw_answer = data.get('answer')
    if not isinstance(raw_answer, str):
        return jsonify({'error': 'answer must be a string'}), 400
    answer = raw_answer.strip()
    if not 1 <= len(answer) <= 3000:
        return jsonify({'error': 'Write an answer of up to 3,000 characters.'}), 400

    attempt = IeltsAttempt(user_id=request.current_user.id, prompt_key=prompt_key, answer=answer)
    db.session.add(attempt)
    db.session.commit()
    learning.check_ielts_answer(attempt, question)
    db.session.expire(attempt)

    return _no_store_json({
        'prompt_key': prompt_key,
        'attempt': _serialize_speaking_attempt(attempt),
    })


@bp.route('/ielts/speaking/feedback', methods=['POST'])
@jwt_required
def api_ielts_speaking_feedback():
    """Retry AI feedback for an owned IELTS speaking attempt."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object'}), 400

    attempt_id = data.get('attempt_id')
    if isinstance(attempt_id, bool) or not isinstance(attempt_id, int) or not 1 <= attempt_id <= 2147483647:
        return _no_store_json({'error': 'attempt_id must be a positive integer'}, 400)

    attempt = IeltsAttempt.query.filter_by(id=attempt_id, user_id=request.current_user.id).first()
    if attempt is None:
        return jsonify({'error': 'IELTS speaking attempt not found'}), 404

    _, question, error = _resolve_speaking_prompt(request.current_user.id, attempt.prompt_key)
    if error:
        return error

    if attempt.feedback is None:
        learning.check_ielts_answer(attempt, question)
        db.session.expire(attempt)

    return _no_store_json({
        'prompt_key': attempt.prompt_key,
        'attempt': _serialize_speaking_attempt(attempt),
    })


@bp.route('/ielts/listening', methods=['GET'])
@jwt_required
def api_ielts_listening_get():
    """Return the authenticated user's IELTS listening test without answer keys or transcript."""
    user_id = request.current_user.id
    raw_test_id = request.args.get('test_id')
    if raw_test_id is not None:
        try:
            parsed_id = int(raw_test_id)
        except ValueError:
            return jsonify({'error': 'Invalid test_id'}), 400
        test, error = _resolve_owned_listening_test(user_id, parsed_id)
        if error:
            return error
    else:
        test = ielts_listening.latest(user_id)

    return _no_store_json(_listening_api_payload(test))


@bp.route('/ielts/listening/audio/<int:test_id>', methods=['GET'])
@jwt_required
def api_ielts_listening_audio(test_id):
    """Stream the MP3 audio recording for an owned IELTS listening test."""
    test, error = _resolve_owned_listening_test(request.current_user.id, test_id)
    if error:
        return error
    path = ielts_listening.audio_file_for(test)
    if path is None:
        return _no_store_json({'error': 'Listening audio not available'}, 404)
    response = send_file(path, mimetype='audio/mpeg', conditional=True)
    response.cache_control.private = True
    response.cache_control.no_store = True
    return response


@bp.route('/ielts/listening/check', methods=['POST'])
@jwt_required
def api_ielts_listening_check():
    """Grade submitted IELTS listening answers and reveal explanations and transcript."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object'}), 400

    raw_answers = data.get('answers')
    if not isinstance(raw_answers, dict):
        return jsonify({'error': 'answers must be a JSON object'}), 400

    normalized_answers = {}
    for key, value in raw_answers.items():
        if not isinstance(key, str):
            return jsonify({'error': 'Answer keys must be strings'}), 400
        if value is None:
            normalized_answers[key] = ''
        elif isinstance(value, str):
            normalized_answers[key] = value
        else:
            return jsonify({'error': 'Each answer must be a string'}), 400

    user_id = request.current_user.id
    if 'test_id' in data and data['test_id'] is not None:
        test, error = _resolve_owned_listening_test(user_id, data['test_id'])
        if error:
            return error
    else:
        test = ielts_listening.latest(user_id)

    return _no_store_json(_listening_api_payload(test, normalized_answers))


@bp.route('/ielts/listening/generate', methods=['POST'])
@jwt_required
def api_ielts_listening_generate():
    """Trigger or poll IELTS listening test generation or missing-audio synthesis."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'Request body must be a JSON object'}), 400

    mode = data.get('mode', 'manual')
    if mode not in ('manual', 'poll', 'prepare_audio', 'poll_audio'):
        return jsonify({'error': 'mode must be "manual", "poll", "prepare_audio", or "poll_audio"'}), 400

    test_id = data.get('test_id')
    if isinstance(test_id, bool) or not isinstance(test_id, int) or not 0 <= test_id <= 2147483647:
        return jsonify({'error': 'test_id must be a non-negative integer'}), 400

    user_id = request.current_user.id
    if mode in ('prepare_audio', 'poll_audio'):
        test, error = _resolve_owned_listening_test(user_id, test_id)
        if error:
            return error
        status = ielts_listening.prepare_audio(user_id, test_id, start=(mode == 'prepare_audio'))
        if status == 'pending':
            return _no_store_json({'status': 'pending'}, 202)
        if status != 'ready':
            return _no_store_json({'status': status}, 200)
        return _no_store_json(_listening_api_payload(test, status='ready'), 200)

    status, test = ielts_listening.request_test(user_id, test_id, mode)
    if status == 'pending':
        return _no_store_json({'status': 'pending'}, 202)
    if status != 'ready':
        return _no_store_json({'status': status}, 200)
    return _no_store_json(_listening_api_payload(test, status='ready'), 200)

