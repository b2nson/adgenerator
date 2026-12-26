"""Ad Multiplier: re-cast a winning ad with new people (and optionally pets/captions) using Seedance 2.5 video edit on Kie.

Port of the Higgsfield 'ad-multiplier' workflow (see claude/AD-MULTIPLIER-FULL-SPEC-AND-FAL-PORT-2026-10-05.md):
source probe -> 4-30s parts (split at real pauses) -> source-person read (Gemini on a contact sheet) -> replacement avatars
(two-axis contrast, complete-look stills on nano-banana-pro, approved before any video spend) -> DETAILED prompt contract with
@Video1/@Image1 tags -> Kie bytedance/seedance-2-5 (silent) -> source audio restored, parts rejoined, QC.  480p preview tier first.
"""
import os, json, re, time, uuid, math, base64, shutil, threading, subprocess, urllib.request
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse
import picker

router = APIRouter()
DATA = os.environ.get('ADGEN_DATA', '/data')
MDIR = DATA + '/mult'
os.makedirs(MDIR, exist_ok=True)
APP = os.path.dirname(os.path.abspath(__file__))
KIE_USD_PER_CREDIT = 0.005
IMG_EST = 0.09
RES = {'480p': dict(label='480p preview (check before paying for 720p)', est=17 * KIE_USD_PER_CREDIT),
       '720p': dict(label='720p final', est=38 * KIE_USD_PER_CREDIT)}
MODEL = 'bytedance/seedance-2-5'
PRESERVE = ('Preserve every caption, subtitle, and other untargeted on-screen text element from @Video1 exactly as it appears, including '
            'its wording, styling, placement, animation, and timing. Text physically attached to a replaced target follows that replacement.')
_ctx = {}
_LOCK = threading.Lock()


def init(need, keys, spend):
    _ctx.update(need=need, keys=keys, spend=spend)


# ---------------- storage ----------------
def _p(mid):
    return f'{MDIR}/{os.path.basename(mid)}/mult.json'


def load(mid):
    if not os.path.exists(_p(mid)):
        raise HTTPException(404, 'no such project')
    return json.load(open(_p(mid)))


def save(m):
    with _LOCK:
        p = _p(m['id']); os.makedirs(os.path.dirname(p), exist_ok=True)
        json.dump(m, open(p + '.tmp', 'w'), indent=1); os.replace(p + '.tmp', p)


def update(mid, fn):
    with _LOCK:
        m = json.load(open(_p(mid))); fn(m)
        json.dump(m, open(_p(mid) + '.tmp', 'w'), indent=1); os.replace(_p(mid) + '.tmp', _p(mid))
        return m


def sh(cmd, timeout=900):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(' '.join(cmd[:5]) + ' ... ' + r.stderr[-600:])
    return r


# ---------------- source probe + split ----------------
def probe(path):
    j = json.loads(sh(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path]).stdout)
    vs = [s for s in j['streams'] if s['codec_type'] == 'video' and not (s.get('disposition') or {}).get('attached_pic')]
    aus = [s for s in j['streams'] if s['codec_type'] == 'audio']
    v = vs[0]
    w, h = int(v['width']), int(v['height'])
    rot = abs(int((v.get('tags') or {}).get('rotate', 0) or 0))
    for sd in v.get('side_data_list') or []:
        if 'rotation' in sd:
            rot = abs(int(sd['rotation']))
    if rot % 180 == 90:
        w, h = h, w
    fr = v.get('avg_frame_rate') or v.get('r_frame_rate') or '30/1'
    try:
        a, b = fr.split('/'); fps = float(a) / float(b) if float(b) else 30.0
    except Exception:
        fps = 30.0
    return dict(dur=float(j['format'].get('duration') or v.get('duration') or 0), w=w, h=h, fps=round(fps or 30.0, 3), audio=bool(aus))


def _silences(path):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-af', 'silencedetect=noise=-26dB:d=0.18', '-f', 'null', '-'],
                       capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r'silence_start: ([0-9.]+)', r)]
    en = [float(x) for x in re.findall(r'silence_end: ([0-9.]+)', r)]
    return [(a + b) / 2 for a, b in zip(st, en)]


