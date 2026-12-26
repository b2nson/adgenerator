"""11-15 Benson: Iterations (Native menu). Drop a winning ad (ours or a competitor's): the copy + the winning image.
1) Reword: the copy comes back reworded (same story, beats, angle, desire, proof and CTA; new wording so Meta and readers see a new ad),
   ported to Celani when it is a competitor's (his winning-copy-reworder rules + the Celani claim rules).
2) Image variations: nano-banana-pro on Kie with the winner as reference 1 and the real Celani product photo as reference 2,
   one new photo per chosen variation (new person, new room, closer angle, different pet...), keeping what makes the winner work."""
import os, re, json, time, uuid, threading, subprocess, urllib.request
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

router = APIRouter()
_ctx = {}
APP = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('ADGEN_DATA', '/data')
IDIR = DATA + '/iter'
_L = threading.Lock()
IMG_USD = 0.09
RUN = set()

AXES = {
    'person': 'NEW PERSON: same scene, same moment and same kind of shot, but a different real-looking person (similar age and vibe as the original, a different face, hair and clothes).',
    'room': 'DIFFERENT ROOM: the same idea and the same moment, staged in a different real room of an ordinary American home (different furniture, colors and layout).',
    'angle': 'NEW ANGLE: the same scene photographed from a different angle or distance (closer, or from the side, or from a seated eye level), like a second photo taken a moment later.',
    'pet': 'DIFFERENT PET: the same scene and moment with a different pet (another breed, size or color of dog or cat; switch dog and cat only if it still fits the story).',
    'light': 'DIFFERENT LIGHT: the same scene at a different time of day (morning window light, evening lamp light or overcast daylight).',
    'reshoot': 'FRESH RE-SHOOT: the same concept and story moment reshot from scratch as if by a different person in a different home, so it reads as a new photo while making the same point.',
}
AXIS_LABEL = dict(person='New person', room='Different room', angle='New angle', pet='Different pet', light='Different light', reshoot='Fresh re-shoot')

ANALYZE = """This is my winning primary long form copy. Please analyze it and give me your thoughts and understand why it is the winning one deeply,
but do not give me a document as your response.
(Context: the brand is Celani, the Celani Odor Gun, a cordless nano-mist odor sprayer; buyers are mostly women 45-65+. {src})

WINNING COPY:
<<<
{copy}
>>>

Cover what applies: the hook and why it stops the scroll (quote it), the narrator setup, the core persuasion engine, the mass desire and fear,
the mechanism and how failed alternatives remove blame, borrowed authority, product reveal timing, the proof structure, objection handling
and the close, and why it works on Meta. Plain conversational text with short labeled paragraphs, no em dashes.
Reply JSON only: {{"analysis": "the full analysis", "short": "3 lines: hook, engine, proof/close"}}"""

