"""HTTP endpoints + Kie generation for drama ads. Mounted by server.py."""
import os, json, time, threading, subprocess, urllib.request
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse
import drama

router = APIRouter()
DATA = drama.DATA
KIE_USD_PER_CREDIT = 0.005
IMG_EST = 0.09                      # nano-banana-pro 1K, Kie price card
VIDEO_MODELS = {                    # est USD per second until a real run is measured (drama_rates.json)
    # 11-09 Benson: our editor makes his dramas on Seedance 2.5 (cast + location as reference images, dialogue generated in the clip)
    'seedance25': dict(label="Seedance 2.5 720p (editor's model, references + in-clip voice)", est=0.28),
    'seedance25_480': dict(label="Seedance 2.5 480p (draft, ~half cost)", est=0.14),
    'omni': dict(label='Gemini Omni Video 720p (locked voices, best consistency)', est=0.08),
    'veo_fast': dict(label='Veo 3.1 Fast 720p (8s clips, voices can drift)', est=0.05),
}

_ctx = {}


def init(need, keys, spend):
    _ctx.update(need=need, keys=keys, spend=spend)


def _kie(path, body=None):
    k = _ctx['keys']().get('kie')
    if not k:
        raise HTTPException(400, 'Add the Kie API key in Settings first')
    req = urllib.request.Request('https://api.kie.ai' + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + k, 'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(req, timeout=60))
    if r.get('code') != 200:
        raise RuntimeError(f"Kie {path}: {r.get('code')} {r.get('msg')}")
    return r.get('data')


def _task(model, inp, note, timeout=1800):
    """run one Kie market task to completion -> (result_url, usd)"""
    tid = _kie('/api/v1/jobs/createTask', dict(model=model, input=inp))['taskId']
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(6)
        d = _kie('/api/v1/jobs/recordInfo?taskId=' + tid) or {}
        if d.get('state') == 'success':
            rj = json.loads(d.get('resultJson') or '{}')
            urls = rj.get('resultUrls') or (rj.get('data') or {}).get('result_urls') or []
            usd = float(d.get('creditsConsumed') or 0) * KIE_USD_PER_CREDIT
            _ctx['spend']('kie', usd, d.get('creditsConsumed') or 0, note)
            return urls[0], usd
        if d.get('state') == 'fail':
            raise RuntimeError(d.get('failMsg') or 'Kie task failed')
    raise RuntimeError('Kie task timed out')


def rate(model):
    try:
        return json.load(open(DATA + '/drama_rates.json'))[model], True
    except Exception:
        return VIDEO_MODELS[model]['est'], False


def learn(model, usd, secs):
    if usd and secs:
        p = DATA + '/drama_rates.json'
        r = json.load(open(p)) if os.path.exists(p) else {}
        r[model] = round(usd / secs, 4)
        json.dump(r, open(p, 'w'))


# ---------------- script ----------------
@router.get('/api/drama/meta')
def meta(req: Request, style: str = ''):
    _ctx['need'](req)
    return dict(narr_voices={'narrator': 'Narrator voice (the CNA ads)', 'erin': "Erin's cloned voice"},avatars={k: v[:90] + '...' for k, v in drama.AVATARS.items()}, voices=list(drama.VOICES),
                models={k: dict(label=v['label'], usd_per_s=rate(k)[0], learned=rate(k)[1]) for k, v in VIDEO_MODELS.items()},
                dramas=[x for x in drama.listing() if not style or x['style'] == style or (style in ('pixar', 'animation') and x['style'] in ('pixar', 'clay'))])


@router.post('/api/drama/script')
async def script(req: Request):
    _ctx['need'](req)
    b = await req.json()
    import asyncio
    if b.get('research_avatar'):                       # Research Map lines (Reddit + buyer surveys) for this avatar and angle
        import scriptgen
        dg, _ = await asyncio.to_thread(scriptgen.digest, b['research_avatar'], b.get('angle') or '')
        b['research'] = dg[:9000]
    s = await asyncio.to_thread(drama.write_script, b)
    b.pop('research', None)
    d = drama.new(b, s)
    return dict(d, lint=drama.lint_script(s, drama.is_narr(b), drama.is_talk(b)))


@router.get('/api/drama/{did}')
def get(req: Request, did: str):
    _ctx['need'](req)
    d = drama.load(did)
    return dict(d, lint=drama.lint_script(d['script'], drama.is_narr(d['brief']), drama.is_talk(d['brief'])))


@router.post('/api/drama/{did}/script')
async def save_script(req: Request, did: str):
    _ctx['need'](req)
    b = await req.json()
    narr = drama.is_narr(drama.load(did)['brief'])
    s = drama.normalize(b['script'], narr)
    def fn(d):
        old = {sh['n']: sh for sh in d['script'].get('shots', [])}
        for sh in s['shots']:              # a shot whose line/framing changed must be regenerated
            o = old.get(sh['n'])
            ks = ('framing', 'speaker', 'action', 'characters') + (() if narr else ('line',))   # narration edits only re-voice
            if o and tuple(str(o.get(k)) for k in ks) != tuple(str(sh.get(k)) for k in ks):
                d['shots'].pop(str(sh['n']), None)
        d['script'] = s
    d = drama.update(did, fn)
    return dict(d, lint=drama.lint_script(s, narr, drama.is_talk(drama.load(did)['brief'])))


# ---------------- cast (portraits, location, Omni characters + voices) ----------------
@router.post('/api/drama/{did}/cast/quote')
async def cast_quote(req: Request, did: str):
    _ctx['need'](req)
    d = drama.load(did)
    n = sum(1 for c in d['script']['cast'] if not d['cast'].get(c['name'], {}).get('portrait')) + (0 if d['location'].get('url') else 1)
    return dict(images=n, usd=round(n * IMG_EST, 2))


def _cast_one(did, c, loc, brief=None):
    name = c['name']
    try:
        drama.update(did, lambda d: d['cast'].__setitem__(name, dict(d['cast'].get(name, {}), state='generating', error=None)))
        url, usd = _task('nano-banana-pro', dict(prompt=drama.portrait_prompt(c, loc, brief), image_input=[], aspect_ratio='9:16',
                                                 resolution='1K', output_format='png'), f'drama {did} portrait {name}', 600)
        voice_key = c.get('voice') or 'female_warm_40s'
        preset, desc = drama.VOICES[voice_key]
        aud = _kie('/api/v1/omni/audio/create', dict(audio_id=preset, name=f'{did}-{name}'[:200],
                                                    voice_description=f"{desc} Character: {c.get('personality', '')}",
                                                    example_dialogue=(c.get('sample') or 'I asked you not to say anything.')[:120]))
        ch = _kie('/api/v1/omni/character/create', dict(descriptions=f"{name}, {c.get('age')}-year-old {c.get('gender')}. {c.get('look')}",
                                                       image_urls=[url], audio_ids=[aud['audioId']], character_name=name))
        drama.update(did, lambda d: d['cast'].__setitem__(name, dict(state='done', portrait=url, usd=round(usd, 3), audio_id=aud['audioId'],
                                                                      character_id=ch['characterId'], voice=voice_key)))
    except Exception as e:
        drama.update(did, lambda d: d['cast'].__setitem__(name, dict(d['cast'].get(name, {}), state='failed', error=str(e)[:300])))


def _location(did, loc, brief=None):
    try:
        drama.update(did, lambda d: d['location'].update(state='generating', error=None))
        url, usd = _task('nano-banana-pro', dict(prompt=drama.location_prompt(loc, brief), image_input=[], aspect_ratio='9:16',
                                                 resolution='1K', output_format='png'), f'drama {did} location', 600)
        drama.update(did, lambda d: d['location'].update(state='done', url=url, usd=round(usd, 3)))
    except Exception as e:
        drama.update(did, lambda d: d['location'].update(state='failed', error=str(e)[:300]))


@router.post('/api/drama/{did}/cast')
async def cast(req: Request, did: str):
    _ctx['need'](req)
    b = await req.json()
    if b.get('approved_usd') is None:
        raise HTTPException(400, 'approve the cost first')
    d = drama.load(did)
    only = set(b.get('only') or [])
    loc = d['script']['location']
    if (not d['location'].get('url') or 'location' in only):
        threading.Thread(target=_location, args=(did, loc, d['brief']), daemon=True).start()
    for c in d['script']['cast']:
        if c['name'] in only or (not only and not d['cast'].get(c['name'], {}).get('portrait')):
            threading.Thread(target=_cast_one, args=(did, c, loc, d['brief']), daemon=True).start()
    return {'ok': True}


# ---------------- shots ----------------
def _shot_secs(d, only=None):
    return sum(sh['seconds'] for sh in d['script']['shots'] if (only and sh['n'] in only) or
               (not only and d['shots'].get(str(sh['n']), {}).get('state') != 'done'))


@router.post('/api/drama/{did}/shots/quote')
async def shots_quote(req: Request, did: str):
    _ctx['need'](req)
    b = await req.json()
    d = drama.load(did)
    model = b.get('model', 'seedance25')
    only = set(b.get('only') or [])
    secs = _shot_secs(d, only)
    if model == 'veo_fast':
        n = sum(1 for sh in d['script']['shots'] if (only and sh['n'] in only) or (not only and d['shots'].get(str(sh['n']), {}).get('state') != 'done'))
        secs = n * 8
    r, learned = rate(model)
    tts = sum(len(sh['line']) + 1 for sh in d['script']['shots']) if drama.is_narr(d['brief']) else 0
    return dict(seconds=secs, usd=round(secs * r, 2), usd_per_s=r, learned=learned, tts_credits=tts,
                note=None if learned else 'Estimate until the first shot is billed; the real rate is learned from Kie.')


def _shot_one(did, n, model):
    d = drama.load(did)
    s = d['script']
    sh = next(x for x in s['shots'] if x['n'] == n)
    key = str(n)
    try:
        drama.update(did, lambda d: d['shots'].__setitem__(key, dict(state='generating', model=model, started=time.time())))
        prompt = drama.shot_prompt(s, sh, d['brief'])
        names = drama.shot_names(sh, d['brief'])
        if model == 'omni':
            cids = [d['cast'][x]['character_id'] for x in names if d['cast'].get(x, {}).get('character_id')][:3]
            imgs = [d['location']['url']] if d['location'].get('url') else []
            inp = dict(prompt=prompt, duration=str(sh['seconds']), character_ids=cids, image_urls=imgs[:7 - len(cids)],
                       aspect_ratio='9:16', resolution='720p')
            url, usd = _task('gemini-omni-video', inp, f'drama {did} shot {n}')
            secs = sh['seconds']
        elif model.startswith('seedance25'):
            who = [x for x in names if d['cast'].get(x, {}).get('portrait')][:4]
            refs = [d['cast'][x]['portrait'] for x in who]
            if d['location'].get('url'):
                refs.append(d['location']['url'])
            legend = ' '.join(f'Reference image {i + 1} is {x}.' for i, x in enumerate(who)) + \
                (f' Reference image {len(who) + 1} is the location.' if d['location'].get('url') else '')
            inp = dict(prompt=(legend + '\n\n' + prompt) if legend else prompt, reference_image_urls=refs,
                       generate_audio=not drama.is_narr(d['brief']),      # dialogue + room tone in the clip; narrated shots stay silent
                       resolution='480p' if model.endswith('_480') else '720p', aspect_ratio='9:16', duration=int(sh['seconds']))
            url, usd = _task('bytedance/seedance-2-5', inp, f'drama {did} shot {n}')
            secs = sh['seconds']
        else:
            refs = [d['cast'][x]['portrait'] for x in names if d['cast'].get(x, {}).get('portrait')][:2]
            if d['location'].get('url'):
                refs.append(d['location']['url'])
            inp = dict(prompt=prompt, model='veo3_fast', image_urls=refs[:3], generation_type='REFERENCE_2_VIDEO',
                       aspect_ratio='9:16', resolution='720p', duration=8)
            url, usd = _task('veo-3-1', inp, f'drama {did} shot {n}')
            secs = 8
        learn(model, usd, secs)
        local = f'{drama.DDIR}/{did}/shot_{n:02d}.mp4'
        urllib.request.urlretrieve(url, local)
        drama.update(did, lambda d: d['shots'].__setitem__(key, dict(state='done', model=model, url=url, local=local, usd=round(usd, 3),
                                                                      line=sh['line'])))
    except Exception as e:
        drama.update(did, lambda d: d['shots'].__setitem__(key, dict(state='failed', model=model, error=str(e)[:300])))


def _shots_run(did, ns, model):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda n: _shot_one(did, n, model), ns))