def plan_parts(path, D):
    """Seedance takes 4-30s per job: longer ads are cut at real pauses near equal points and rejoined after."""
    if D <= 30.0:
        return [[0.0, round(D, 3)]]
    n = math.ceil(D / 29.0)
    mids = _silences(path)
    cuts, prev = [], 0.0
    for k in range(1, n):
        ideal = D * k / n
        near = [m for m in mids if abs(m - ideal) <= 3.0 and m - prev >= 4.5 and D - m >= 4.5]
        c = min(near, key=lambda m: abs(m - ideal)) if near else ideal
        if c - prev > 30.0:
            c = prev + 29.5
        cuts.append(round(c, 3)); prev = c
    edges = [0.0] + cuts + [round(D, 3)]
    return [[edges[i], edges[i + 1]] for i in range(len(edges) - 1)]


def contact_sheet(src, D, out):
    ts = [D * (k + 0.5) / 8 for k in range(8)]
    ins = sum((['-ss', f'{t:.2f}', '-i', src] for t in ts), [])
    fc = ''.join(f'[{k}:v]scale=360:-2,setsar=1[f{k}];' for k in range(8)) + ''.join(f'[f{k}]' for k in range(8)) + 'hstack=inputs=8,scale=2400:-2[o]'
    sh(['ffmpeg', '-v', 'error', '-y'] + ins + ['-filter_complex', fc, '-map', '[o]', '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-q:v', '4', out])


def prepare(mid):
    """normalize source, split into parts, contact sheet, Gemini read of who/what is on screen"""
    d = f'{MDIR}/{mid}'
    try:
        raw = f'{d}/upload'
        info = probe(raw)
        if info['dur'] < 4.0:
            raise RuntimeError(f"source is {info['dur']:.1f}s; Seedance needs at least 4 seconds")
        sc = 1080 if min(info['w'], info['h']) > 1080 else min(info['w'], info['h'])
        vf = f"scale='if(lt(iw,ih),{sc},-2)':'if(lt(iw,ih),-2,{sc})',setsar=1,format=yuv420p" if sc else 'format=yuv420p'
        cmd = ['ffmpeg', '-v', 'error', '-y', '-i', raw, '-vf', vf, '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-bf', '0']
        cmd += (['-c:a', 'aac', '-b:a', '192k'] if info['audio'] else ['-an']) + ['-movflags', '+faststart', f'{d}/source.mp4']
        sh(cmd)
        info = probe(f'{d}/source.mp4')
        parts = plan_parts(f'{d}/source.mp4', info['dur'])
        for k, (a, b) in enumerate(parts):
            pc = ['ffmpeg', '-v', 'error', '-y', '-ss', f'{a:.3f}', '-i', f'{d}/source.mp4', '-t', f'{b - a:.3f}', '-c:v', 'libx264', '-crf', '17',
                  '-preset', 'fast', '-bf', '0'] + (['-c:a', 'aac', '-b:a', '192k'] if info['audio'] else ['-an']) + ['-movflags', '+faststart', f'{d}/part_{k}.mp4']
            sh(pc)
        for k in range(len(parts)):
            parts[k] = [parts[k][0], parts[k][1], round(probe(f'{d}/part_{k}.mp4')['dur'], 3)]
        contact_sheet(f'{d}/source.mp4', info['dur'], f'{d}/sheet.jpg')
        os.remove(raw)
        update(mid, lambda m: m.update(state='reading', src=dict(info, parts=parts)))
        try:
            an = analyze(f'{d}/sheet.jpg')
        except Exception as e:
            an = dict(error=f'could not read the video automatically ({str(e)[:120]}); describe the person yourself')
        def fn(m):
            m['analysis'] = an
            ppl = an.get('people') or []
            m['target'] = m.get('target') or (ppl[0].get('description') if ppl else 'the main on-camera person')
            m['caption_mode'] = 'remove' if an.get('captions') else 'none'
            m['state'] = 'ready'
        update(mid, fn)
    except Exception as e:
        update(mid, lambda m: m.update(state='failed', error=str(e)[:500]))


