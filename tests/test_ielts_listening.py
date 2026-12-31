import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask, g
from flask_login import LoginManager

from database import db
from models.english_learning import IeltsListeningTest
from models.user import User
from routes import register_blueprints
from services import english_learning as learning, ielts_listening, ielts_voices, piper_tts
from utils.i18n import init_i18n


class IeltsListeningTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.piper_home = (Path(self.tmpdir.name) / 'piper').resolve()
        self.audio_dir = (Path(self.tmpdir.name) / 'audio').resolve()
        (self.piper_home / 'venv' / 'bin').mkdir(parents=True)
        (self.piper_home / 'models').mkdir(parents=True)
        self.python_bin = self.piper_home / 'venv' / 'bin' / 'python'
        self.convert_py = Path(ielts_voices.__file__).resolve()
        self.python_bin.write_text('#!/bin/sh\n', encoding='utf-8')
        os.chmod(self.python_bin, 0o755)
        for name in ('config.json', ielts_voices.MODEL, ielts_voices.MODEL + '.json'):
            (self.piper_home / 'models' / name).touch()

        app = Flask(__name__, template_folder=str(Path('templates').resolve()))
        app.config.update(
            TESTING=True,
            SECRET_KEY='test',
            SQLALCHEMY_DATABASE_URI='sqlite://',
            PIPER_HOME=str(self.piper_home),
            IELTS_AUDIO_DIR=str(self.audio_dir),
        )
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
        g.pop('_login_user', None)
        with self.client.session_transaction() as session:
            session['_user_id'] = str(uid)
            session['_fresh'] = True

    def post(self, action, **data):
        return self.client.post('/learn/english/' + action, data={'csrf_token': self.csrf, **data})

    def test_curated_speakers_resolve_by_name_and_never_cross_roles(self):
        roles = {role: {name for names in groups.values() for name in names}
                 for role, groups in ielts_voices.VOICES.items()}
        self.assertTrue(roles['F'].isdisjoint(roles['M']))
        self.assertEqual([len(roles[r]) for r in ('F', 'M')], [6, 6])
        mapping = {'p225': 51, 'p226': 0, 'unknown': 1}
        self.assertEqual(ielts_voices.select_speakers(mapping), {'F': 51, 'M': 0})
        with self.assertRaises(ValueError):
            ielts_voices.select_speakers({'p225': 51, 'unknown': 1})
        (self.piper_home / 'models' / ielts_voices.MODEL).unlink()
        self.assertFalse(piper_tts.is_available())

    def test_piper_format_dialogue_and_limits(self):
        formatted = piper_tts.format_dialogue([
            {'speaker': 'F', 'text': 'Hello there.'},
            {'pause': 1.5},
            {'speaker': 'M', 'text': 'Hi Amy.'},
        ])
        self.assertEqual(formatted, 'F: Hello there.\n[PAUSE:1.5]\nM: Hi Amy.')

        with self.assertRaises(ValueError):
            piper_tts.format_dialogue([{'speaker': 'X', 'text': 'Invalid speaker'}])
        with self.assertRaises(ValueError):
            piper_tts.format_dialogue([{'speaker': 'F', 'text': 'a' * 401}])
        with self.assertRaises(ValueError):
            piper_tts.format_dialogue([{'pause': 11}])

    def test_piper_synthesize_success_and_failure_preserves_previous(self):
        script = [{'speaker': 'F', 'text': 'Welcome.'}, {'speaker': 'M', 'text': 'Thanks.'}]

        def fake_run(args, input, stdout, stderr, timeout, check):
            out_path = Path(args[args.index('--output') + 1])
            out_path.write_bytes(b'ID3-fake-mp3-bytes')
            self.assertEqual(args[0], str(self.python_bin))
            self.assertEqual(args[1:5], ['-I', str(self.convert_py), '--models', str(self.piper_home / 'models')])
            self.assertEqual(input.decode('utf-8'), 'F: Welcome.\nM: Thanks.')
            return subprocess.CompletedProcess(
                args, 0,
                stdout=json.dumps({'success': True, 'output': str(out_path), 'duration': 12.345, 'segments': 2}).encode(),
                stderr=b'',
            )

        with patch('services.piper_tts.subprocess.run', side_effect=fake_run):
            result = piper_tts.synthesize(script, media_key='lesson-1.mp3')
        self.assertEqual(result, ('lesson-1.mp3', 12.35))
        saved = self.audio_dir / 'lesson-1.mp3'
        self.assertEqual(saved.read_bytes(), b'ID3-fake-mp3-bytes')

        # Failure keeps the previous MP3 intact.
        fail_proc = subprocess.CompletedProcess([], 1, stdout=b'', stderr=b'synth error')
        with patch('services.piper_tts.subprocess.run', return_value=fail_proc):
            failed = piper_tts.synthesize(script, media_key='lesson-1.mp3')
        self.assertIsNone(failed)
        self.assertEqual(saved.read_bytes(), b'ID3-fake-mp3-bytes')

    def test_listening_hub_grading_transcript_and_audio_ownership(self):
        hub = self.client.get('/learn/english/ielts-speaking').get_data(as_text=True)
        self.assertIn('id="ielts-part-4"', hub)
        self.assertIn('Part 4 · Listening', hub)
        self.assertIn('Booking a weekend bicycle repair workshop', hub)
        self.assertIn('data-listening-transcript-toggle', hub)
        self.assertIn('id="listening-transcript"', hub)
        self.assertNotIn('Correct answer: courtyard', hub)

        # Audio returns 404 before MP3 is synthesized.
        self.assertEqual(self.client.get('/learn/english/ielts-listening/audio/0').status_code, 404)

        # Write default MP3 and verify audio/mpeg + no-store headers.
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        (self.audio_dir / ielts_listening.DEFAULT_MEDIA_KEY).write_bytes(b'ID3-default-mp3')
        audio_resp = self.client.get('/learn/english/ielts-listening/audio/0')
        self.assertEqual(audio_resp.status_code, 200)
        self.assertEqual(audio_resp.mimetype, 'audio/mpeg')
        self.assertIn('no-store', audio_resp.headers.get('Cache-Control', ''))
        audio_resp.close()

        # Submit answers and verify score, explanations, and revealed transcript.
        review = self.post(
            'ielts-listening',
            test_id='0',
            lq1='14',
            lq2='9:30',
            lq3=' COURTYARD ',
            lq4='15',
            lq5='gloves',
            lq6='8',
            lq7='B',
            lq8='A',
            lq9='C',
            lq10='B',
        ).get_data(as_text=True)
        self.assertIn('Listening score: 10/10', review)
        self.assertIn('id="listening-transcript"', review)
        self.assertIn('Northbridge Community Centre', review)

        # Chinese localization
        self.client.set_cookie('language', 'zh-CN')
        zh_review = self.post('ielts-listening', test_id='0', lq1='14').get_data(as_text=True)
        self.assertIn('听力得分：1/10', zh_review)
        self.assertIn('查看听力原文', zh_review)

    def test_listening_ai_generation_and_ownership(self):
        fake_ai_payload = {
            'title': 'Joining a local astronomy club',
            'part': 1,
            'script': [
                {'speaker': 'F', 'text': 'Welcome to the Hillside Astronomy Club.'},
                {'speaker': 'M', 'text': 'Thanks, I would like to join the Friday telescope night.'},
                {'speaker': 'F', 'text': 'Meetings begin at seven thirty in the observatory.'},
                {'pause': 1.0},
                {'speaker': 'M', 'text': 'How much is annual membership?'},
                {'speaker': 'F', 'text': 'It is twenty four pounds, including star charts.'},
                {'speaker': 'M', 'text': 'Great, I will bring a warm coat.'},
                {'speaker': 'F', 'text': 'See you on Friday evening at the observatory.'},
            ],
            'complete': [
                [f'Note {i}: ___', f'ans{i}'] for i in range(1, 7)
            ],
            'choice': [
                [f'Question {i}?', 'A', ['First', 'Second', 'Third']] for i in range(7, 11)
            ],
            'explanations': [f'Explanation {i}.' for i in range(1, 11)],
        }

        queued = []
        def fake_enqueue(fn, *args):
            queued.append((fn, args))
            return True

        def fake_synth(script, **kwargs):
            self.audio_dir.mkdir(parents=True, exist_ok=True)
            key = 'gen-listening-1.mp3'
            (self.audio_dir / key).write_bytes(b'ID3-gen-mp3')
            return key, 28.4

        with patch('services.piper_tts.enqueue_job', side_effect=fake_enqueue), \
             patch.object(learning, 'ask_ai', return_value=fake_ai_payload), \
             patch('services.piper_tts.synthesize', side_effect=fake_synth):
            r1 = self.post('ielts-listening/test', mode='manual', test_id='0').get_json()
            self.assertEqual(r1['status'], 'pending')
            self.assertEqual(len(queued), 1)
            fn, args = queued.pop()
            fn(*args)
            db.session.expire_all()
            r2 = self.post('ielts-listening/test', mode='poll', test_id='0').get_json()
            self.assertEqual(r2['status'], 'ready')
            self.assertIn('Joining a local astronomy club', r2['html'])

        generated = IeltsListeningTest.query.one()
        self.assertEqual(generated.media_key, 'gen-listening-1.mp3')
        self.assertAlmostEqual(generated.duration, 28.4)

        # Second user cannot access first user's listening audio or grade against it.
        self.sign_in(2)
        self.assertEqual(self.client.get(f'/learn/english/ielts-listening/audio/{generated.id}').status_code, 404)
        self.assertEqual(self.post('ielts-listening', test_id=str(generated.id), lq1='ans1').status_code, 404)

        # Generated test transcript uses neutral speaker labels (not Amy/Ryan).
        self.sign_in(1)
        gen_review = self.post('ielts-listening', test_id=str(generated.id), lq1='ans1').get_data(as_text=True)
        self.assertIn('Speaker A', gen_review)
        self.assertIn('Speaker B', gen_review)

        # If generated MP3 is missing and synthesis fails, polling returns failed without re-launching.
        (self.audio_dir / 'gen-listening-1.mp3').unlink()
        failed_jobs = []
        with patch('services.piper_tts.enqueue_job', side_effect=lambda fn, *a: failed_jobs.append((fn, a)) or True), \
             patch('services.piper_tts.synthesize', return_value=None):
            p1 = self.post('ielts-listening/test', mode='prepare_audio', test_id=str(generated.id)).get_json()
            self.assertEqual(p1['status'], 'pending')
            self.assertEqual(len(failed_jobs), 1)
            fn, args = failed_jobs.pop()
            fn(*args)
            p2 = self.post('ielts-listening/test', mode='poll_audio', test_id=str(generated.id)).get_json()
            self.assertEqual(p2['status'], 'failed')
            self.assertEqual(len(failed_jobs), 0)