REWORD = """Please reword this copy, same messaging, same desire, same angle, but reworded so it seems like a new copy, even though the exact same
messaging is being said, and some of the wording should be very similar (including the hook, it should be basically the same just reworded).
When I say reworded, you are keeping the same message from the sentence, for example, the sentence "Hi my name is Bob", should be reworded to
something like "Hello. Bob's the name". Make sure that you consistently reword through the entire copy, I shouldn't notice the copy starting to
not reword and use the same wording halfway or closer to the end of the copy, keep it consistently reworded. Do not give me a document as your response.

YOUR ANALYSIS OF WHY IT WINS (keep every one of these working in the reword):
{analysis}

{port}
{strength}
ALSO:
- Keep the same story, beats, order, characters, names, numbers, proof points and CTA. Do not add or remove beats; paragraph count stays about the same.
- Keep the formatting: short paragraphs, one blank line between, the same rhythm of one-line beats, emoji where they were.
- Reword quoted reviews and dialogue too. Before you reply, check the last third and any P.S.: nothing verbatim or near-verbatim.
- Each version must differ from the other versions too. No em dashes or en dashes. Sound like a real person's post.
CELANI RULES (apply silently, then list each change in "flags"):
- Product name Celani Odor Gun, link https://celani.us/products/celani-odor-gun. 30-day money-back guarantee (never 60 or 90).
- Price and offer: $100, which comes with 2 bottles of the enzyme formula, plus a free pet hair brush glove and a pack of activated charcoal
  bags. If the original has a price, bundle or "normally $X" line, replace it with this; never invent a higher "was" price.
- It is the same product as in most competitor ads. KEEP the original's product features as written (nozzle, settings, tank size,
  charging cable, bottle sizes and counts); only change the brand name.
- Mechanism: say the enzymes break down the odor on a molecular level. Never mention probiotics or a "2-step" formula.
- After-state: the room "smells like nothing" (keep it if the original says it, use it when describing the result). Never mention a
  citrus or any other scent.
- KEEP the narrator's failed fixes exactly as the original names them (enzyme cleaners, "the pet stuff", carpet shampooers and all):
  do not swap them for other fixes and do not add sentences explaining why each one failed.
- "Mist", never "fog". No "only" or exclusivity claims.
- Blue light = spot finder only: no UV, disinfect or sanitize. Never "pet-safe", "100% safe", "non-toxic", "natural";
  approved: "safe to use around pets and kids". No invented reviews, counts, ratings, doctors or urgency.
- Flag numbers, timelines, usage frequency or cost figures for Benson to verify.
{notes}
COPY TO REWORD:
<<<
{copy}
>>>

Reply JSON only: {{"versions": [{{"label": "2-4 words", "text": "the full reworded copy, ready to paste", "headline": "3-6 word Meta headline in Title Case that continues this version's hook (no em dashes, no banned claims)", "flags": ["each compliance change or number to verify"]}}]}}
Write exactly {n} versions."""

STRENGTHS = dict(
    light='',
    medium='MEDIUM: same beats and order, but restructure sentences more freely, merge or split sentences inside a paragraph, and give the hook a '
           'clearly new wording of the same idea.')


def _dir(i):
    if not re.fullmatch(r'[0-9a-f-]{6,40}', i or ''):
        raise HTTPException(404)
    return f'{IDIR}/{i}'


def load(i):
    p = _dir(i) + '/it.json'
    if not os.path.exists(p):
        raise HTTPException(404, 'no such iteration')
    return json.load(open(p))


def save(d):
    d['updated'] = time.time()
    p = _dir(d['id']) + '/it.json'
    json.dump(d, open(p + '.tmp', 'w'), indent=1)
    os.replace(p + '.tmp', p)


def update(i, fn):
    with _L:
        d = load(i)
        fn(d)
        save(d)
        return d


def init(need, keys, spend):
    _ctx.update(need=need, keys=keys, spend=spend)
    os.makedirs(IDIR, exist_ok=True)


def _base(req):
    import ugc
    return ugc.base() or str(req.base_url).rstrip('/')


def _pub(d, f, base):
    return f"{base}/pub/iter/{d['tok']}/{d['id']}/{f}"


# ---------------- reword ----------------
def _reword(i, n, strength, notes):
    import llm
    d = load(i)
    comp = d.get('source') == 'competitor'
    port = ('PORT: this is a COMPETITOR\'s winning ad. Port it to the Celani Odor Gun: replace their product, brand, page name, links, prices and '
            'offer with Celani\'s, and drop or flag any claim Celani cannot make.' if comp else '')
    try:
        if not d.get('analysis') or d.get('analysis_of') != d['copy']:        # Prompt #1: understand why it wins (once per copy)
            a = llm.copy(ANALYZE.format(copy=d['copy'][:14000], src='This is a competitor\'s winning ad.' if comp else 'This is one of our own winning ads.'),
                         0.5, 'auto')
            ana, short = str(a.get('analysis') or ''), str(a.get('short') or '')
            update(i, lambda x: x.update(analysis=ana, why=short, analysis_of=x['copy']))
            d = load(i)
        r = llm.copy(REWORD.format(analysis=d.get('analysis', '')[:6000], port=port, strength=STRENGTHS.get(strength, ''), copy=d['copy'][:14000], n=n,
                                   notes=('\nBENSON\'S NOTES FOR THIS ROUND: ' + notes + '\n') if notes else ''), 0.85, 'auto')
        vs = []
        for v in (r.get('versions') or [])[:n]:
            t = re.sub(r'\s*[—–]\s*', ', ', str(v.get('text') or '')).strip()
            if t:
                vs.append(dict(id=uuid.uuid4().hex[:6], label=str(v.get('label') or '')[:40], text=t, strength=strength,
                               headline=re.sub(r'\s*[\u2014\u2013]\s*', ', ', str(v.get('headline') or '')).strip()[:80],
                               flags=[str(f) for f in (v.get('flags') or [])][:8], t=time.time()))
        if not vs:
            raise RuntimeError('the writer returned no versions')
        update(i, lambda x: (x.update(job=None), x.setdefault('versions', []).extend(vs)))
    except Exception as e:
        msg = f'Reword failed: {str(e)[:300]}'
        update(i, lambda x: x.update(job=None, error=msg))