def _gem(parts, temperature=0.4):
    ks = [x for x in (picker._key('gemini2'), picker._key('gemini')) if x]
    if not ks:
        raise RuntimeError('no Gemini key in Settings')
    last = None
    for attempt, m in enumerate(['gemini-3.5-flash', 'gemini-flash-latest', 'gemini-3.5-flash', 'gemini-flash-lite-latest']):
        gc = dict(responseMimeType='application/json', temperature=temperature, maxOutputTokens=8000)
        if '3.' in m:
            gc['thinkingConfig'] = {'thinkingLevel': 'low'}
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={ks[attempt % len(ks)]}',
                                         data=json.dumps(dict(contents=[dict(parts=parts)], generationConfig=gc)).encode(),
                                         headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=120))
            return json.loads(r['candidates'][0]['content']['parts'][0]['text'])
        except Exception as e:
            last = f'{m}: {e}'; time.sleep(3 * (attempt + 1))
    raise RuntimeError(f'Gemini failed: {last}')


def analyze(sheet):
    img = base64.b64encode(open(sheet, 'rb').read()).decode()
    q = """These are 8 frames in order from one video ad. Reply JSON only:
{"people": [{"label": "short name e.g. 'woman in beige sweater'", "description": "apparent age, gender, apparent ethnicity presentation,
   build, hair (length, color, style), full outfit with colors, footwear, accessories", "screen_time": "most|some|brief"}],
 "animals": ["species, breed, color, where"], "captions": ["every burned-in caption/subtitle text you can read"],
 "device": "describe any handheld device/sprayer/product in hand, or empty", "setting": "rooms/places", "format": "e.g. silent demo montage, talking head"}
People ordered by screen time, most first. Describe only what is visible."""
    return _gem([dict(text=q), dict(inline_data=dict(mime_type='image/jpeg', data=img))], 0.2)


def suggest(m, n=4, note=''):
    an = m.get('analysis') or {}
    q = f"""We are re-casting a winning video ad for the Celani Odor Gun (pet / home odor). The on-camera person to replace:
{m.get('target')}
Celani buyers: mostly women 45-68 (best: 45-64), some men 45-64. {('Founder note: ' + note) if note else ''}
Design {n} replacement people. HARD RULE (two-axis casting gate): each must differ from the source person on BOTH apparent ethnicity
presentation AND hairstyle (length/texture/shape). Spread ethnicities and ages across the set; ages inside 45-68 unless the note says
otherwise. Give concrete visible age markers (smile lines, crow's feet, grey at the temples, softened jawline) so they do not read
young. Wardrobe: ordinary at-home clothes with specific colors (name each garment), no logos. Setting of the source: {an.get('setting', '')}.
Reply JSON only: {{"avatars": [{{"alias": "Woman 61, Black, short silver coils", "description": "full visible look: age, gender,
apparent ethnicity, build, face, hair, skin tone, age markers", "garments": "each garment with color, footwear, accessories"}}]}}"""
    return (_gem([dict(text=q)], 0.9).get('avatars') or [])[:n]


