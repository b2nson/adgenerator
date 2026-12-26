"""Mist-montage builder on Kie (11-11 Benson: "do not continue using higgsfield for the other actual builds").

Frames: nano-banana-pro image edit (refs = the Celani product photo + the avatar's frame 01).
Clips:  kling-3.0/video image-to-video (std, no sound), the frame as the first frame.
Every frame/clip is saved in HOOKGEN under a 40-hex name, so it is public at /pub/h/<name> (Kie fetches it from there)
and readable for the admin at /admin/read/hookgen/<name>. Jobs: DATA/montage.json.
Mounted by server.py:  import montage; montage.init(need, DATA, HOOKGEN); app.include_router(montage.router)
"""
import os, json, time, uuid, threading, subprocess, urllib.request
from fastapi import APIRouter, Request, HTTPException
import drama_api, hmac

router = APIRouter()
_c = {}
LOCK = threading.Lock()
PRODUCT = 'src_1b7c8b369da7.jpg'          # cast photo "Celani Odor Gun" (public at /pub/cast/<file>)


def init(need, data, hookgen):
    _c.update(need=need, data=data, hook=hookgen, db=data + '/montage.json')
    os.makedirs(hookgen, exist_ok=True)


def _load():
    try:
        return json.load(open(_c['db']))
    except Exception:
        return {}


def _set(tid, **kw):
    with LOCK:
        d = _load(); d.setdefault(tid, {}).update(kw)
        json.dump(d, open(_c['db'] + '.tmp', 'w')); os.replace(_c['db'] + '.tmp', _c['db'])


def _auth(req):
    k = os.environ.get('INGEST_KEY', '')
    if k and hmac.compare_digest(req.headers.get('x-key', ''), k):
        return
    _c['need'](req)


def _root(req):
    return str(req.base_url).rstrip('/').replace('http://', 'https://')


def _save(url, ext):
    name = uuid.uuid4().hex + uuid.uuid4().hex[:8]
    raw = f"{_c['hook']}/{name}.src"
    urllib.request.urlretrieve(url, raw)
    out = f"{_c['hook']}/{name}.{ext}"
    if ext == 'jpg':
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-q:v', '2', out], check=True); os.remove(raw)
    else:
        os.replace(raw, out)
    return f'{name}.{ext}'


def _run(tid, kind, model, inp, ext):
    try:
        _set(tid, state='generating')
        url, usd = drama_api._task(model, inp, f'montage {kind} {tid}', 1800)
        _set(tid, state='done', file=_save(url, ext), usd=round(usd, 4), src=url)
    except Exception as e:
        _set(tid, state='failed', error=str(e)[:400])


@router.post('/api/montage/frame')
async def frame(req: Request):
    """{prompt, refs:[public urls or /pub/h names], product:true} -> {id}; nano-banana-pro 1K/2K 9:16"""
    _auth(req)
    b = await req.json()
    root = _root(req)
    refs = [(r if r.startswith('http') else f'{root}/pub/h/{r}') for r in (b.get('refs') or [])]
    if b.get('product', True):
        refs = [f'{root}/pub/cast/{PRODUCT}'] + refs
    tid = 'f' + uuid.uuid4().hex[:9]
    _set(tid, kind='frame', prompt=b['prompt'], t=time.time(), state='queued')
    inp = dict(prompt=b['prompt'][:4900], image_input=refs, aspect_ratio='9:16', resolution=b.get('resolution', '2K'), output_format='png')
    threading.Thread(target=_run, args=(tid, 'frame', 'nano-banana-pro', inp, 'jpg'), daemon=True).start()
    return {'id': tid}


@router.post('/api/montage/clip')
async def clip(req: Request):
    """{prompt, frame:<hookgen jpg name or url>, secs:3-15, mode:'std'|'pro'} -> {id}; kling-3.0 image-to-video, no sound"""
    _auth(req)
    b = await req.json()
    fr = b['frame']
    img = fr if fr.startswith('http') else f"{_root(req)}/pub/h/{fr}"
    tid = 'c' + uuid.uuid4().hex[:9]
    _set(tid, kind='clip', prompt=b['prompt'], frame=fr, t=time.time(), state='queued')
    inp = dict(prompt=b['prompt'][:2400], image_urls=[img], sound=False, duration=str(int(b.get('secs', 3))),
               mode=b.get('mode', 'std'), multi_shots=False)
    threading.Thread(target=_run, args=(tid, 'clip', 'kling-3.0/video', inp, 'mp4'), daemon=True).start()
    return {'id': tid}


@router.post('/api/montage/upload')
async def upload(req: Request):
    """raw image bytes (jpg/png) -> hookgen jpg name (to use a frame made elsewhere as a ref or a first frame)"""
    _auth(req)
    data = await req.body()
    name = uuid.uuid4().hex + uuid.uuid4().hex[:8]
    raw = f"{_c['hook']}/{name}.src"
    open(raw, 'wb').write(data)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', raw, '-q:v', '2', f"{_c['hook']}/{name}.jpg"], check=True); os.remove(raw)
    return {'file': f'{name}.jpg'}


@router.get('/api/montage/status')
def status(req: Request, ids: str = ''):
    _auth(req)
    d = _load()
    return {i: d.get(i) for i in ids.split(',') if i}