@router.post('/api/drama/{did}/shots')
async def shots(req: Request, did: str):
    _ctx['need'](req)
    b = await req.json()
    if b.get('approved_usd') is None:
        raise HTTPException(400, 'approve the cost first')
    d = drama.load(did)
    model = b.get('model', 'seedance25')
    missing = [c['name'] for c in d['script']['cast'] if not d['cast'].get(c['name'], {}).get('character_id')]
    if missing:
        raise HTTPException(400, 'Cast first: ' + ', '.join(missing))
    only = set(b.get('only') or [])
    ns = [sh['n'] for sh in d['script']['shots'] if (only and sh['n'] in only) or
          (not only and d['shots'].get(str(sh['n']), {}).get('state') != 'done')]
    threading.Thread(target=_shots_run, args=(did, ns, model), daemon=True).start()
    return {'started': ns}


# ---------------- assemble ----------------
@router.post('/api/drama/{did}/render')
async def render(req: Request, did: str):
    _ctx['need'](req)
    b = await req.json()
    d = drama.load(did)
    missing = [sh['n'] for sh in d['script']['shots'] if d['shots'].get(str(sh['n']), {}).get('state') != 'done']
    if missing and not b.get('allow_missing'):
        raise HTTPException(400, f'shots not generated yet: {missing}')
    narr = drama.is_narr(d['brief'])
    if narr and b.get('tts_credits') is None:
        raise HTTPException(400, 'approve the narration voiceover credits first')
    drama.update(did, lambda d: d.__setitem__('render', dict(state='rendering', started=time.time(), music=b.get('music', 'safe'),
                                                            end_card=b.get('end_card') or d['script'].get('end_card'),
                                                            narr_voice=b.get('narr_voice') or 'narrator')))
    log = open(f'{drama.DDIR}/{did}/render.log', 'w')
    app = os.path.dirname(os.path.abspath(__file__))
    subprocess.Popen([os.sys.executable, app + '/engine/drama_render.py', did], cwd=app + '/engine', stdout=log, stderr=subprocess.STDOUT,
                     env=dict(os.environ, ADGEN_DATA=DATA, ADGEN_LIB=DATA + '/lib', PYTHONUNBUFFERED='1',
                              TTS_BUDGET=str(int(b.get('tts_credits') or 0) + 50)))
    return {'ok': True}


@router.get('/api/drama/{did}/file/{name}')
def file(req: Request, did: str, name: str, dl: int = 0):
    _ctx['need'](req)
    p = f'{drama.DDIR}/{os.path.basename(did)}/{os.path.basename(name)}'
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, filename=name if dl else None)
