import json
import logging
from flask import Blueprint, Response, request, jsonify
from database import db
from models.english_learning import IeltsTest
from models.secret_moment import SecretMoment
from services import ielts_tests
from services.ielts_reading import reading_test, serialize_reading_test
from utils.jwt import jwt_required

logger = logging.getLogger(__name__)

bp = Blueprint('app_api', __name__)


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

    sections, _ = reading_test(passages=ielts_tests.passages(test))
    payload = serialize_reading_test(test.id if test else 0, sections)
    return jsonify(payload)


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

    sections, score = reading_test(normalized_answers, ielts_tests.passages(test))
    payload = serialize_reading_test(test.id if test else 0, sections, score=score)
    return jsonify(payload)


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

    sections, _ = reading_test(passages=ielts_tests.passages(test))
    payload = serialize_reading_test(test.id if test else 0, sections)
    return jsonify({'status': 'ready', **payload}), 200

