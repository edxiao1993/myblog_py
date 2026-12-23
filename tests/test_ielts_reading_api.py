from datetime import date
import unittest
from unittest.mock import patch

from flask import Flask

from database import db
from models.english_learning import IeltsTest
from models.user import User
from routes import register_blueprints
from services import ielts_tests
from services.ielts_reading import PASSAGES
from utils.i18n import init_i18n
from utils.jwt import generate_access_token


class IeltsReadingApiTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config.update(
            TESTING=True,
            SECRET_KEY='test-secret',
            JWT_SECRET_KEY='test-jwt-secret',
            SQLALCHEMY_DATABASE_URI='sqlite://',
        )
        init_i18n(app)
        db.init_app(app)
        register_blueprints(app)
        self.context = app.app_context()
        self.context.push()
        self.addCleanup(self.context.pop)
        db.create_all()

        self.user1 = User(username='alice', email='alice@example.test', password_hash='hash')
        self.user2 = User(username='bob', email='bob@example.test', password_hash='hash')
        db.session.add_all([self.user1, self.user2])
        db.session.commit()

        self.client = app.test_client()
        self.token1 = generate_access_token(self.user1.id)
        self.token2 = generate_access_token(self.user2.id)

    def _headers(self, token):
        return {'Authorization': f'Bearer {token}'}

    def _create_generated_test(self, user_id, title='Custom Generated Passage'):
        custom_passages = [
            (title, PASSAGES[0][1], PASSAGES[0][2]),
            PASSAGES[1],
            PASSAGES[2],
        ]
        test = IeltsTest(
            user_id=user_id,
            previous_id=0,
            issue_date=date(2026, 12, 17),
            content={'speaking': [], 'passages': custom_passages},
        )
        db.session.add(test)
        db.session.commit()
        return test

    def test_requires_jwt_auth(self):
        self.assertEqual(self.client.get('/api/ielts/reading').status_code, 401)
        self.assertEqual(self.client.post('/api/ielts/reading/check', json={'answers': {}}).status_code, 401)
        self.assertEqual(self.client.post('/api/ielts/reading/generate', json={'test_id': 0}).status_code, 401)

    def test_get_default_reading_test_hides_answer_keys(self):
        resp = self.client.get('/api/ielts/reading', headers=self._headers(self.token1))
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()

        self.assertEqual(data['test_id'], 0)
        self.assertEqual(data['mode'], 'practice')
        self.assertEqual(data['time_limit_seconds'], 1200)
        self.assertEqual(data['total_questions'], 13)
        self.assertNotIn('score', data)
        self.assertEqual(len(data['passages']), 1)
        self.assertEqual(data['passages'][0]['number'], 1)

        first_item = data['passages'][0]['tasks'][0]['items'][0]
        self.assertEqual(first_item['name'], 'q1')
        self.assertEqual(first_item['input_type'], 'choice')
        self.assertEqual(first_item['choices'][0], {'value': 'TRUE', 'label': 'TRUE'})
        self.assertNotIn('key', first_item)
        self.assertNotIn('correct_answer', first_item)

        word_item = data['passages'][0]['tasks'][1]['items'][0]
        self.assertEqual(word_item['name'], 'q7')
        self.assertEqual(word_item['input_type'], 'text')
        self.assertEqual(word_item['choices'], [])

    def test_get_respects_latest_test_id_and_ownership(self):
        generated = self._create_generated_test(self.user1.id, 'User1 Passage')

        latest = self.client.get('/api/ielts/reading', headers=self._headers(self.token1)).get_json()
        self.assertEqual(latest['test_id'], generated.id)
        self.assertEqual(latest['passages'][0]['title'], 'User1 Passage')

        default_again = self.client.get('/api/ielts/reading?test_id=0', headers=self._headers(self.token1)).get_json()
        self.assertEqual(default_again['test_id'], 0)
        self.assertEqual(default_again['passages'][0]['title'], PASSAGES[0][0])

        forbidden = self.client.get(f'/api/ielts/reading?test_id={generated.id}', headers=self._headers(self.token2))
        self.assertEqual(forbidden.status_code, 404)

        self.assertEqual(self.client.get('/api/ielts/reading?test_id=abc', headers=self._headers(self.token1)).status_code, 400)
        self.assertEqual(self.client.get('/api/ielts/reading?test_id=-1', headers=self._headers(self.token1)).status_code, 400)

    def test_check_answers_grades_and_validates(self):
        resp = self.client.post(
            '/api/ielts/reading/check',
            headers=self._headers(self.token1),
            json={
                'test_id': 0,
                'answers': {
                    'q1': 'true',       # case-insensitive match -> TRUE
                    'q2': 'TRUE',       # wrong (key is FALSE)
                    'q7': '  CABLES ',  # trimmed case-insensitive match -> cables
                    'q8': None,         # treated as unanswered
                },
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data['test_id'], 0)
        self.assertEqual(data['mode'], 'practice')
        self.assertEqual(data['score'], 2)
        self.assertEqual(data['total_questions'], 13)

        items = {
            item['name']: item
            for passage in data['passages']
            for task in passage['tasks']
            for item in task['items']
        }
        self.assertTrue(items['q1']['correct'])
        self.assertEqual(items['q1']['correct_answer'], 'TRUE')
        self.assertTrue(items['q1']['explanation'])
        self.assertFalse(items['q2']['correct'])
        self.assertEqual(items['q2']['answer'], 'TRUE')
        self.assertEqual(items['q2']['correct_answer'], 'FALSE')
        self.assertTrue(items['q7']['correct'])
        self.assertEqual(items['q7']['answer'], 'CABLES')
        self.assertFalse(items['q8']['correct'])
        self.assertEqual(items['q8']['answer'], '')

        # Validation errors
        self.assertEqual(
            self.client.post('/api/ielts/reading/check', headers=self._headers(self.token1), json={'answers': []}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post('/api/ielts/reading/check', headers=self._headers(self.token1), json={'answers': {'q1': 123}}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post('/api/ielts/reading/check', headers=self._headers(self.token1), json={'test_id': True, 'answers': {}}).status_code,
            400,
        )

        # Ownership check
        other_test = self._create_generated_test(self.user2.id, 'Bob Passage')
        self.assertEqual(
            self.client.post(
                '/api/ielts/reading/check',
                headers=self._headers(self.token1),
                json={'test_id': other_test.id, 'answers': {}},
            ).status_code,
            404,
        )

    def test_generate_and_poll_endpoints(self):
        with patch.object(ielts_tests, 'request_test', return_value=('pending', None)) as mocked:
            resp = self.client.post(
                '/api/ielts/reading/generate',
                headers=self._headers(self.token1),
                json={'test_id': 0, 'mode': 'manual'},
            )
            self.assertEqual(resp.status_code, 202)
            self.assertEqual(resp.get_json(), {'status': 'pending'})
            mocked.assert_called_once_with(self.user1.id, 0, 'manual')

        generated = self._create_generated_test(self.user1.id, 'Ready Passage')
        with patch.object(ielts_tests, 'request_test', return_value=('ready', generated)):
            resp = self.client.post(
                '/api/ielts/reading/generate',
                headers=self._headers(self.token1),
                json={'test_id': 0, 'mode': 'poll'},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertEqual(data['status'], 'ready')
            self.assertEqual(data['test_id'], generated.id)
            self.assertEqual(data['passages'][0]['title'], 'Ready Passage')

        with patch.object(ielts_tests, 'request_test', return_value=('failed', None)):
            resp = self.client.post(
                '/api/ielts/reading/generate',
                headers=self._headers(self.token1),
                json={'test_id': 0, 'mode': 'poll'},
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get_json(), {'status': 'failed'})

        self.assertEqual(
            self.client.post(
                '/api/ielts/reading/generate',
                headers=self._headers(self.token1),
                json={'test_id': 0, 'mode': 'invalid'},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                '/api/ielts/reading/generate',
                headers=self._headers(self.token1),
                json={'test_id': True},
            ).status_code,
            400,
        )
