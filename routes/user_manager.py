import logging
import secrets

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user

from services import user_manager
from utils.i18n import translate

logger = logging.getLogger(__name__)

bp = Blueprint('user_manager', __name__, url_prefix='/admin/users')


@bp.before_request
@login_required
def protect():
    if not user_manager.is_user_manager(current_user):
        abort(403)
    if request.method == 'POST':
        token = session.get('user_manager_csrf')
        if not token or not secrets.compare_digest(token.encode(), request.form.get('csrf_token', '').encode()):
            abort(400, translate('Reload the page and try again.'))


@bp.get('')
def index():
    session.setdefault('user_manager_csrf', secrets.token_hex(32))
    users = user_manager.list_users()
    return render_template('user_manager.html', users=users, admin_username=user_manager.ADMIN_USERNAME)


@bp.post('/add')
def add_user():
    user, error = user_manager.create_user(
        request.form.get('username'),
        request.form.get('email'),
        request.form.get('password'),
    )
    if error:
        flash(translate(error), 'error')
    else:
        logger.info("User '%s' created by '%s'", user.username, current_user.username)
        flash(translate('User "{username}" created.', username=user.username), 'success')
    return redirect(url_for('.index'))


@bp.post('/<int:user_id>/password')
def change_password(user_id):
    user, error = user_manager.update_user_password(user_id, request.form.get('password'))
    if error:
        flash(translate(error), 'error')
    else:
        if user.id == current_user.id:
            login_user(user, remember=True)
        logger.info("Password updated for user '%s' by '%s'", user.username, current_user.username)
        flash(translate('Password updated for "{username}".', username=user.username), 'success')
    return redirect(url_for('.index'))


@bp.post('/<int:user_id>/delete')
def remove_user(user_id):
    username, error = user_manager.delete_user(user_id)
    if error:
        flash(translate(error), 'error')
    else:
        logger.info("User '%s' removed by '%s'", username, current_user.username)
        flash(translate('User "{username}" removed.', username=username), 'success')
    return redirect(url_for('.index'))