# ---------------- prompt contract (DETAILED template) ----------------
def build_prompt(m, av):
    alias = (av['alias'].split(',')[0].strip() or 'New person')[:40]
    target = m.get('target') or 'the main on-camera person'
    look = f"{av.get('description', '')}. Wearing {av.get('garments', '')}".strip('. ')
    cap = m.get('caption_mode') or 'none'
    ops, n = [], 1
    ops.append(f"{n}. REPLACE — the source person ({target}) in @Video1 becomes {alias} from @Image1 in every appearance, through cuts, "
               f"entrances, exits, occlusions, motion blur, transitions, reflections and shadows, transferring {alias}'s complete look "
               f"including the outfit ({av.get('garments', 'as in @Image1')}). The original source person identified as {target} in @Video1 must "
               f"never appear in any frame of the output. Replace that person completely with {alias} from @Image1 in every appearance, "
               f"transferring the complete reference-defined look and retaining only the original performance, pose, blocking, interactions, and timing.")
    if m.get('pet'):
        n += 1
        ops.append(f"{n}. REPLACE — {m['pet']}. Same motion, position, size in frame and timing; the animal stays FULLY VISIBLE, not cropped.")
    if cap == 'remove':
        n += 1
        ops.append(f"{n}. REMOVE — every burned-in caption, subtitle and overlay text from @Video1, in every frame; render the clean picture underneath. "
                   f"Do not add any new text.")
    if m.get('extra'):
        n += 1
        ops.append(f"{n}. MODIFY — {m['extra']}")
    scope = 'the source person' + (', the animal named above' if m.get('pet') else '') + (', the overlay captions' if cap == 'remove' else '') + \
            (', the extra change named above' if m.get('extra') else '')
    lines = [f"@Image1 — {alias}, the complete replacement look for {target}: {look}. Transfer this entire look from @Image1, including the full outfit and all worn accessories."]
    if cap != 'remove':
        lines.append(PRESERVE)
    lines.append("Video edit. Keep this @Video1 clip exactly as it is — the same shots and cuts, camera moves, framing, composition, unmapped "
                 "performers, setting, untargeted held and environmental props, lighting, pacing, and timing. Change only " + scope +
                 ", keeping source blocking, poses, motion, position, screen placement, and timing while rendering the replacement person's complete image-defined look.")
    lines += ops
    lines.append(f"IDENTITY lock: {alias} keeps the exact face, hair, skin tone, apparent age and outfit of @Image1 in every frame, with no blending "
                 f"toward the source person and no de-aging. Every animal keeps its exact species, breed, color and markings{' except the one replaced above' if m.get('pet') else ''}, "
                 f"FULLY VISIBLE and not cropped. The white handheld odor-gun device and its mist are a real product: keep their exact shape, color, size and "
                 f"motion from @Video1 in every frame, never redesigned, never removed.")
    lines.append(f"Render {alias} from @Image1 with the complete reference-defined look, including clothing and accessories, inheriting only the source performance and timing.")
    lines.append("Everything else — untouched people, animals, objects, untargeted wardrobe, " + ('' if cap == 'remove' else 'all on-screen text, ') +
                 "the environment, lighting, the camera moves and all timing — stays exactly the same.")
    p = '\n'.join(lines)
    problems = []
    if len(p) > 3900:
        problems.append(f'prompt is {len(p)} characters (max 3900): shorten the description or extra edit')
    if '@Image1' not in p or '@Video1' not in p:
        problems.append('missing a media tag')
    if cap != 'remove' and p.count(PRESERVE) != 1:
        problems.append('text preservation block must appear exactly once')
    if re.search(r'https?://|@image|@video', p):
        problems.append('URL or wrong tag case in prompt')
    return p, problems


# ---------------- Kie ----------------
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


def _task(model, inp, note, timeout=2400):
    tid = _kie('/api/v1/jobs/createTask', dict(model=model, input=inp))['taskId']
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(8)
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


def rate(res):
    try:
        return json.load(open(DATA + '/mult_rates.json'))[res], True
    except Exception:
        return RES[res]['est'], False


def learn(res, usd, secs):
    if usd and secs:
        p = DATA + '/mult_rates.json'
        r = json.load(open(p)) if os.path.exists(p) else {}
        r[res] = round(usd / secs, 4); json.dump(r, open(p, 'w'))


def billed_secs(m):
    """Kie bills video-input edits on (input seconds + output seconds) per part"""
    return sum(p[2] + math.ceil(p[2]) for p in m['src']['parts'])


def aspect(w, h):
    opts = {'9:16': 9 / 16, '16:9': 16 / 9, '1:1': 1.0, '3:4': 0.75, '4:3': 4 / 3, '21:9': 21 / 9}
    return min(opts, key=lambda k: abs(opts[k] - w / h))


def pub(m, name):
    return f"{m['base']}/pub/m/{m['tok']}/{name}"


# ---------------- workers ----------------
def _still(mid, aid):
    m = load(mid); av = m['avatars'][aid]
    try:
        update(mid, lambda m: m['avatars'][aid].update(state='generating', error=None))
        prompt = (f"Photoreal vertical photo, full body head to toe, of {av['alias']}: {av.get('description', '')}. Wearing {av.get('garments', '')}. "
                  f"Standing relaxed in a bright ordinary home, natural window light, shot on a phone, real skin texture with visible age, "
                  f"neutral friendly expression, looking at camera. No text, no logos, nothing in hands.")
        url, usd = _task('nano-banana-pro', dict(prompt=prompt, image_input=[], aspect_ratio='3:4', resolution='1K', output_format='png'),
                         f'mult {mid} avatar {aid}', 600)
        urllib.request.urlretrieve(url, f'{MDIR}/{mid}/av_{aid}.png')
        update(mid, lambda m: m['avatars'][aid].update(state='ready', image=f'av_{aid}.png', usd=round(usd, 3)))
    except Exception as e:
        update(mid, lambda m: m['avatars'][aid].update(state='failed', error=str(e)[:300]))


