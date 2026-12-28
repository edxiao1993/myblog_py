from datetime import datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import patch

from flask import Flask, g
from flask_login import LoginManager

from database import db
from models.english_learning import IeltsTest
from models.user import User
from routes import register_blueprints
from services import english_learning as learning, ielts_tests
from services.ielts_reading import PASSAGES
from utils.i18n import init_i18n
from utils.jwt import generate_access_token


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

    @staticmethod
    def generated_content():
        reading = []
        for index, (title, text, _) in enumerate(PASSAGES):
            answers = ['TRUE', 'A', 'YES']
            reading.append({
                'title': f'Generated topic {index}', 'text': text,
                'explanations': [f'Evidence <{index}>'] * (14 if index == 2 else 13),
                'identify': [[f'Identify {index}-{n}', answers[index]] for n in range(6 if index == 2 else 5)],
                'complete': [[f'Complete {index}-{n} ___', 'the'] for n in range(4)],
                'choice': [[f'Choose {index}-{n}', 'B', list('wxyz')] for n in range(4)],
            })
        return {'speaking': [[f'Topic {i}', f'Question <b>{i}</b>?'] for i in range(4)], 'reading': reading}

    @patch('services.ielts_tests.Thread')
    @patch.object(learning, 'ask_ai')
    def test_ielts_generation_is_manual_only(self, ai, thread):
        def complete_job():
            kwargs = thread.call_args.kwargs
            kwargs['target'](*kwargs['args'])
            db.session.expire_all()

        def request(mode, test_id=0):
            return self.post('ielts-test', mode=mode, test_id=test_id).get_json()

        self.assertEqual(self.client.post('/learn/english/ielts-test').status_code, 400)
        self.assertEqual(self.post('ielts-test', mode='daily', test_id=0).status_code, 400)
        self.assertEqual(request('poll')['status'], 'failed')
        thread.assert_not_called()
        self.assertEqual(request('manual')['status'], 'pending')
        self.assertEqual(request('manual')['status'], 'pending')
        self.assertEqual(request('poll')['status'], 'pending')
        self.assertEqual(thread.call_count, 1)
        ai.return_value = self.generated_content()
        complete_job()
        first = IeltsTest.query.one()
        first_id = first.id
        result = request('poll')
        self.assertEqual(result['status'], 'ready')
        self.assertIn('Generated topic 0', result['html'])
        self.assertIn('Question &lt;b&gt;0&lt;/b&gt;?', result['html'])
        self.assertNotIn('Correct answer: the', result['html'])
        self.assertEqual(request('manual', first_id)['status'], 'pending')
        for passage in ai.return_value['reading']:
            passage['title'] += ' (new)'
        ai.return_value['reading'][0]['identify'][0][1] = 'FALSE'
        complete_job()
        self.assertEqual(request('poll', first_id)['status'], 'ready')
        second = ielts_tests.latest(1)
        self.assertNotEqual(first_id, second.id)
        for test_id, score in [(first_id, 1), (second.id, 0)]:
            page = self.post('ielts-reading', test_id=test_id, q1='TRUE').get_data(as_text=True)
            self.assertIn(f'Reading score: {score}/40', page)
        practice = self.post('ielts-reading', test_id=first_id, passage=2, q14='A').get_data(as_text=True)
        self.assertIn('Evidence &lt;1&gt;', practice)
        self.assertIn('Reading score: 1/13', practice)
        self.assertEqual(request('restore', first_id)['status'], 'ready')
        second.issue_date = datetime(2020, 1, 1).date()
        db.session.commit()
        page = self.client.get('/learn/english/ielts-speaking').get_data(as_text=True)
        self.assertIn('Generate New Test', page)
        self.assertIn('Generated topic 0 (new)', page)
        self.assertEqual(thread.call_count, 2)
        ai.return_value = None
        prompt = f'test-{first_id}-0'
        self.assertEqual(self.post('ielts-speaking', prompt=prompt, answer='Example').status_code, 302)
        self.assertEqual(ai.call_args.args[1]['prompt'], 'Question <b>0</b>?')
        self.sign_in(2)
        self.assertEqual(self.post('ielts-test', mode='restore', test_id=first_id).status_code, 404)
        self.assertEqual(self.post('ielts-reading', test_id=first_id, q1='TRUE').status_code, 404)
        self.assertEqual(self.post('ielts-speaking', prompt=prompt, answer='Example').status_code, 404)

    @patch('services.ielts_tests.Thread')
    @patch.object(learning, 'ask_ai')
    def test_invalid_ai_test_keeps_previous_test_and_allows_retry(self, ai, thread):
        ai.return_value = self.generated_content()
        ai.return_value['reading'][0]['choice'][0][1] = 'Z'
        self.post('ielts-test', mode='manual', test_id=0)
        kwargs = thread.call_args.kwargs
        kwargs['target'](*kwargs['args'])
        db.session.expire_all()
        self.assertEqual(self.post('ielts-test', mode='poll', test_id=0).get_json()['status'], 'failed')
        self.assertIsNone(ielts_tests.latest(1))
        self.assertEqual(self.post('ielts-test', mode='manual', test_id=0).get_json()['status'], 'pending')
        self.assertEqual(thread.call_count, 2)

    def test_mobile_reading_practice_only(self):
        self.client.application.config['JWT_SECRET_KEY'] = 'test-only-key' * 4
        auth = {'Authorization': 'Bearer ' + generate_access_token(1)}
        legacy = '/api/ielts/reading'
        page = self.client.get(legacy + '?passage=2', headers=auth).get_json()
        self.assertEqual(page['time_limit_seconds'], 1200)
        self.assertEqual([p['number'] for p in page['passages']], [2])
        self.assertNotIn('correct_answer', page['passages'][0]['tasks'][0]['items'][0])
        review = self.client.post(legacy + '/check', headers=auth, json={
            'passage': 2, 'test_id': 0, 'answers': {'q14': 'G'}}).get_json()
        self.assertEqual((review['score'], review['total_questions']), (1, 13))
        self.assertTrue(review['passages'][0]['tasks'][0]['items'][0]['explanation'])
        self.assertEqual(self.client.get(legacy + '?mode=exam', headers=auth).status_code, 400)
        base = '/api/english/ielts/reading/practice/'
        self.assertEqual(self.client.get(base + '1').status_code, 401)
        for path in ('0', '4', '1?mode=exam'):
            self.assertEqual(self.client.get(base + path, headers=auth).status_code, 400)
        for number, total in [(1, 13), (2, 13), (3, 14)]:
            page = self.client.get(base + str(number), headers=auth).get_json()
            self.assertEqual((page['mode'], page['duration_seconds'], page['total']), ('practice', 1200, total))
            for group in page['groups']:
                for item in group['questions']:
                    self.assertFalse({'key', 'correct', 'explanation'} & item.keys())
        path = base + '2'
        data = {'test_id': 0, 'answers': {'q14': 'G'}}
        review = self.client.post(path, headers=auth, json=data).get_json()
        self.assertEqual(review['score'], 1)
        self.assertIn('explanation', review['groups'][0]['questions'][0])
        for invalid in ({'mode': 'exam'}, {'answers': {'q1': 'TRUE'}}, {'answers': {'q14': 1}}):
            self.assertEqual(self.client.post(path, headers=auth, json={**data, **invalid}).status_code, 400)
        test = IeltsTest(user_id=1, previous_id=0, issue_date=datetime.now().date(),
                         content=ielts_tests.validate_test(self.generated_content()))
        db.session.add(test)
        db.session.commit()
        self.assertEqual(self.client.get(path, headers=auth).get_json()['test_id'], test.id)
        self.assertEqual(self.client.post(path, headers=auth, json=data).get_json()['score'], 1)
        data['test_id'] = test.id
        self.assertEqual(self.client.post(path, headers=auth, json=data).get_json()['score'], 0)
        other = {'Authorization': 'Bearer ' + generate_access_token(2)}
        self.assertEqual(self.client.post(path, headers=other, json=data).status_code, 404)

    def test_reading_practice_only_grades_selected_passage(self):
        self.assertEqual(self.post('ielts-reading', passage=4).status_code, 400)
        for passage, total in [(1, 13), (2, 13), (3, 14)]:
            review = self.post('ielts-reading', passage=passage, q1='TRUE', q14='G', q27='NO').get_data(as_text=True)
            self.assertIn(f'Reading score: 1/{total}', review)
            self.assertEqual(review.count('<section id="passage-'), 1)
            self.assertIn(f'id="passage-{passage}"', review)
            self.assertEqual(review.count('<strong>Explanation:</strong>'), total)
        self.client.set_cookie('language', 'zh-CN')
        page = self.client.get('/learn/english/ielts-speaking').get_data(as_text=True)
        self.assertIn('练习 · 第 3 篇 · 20 分钟', page)
        self.assertIn('考试 · 3 篇文章 · 40 道题 · 60 分钟', page)

    def test_academic_reading_test_and_review(self):
        path = '/learn/english/ielts-reading'
        self.assertEqual(self.client.post(path).status_code, 400)
        self.assertEqual(self.client.get(path).status_code, 405)
        hub = self.client.get('/learn/english/ielts-speaking').get_data(as_text=True)
        self.assertNotIn(f'href="{path}"', hub)
        self.assertIn('id="ielts-public-space-discussion"', hub.split('id="ielts-part-2"')[1].split('id="ielts-part-3"')[0])
        page = hub.split('id="ielts-part-3"')[1]
        self.assertIn('Start reading test', page)
        self.assertEqual(page.count('<section id="passage-'), 3)
        for number in range(1, 41):
            self.assertEqual(page.count(f'name="q{number}"'), 1)
        self.assertNotIn('Correct answer: cables', page)
        answers = ('TRUE FALSE NOT_GIVEN TRUE FALSE NOT_GIVEN cables stages gutters recess benches cotton rainfall '
                   'G D B C E F C B D A pole height bubbles NO YES NOT_GIVEN YES NO NOT_GIVEN NO B D A C B A D')
        data = {f'q{i}': value.replace('_', ' ') for i, value in enumerate(answers.split(), 1)}
        review = self.post('ielts-reading', **data).get_data(as_text=True)
        self.assertIn('Reading score: 40/40', review)
        self.assertNotIn('<html', review)
        self.assertIn('id="reading-retake"', review)
        self.client.set_cookie('language', 'zh-CN')
        review = self.post('ielts-reading', q1='TRUE', q7=' CABLES ', q8='<b>test</b>').get_data(as_text=True)
        self.assertIn('阅读得分：2/40', review)
        self.assertIn('正确答案：stages', review)
        self.assertIn('&lt;b&gt;test&lt;/b&gt;', review)
        self.assertIn('每空只填一个单词', review)

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_ielts_speaking_saves_answer_and_retries_private_feedback(self, ai):
        path = '/learn/english/ielts-speaking'
        prompt_id = 'public-space-interview'
        home = self.client.get('/learn/english').get_data(as_text=True)
        self.assertIn(path, home)
        overview = self.client.get(path).get_data(as_text=True)
        for part, title in enumerate(('Interview', 'Discussion', 'Reading'), 1):
            self.assertIn(f'id="ielts-part-{part}"', overview)
            self.assertIn(f'Part {part} · {title}', overview)
        self.assertEqual(overview.count('name="answer"'), 4)
        self.assertNotIn('public-space-cue-card', overview)
        self.assertIn('/learn/english/ielts-reading', overview)
        self.assertEqual(self.post('ielts-speaking', prompt='public-space-cue-card', answer='Test').status_code, 404)
        page = self.client.get(f'{path}?prompt={prompt_id}').get_data(as_text=True)
        self.assertIn('What public place near your home do you visit most often', page)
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
        self.assertIn('<span>雅思</span>', page)
        self.assertIn('· 阅读', page)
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
        self.assertIn('日常课程、雅思口语与阅读练习、词汇积累，一站式学习。', zh_page)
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

        # Clicking "Check for a new lesson" immediately generates the next lesson on demand.
        self.assertEqual(self.post('prepare').status_code, 302)
        self.assertEqual(learning.Lesson.query.count(), 2)
        next_lesson = learning.Lesson.query.order_by(learning.Lesson.position.desc()).first()
        self.assertEqual(next_lesson.position, 1)
        self.assertIsNone(next_lesson.completed_date)
        # Calling prepare again while a lesson is active does not create a duplicate.
        self.assertEqual(self.post('prepare').status_code, 302)
        self.assertEqual(learning.Lesson.query.count(), 2)

        # Completing an on-demand lesson today does not delay tomorrow's scheduled lesson.
        self.post('answer', lesson_id=str(next_lesson.id), answer='Excuse me, where is the bus stop?')
        self.post('finish', lesson_id=str(next_lesson.id))
        learner = db.session.get(learning.Enrollment, 1)
        from datetime import timedelta
        tomorrow = learning.local_now(learner) + timedelta(days=1)
        tomorrow_utc = tomorrow.replace(hour=learner.hour, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        self.assertTrue(learning.prepare(learner, tomorrow_utc))
        self.assertEqual(learning.Lesson.query.count(), 3)

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_vocabulary_phonetic_and_sentence_judgment(self, ai):
        db.session.add(learning.Enrollment(user_id=1, level='intermediate', zone='UTC', hour=3))
        db.session.commit()
        self.post('vocabulary/next')
        word = learning.VocabularyWord.query.one()
        vocab_html = self.client.get('/learn/english?tab=vocabulary').get_data(as_text=True)
        self.assertIn('/kənˈviː.ni.ənt/', vocab_html)
        self.assertIn('Make your own sentence', vocab_html)

        # Validation
        self.assertEqual(self.post('vocabulary/sentence', word_id=word.id, sentence='  ').status_code, 400)

        # Save sentence when AI is unavailable, then retry feedback
        resp = self.post('vocabulary/sentence', word_id=word.id, sentence='<script>This bus is convenient.</script>')
        self.assertEqual(resp.location, '/learn/english?tab=vocabulary#vocabulary-sentence-practice')
        attempt = learning.VocabularySentenceAttempt.query.one()
        self.assertIsNone(attempt.feedback)
        page = self.client.get(resp.location).get_data(as_text=True)
        self.assertIn('&lt;script&gt;This bus is convenient.&lt;/script&gt;', page)
        self.assertIn('Feedback is unavailable. Your answer is saved.', page)

        # Ownership check
        self.sign_in(2)
        self.assertEqual(self.post('vocabulary/sentence', word_id=word.id, sentence='Test.').status_code, 404)
        self.assertEqual(self.post('vocabulary/sentence/feedback', attempt_id=attempt.id).status_code, 404)
        self.sign_in(1)

        ai.return_value = {
            'verdict': 'needs_work',
            'explanation': 'Good meaning, but check the article.',
            'suggestion': 'The bus stop is very convenient for work.',
        }
        self.assertEqual(self.post('vocabulary/sentence/feedback', attempt_id=attempt.id).status_code, 302)
        page = self.client.get('/learn/english?tab=vocabulary').get_data(as_text=True)
        self.assertIn('Needs improvement', page)
        self.assertIn('Good meaning, but check the article.', page)
        self.assertIn('The bus stop is very convenient for work.', page)

        self.client.set_cookie('language', 'zh-CN')
        zh_page = self.client.get('/learn/english?tab=vocabulary').get_data(as_text=True)
        self.assertIn('用这个单词造句', zh_page)
        self.assertIn('需要改进', zh_page)
        self.assertIn('修改建议', zh_page)

        # Advancing to a new word ignores stale sentence submissions for the old word.
        ai.return_value = None
        self.post('vocabulary/next', word_id=word.id)
        count_before = learning.VocabularySentenceAttempt.query.count()
        stale_resp = self.post('vocabulary/sentence', word_id=word.id, sentence='Stale sentence.')
        self.assertEqual(stale_resp.location, '/learn/english?tab=vocabulary#ielts-vocabulary')
        self.assertEqual(learning.VocabularySentenceAttempt.query.count(), count_before)
