from datetime import datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import patch

from flask import Flask, g
from flask_login import LoginManager

from database import db
from models.user import User
from routes import register_blueprints
from services import english_learning as learning
from utils.i18n import init_i18n


class EnglishLearningTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__, template_folder=str(Path('templates').resolve()))
        app.config.update(TESTING=True, SECRET_KEY='test', SQLALCHEMY_DATABASE_URI='sqlite://')
        init_i18n(app)
        db.init_app(app)
        LoginManager(app).user_loader(lambda uid: db.session.get(User, int(uid)))
        register_blueprints(app)
        self.context = app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        db.create_all()
        db.session.add_all(User(username=name, email=name + '@example.test', password_hash='test')
                           for name in ('first', 'second'))
        db.session.commit()
        self.client = app.test_client()
        self.sign_in(1)
        self.client.get('/learn/english')
        with self.client.session_transaction() as session:
            self.csrf = session['english_csrf']

    def sign_in(self, uid):
        g.pop("_login_user", None)
        with self.client.session_transaction() as session:
            session['_user_id'] = str(uid)
            session['_fresh'] = True

    def post(self, action, **data):
        return self.client.post('/learn/english/' + action, data={'csrf_token': self.csrf, **data})

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_placement_answer_retry_completion_and_progress(self, ai):
        self.assertEqual(self.client.post('/learn/english/place').status_code, 400)
        self.assertEqual(self.post('place', q0='0', q1='0', q2='0', q3='0', q4='0', q5='0',
                                   writing='I can meet on Thursday.', zone='Asia/Shanghai',
                                   hour='3').status_code, 302)
        learner = db.session.get(learning.Enrollment, 1)
        self.assertEqual(learner.level, 'beginner')
        self.assertEqual(self.post('prepare').status_code, 302)
        lesson = learning.Lesson.query.one()
        lesson_id = str(lesson.id)
        self.assertEqual(self.post('answer', lesson_id=lesson_id, answer='<script>hello</script>').status_code, 302)
        attempt = learning.Attempt.query.one()
        self.assertIsNone(attempt.feedback)
        ai.return_value = {'strength': 'Clear request.', 'improvement': 'Use a greeting.',
                           'sample': 'Hi, I am Mei.'}
        self.assertEqual(self.post('feedback', lesson_id=lesson_id, attempt_id=str(attempt.id)).status_code, 302)
        page = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn('Clear request.', page)
        self.assertIn('&lt;script&gt;hello&lt;/script&gt;', page)
        self.assertEqual(learning.Attempt.query.count(), 1)
        self.sign_in(2)
        self.assertEqual(self.post('finish', lesson_id=lesson_id).status_code, 404)
        self.sign_in(1)
        self.post('finish', lesson_id=lesson_id)
        self.post('finish', lesson_id=lesson_id)
        db.session.expire_all()
        self.assertEqual(db.session.get(learning.Enrollment, 1).position, 1)
        self.assertEqual(learning.Lesson.query.one().completed_date, learning.local_now(learner).date())
        self.client.set_cookie('language', 'zh-CN')
        self.assertIn('已练习 1 天', self.client.get('/learn/english').get_data(as_text=True))

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_schedule_and_streak_use_the_learners_date(self, ai):
        learner = learning.Enrollment(user_id=1, level='beginner', zone='Asia/Shanghai', hour=3)
        db.session.add(learner)
        db.session.commit()
        self.assertFalse(learning.prepare(learner, datetime(2026, 12, 9, 18, 59, tzinfo=timezone.utc)))
        self.assertTrue(learning.prepare(learner, datetime(2026, 12, 9, 19, tzinfo=timezone.utc)))
        self.assertFalse(learning.prepare(learner, datetime(2026, 12, 10, 19, tzinfo=timezone.utc)))
        lesson = learning.Lesson.query.one()
        self.assertEqual(lesson.issue_date.isoformat(), '2026-12-10')
        self.assertEqual(learning.progress([lesson.issue_date], lesson.issue_date), (1, 1))

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_fifteen_completion_days_persist(self, ai):
        from datetime import timedelta

        learner = learning.Enrollment(user_id=1, level='beginner', zone='UTC', hour=3)
        db.session.add(learner)
        db.session.commit()
        start = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
        for index in range(15):
            # Skip one calendar day between the tenth and eleventh lessons.
            day = start + timedelta(days=index + (index >= 10))
            self.assertTrue(learning.prepare(learner, day))
            lesson = learning.Lesson.query.filter_by(position=index).one()
            db.session.add(learning.Attempt(lesson_id=lesson.id, answer='Example answer.'))
            db.session.commit()
            with patch.object(learning, 'datetime') as clock:
                clock.now.return_value = day
                learning.finish(learner, lesson)
        db.session.remove()
        self.sign_in(1)
        dated = [lesson.completed_date for lesson in learning.Lesson.query.all()]
        self.assertEqual(learning.progress(dated, day.date()), (15, 5))
        with patch.object(learning, 'datetime') as clock:
            clock.now.return_value = day
            page = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn('15 days practiced', page)
        self.assertIn('5-day streak', page)
        self.assertIn('Course complete', page)