def _part(mid, aid, res, k, prompt):
    m = load(mid); key = f'{aid}_{res}'
    a, b, du = m['src']['parts'][k]
    try:
        update(mid, lambda m: m['outputs'][key]['parts'].__setitem__(str(k), dict(state='generating')))
        inp = dict(prompt=prompt, reference_video_urls=[pub(m, f'part_{k}.mp4')], reference_image_urls=[pub(m, m['avatars'][aid]['image'])],
                   generate_audio=False, resolution=res, aspect_ratio=aspect(m['src']['w'], m['src']['h']), duration=math.ceil(du))
        url, usd = _task(MODEL, inp, f'mult {mid} {aid} {res} part {k}')
        learn(res, usd, du + math.ceil(du))
        local = f'{MDIR}/{mid}/raw_{key}_{k}.mp4'
        urllib.request.urlretrieve(url, local)
        update(mid, lambda m: m['outputs'][key]['parts'].__setitem__(str(k), dict(state='done', local=local, usd=round(usd, 3))))
        return True
    except Exception as e:
        update(mid, lambda m: m['outputs'][key]['parts'].__setitem__(str(k), dict(state='failed', error=str(e)[:300])))
        return False


def _finish(mid, aid, res):
    key = f'{aid}_{res}'
    try:
        update(mid, lambda m: m['outputs'][key].update(state='finishing'))
        r = subprocess.run([os.sys.executable, APP + '/engine/mult_finish.py', mid, aid, res], capture_output=True, text=True,
                           cwd=APP + '/engine', env=dict(os.environ, ADGEN_DATA=DATA, ADGEN_LIB=DATA + '/lib'), timeout=1800)
        out = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
        if not out:
            raise RuntimeError(r.stderr[-500:])
        update(mid, lambda m: m['outputs'][key].update(state='done', **out))
    except Exception as e:
        update(mid, lambda m: m['outputs'][key].update(state='failed', error=str(e)[:500]))


def _run(mid, jobs):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda j: (j, _part(mid, *j)), jobs))
    done = {}
    for (aid, r, k, _), ok in res:
        done.setdefault((aid, r), []).append(ok)
    for (aid, r), oks in done.items():
        m = load(mid)
        parts = m['outputs'][f'{aid}_{r}']['parts']
        if all(parts.get(str(k), {}).get('state') == 'done' for k in range(len(m['src']['parts']))):
            _finish(mid, aid, r)
        else:
            update(mid, lambda m: m['outputs'][f'{aid}_{r}'].update(state='failed', error='a part failed; regenerate to retry the failed part only'))


# ---------------- HTTP ----------------
def _new(base, name):
    mid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    os.makedirs(f'{MDIR}/{mid}')
    m = dict(id=mid, created=time.time(), name=name[:80], tok=uuid.uuid4().hex + uuid.uuid4().hex[:8], base=base, state='preparing',
             avatars={}, outputs={}, caption_mode='none', overlay='', pet='', extra='', target='')
    save(m)
    return m


def _base(req):
    host = req.headers.get('x-forwarded-host') or req.headers.get('host')
    return ('https://' if 'localhost' not in host and '127.0.0.1' not in host else 'http://') + host


@router.post('/api/mult/new')
async def new(req: Request):
    _ctx['need'](req)
    body = await req.body()
    if len(body) > 300 * 1024 * 1024:
        raise HTTPException(400, 'file too big (300MB max)')
    m = _new(_base(req), req.headers.get('x-filename') or 'upload.mp4')
    open(f"{MDIR}/{m['id']}/upload", 'wb').write(body)
    threading.Thread(target=prepare, args=(m['id'],), daemon=True).start()
    return m


