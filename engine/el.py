"""ElevenLabs + clip library helpers for the Railway ad generator (port of ~/nl/el.py).
Keys come from /data/keys.json (pushed from the API Keys file, never typed into code)."""
import os, json, uuid, subprocess, urllib.request

DATA = os.environ.get('ADGEN_DATA', '/data')
ROOT = os.environ.get('ADGEN_LIB', DATA + '/lib')


def _key(name):
    try:
        return json.load(open(DATA + '/keys.json')).get(name, '')
    except FileNotFoundError:
        return ''


KEY = _key('elevenlabs')


def load_lib():
    lib = json.load(open(ROOT + '/Studio/index/library.json'))
    for extra in ('/generated.json', '/cliplib.json'):
        g = DATA + extra
        if os.path.exists(g):
            lib.update(json.load(open(g)))
    return lib


LIB = load_lib()
_DUR = {}


def clip(pre):
    r = [r for k, r in LIB.items() if k.startswith(pre)][0]
    p = r['path'] if r['path'].startswith('/') else ROOT + '/' + r['path']
    d = float(r.get('dur') or 0)
    if not d:
        if p not in _DUR:
            _DUR[p] = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                           capture_output=True, text=True).stdout or 0)
        d = _DUR[p]
    return p, d


def get(u):
    r = urllib.request.Request('https://api.elevenlabs.io' + u, headers={'xi-api-key': KEY})
    return json.load(urllib.request.urlopen(r, timeout=30))


def post_json(u, body):
    r = urllib.request.Request('https://api.elevenlabs.io' + u, data=json.dumps(body).encode(),
                               headers={'xi-api-key': KEY, 'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(r, timeout=180))


def stt(path):
    b = '----x' + uuid.uuid4().hex
    data = open(path, 'rb').read()
    body = (f'--{b}\r\nContent-Disposition: form-data; name="model_id"\r\n\r\nscribe_v1\r\n--{b}\r\n'
            f'Content-Disposition: form-data; name="file"; filename="a.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n').encode() + data + f'\r\n--{b}--\r\n'.encode()
    r = urllib.request.Request('https://api.elevenlabs.io/v1/speech-to-text', data=body,
                               headers={'xi-api-key': KEY, 'Content-Type': 'multipart/form-data; boundary=' + b})
    return json.load(urllib.request.urlopen(r, timeout=180))
