"""User management service restricted to the 'kevin' account."""
import logging
from pathlib import Path
import shutil

from flask import current_app
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from database import db
from models.english_learning import (
    Attempt,
    Enrollment,
    IeltsAttempt,
    IeltsListeningTest,
    IeltsTest,
    Lesson,
    VocabularyPhonetic,
    VocabularySentenceAttempt,
    VocabularyWord,
)
from models.push_device import PushDevice
from models.refresh_token import RefreshToken
from models.secret_moment import SecretMoment
from models.user import User
from services import duckdb_service, piper_tts
from utils.jwt import revoke_all_user_tokens

logger = logging.getLogger(__name__)
ADMIN_USERNAME = 'kevin'


def is_user_manager(user):
    return bool(user and getattr(user, 'is_authenticated', False) and user.username == ADMIN_USERNAME)


def list_users():
    return User.query.order_by(User.id.asc()).all()


def create_user(username, email, password):
    username = (username or '').strip()
    email = (email or '').strip()
    password = password or ''

    if not username or not email or not password:
        return None, 'All fields are required!'
    if len(username) > 80:
        return None, 'Username must be 80 characters or fewer.'
    if len(email) > 120 or '@' not in email:
        return None, 'Enter a valid email address.'
    if len(password) < 4 or len(password) > 256:
        return None, 'Password must be between 4 and 256 characters.'

    if User.query.filter_by(username=username).first():
        return None, 'Username already exists! Please choose another one.'
    if User.query.filter_by(email=email).first():
        return None, 'Email already registered! Please choose another one.'

    user = User(username=username, email=email)
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return None, 'Username or email already exists.'
    return user, None


def update_user_password(user_id, new_password):
    password = new_password or ''
    if len(password) < 4 or len(password) > 256:
        return None, 'Password must be between 4 and 256 characters.'

    user = db.session.get(User, user_id)
    if user is None:
        return None, 'User not found.'

    user.set_password(password)
    db.session.commit()
    revoke_all_user_tokens(user.id)
    return user, None


def _remove_user_directory(base_dir, username):
    if not base_dir or not username:
        return
    base = Path(base_dir).resolve()
    target = (base / username).resolve()
    if target.parent != base:
        return
    if target.exists():
        shutil.rmtree(target)


def delete_user(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        return None, 'User not found.'
    if user.username == ADMIN_USERNAME:
        return None, 'The admin account cannot be removed.'

    username = user.username
    uid = user.id

    # Clean up archived DuckDB conversations first so failures abort cleanly before DB commit.
    try:
        duckdb_service.delete_user_sessions(uid)
    except Exception as error:
        logger.error("Failed to remove DuckDB sessions for user '%s': %s", username, type(error).__name__)
        return None, 'Could not remove all user data. Please try again.'

    media_keys = [
        row[0] for row in db.session.execute(
            select(IeltsListeningTest.media_key).where(
                IeltsListeningTest.user_id == uid,
                IeltsListeningTest.media_key.isnot(None),
            )
        )
    ]
    lesson_ids = [row[0] for row in db.session.execute(
        select(Lesson.id).where(Lesson.user_id == uid)
    )]
    word_ids = [row[0] for row in db.session.execute(
        select(VocabularyWord.id).where(VocabularyWord.user_id == uid)
    )]

    if lesson_ids:
        db.session.execute(delete(Attempt).where(Attempt.lesson_id.in_(lesson_ids)))
    db.session.execute(delete(Lesson).where(Lesson.user_id == uid))

    if word_ids:
        db.session.execute(delete(VocabularyPhonetic).where(VocabularyPhonetic.word_id.in_(word_ids)))
        db.session.execute(delete(VocabularySentenceAttempt).where(VocabularySentenceAttempt.word_id.in_(word_ids)))
    db.session.execute(delete(VocabularySentenceAttempt).where(VocabularySentenceAttempt.user_id == uid))
    db.session.execute(delete(VocabularyWord).where(VocabularyWord.user_id == uid))
    db.session.execute(delete(Enrollment).where(Enrollment.user_id == uid))

    db.session.execute(delete(IeltsAttempt).where(IeltsAttempt.user_id == uid))
    db.session.execute(delete(IeltsListeningTest).where(IeltsListeningTest.user_id == uid))
    db.session.execute(delete(IeltsTest).where(IeltsTest.user_id == uid))

    db.session.execute(delete(PushDevice).where(PushDevice.user_id == uid))
    db.session.execute(delete(RefreshToken).where(RefreshToken.user_id == uid))
    db.session.execute(delete(SecretMoment).where(SecretMoment.user_id == uid))

    db.session.delete(user)
    db.session.commit()

    # Isolate filesystem artifacts (Pi conversations, workspace, IELTS listening audio).
    for key in media_keys:
        path = piper_tts.resolve_media_path(key)
        if path and path.is_file():
            try:
                path.unlink()
            except OSError:
                logger.warning("Could not remove IELTS audio file '%s' for deleted user '%s'", key, username)
    for config_key in ('PI_DATA_DIR', 'PI_WORKSPACE'):
        base_dir = current_app.config.get(config_key)
        if base_dir:
            try:
                _remove_user_directory(base_dir, username)
            except OSError as error:
                logger.warning("Could not remove %s for deleted user '%s': %s", config_key, username, type(error).__name__)

    return username, None