# ---------------- image variations ----------------
def _img_prompt(axis, extra, text_mode, text_custom, competitor, product='none'):
    t = {'keep': 'If the reference has words on it (a caption, a headline, a sticker), put the same words in the same place and style.',
         'remove': 'The new image contains no text of any kind.',
         'custom': f'Put this text on the image in the same place and style as the text on the reference: "{text_custom}". No other text.'}[text_mode]
    if text_mode == 'custom' and not text_custom:
        t = 'The new image contains no text of any kind.'
    gun = ('the Celani Odor Gun copied EXACTLY from reference image 2 (same white body, shape, blue light ring, label and clear bottle, never '
           'redesigned)')
    prod = {'swap': f'The product shown in reference image 1 (sprayer, bottle, device or package) is replaced by {gun}, held or placed the same way.',
            'add': f'Someone in the photo is naturally using or holding {gun}.',
            'none': 'Do not add any product, sprayer, bottle or device that is not in reference image 1.'}[product]
    return (f"Reference image 1 is a winning Facebook ad photo. Make ONE new photo that is a variation of it.\nVARIATION: {AXES.get(axis, '')}\n"
            + (f"ALSO: {extra}\n" if extra else '')
            + "Keep what makes the original work: the same kind of shot, the same story moment and emotion, a similar overall composition, the "
              "same realism and phone-photo feel. But it must be a genuinely DIFFERENT real photo, never a filter or edit of the same one: every person, "
              "pet and object is re-posed and re-arranged, pets are different individual animals in new positions, and nothing is copied pixel for "
              "pixel. Replace any real business name, sign, logo or poster text in the background with plain unbranded decor.\n"
            + prod + (' Remove the competitor\'s logo, brand name and packaging entirely.' if competitor else '')
            + ' No other brand names or logos anywhere. Any mist is a soft fine haze, never a wet stream; surfaces never look wet. '
            + t + ' A naturally captured casual smartphone photo: ordinary light, true-to-life colors, casual imperfect framing, no AI polish, '
              'no phone interface, no watermark.')


def _img_run(i, k, prompt, refs, aspect):
    import drama_api
    RUN.add((i, k))
    try:
        tid = drama_api._kie('/api/v1/jobs/createTask', dict(model='nano-banana-pro', input=dict(
            prompt=prompt[:4900], image_input=refs, aspect_ratio=aspect, resolution='1K', output_format='png')))['taskId']
        update(i, lambda x: x['images'][k].update(task=tid))
        t0 = time.time()
        while time.time() - t0 < 1200:
            time.sleep(5)
            r = drama_api._kie('/api/v1/jobs/recordInfo?taskId=' + tid) or {}
            if r.get('state') == 'success':
                rj = json.loads(r.get('resultJson') or '{}')
                url = (rj.get('resultUrls') or [None])[0]
                usd = float(r.get('creditsConsumed') or 0) * drama_api.KIE_USD_PER_CREDIT
                fn = f'v_{k}.png'
                urllib.request.urlretrieve(url, f'{_dir(i)}/{fn}')
                _ctx['spend']('kie', usd, r.get('creditsConsumed') or 0, f'iteration image {i}')
                update(i, lambda x: x['images'][k].update(state='done', file=fn, usd=round(usd, 3)))
                return
            if r.get('state') == 'fail':
                raise RuntimeError(r.get('failMsg') or 'Kie task failed')
        raise RuntimeError('timed out')
    except Exception as e:
        msg = str(e)[:300]
        update(i, lambda x: x['images'][k].update(state='failed', error=msg))
    finally:
        RUN.discard((i, k))