@router.post('/api/mult/from')
async def from_existing(req: Request):
    _ctx['need'](req)
    b = await req.json()
    if b.get('kind') == 'job':
        jd = f"{DATA}/jobs/{os.path.basename(b['id'])}"
        st = json.load(open(jd + '/status.json')); src = f"{jd}/{st['video']}"
    else:
        dd = f"{DATA}/dramas/{os.path.basename(b['id'])}"
        st = json.load(open(dd + '/drama.json'))['render']; src = f"{dd}/{st['video']}"
    m = _new(_base(req), os.path.basename(src))
    shutil.copy(src, f"{MDIR}/{m['id']}/upload")
    threading.Thread(target=prepare, args=(m['id'],), daemon=True).start()
    return m


@router.get('/api/mult/meta')
def meta(req: Request):
    _ctx['need'](req)
    out = []
    for mid in sorted(os.listdir(MDIR), reverse=True)[:40]:
        try:
            m = load(mid)
            out.append(dict(id=mid, name=m['name'], state=m.get('state'), avatars=len(m['avatars']),
                            done=sum(1 for o in m['outputs'].values() if o.get('state') == 'done')))
        except Exception:
            pass
    sources = []
    for jid in sorted(os.listdir(DATA + '/jobs'), reverse=True)[:25]:
        try:
            st = json.load(open(f'{DATA}/jobs/{jid}/status.json'))
            if st.get('state') == 'done':
                sources.append(dict(kind='job', id=jid, name=st.get('video'), seconds=st.get('seconds')))
        except Exception:
            pass
    for did in sorted(os.listdir(DATA + '/dramas'), reverse=True)[:15]:
        try:
            r = json.load(open(f'{DATA}/dramas/{did}/drama.json')).get('render') or {}
            if r.get('state') == 'done':
                sources.append(dict(kind='drama', id=did, name=r.get('video'), seconds=r.get('seconds')))
        except Exception:
            pass
    return dict(projects=out, sources=sources, res={k: dict(label=v['label'], usd_per_s=rate(k)[0], learned=rate(k)[1]) for k, v in RES.items()})


@router.get('/api/mult/{mid}')
def get(req: Request, mid: str):
    _ctx['need'](req)
    m = load(mid)
    m.pop('tok', None)
    if m.get('src'):
        m['billed_secs'] = round(billed_secs(m), 2)
    return m


@router.post('/api/mult/{mid}/settings')
async def settings(req: Request, mid: str):
    _ctx['need'](req)
    b = await req.json()
    keep = {k: str(b[k])[:1200] for k in ('target', 'caption_mode', 'overlay', 'pet', 'extra') if k in b}
    return update(mid, lambda m: m.update(keep))


@router.post('/api/mult/{mid}/suggest')
async def suggest_ep(req: Request, mid: str):
    _ctx['need'](req)
    b = await req.json()
    import asyncio
    avs = await asyncio.to_thread(suggest, load(mid), int(b.get('n') or 4), b.get('note') or '')
    def fn(m):
        for a in avs:
            m['avatars'][uuid.uuid4().hex[:6]] = dict(alias=a.get('alias', 'New person'), description=a.get('description', ''),
                                                      garments=a.get('garments', ''), state='idea')
    return update(mid, fn)


@router.post('/api/mult/{mid}/avatar')
async def avatar_add(req: Request, mid: str):
    _ctx['need'](req)
    b = await req.json()
    aid = b.get('aid') or uuid.uuid4().hex[:6]
    def fn(m):
        av = m['avatars'].get(aid, dict(state='idea'))
        for k in ('alias', 'description', 'garments'):
            if k in b:
                av[k] = str(b[k])[:600]
        if b.get('delete'):
            m['avatars'].pop(aid, None)
        else:
            m['avatars'][aid] = av
    return update(mid, fn)


@router.post('/api/mult/{mid}/avatar_upload')
async def avatar_upload(req: Request, mid: str, alias: str = 'Uploaded person', garments: str = ''):
    _ctx['need'](req)
    body = await req.body()
    aid = uuid.uuid4().hex[:6]
    ext = 'png' if body[:4] == b'\x89PNG' else 'jpg'
    open(f'{MDIR}/{os.path.basename(mid)}/av_{aid}.{ext}', 'wb').write(body)
    return update(mid, lambda m: m['avatars'].__setitem__(aid, dict(alias=alias, description='as in the photo', garments=garments or 'the outfit in the photo',
                                                                     state='ready', image=f'av_{aid}.{ext}', uploaded=True)))


