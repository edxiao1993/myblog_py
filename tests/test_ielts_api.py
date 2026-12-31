from datetime import date
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask

from database import db
from models.english_learning import IeltsAttempt, IeltsListeningTest, IeltsTest
from models.user import User
from routes import register_blueprints
from services import english_learning as learning, ielts_listening
from services.ielts_reading import PASSAGES
from utils.i18n import init_i18n
from utils.jwt import generate_access_token


class IeltsAllPartsApiTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.piper_home = (Path(self.tmpdir.name) / 'piper').resolve()
        self.audio_dir = (Path(self.tmpdir.name) / 'audio').resolve()
        (self.piper_home / 'venv' / 'bin').mkdir(parents=True)
        (self.piper_home / 'models').mkdir(parents=True)
        py_bin = self.piper_home / 'venv' / 'bin' / 'python'
        py_bin.write_text('#!/bin/sh\n', encoding='utf-8')
        os.chmod(py_bin, 0o755)
        for name in ('config.json', 'en_GB-vctk-medium.onnx', 'en_GB-vctk-medium.onnx.json'):
            (self.piper_home / 'models' / name).touch()

        app = Flask(__name__)
        app.config.update(
            TESTING=True,
            SECRET_KEY='test-secret',
            JWT_SECRET_KEY='test-jwt-secret',
            SQLALCHEMY_DATABASE_URI='sqlite://',
            PIPER_HOME=str(self.piper_home),
            IELTS_AUDIO_DIR=str(self.audio_dir),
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

    def test_auth_required_on_all_new_ielts_endpoints(self):
        for method, path in [
            ('GET', '/api/ielts/parts'),
            ('GET', '/api/ielts/speaking'),
            ('POST', '/api/ielts/speaking/answer'),
            ('POST', '/api/ielts/speaking/feedback'),
            ('GET', '/api/ielts/listening'),
            ('GET', '/api/ielts/listening/audio/0'),
            ('POST', '/api/ielts/listening/check'),
            ('POST', '/api/ielts/listening/generate'),
        ]:
            resp = self.client.open(path, method=method, json={})
            self.assertEqual(resp.status_code, 401, f'{method} {path} should require JWT')

    def test_parts_overview_lists_all_four_parts(self):
        resp = self.client.get('/api/ielts/parts', headers=self._headers(self.token1))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('no-store', resp.headers.get('Cache-Control', ''))
        data = resp.get_json()
        self.assertEqual([p['part'] for p in data['parts']], [1, 2, 3, 4])
        self.assertEqual([p['key'] for p in data['parts']], ['interview', 'discussion', 'reading', 'listening'])
        self.assertEqual(data['parts'][3]['total_questions'], 10)
        self.assertFalse(data['parts'][3]['audio_ready'])

    @patch.object(learning, 'ask_ai', return_value=None)
    def test_speaking_parts_1_and_2_answer_and_retry_feedback(self, ai):
        resp = self.client.get('/api/ielts/speaking', headers=self._headers(self.token1))
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(len(data['parts']), 2)
        self.assertEqual(data['parts'][0]['key'], 'interview')
        self.assertEqual(data['parts'][1]['key'], 'discussion')

        part1_only = self.client.get('/api/ielts/speaking?part=1', headers=self._headers(self.token1)).get_json()
        self.assertEqual(len(part1_only['parts']), 1)
        self.assertEqual(part1_only['parts'][0]['part'], 1)
        self.assertEqual(self.client.get('/api/ielts/speaking?part=3', headers=self._headers(self.token1)).status_code, 400)

        # Submit answer with AI unavailable
        submit = self.client.post(
            '/api/ielts/speaking/answer',
            headers=self._headers(self.token1),
            json={'prompt_key': 'public-space-interview', 'answer': 'I visit the city park every morning.'},
        )
        self.assertEqual(submit.status_code, 200)
        attempt_id = submit.get_json()['attempt']['id']
        self.assertIsNone(submit.get_json()['attempt']['feedback'])

        # Another user cannot retry feedback for user1's attempt
        self.assertEqual(
            self.client.post(
                '/api/ielts/speaking/feedback',
                headers=self._headers(self.token2),
                json={'attempt_id': attempt_id},
            ).status_code,
            404,
        )

        # Oversized attempt_id returns 400 cleanly (no OverflowError)
        self.assertEqual(
            self.client.post(
                '/api/ielts/speaking/feedback',
                headers=self._headers(self.token1),
                json={'attempt_id': 2 ** 63},
            ).status_code,
            400,
        )

        # Retry feedback as user1 with AI available
        ai.return_value = {
            'relevance': 'Directly answers the question.',
            'coherence': 'Clear sequence.',
            'vocabulary': 'Natural everyday words.',
            'grammar': 'Accurate present simple.',
            'sample': 'I often walk through the riverside park near my home.',
        }
        retry = self.client.post(
            '/api/ielts/speaking/feedback',
            headers=self._headers(self.token1),
            json={'attempt_id': attempt_id},
        )
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.get_json()['attempt']['feedback']['relevance'], 'Directly answers the question.')

        # Ownership check on generated speaking prompt
        other_test = IeltsTest(
            user_id=self.user2.id,
            previous_id=0,
            issue_date=date(2026, 12, 25),
            content={'speaking': [('Topic', 'Question?')], 'passages': PASSAGES},
        )
        db.session.add(other_test)
        db.session.commit()
        self.assertEqual(
            self.client.post(
                '/api/ielts/speaking/answer',
                headers=self._headers(self.token1),
                json={'prompt_key': f'test-{other_test.id}-0', 'answer': 'Hello'},
            ).status_code,
            404,
        )

    def test_listening_get_audio_check_and_generate(self):
        # Ungraded GET hides keys and transcript
        get_resp = self.client.get('/api/ielts/listening', headers=self._headers(self.token1))
        self.assertEqual(get_resp.status_code, 200)
        data = get_resp.get_json()
        self.assertEqual(data['test_id'], 0)
        self.assertEqual(data['total_questions'], 10)
        self.assertFalse(data['audio_ready'])
        self.assertIsNone(data['audio_url'])
        self.assertTrue(len(data['transcript']) > 0)
        self.assertNotIn('score', data)
        first_item = data['tasks'][0]['items'][0]
        self.assertEqual(first_item['name'], 'lq1')
        self.assertEqual(first_item['input_type'], 'text')
        self.assertNotIn('correct_answer', first_item)

        # Audio 404 before synthesized (with no-store), 200 audio/mpeg after
        missing_audio = self.client.get('/api/ielts/listening/audio/0', headers=self._headers(self.token1))
        self.assertEqual(missing_audio.status_code, 404)
        self.assertIn('no-store', missing_audio.headers.get('Cache-Control', ''))
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        (self.audio_dir / ielts_listening.DEFAULT_MEDIA_KEY).write_bytes(b'ID3-api-mp3')
        audio = self.client.get('/api/ielts/listening/audio/0', headers=self._headers(self.token1))
        self.assertEqual(audio.status_code, 200)
        self.assertEqual(audio.mimetype, 'audio/mpeg')
        audio.close()

        # Check answers reveals score, explanations, and transcript
        check = self.client.post(
            '/api/ielts/listening/check',
            headers=self._headers(self.token1),
            json={'test_id': 0, 'answers': {'lq1': '14', 'lq3': 'courtyard', 'lq7': 'B'}},
        )
        self.assertEqual(check.status_code, 200)
        cdata = check.get_json()
        self.assertEqual(cdata['score'], 3)
        self.assertTrue(cdata['audio_ready'])
        self.assertEqual(cdata['audio_url'], '/api/ielts/listening/audio/0')
        self.assertTrue(len(cdata['transcript']) > 0)
        self.assertEqual(cdata['transcript'][0]['speaker'], 'Amy')

        # Ownership check on another user's generated listening test
        other_listening = IeltsListeningTest(
            user_id=self.user2.id,
            previous_id=0,
            issue_date=date(2026, 12, 25),
            content=ielts_listening.DEFAULT_LISTENING,
            media_key='bob-listening.mp3',
            duration=30.0,
        )
        db.session.add(other_listening)
        db.session.commit()
        (self.audio_dir / 'bob-listening.mp3').write_bytes(b'ID3-bob')
        self.assertEqual(
            self.client.get(f'/api/ielts/listening?test_id={other_listening.id}', headers=self._headers(self.token1)).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f'/api/ielts/listening/audio/{other_listening.id}', headers=self._headers(self.token1)).status_code,
            404,
        )

        # Generate endpoint pending/ready handling
        with patch.object(ielts_listening, 'request_test', return_value=('pending', None)):
            g1 = self.client.post(
                '/api/ielts/listening/generate',
                headers=self._headers(self.token1),
                json={'test_id': 0, 'mode': 'manual'},
            )
            self.assertEqual(g1.status_code, 202)
            self.assertEqual(g1.get_json(), {'status': 'pending'})