# ---------------- routes ----------------
@router.get('/iterations', response_class=HTMLResponse)
def page(req: Request):
    try:
        _ctx['need'](req)
    except HTTPException:
        return RedirectResponse('/login')
    return HTMLResponse(open(APP + '/iter.html').read(), headers={'Cache-Control': 'no-store'})


@router.get('/api/iter/list')
def r_list(req: Request):
    _ctx['need'](req)
    out = []
    for f in os.listdir(IDIR) if os.path.isdir(IDIR) else []:
        try:
            d = json.load(open(f'{IDIR}/{f}/it.json'))
        except Exception:
            continue
        done = [v for v in d.get('images', {}).values() if v.get('state') == 'done']
        out.append(dict(id=d['id'], title=d.get('title'), source=d.get('source'), updated=d.get('updated'), versions=len(d.get('versions') or []),
                        images=len(done), thumb=(f"/api/iter/file/{d['id']}/{(done[-1] if done else {}).get('file') or (d.get('winners') or [''])[0]}"
                                                 if (done or d.get('winners')) else '')))
    return sorted(out, key=lambda x: -(x['updated'] or 0))


def create(b):
    copy = str(b.get('copy') or '').strip()
    i = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    os.makedirs(_dir(i), exist_ok=True)
    first = next((l for l in copy.splitlines() if l.strip()), '')
    d = dict(id=i, tok=uuid.uuid4().hex, title=(str(b.get('title') or '').strip() or first[:70] or 'New iteration'),
             source='competitor' if b.get('source') == 'competitor' else 'ours', copy=copy, notes=str(b.get('notes') or ''),
             winners=[], versions=[], images={}, created=time.time(), concept_id=str(b.get('concept_id') or ''))
    with _L:
        save(d)
    return d


@router.post('/api/iter/new')
async def r_new(req: Request):
    _ctx['need'](req)
    return create(await req.json())


@router.get('/api/iter/{i}')
def r_get(req: Request, i: str):
    _ctx['need'](req)
    d = load(i)
    d['running'] = sorted(k for (j, k) in RUN if j == i)
    return d


@router.post('/api/iter/{i}/save')
async def r_save(req: Request, i: str):
    _ctx['need'](req)
    b = await req.json()

    def ap(x):
        for k in ('title', 'copy', 'notes', 'concept_id'):
            if k in b:
                x[k] = str(b[k])
        if b.get('source') in ('ours', 'competitor'):
            x['source'] = b['source']
        if 'version' in b:                       # edit one reworded version in place
            for v in x.get('versions') or []:
                if v['id'] == b['version'].get('id'):
                    v['text'] = str(b['version'].get('text') or v['text'])
    return update(i, ap)


@router.post('/api/iter/{i}/winner')
async def r_winner(req: Request, i: str, fname: str = 'w.jpg'):
    """upload the winning image (raw body); up to 4"""
    _ctx['need'](req)
    return add_winner(i, await req.body())


