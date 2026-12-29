from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from flask import Flask, g
from flask_login import LoginManager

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
from routes import register_blueprints
from utils.i18n import init_i18n
from utils.jwt import generate_access_token, verify_access_token


class UserManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.pi_data = Path(self.tmpdir.name) / 'pi'
        self.pi_workspace = Path(self.tmpdir.name) / 'workspace'
        self.audio_dir = Path(self.tmpdir.name) / 'audio'

        app = Flask(__name__, template_folder=str(Path('templates').resolve()))
        app.config.update(
            TESTING=True,
            SECRET_KEY='test-secret',
            JWT_SECRET_KEY='test-jwt',
            SQLALCHEMY_DATABASE_URI='sqlite://',
            PI_DATA_DIR=str(self.pi_data),
            PI_WORKSPACE=str(self.pi_workspace),
            IELTS_AUDIO_DIR=str(self.audio_dir),
        )
        init_i18n(app)
        db.init_app(app)
        login_manager = LoginManager(app)
        login_manager.login_view = 'auth.login'
        login_manager.user_loader(User.load_by_session_id)
        register_blueprints(app)
        self.context = app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        db.create_all()

        self.kevin = User(username='kevin', email='kevin@example.test')
        self.kevin.set_password('kevin-pass')
        self.alice = User(username='alice', email='alice@example.test')
        self.alice.set_password('alice-pass')
        db.session.add_all([self.kevin, self.alice])
        db.session.commit()

        self.client = app.test_client()

    def sign_in(self, user):
        g.pop('_login_user', None)
        with self.client.session_transaction() as sess:
            sess['_user_id'] = user.get_id()
            sess['_fresh'] = True

    def get_csrf(self):
        self.client.get('/admin/users')
        with self.client.session_transaction() as sess:
            return sess['user_manager_csrf']

    def test_access_restricted_to_kevin_only(self):
        # Public registration routes are removed
        self.assertEqual(self.client.get('/register').status_code, 404)
        self.assertEqual(self.client.post('/register', data={'username': 'x'}).status_code, 404)
        self.assertEqual(self.client.post('/api/register', json={'username': 'x'}).status_code, 404)

        # Unauthenticated redirects to login
        self.assertEqual(self.client.get('/admin/users').status_code, 302)

        # Non-kevin user gets 403 on GET and all POST endpoints, and no nav link
        self.sign_in(self.alice)
        self.assertEqual(self.client.get('/admin/users').status_code, 403)
        self.assertEqual(self.client.post('/admin/users/add', data={'username': 'x'}).status_code, 403)
        self.assertEqual(self.client.post(f'/admin/users/{self.kevin.id}/password', data={'password': 'newpass'}).status_code, 403)
        self.assertEqual(self.client.post(f'/admin/users/{self.kevin.id}/delete').status_code, 403)

        home_alice = self.client.get('/learn/english').get_data(as_text=True)
        self.assertNotIn('/admin/users', home_alice)

        # kevin gets 200 and sees nav link; missing CSRF returns 400
        self.sign_in(self.kevin)
        page = self.client.get('/admin/users').get_data(as_text=True)
        self.assertIn('User Manager', page)
        self.assertIn('/admin/users', page)
        self.assertEqual(self.client.post('/admin/users/add', data={'username': 'bob'}).status_code, 400)

    def test_kevin_can_add_user_and_rejects_duplicates(self):
        self.sign_in(self.kevin)
        csrf = self.get_csrf()

        resp = self.client.post('/admin/users/add', data={
            'csrf_token': csrf,
            'username': 'bob',
            'email': 'bob@example.test',
            'password': 'bob-password',
        }, follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('bob', resp.get_data(as_text=True))

        bob = User.query.filter_by(username='bob').one()
        self.assertTrue(bob.check_password('bob-password'))

        # Duplicate username rejected
        dup = self.client.post('/admin/users/add', data={
            'csrf_token': csrf,
            'username': 'bob',
            'email': 'bob2@example.test',
            'password': 'bob-password',
        }, follow_redirects=True)
        self.assertIn('Username already exists', dup.get_data(as_text=True))
        self.assertEqual(User.query.filter_by(username='bob').count(), 1)

    def test_kevin_can_modify_password_of_others_and_self(self):
        self.sign_in(self.kevin)
        csrf = self.get_csrf()

        # Add a refresh token and access JWT for alice to verify password reset revokes both
        old_alice_session_id = self.alice.get_id()
        old_alice_jwt = generate_access_token(self.alice.id)
        self.assertIsNotNone(verify_access_token(old_alice_jwt))
        rt = RefreshToken(
            token='alice-refresh-token',
            user_id=self.alice.id,
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=7),
        )
        db.session.add(rt)
        db.session.commit()

        # Update alice's password
        r1 = self.client.post(f'/admin/users/{self.alice.id}/password', data={
            'csrf_token': csrf,
            'password': 'new-alice-pass',
        }, follow_redirects=True)
        self.assertEqual(r1.status_code, 200)
        db.session.expire_all()
        self.assertTrue(db.session.get(User, self.alice.id).check_password('new-alice-pass'))
        self.assertTrue(RefreshToken.query.filter_by(token='alice-refresh-token').one().revoked)
        self.assertIsNone(User.load_by_session_id(old_alice_session_id))
        self.assertIsNone(verify_access_token(old_alice_jwt))

        # Update kevin's own password (keeps current session valid via re-login)
        old_kevin_session_id = self.kevin.get_id()
        r2 = self.client.post(f'/admin/users/{self.kevin.id}/password', data={
            'csrf_token': csrf,
            'password': 'new-kevin-pass',
        }, follow_redirects=True)
        self.assertEqual(r2.status_code, 200)
        db.session.expire_all()
        self.assertTrue(db.session.get(User, self.kevin.id).check_password('new-kevin-pass'))
        self.assertIsNone(User.load_by_session_id(old_kevin_session_id))
        self.assertEqual(self.client.get('/admin/users').status_code, 200)

    def test_kevin_can_remove_user_with_related_records_but_not_kevin(self):
        self.sign_in(self.kevin)
        csrf = self.get_csrf()

        # Seed dependent records for alice across all FK-linked tables
        today = date(2026, 12, 29)
        db.session.add(Enrollment(user_id=self.alice.id, level='beginner', zone='UTC', hour=3))
        db.session.flush()
        lesson = Lesson(user_id=self.alice.id, position=0, issue_date=today, content={'objective': 'o', 'example': 'e', 'prompt': 'p'})
        db.session.add(lesson)
        db.session.flush()
        db.session.add(Attempt(lesson_id=lesson.id, answer='hi'))
        word = VocabularyWord(user_id=self.alice.id, position=0, word='borrow', definition='d', example='e', exercise='___')
        db.session.add(word)
        db.session.flush()
        db.session.add(VocabularyPhonetic(word_id=word.id, phonetic='/ˈbɒr.oʊ/'))
        db.session.add(VocabularySentenceAttempt(word_id=word.id, user_id=self.alice.id, sentence='May I borrow it?'))
        db.session.add(IeltsTest(user_id=self.alice.id, previous_id=0, issue_date=today))
        db.session.add(IeltsListeningTest(user_id=self.alice.id, previous_id=0, issue_date=today, media_key='alice-audio.mp3'))
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        (self.audio_dir / 'alice-audio.mp3').write_bytes(b'ID3-alice')
        (self.pi_data / 'alice').mkdir(parents=True, exist_ok=True)
        (self.pi_data / 'alice' / 'messages.jsonl').write_text('secret', encoding='utf-8')
        (self.pi_workspace / 'alice').mkdir(parents=True, exist_ok=True)
        (self.pi_workspace / 'alice' / 'notes.txt').write_text('private', encoding='utf-8')
        db.session.add(IeltsAttempt(user_id=self.alice.id, prompt_key='public-space-interview', answer='park'))
        db.session.add(SecretMoment(moment='secret', user_id=self.alice.id))
        db.session.add(PushDevice(
            installation_id='inst-1', user_id=self.alice.id, device_token='push-tok', environment='sandbox'
        ))
        db.session.add(RefreshToken(
            token='tok2', user_id=self.alice.id,
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1),
        ))
        db.session.commit()

        # Cannot remove kevin
        r_self = self.client.post(f'/admin/users/{self.kevin.id}/delete', data={'csrf_token': csrf}, follow_redirects=True)
        self.assertIn('The admin account cannot be removed.', r_self.get_data(as_text=True))
        self.assertIsNotNone(db.session.get(User, self.kevin.id))

        # Removing alice cleans up all dependent records and deletes the user
        r_del = self.client.post(f'/admin/users/{self.alice.id}/delete', data={'csrf_token': csrf}, follow_redirects=True)
        self.assertEqual(r_del.status_code, 200)
        self.assertIsNone(db.session.get(User, self.alice.id))
        self.assertEqual(Enrollment.query.filter_by(user_id=self.alice.id).count(), 0)
        self.assertEqual(SecretMoment.query.filter_by(user_id=self.alice.id).count(), 0)
        self.assertFalse((self.audio_dir / 'alice-audio.mp3').exists())
        self.assertFalse((self.pi_data / 'alice').exists())
        self.assertFalse((self.pi_workspace / 'alice').exists())

        # Chinese localization
        self.client.set_cookie('language', 'zh-CN')
        zh_page = self.client.get('/admin/users').get_data(as_text=True)
        self.assertIn('用户管理', zh_page)
        self.assertIn('添加用户', zh_page)
        self.assertIn('修改密码', zh_page)