@router.post('/api/mult/{mid}/stills')
async def stills(req: Request, mid: str):
    _ctx['need'](req)
    b = await req.json()
    if b.get('approved_usd') is None:
        raise HTTPException(400, 'approve the cost first')
    m = load(mid)
    for aid in b.get('aids') or []:
        if aid in m['avatars']:
            threading.Thread(target=_still, args=(mid, aid), daemon=True).start()
    return {'ok': True}


@router.get('/api/mult/{mid}/prompt/{aid}')
def prompt_preview(req: Request, mid: str, aid: str):
    _ctx['need'](req)
    m = load(mid)
    p, problems = build_prompt(m, m['avatars'][aid])
    return dict(prompt=p, problems=problems)


def _jobs(m, aids, res, retry):
    jobs = []
    for aid in aids:
        key = f'{aid}_{res}'
        o = m['outputs'].get(key) or {}
        for k in range(len(m['src']['parts'])):
            if retry and (o.get('parts') or {}).get(str(k), {}).get('state') == 'done':
                continue
            jobs.append((aid, res, k))
    return jobs


@router.post('/api/mult/{mid}/quote')
async def quote(req: Request, mid: str):
    _ctx['need'](req)
    b = await req.json()
    m = load(mid); res = b.get('res', '480p')
    r, learned = rate(res)
    jobs = _jobs(m, b.get('aids') or [], res, True)
    secs = sum(m['src']['parts'][k][2] + math.ceil(m['src']['parts'][k][2]) for _, _, k in jobs)
    return dict(jobs=len(jobs), billed_secs=round(secs, 1), usd=round(secs * r, 2), usd_per_s=r, learned=learned,
                note=None if learned else 'Estimate from Kie\'s price card (input + output seconds); the real rate is learned after the first job.')


@router.post('/api/mult/{mid}/run')
async def run(req: Request, mid: str):
    _ctx['need'](req)
    b = await req.json()
    if b.get('approved_usd') is None:
        raise HTTPException(400, 'approve the cost first')
    m = load(mid); res = b.get('res', '480p')
    if res not in RES:
        raise HTTPException(400, 'bad resolution')
    aids = [a for a in b.get('aids') or [] if m['avatars'].get(a, {}).get('state') == 'ready']
    if not aids:
        raise HTTPException(400, 'make or upload the avatar photos first')
    prompts = {}
    for aid in aids:
        p, problems = build_prompt(m, m['avatars'][aid])
        if problems:
            raise HTTPException(400, f"{m['avatars'][aid]['alias']}: " + '; '.join(problems))
        prompts[aid] = p
    jobs = _jobs(m, aids, res, True)
    def fn(m):
        m['base'] = _base(req)
        for aid in aids:
            key = f'{aid}_{res}'
            o = m['outputs'].setdefault(key, dict(aid=aid, res=res, parts={}))
            o.update(state='generating', error=None, prompt=prompts[aid], started=time.time())
    update(mid, fn)
    threading.Thread(target=_run, args=(mid, [(a, r, k, prompts[a]) for a, r, k in jobs]), daemon=True).start()
    return {'started': len(jobs)}


@router.get('/api/mult/{mid}/file/{name}')
def file(req: Request, mid: str, name: str, dl: int = 0):
    _ctx['need'](req)
    p = f'{MDIR}/{os.path.basename(mid)}/{os.path.basename(name)}'
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, filename=name if dl else None)


@router.get('/pub/m/{tok}/{name}')
def public(tok: str, name: str):
    """unguessable per-project link so Kie can fetch the source part and the avatar photo; nothing else is exposed"""
    name = os.path.basename(name)
    if not re.fullmatch(r'(part_\d+\.mp4|av_[0-9a-f]{6}\.(png|jpg))', name):
        raise HTTPException(404)
    for mid in os.listdir(MDIR):
        try:
            m = json.load(open(_p(mid)))
        except Exception:
            continue
        if m.get('tok') == tok:
            p = f'{MDIR}/{mid}/{name}'
            if os.path.exists(p):
                return FileResponse(p)
    raise HTTPException(404)