def add_winner(i, raw):
    load(i)
    if len(raw) < 2000:
        raise HTTPException(400, 'upload an image')
    f = f'w_{uuid.uuid4().hex[:6]}.jpg'
    tmp = f'{_dir(i)}/tmp_{uuid.uuid4().hex[:6]}'
    open(tmp, 'wb').write(raw)
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=min(1600\\,iw):-2', '-q:v', '2',
                        f'{_dir(i)}/{f}'], capture_output=True)
    os.remove(tmp)
    if r.returncode:
        raise HTTPException(400, 'could not read that image')
    try:
        pr = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', f'{_dir(i)}/{f}'],
                            capture_output=True, text=True).stdout.strip().split(',')
        w, h = int(pr[0]), int(pr[1])
    except Exception:
        w = h = 1

    info = has_product(f'{_dir(i)}/{f}')

    def ap(x):
        x.setdefault('winners', []).append(f)
        x['winners'] = x['winners'][-4:]
        x.setdefault('dims', {})[f] = [w, h]
        x.setdefault('winner_info', {})[f] = info
    return update(i, ap)


def has_product(path):
    """11-15 Benson: 'Auto' only swaps in the Odor Gun when the winning image actually shows a product to replace"""
    try:
        import launch
        r = launch._json(launch._gemini_images([path], 'Look at this ad photo. Is a product for sale visible in it: a spray bottle, sprayer, '
                         'device, gadget, bottle, box or package that the ad is selling? People, pets, furniture, cars and ordinary household '
                         'items do not count. Reply JSON only: {"product": true or false, "what": "the product in a few words, or empty"}'))
        return dict(product=bool(r.get('product')), what=str(r.get('what') or '')[:80])
    except Exception as e:
        print('[iter] product check', e, flush=True)
        return dict(product=None, what='')


def _winner_has_product(d, w):
    info = (d.get('winner_info') or {}).get(w)
    if not info or info.get('product') is None:           # older uploads, or the check failed: look now
        info = has_product(f"{_dir(d['id'])}/{w}")
        update(d['id'], lambda x: x.setdefault('winner_info', {}).__setitem__(w, info))
    return info.get('product')


@router.post('/api/iter/{i}/winner/remove')
async def r_wrm(req: Request, i: str):
    _ctx['need'](req)
    b = await req.json()
    return update(i, lambda x: x.update(winners=[w for w in x.get('winners', []) if w != b.get('file')]))


@router.post('/api/iter/{i}/reword')
async def r_reword(req: Request, i: str):
    _ctx['need'](req)
    b = await req.json()
    return start_reword(i, int(b.get('n') or 2), b.get('strength') or 'light', str(b.get('notes') or ''))


def start_reword(i, n, strength, notes):
    d = load(i)
    if len(d.get('copy') or '') < 40:
        raise HTTPException(400, 'paste the winning copy first')
    if d.get('job'):
        raise HTTPException(409, 'already rewording')
    n = max(1, min(4, int(n or 2)))
    update(i, lambda x: x.update(job='reword', error=None))
    threading.Thread(target=_reword, args=(i, n, strength if strength in STRENGTHS else 'light', notes[:800]), daemon=True).start()
    return load(i)


def _aspect(d, f):
    w, h = (d.get('dims') or {}).get(f, [1, 1])
    r = w / max(h, 1)
    return min((('1:1', 1), ('4:5', .8), ('9:16', .5625), ('16:9', 1.778), ('3:4', .75), ('2:3', .667)), key=lambda a: abs(a[1] - r))[0]


@router.post('/api/iter/{i}/images')
async def r_images(req: Request, i: str):
    """{winner, axes: [...], extra, text: keep|remove|custom, text_custom, aspect?}: one new image per axis"""
    _ctx['need'](req)
    b = await req.json()
    return start_images(i, b, _base(req))


