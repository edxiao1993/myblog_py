import logging
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, logout_user, login_user
from models.user import User

logger = logging.getLogger(__name__)

bp = Blueprint('auth', __name__)


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            login_user(user, remember=True)
            next_page = request.args.get('next')
            logger.info("User '%s' logged in successfully", username)
            return redirect(next_page) if next_page else redirect(url_for('pi_agent.page'))
        else:
            logger.warning("Login failed for username '%s'", username)
            flash('Invalid username or password!', 'error')

    return render_template('login.html')


@bp.route('/logout')
@login_required
def logout():
    logger.info("User logged out")
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))
