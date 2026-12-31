"""Render validated IELTS dialogues in Piper's isolated Python environment."""
import argparse
import fcntl
import json
from pathlib import Path
import random
import subprocess
import sys
from tempfile import TemporaryDirectory

MODEL = 'en_GB-vctk-medium.onnx'
# VCTK speaker-info.txt labels, not the model's installation-specific numeric IDs.
# https://doi.org/10.7488/ds/2645
VOICES = {
    'F': {
        'English': ('p225', 'p228', 'p282'),
        'American': ('p299',),
        'Indian': ('p248',),
        'Irish': ('p295',),
    },
    'M': {
        'English': ('p226', 'p227'),
        'American': ('p334', 'p360'),
        'Indian': ('p376',),
        'Scottish': ('p255',),
    },
}


def select_speakers(speaker_map):
    """Choose an accent and then a matching voice once per role per recording."""
    selected = {}
    for role, accents in VOICES.items():
        groups = [[speaker_map[name] for name in names if name in speaker_map]
                  for names in accents.values()]
        available = [group for group in groups if group]
        if not available:
            raise ValueError(f'No curated VCTK voice for role {role}')
        selected[role] = random.choice(random.choice(available))
    return selected


def render(args, config):
    from imageio_ffmpeg import get_ffmpeg_exe
    from piper_tts import PiperVoice, SynthesisConfig

    speed = config['speed'] if args.speed is None else args.speed
    pause = config['pause'] if args.pause is None else args.pause
    if not 0.5 <= speed <= 2 or not 0 <= pause <= 10:
        raise ValueError('Invalid speed or pause')
    voice = PiperVoice.load(args.models / MODEL)
    rate = voice.config.sample_rate
    speakers = select_speakers(voice.config.speaker_id_map)
    settings = {role: SynthesisConfig(length_scale=1 / speed, speaker_id=number)
                for role, number in speakers.items()}
    with TemporaryDirectory(dir=args.output.parent) as folder:
        raw = Path(folder) / 'speech.pcm'
        with raw.open('wb') as stream:
            previous_line = False
            for line in sys.stdin.read().splitlines():
                if line.startswith('[PAUSE:'):
                    stream.write(b'\0\0' * round(rate * float(line[7:-1])))
                    previous_line = False
                    continue
                role, text = line.split(': ', 1)
                if previous_line:
                    stream.write(b'\0\0' * round(rate * pause))
                start = stream.tell()
                for chunk in voice.synthesize(text, syn_config=settings[role]):
                    stream.write(chunk.audio_int16_bytes)
                if stream.tell() == start:
                    raise ValueError('Empty spoken line')
                previous_line = True
        subprocess.run([get_ffmpeg_exe(), '-nostdin', '-v', 'error', '-f', 's16le',
                        '-ar', str(rate), '-ac', '1', '-i', str(raw), '-ac', str(config['channels']),
                        '-c:a', 'libmp3lame', '-b:a', config['bitrate'], str(args.output)],
                       check=True, timeout=120)
        return raw.stat().st_size / (2 * rate)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--models', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--speed', type=float)
    parser.add_argument('--pause', type=float)
    args = parser.parse_args()
    # Share the existing converter's cross-worker lock while using one model for both roles.
    with (args.models / 'config.json').open(encoding='utf-8') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        duration = render(args, json.load(lock))
    print(json.dumps({'success': True, 'duration': duration}))
