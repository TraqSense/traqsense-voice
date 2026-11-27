# TraqSense Voice, protocol v1. GPL-3.0-or-later, see LICENSE.
# One job: text in on stdin, 24 kHz mono 16 bit PCM out on stdout. No network, no files written,
# no phoneme, file or configuration operation.
#   traqsense-voice --protocol 1 --model <abs path> --voices <abs dir> --threads <n>
import argparse, json, os, re, sys, time

MAX_LINE = 4096
MAX_AUDIO_BYTES = 1440000
TEXT = re.compile(r"^[A-Za-z0-9 ,.:'?!-]{1,400}$")
WORD = re.compile(r"[A-Za-z0-9]")
VOICE = re.compile(r"^[a-z]{2}_[a-z]{2,24}$")
LANGS = ('en-us', 'en-gb')
ENGINE = '1.0.0'

# Take the real stdout for protocol bytes, then point fd 1 at stderr so that nothing a library
# prints (Python or native) can corrupt the framing.
wire = os.fdopen(os.dup(1), 'wb', buffering=0)
os.dup2(2, 1)
sys.stdout = sys.stderr
if os.name == 'nt':
    import ctypes, msvcrt
    kernel32 = ctypes.windll.kernel32
    # Libraries are found in the program folder and System32 only, never through PATH.
    kernel32.SetDefaultDllDirectories(0x00001000)
    # Native libraries that ask Windows for the standard output handle get stderr as well.
    kernel32.SetStdHandle(-11, ctypes.c_void_p(msvcrt.get_osfhandle(2)))
    msvcrt.setmode(wire.fileno(), os.O_BINARY)
    msvcrt.setmode(0, os.O_BINARY)
stdin = os.fdopen(0, 'rb', buffering=0)

parser = argparse.ArgumentParser()
parser.add_argument('--protocol', type=int, required=True)
parser.add_argument('--model', required=True)
parser.add_argument('--voices', required=True)
parser.add_argument('--threads', type=int, default=1)
args = parser.parse_args()
if args.protocol != 1 or not os.path.isabs(args.model) or not os.path.isabs(args.voices):
    sys.exit(2)

import numpy as np
import onnxruntime as rt
from kokoro_onnx import Kokoro

voices = {}
for name in sorted(os.listdir(args.voices)):
    stem, ext = os.path.splitext(name)
    if ext == '.npy' and VOICE.fullmatch(stem) and len(voices) < 8:
        voices[stem] = np.load(os.path.join(args.voices, name), allow_pickle=False).astype(np.float32)
if not voices:
    sys.exit(3)

options = rt.SessionOptions()
options.intra_op_num_threads = max(1, min(4, args.threads))
options.inter_op_num_threads = 1
session = rt.InferenceSession(args.model, sess_options=options, providers=['CPUExecutionProvider'])
first = os.path.join(args.voices, next(iter(voices)) + '.npy')
kokoro = Kokoro.from_session(session, first)
kokoro.create('Ready.', voice=next(iter(voices.values())), speed=1.2, lang='en-us')


def send(header, body=b''):
    data = memoryview((json.dumps(header, separators=(',', ':')) + '\n').encode('utf-8') + body)
    while len(data):
        data = data[wire.write(data):]


def read_line():
    # Bounded: a line longer than MAX_LINE is discarded as it arrives, never held.
    line = bytearray()
    over = False
    while True:
        byte = stdin.read(1)
        if not byte:
            return None, False
        if byte == b'\n':
            return bytes(line), over
        if len(line) < MAX_LINE:
            line += byte
        else:
            over = True


def speak(ask):
    text, voice, lang, speed = ask.get('text'), ask.get('voice'), ask.get('lang'), ask.get('speed')
    if not isinstance(text, str) or not TEXT.fullmatch(text) or not WORD.search(text):
        return {'ok': False, 'error': 'too_long' if isinstance(text, str) and len(text) > 400 else 'bad_request'}, b''
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 0.7 <= speed <= 1.6 or lang not in LANGS:
        return {'ok': False, 'error': 'bad_request'}, b''
    if not isinstance(voice, str) or voice not in voices:
        return {'ok': False, 'error': 'unknown_voice'}, b''
    started = time.perf_counter()
    samples, rate = kokoro.create(text, voice=voices[voice], speed=float(speed), lang=lang)
    made = round((time.perf_counter() - started) * 1000)
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype('<i2').tobytes()
    if rate != 24000 or not pcm:
        return {'ok': False, 'error': 'synth_failed'}, b''
    if len(pcm) > MAX_AUDIO_BYTES:
        return {'ok': False, 'error': 'too_long'}, b''
    return {'ok': True, 'rate': 24000, 'channels': 1, 'format': 's16le', 'bytes': len(pcm), 'madeMs': made}, pcm


send({'type': 'ready', 'protocol': 1, 'engine': ENGINE, 'voices': sorted(voices)})
while True:
    raw, over = read_line()
    if raw is None:
        break
    ident = None
    try:
        if over:
            send({'id': None, 'ok': False, 'error': 'too_long'})
            continue
        ask = json.loads(raw.decode('utf-8'))
        if not isinstance(ask, dict) or isinstance(ask.get('id'), bool) or not isinstance(ask.get('id'), int):
            send({'id': None, 'ok': False, 'error': 'bad_request'})
            continue
        ident = ask['id']
        if ask.get('op') == 'ping':
            send({'id': ident, 'ok': True})
        elif ask.get('op') == 'speak':
            header, body = speak(ask)
            send({'id': ident, **header}, body)
        else:
            send({'id': ident, 'ok': False, 'error': 'bad_request'})
    except Exception as error:
        print('request failed:', type(error).__name__, file=sys.stderr)
        send({'id': ident, 'ok': False, 'error': 'synth_failed' if ident is not None else 'bad_request'})
