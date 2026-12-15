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

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_ielts_speaking_saves_answer_and_retries_private_feedback(self, ai):
        path = '/learn/english/ielts-speaking'
        prompt_id = 'public-space-cue-card'
        home = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn(path, home)
        overview = self.client.get(path).get_data(as_text=True)
        for part in (1, 2, 3):
            self.assertIn(f'id="ielts-part-{part}"', overview)
        self.assertEqual(overview.count('name="answer"'), 6)
        page = self.client.get(f'{path}?prompt={prompt_id}').get_data(as_text=True)
        self.assertIn('Describe a public place in your town that you enjoy visiting.', page)
        self.assertIn('Find my level', home)
        self.assertEqual(self.client.post(path, data={'prompt': prompt_id, 'answer': 'I like the park.'}).status_code, 400)
        self.assertEqual(self.post('ielts-speaking', prompt='missing', answer='My answer.').status_code, 404)
        self.assertEqual(self.post('ielts-speaking', prompt=prompt_id, answer='  ').status_code, 400)

        answer = '<script>My answer</script>'
        response = self.post('ielts-speaking', prompt=prompt_id, answer=answer)
        self.assertEqual(response.location, f'{path}?prompt={prompt_id}#ielts-{prompt_id}')
        page = self.client.get(response.location).get_data(as_text=True)
        self.assertIn('&lt;script&gt;My answer&lt;/script&gt;', page)
        self.assertIn('Feedback is unavailable. Your answer is saved.', page)
        self.assertIn(answer, ai.call_args.args[1]['answer'])
        attempt = learning.IeltsAttempt.query.one()
        attempt_id = attempt.id
        self.assertEqual(attempt.prompt_key, prompt_id)
        self.assertIsNone(attempt.feedback)

        self.sign_in(2)
        self.assertNotIn('My answer', self.client.get(response.location).get_data(as_text=True))
        self.assertEqual(self.post('ielts-speaking/feedback', attempt_id=attempt_id).status_code, 404)
        self.sign_in(1)
        ai.return_value = {'relevance': 'Say why you go there.', 'coherence': 'Link the ideas.',
                           'vocabulary': 'Try “nearby”.', 'grammar': 'Use “go to”.',
                           'sample': '<em>I go to the park nearby.</em>'}
        self.assertEqual(self.post('ielts-speaking/feedback', attempt_id=attempt_id).location, response.location)
        self.client.set_cookie('language', 'zh-CN')
        page = self.client.get(response.location).get_data(as_text=True)
        self.assertIn('雅思口语', page)
        self.assertIn('内容与切题程度', page)
        self.assertIn('Say why you go there.', page)
        self.assertIn('&lt;em&gt;I go to the park nearby.&lt;/em&gt;', page)
        self.assertEqual(learning.IeltsAttempt.query.count(), 1)
        self.assertIsNone(db.session.get(learning.Enrollment, 1))

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_word_practice_uses_level_and_skips_known_words(self, ai):
        path = '/learn/english/ielts-speaking'
        page = self.client.get(path).get_data(as_text=True)
        self.assertIn('Take the placement check to get words for your level.', page)
        self.assertEqual(self.post('vocabulary/next').status_code, 404)

        db.session.add(learning.Enrollment(user_id=1, level='intermediate', zone='UTC', hour=3))
        db.session.commit()
        next_response = self.post('vocabulary/next')
        self.assertEqual(next_response.location, '/learn/english?tab=vocabulary#ielts-vocabulary')
        word = learning.VocabularyWord.query.one()
        self.assertEqual(ai.call_args.args[1]['level'], 'intermediate')
        vocab_html = self.client.get(next_response.location).get_data(as_text=True)
        self.assertIn(word.word, vocab_html)
        self.assertIn('data-active-tab="vocabulary"', vocab_html)
        ai.return_value = {'word': word.word.upper(), 'definition': word.definition,
                           'example': word.example, 'exercise': word.exercise}
        self.assertEqual(self.post('vocabulary/check', word_id=word.id, answer='wrong').status_code, 302)
        self.assertFalse(word.completed)
        self.assertEqual(self.post('vocabulary/next', word_id=word.id).status_code, 302)
        self.assertIn(word.word, ai.call_args.args[1]['previous_words'])
        second = learning.VocabularyWord.query.order_by(learning.VocabularyWord.position.desc()).first()
        self.assertNotEqual(word.word, second.word)
        self.post('vocabulary/next', word_id=word.id)
        self.assertEqual(learning.VocabularyWord.query.count(), 2)

        self.sign_in(2)
        self.assertEqual(self.post('vocabulary/check', word_id=second.id, answer=second.word).status_code, 404)
        self.sign_in(1)
        self.post('vocabulary/check', word_id=second.id, answer=second.word.upper())
        self.assertTrue(second.completed)
        self.assertIn('Correct. You used the word in context.', self.client.get(path).get_data(as_text=True))
        self.assertEqual(db.session.get(learning.Enrollment, 1).position, 0)

    def test_unified_hub_includes_all_learning_parts_and_tab_selection(self):
        home = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn('data-active-tab="everyday"', home)
        for panel in ('english-panel-everyday', 'english-panel-ielts', 'english-panel-vocabulary'):
            self.assertIn(f'id="{panel}"', home)
        self.assertIn('id="ielts-part-1"', home)
        self.assertIn('id="ielts-vocabulary"', home)

        vocab_page = self.client.get('/learn/english?tab=vocabulary').get_data(as_text=True)
        self.assertIn('data-active-tab="vocabulary"', vocab_page)

        ielts_page = self.client.get('/learn/english/ielts-speaking').get_data(as_text=True)
        self.assertIn('data-active-tab="ielts"', ielts_page)
        self.assertIn('id="english-panel-everyday"', ielts_page)

        fallback_page = self.client.get('/learn/english?tab=unknown').get_data(as_text=True)
        self.assertIn('data-active-tab="everyday"', fallback_page)

        self.client.set_cookie('language', 'zh-CN')
        zh_page = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn('日常课程、雅思口语练习与词汇积累，一站式学习。', zh_page)
        self.assertIn('学习板块', zh_page)
        self.assertIn('全部部分', zh_page)
        self.assertIn('约需 2 分钟', zh_page)

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_everyday_calm_workspace_and_placement_wizard(self, ai):
        placement = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn('data-placement-wizard', placement)
        self.assertEqual(placement.count('data-wizard-step'), 8)
        self.assertIn('data-soft-limit="900"', placement)

        db.session.add(learning.Enrollment(user_id=1, level='beginner', zone='UTC', hour=3))
        db.session.commit()
        self.post('prepare')
        active_page = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn('english-lesson-steps', active_page)
        self.assertIn('1–3 short sentences is plenty.', active_page)
        self.assertNotIn('english-retry-drawer', active_page)

        lesson = learning.Lesson.query.one()
        self.post('answer', lesson_id=str(lesson.id), answer='Hi, I am Ana.')
        after_answer = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn('english-retry-drawer', after_answer)
        self.assertIn('Finish lesson', after_answer)

        self.post('finish', lesson_id=str(lesson.id))
        done_today = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn("You&#39;re all set for today", done_today)
        self.assertIn('Try a quick word', done_today)