def start_images(i, b, base, max_n=8):
    """b: {winner, axes (may repeat), extra, text, text_custom, aspect, product}"""
    d = load(i)
    w = b.get('winner') or (d.get('winners') or [None])[0]
    if not w or w not in d.get('winners', []):
        raise HTTPException(400, 'upload the winning image first')
    axes = [a for a in (b.get('axes') or []) if a in AXES][:max_n]
    if not axes:
        raise HTTPException(400, 'pick at least one variation')
    import presell
    prod = b.get('product') if b.get('product') in ('none', 'swap', 'add') else ('swap' if d.get('source') == 'competitor' else 'none')
    if prod == 'swap' and _winner_has_product(d, w) is False:      # nothing to swap: never add the gun to a photo that had no product
        prod = 'none'
    refs = [_pub(d, w, base)] + ([presell._product_url()] if prod != 'none' and presell._product_url() else [])
    aspect = b.get('aspect') if b.get('aspect') in ('1:1', '4:5', '9:16', '16:9', '3:4', '2:3') else _aspect(d, w)
    tm = b.get('text') if b.get('text') in ('keep', 'remove', 'custom') else 'keep'
    made = []

    def ap(x):
        for a in axes:
            k = uuid.uuid4().hex[:6]
            x.setdefault('images', {})[k] = dict(k=k, axis=a, label=AXIS_LABEL[a], extra=str(b.get('extra') or '')[:400], winner=w, aspect=aspect,
                                                 state='running', t=time.time(),
                                                 product=prod, prompt=_img_prompt(a, str(b.get('extra') or '')[:400], tm, str(b.get('text_custom') or '')[:200],
                                                                    x.get('source') == 'competitor', prod))
            made.append(k)
    d = update(i, ap)
    for k in made:
        threading.Thread(target=_img_run, args=(i, k, d['images'][k]['prompt'], refs, aspect), daemon=True).start()
    return load(i)


@router.post('/api/iter/{i}/image/{k}/again')
def r_again(req: Request, i: str, k: str):
    _ctx['need'](req)
    d = load(i)
    v = d.get('images', {}).get(k)
    if not v:
        raise HTTPException(404)
    import presell
    base = _base(req)
    prod, prompt = v.get('product', 'swap'), v['prompt']
    if prod == 'swap' and _winner_has_product(d, v['winner']) is False:     # re-made under the new rule: no gun in a photo that had no product
        prod = 'none'
        prompt = re.sub(r'The product shown in reference image 1.*?held or placed the same way\.',
                        'Do not add any product, sprayer, bottle or device that is not in reference image 1.', prompt, flags=re.S)
    refs = [_pub(d, v['winner'], base)] + ([presell._product_url()] if prod != 'none' and presell._product_url() else [])
    nk = uuid.uuid4().hex[:6]
    update(i, lambda x: x['images'].__setitem__(nk, dict(v, k=nk, state='running', file=None, error=None, usd=None, t=time.time(), product=prod, prompt=prompt)))
    threading.Thread(target=_img_run, args=(i, nk, prompt, refs, v['aspect']), daemon=True).start()
    return load(i)


@router.post('/api/iter/{i}/image/{k}/delete')
def r_idel(req: Request, i: str, k: str):
    _ctx['need'](req)
    return update(i, lambda x: x.get('images', {}).pop(k, None))


@router.post('/api/iter/{i}/version/{v}/delete')
def r_vdel(req: Request, i: str, v: str):
    _ctx['need'](req)
    return update(i, lambda x: x.update(versions=[y for y in x.get('versions', []) if y['id'] != v]))


@router.post('/api/iter/{i}/delete')
def r_del(req: Request, i: str):
    _ctx['need'](req)
    import shutil
    load(i)
    shutil.rmtree(_dir(i), ignore_errors=True)
    return dict(ok=True)


@router.get('/api/iter/file/{i}/{name}')
def r_file(req: Request, i: str, name: str):
    _ctx['need'](req)
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', name):
        raise HTTPException(404)
    p = f'{_dir(i)}/{name}'
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, headers={'Cache-Control': 'max-age=86400'})


@router.get('/pub/iter/{tok}/{i}/{name}')
def r_pub(tok: str, i: str, name: str):
    """public link for Kie to read the winning image"""
    d = load(i)
    if tok != d.get('tok') or not re.fullmatch(r'[A-Za-z0-9_.-]+', name):
        raise HTTPException(404)
    p = f'{_dir(i)}/{name}'
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


# ---------------- 11-15 Benson: export card (zip, copy, send to Launch) ----------------
def _pick(d, b):
    imgs = [v for v in (d.get('images') or {}).values() if v.get('state') == 'done' and v.get('file')]
    if b.get('images'):
        imgs = [v for v in imgs if v['k'] in set(b['images'])]
    vers = d.get('versions') or []
    v = next((x for x in vers if x['id'] == b.get('version')), vers[-1] if vers else None)
    return imgs, v


@router.get('/api/iter/{i}/zip')
def r_zip(req: Request, i: str, images: str = '', version: str = ''):
    _ctx['need'](req)
    import io, zipfile
    from fastapi.responses import Response
    d = load(i)
    imgs, v = _pick(d, dict(images=[x for x in images.split(',') if x], version=version))
    if not imgs and not v:
        raise HTTPException(400, 'nothing to export yet')
    buf = io.BytesIO()
    slug = re.sub(r'[^A-Za-z0-9]+', '-', d.get('title') or 'iteration').strip('-')[:40] or 'iteration'
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, x in enumerate(imgs, 1):
            z.write(f'{_dir(i)}/{x["file"]}', f'{slug}_V{n}_{x.get("axis", "")}.png')
        if v:
            z.writestr(f'{slug}_copy.txt', (f"HEADLINE: {v.get('headline') or ''}\n\n" if v.get('headline') else '') + v['text'] + '\n')
    return Response(buf.getvalue(), media_type='application/zip', headers={'Content-Disposition': f'attachment; filename="{slug}.zip"'})


@router.post('/api/iter/{i}/to_launch')
async def r_to_launch(req: Request, i: str):
    """make a Launch job with these images + this copy as one ad set; the Launch tab opens it ready to Continue"""
    _ctx['need'](req)
    b = await req.json()
    return stage(i, b)


def stage(i, b):
    """put one iteration (chosen images + copy version) into a waiting Launch job as one ad set; b.job joins an existing one"""
    import shutil, launch
    d = load(i)
    imgs, v = _pick(d, b)
    if not imgs:
        raise HTTPException(400, 'pick at least one finished image')
    if not v:
        raise HTTPException(400, 'reword the copy first (the ads need primary text)')
    jid = None                                           # join the launch still waiting from earlier sends (not launched yet)
    if b.get('job'):
        try:
            jj = launch.load(str(b['job']))
            if not jj.get('sets') and jj.get('state') not in ('running',) and jj.get('prefill') is not None:
                jid = jj['id']
        except Exception:
            jid = None
    if not jid:
        jid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
        os.makedirs(launch._jd(jid) + '/files', exist_ok=True)
        launch.save(dict(id=jid, created=time.time(), tok=uuid.uuid4().hex, state='inspected', files=[], log=[], sets=[], prefill=[]))
    group = (d.get('title') or 'Iteration')[:60]
    gkey = re.sub(r'[^A-Za-z0-9]', '', group)[:24]
    recs = []
    for n, x in enumerate(imgs, 1):
        name = f'{gkey}{i[-4:]}__V{n}.png'                   # the iteration id keeps two same-named iterations apart
        shutil.copy(f'{_dir(i)}/{x["file"]}', launch._jd(jid) + '/files/' + name)
        r = launch.inspect_file(jid, name)
        r.update(display=f'V{n}.png', group=group)
        recs.append(r)
    words = len(v['text'].split())
    def fn(j):
        j['prefill'] = [p for p in j.get('prefill') or [] if p.get('iteration') != i]      # re-sending the same iteration replaces it
        nm, k = group, 2
        while any(p['name'] == nm for p in j['prefill']):
            nm, k = f'{group} ({k})', k + 1
        for r in recs:
            r['group'] = nm
        keep = {n for p in j['prefill'] for n in p['files']}
        j['files'] = launch.flag([f for f in j['files'] if f['name'] in keep] + recs)
        j['prefill'].append(dict(name=nm, files=[r['name'] for r in recs], body=v['text'], headline=v.get('headline') or '',
                                 ad_type='native' if words > 150 else 'static', iteration=i,
                                 concept_id=str(b.get('concept_id') or d.get('concept_id') or '')))
    j = launch.update(jid, fn)
    return dict(launch=f'/launch?job={jid}', job=jid, waiting=[p['name'] for p in j['prefill']])
