"""11-15 Benson: the Native > Iterations feature for Grokbot, under the agent key (/api/grok/* only; /api/iter stays app-only).
Same code the /iterations page uses (iter.py): reword a winner with Benson's two prompts + the Celani claim rules, and make image
variations of the winning image on Kie. Images are a paid step: they are only quoted here and generate after /approve with
approved_usd >= the quote. One approval = one paid step, no automatic retries. Reword runs on the app's own LLM keys at a cost of
a few cents and is treated like the free drafts in /api/grok/ads."""
import re, time, json, base64, urllib.request
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()
PICKS = {'new_person': 'person', 'different_room': 'room', 'new_angle': 'angle', 'different_pet': 'pet', 'different_light': 'light',
         'fresh_reshoot': 'reshoot'}
PRODUCT_MODES = {'auto': None, 'swap': 'swap', 'add': 'add', 'none': 'none'}
TEXT_MODES = ('keep', 'remove', 'custom')
SHAPES = {'match': '', '1:1': '1:1', '4:5': '4:5', '9:16': '9:16', '16:9': '16:9'}
MAX_IMAGES = 8


def _need(req):
    import grokagent
    grokagent._need(req)


def _base(req):
    return str(req.base_url).rstrip('/').replace('http://', 'https://')


def _fetch(u):
    if not re.match(r'^https://', str(u or '')):
        raise HTTPException(400, 'image_url must be an https link')
    req = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0 (CelaniStudio)'})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read(15 * 1024 * 1024 + 1)
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(400, 'image is over 15 MB')
    return raw


def _images_in(b):
    out = []
    for k in ('image_url', 'image_base64'):
        v = b.get(k)
        for x in (v if isinstance(v, list) else [v] if v else []):
            out.append((k, x))
    for x in b.get('images') or []:
        if isinstance(x, dict):
            if x.get('url'):
                out.append(('image_url', x['url']))
            elif x.get('base64'):
                out.append(('image_base64', x['base64']))
    if len(out) > 4:
        raise HTTPException(400, 'up to 4 winning images')
    raws = []
    for k, v in out:
        if k == 'image_url':
            raws.append(_fetch(v))
        else:
            try:
                raws.append(base64.b64decode(re.sub(r'^data:[^,]+,', '', str(v))))
            except Exception:
                raise HTTPException(400, 'image_base64 is not valid base64')
    return raws


def view(i, base):
    import iter as it
    d = it.load(i)
    pend = d.get('grok_pending')
    imgs = sorted((d.get('images') or {}).values(), key=lambda v: v.get('t') or 0)
    running = [v for v in imgs if v.get('state') == 'running']
    if d.get('job') == 'reword':
        stage, nxt = 'rewording', 'Rewording (about a minute). GET this again in 30-60 seconds.'
    elif pend:
        stage = 'needs_approval'
        nxt = (f"Text Benson the quote: about ${pend['quote_usd']:.2f} for {pend['quote_for']}. Only after a clear yes, POST "
               f"/api/grok/iterations/{i}/approve with {{\"approved_usd\": {pend['quote_usd']}}}.")
    elif running:
        stage, nxt = 'generating', f'{len(running)} image(s) generating (about a minute each, in parallel). GET this again in 30-60 seconds.'
    elif d.get('versions') or any(v.get('state') == 'done' for v in imgs):
        stage, nxt = 'review', ('Review the reworded copy (check the flags) and the images, then send Benson links.open. More: POST /reword or '
                                 'POST /images for a new quote.')
    else:
        stage, nxt = 'new', 'POST /reword for the copy and/or POST /images to quote image variations.'
    return dict(id=i, name=d.get('title'), source=d.get('source'), stage=stage, next=nxt, error=d.get('error'),
                winner_images=[f"{base}/api/grok/iterations/{i}/file/{w}" for w in d.get('winners') or []],
                why_it_wins=d.get('why'), analysis=d.get('analysis'),
                reword=[dict(id=v['id'], label=v.get('label'), level=v.get('strength'), headline=v.get('headline'), text=v['text'], flags=v.get('flags') or [])
                        for v in d.get('versions') or []],
                images=[dict(k=v['k'], pick=next((p for p, a in PICKS.items() if a == v.get('axis')), v.get('axis')), state=v.get('state'),
                             url=f"{base}/api/grok/iterations/{i}/file/{v['file']}" if v.get('file') else None, usd=v.get('usd'), error=v.get('error'),
                             winner_image_index=(d.get('winners') or []).index(v['winner']) if v.get('winner') in (d.get('winners') or []) else None)
                        for v in imgs],
                quote_usd=pend['quote_usd'] if pend else None, quote_for=pend['quote_for'] if pend else None,
                spent_usd=round(sum(v.get('usd') or 0 for v in imgs), 2),
                links=dict(open=f"{base}/iterations#{i}"))



ENGAGE_CTA = re.compile(r'\b(visit profile|like page|follow|send message|get directions|see more|no button)\b', re.I)
FB_ONLY = re.compile(r'^(https?://)?(www\.|m\.)?(fb\.com|facebook\.com|instagram\.com)(/[^\s|]*)?$', re.I)


def _engagement_post(b):
    """11-17: Grokbot swiped Halmere's boosted puppy-birthday page post (CTA Visit profile, headline fb.com) as a 'winner'.
    A sales winner sends people off Facebook; a page post with a profile button is engagement bait. Turn those away at the door."""
    notes = str(b.get('notes') or '')
    cta = str(b.get('cta') or b.get('call_to_action') or '')
    m = re.search(r'CTA\s*:\s*([^|.\n]+)', notes, re.I)
    cta = cta or (m.group(1) if m else '')
    if cta and ENGAGE_CTA.search(cta):
        return f'button is "{cta.strip()}"'
    link = str(b.get('link') or b.get('link_url') or b.get('display_link') or '').strip()
    m = re.search(r'(?:Original headline|Display link|Link)\s*:\s*([^|\s]+)', notes, re.I)
    link = link or (m.group(1) if m else '')
    if link and FB_ONLY.match(link.strip()):
        return f'link goes to {link.strip()}'
    return ''

@router.get('/api/grok/iterations')
def r_list(req: Request):
    _need(req)
    return _list()


def _list():
    import iter as it, os
    out = []
    for f in os.listdir(it.IDIR) if os.path.isdir(it.IDIR) else []:
        try:
            d = json.load(open(f'{it.IDIR}/{f}/it.json'))
        except Exception:
            continue
        out.append(dict(id=d['id'], name=d.get('title'), source=d.get('source'), versions=len(d.get('versions') or []),
                        images=sum(1 for v in (d.get('images') or {}).values() if v.get('state') == 'done'),
                        pending_quote_usd=(d.get('grok_pending') or {}).get('quote_usd'), updated=d.get('updated')))
    return sorted(out, key=lambda x: -(x['updated'] or 0))[:60]


@router.post('/api/grok/iterations')
async def r_new(req: Request):
    _need(req)
    import iter as it
    b = await req.json()
    copy = str(b.get('winning_copy') or b.get('copy') or '').strip()
    if len(copy) < 40:
        raise HTTPException(400, 'winning_copy is required (the full primary text)')
    src = b.get('source') if b.get('source') in ('ours', 'competitor') else None
    if not src:
        raise HTTPException(400, 'source must be "ours" or "competitor"')
    why = _engagement_post(b)
    if why:
        raise HTTPException(400, f'skipped: this is an engagement post, not a sales ad ({why}). Only swipe ads that send people to a store or landing page.')
    raws = _images_in(b)
    d = it.create(dict(title=b.get('name') or '', source=src, copy=copy, notes=b.get('notes') or '', concept_id=b.get('concept_id') or ''))
    for raw in raws:
        it.add_winner(d['id'], raw)
    return view(d['id'], _base(req))


@router.post('/api/grok/iterations/quote-batch')
async def r_quote_batch(req: Request):
    """{items: [{id, ...same body as /images}]} -> one total quote; approve with /approve-batch"""
    _need(req)
    b = await req.json()
    rows, total = [], 0.0
    for x in b.get('items') or []:
        q = _quote(str(x.get('id') or ''), x)
        rows.append(dict(id=x['id'], quote_usd=q['quote_usd'], quote_for=q['quote_for']))
        total += q['quote_usd']
    if not rows:
        raise HTTPException(400, 'items: [{id, picks, count, ...}]')
    total = round(total, 2)
    n_img = sum(int(re.match(r'\d+', r['quote_for']).group()) for r in rows)
    return dict(stage='needs_approval', items=rows, quote_usd=total, quote_for=f"{n_img} images on Kie across {len(rows)} iterations",
                next=f'Text Benson the total (about ${total:.2f}). Only after a clear yes, POST /api/grok/iterations/approve-batch with '
                     f'{{"ids": [...], "approved_usd": {total}}}.')


@router.post('/api/grok/iterations/approve-batch')
async def r_approve_batch(req: Request):
    _need(req)
    import iter as it
    b = await req.json()
    ids = [str(x) for x in b.get('ids') or []]
    pend = []
    for i in ids:
        p = it.load(i).get('grok_pending')
        if not p:
            raise HTTPException(409, f'{i} has no quote waiting; quote it again')
        pend.append((i, p))
    total = round(sum(p['quote_usd'] for _, p in pend), 2)
    if float(b.get('approved_usd') or 0) + 1e-9 < total:
        raise HTTPException(409, f'approved_usd is below the current total quote of ${total:.2f}')
    for i, _ in pend:
        _run(i, _base(req))
    return dict(started=ids, approved_usd=total, next='GET each /api/grok/iterations/{id} in 60 seconds.')


@router.get('/api/grok/iterations/{i}')
def r_get(req: Request, i: str):
    _need(req)
    return view(i, _base(req))


@router.post('/api/grok/iterations/{i}/reword')
async def r_reword(req: Request, i: str):
    """free step (the app's own LLM keys, a few cents). Waits up to ~2.5 min and returns the versions."""
    _need(req)
    import iter as it, asyncio
    b = await req.json()
    lvl = b.get('level') or 'light'
    if lvl not in ('light', 'medium'):
        raise HTTPException(400, 'level must be "light" or "medium"')
    n = max(1, min(2, int(b.get('versions') or 1)))
    before = len(it.load(i).get('versions') or [])
    it.start_reword(i, n, lvl, str(b.get('notes') or ''))
    for _ in range(50):
        await asyncio.sleep(3)
        d = it.load(i)
        if not d.get('job'):
            break
    out = view(i, _base(req))
    out['new_versions'] = out['reword'][before:]
    return out


def _quote(i, b):
    import iter as it
    d = it.load(i)
    w = d.get('winners') or []
    if not w:
        raise HTTPException(400, f'{i}: this iteration has no winning image')
    idx = int(b.get('winner_image_index') or 0)
    if not 0 <= idx < len(w):
        raise HTTPException(400, f'winner_image_index must be 0-{len(w) - 1}')
    picks = [p for p in b.get('picks') or [] if p in PICKS]
    if not picks:
        raise HTTPException(400, f'picks: one or more of {list(PICKS)}')
    count = max(1, min(4, int(b.get('count') or 1)))
    axes = [PICKS[p] for p in picks for _ in range(count)]
    if len(axes) > MAX_IMAGES:
        raise HTTPException(400, f'{len(axes)} images in one step; the limit is {MAX_IMAGES} (picks x count)')
    pm = b.get('product_mode') or 'auto'
    if pm not in PRODUCT_MODES:
        raise HTTPException(400, f'product_mode must be one of {list(PRODUCT_MODES)}')
    tm = b.get('text_on_image') or 'keep'
    if tm not in TEXT_MODES:
        raise HTTPException(400, f'text_on_image must be one of {list(TEXT_MODES)}')
    sh = b.get('shape') or 'match'
    if sh not in SHAPES:
        raise HTTPException(400, f'shape must be one of {list(SHAPES)}')
    usd = round(len(axes) * it.IMG_USD, 2)
    pend = dict(winner=w[idx], axes=axes, extra=str(b.get('extra_notes') or '')[:400], text=tm, text_custom=str(b.get('text_custom') or '')[:200],
                aspect=SHAPES[sh], product=PRODUCT_MODES[pm], quote_usd=usd,
                quote_for=f"{len(axes)} image{'s' if len(axes) > 1 else ''} on Kie ({', '.join(picks)} x {count})", t=time.time())
    it.update(i, lambda x: x.update(grok_pending=pend))
    return pend


@router.post('/api/grok/iterations/{i}/images')
async def r_images(req: Request, i: str):
    """never generates: stores and returns a quote (stage needs_approval)"""
    _need(req)
    _quote(i, await req.json())
    return view(i, _base(req))


def _run(i, base):
    import iter as it
    holder = {}
    def take(x):
        holder['p'] = x.pop('grok_pending', None)
        if holder['p']:
            x.setdefault('grok_approvals', []).append(dict(t=time.time(), usd=holder['p']['quote_usd'], what=holder['p']['quote_for']))
    it.update(i, take)
    p = holder.get('p')
    if not p:
        raise HTTPException(409, 'no quote waiting')
    body = dict(winner=p['winner'], axes=p['axes'], extra=p['extra'], text=p['text'], text_custom=p['text_custom'], aspect=p['aspect'])
    if p.get('product'):
        body['product'] = p['product']
    it.start_images(i, body, base, max_n=MAX_IMAGES)


@router.post('/api/grok/iterations/{i}/approve')
async def r_approve(req: Request, i: str):
    """one approval = one paid step; generates only if approved_usd >= the current quote; no retries"""
    _need(req)
    import iter as it
    b = await req.json()
    p = it.load(i).get('grok_pending')
    if not p:
        raise HTTPException(409, 'nothing is waiting for approval; POST /images to get a quote first')
    if float(b.get('approved_usd') or 0) + 1e-9 < p['quote_usd']:
        raise HTTPException(409, f"approved_usd is below the current quote of ${p['quote_usd']:.2f}")
    _run(i, _base(req))
    return view(i, _base(req))


@router.get('/api/grok/iterations/{i}/file/{name}')
def r_file(req: Request, i: str, name: str):
    _need(req)
    import iter as it
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', name):
        raise HTTPException(404)
    p = f'{it._dir(i)}/{name}'
    import os
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


# ---------------- stage for launch (11-15): fills the Launch tab only; nothing is created in Meta ----------------
STAGED_F = '/data/launch_staged.json'


@router.post('/api/grok/iterations/to-launch')
async def r_to_launch(req: Request):
    """{ids:[...], items?:[{id, images?:[k...], version?}]} -> one waiting Launch job, one ad set per iteration.
    Default per iteration: its newest copy version + the finished images made after that version."""
    _need(req)
    import iter as it
    b = await req.json()
    items = list(b.get('items') or []) + [dict(id=x) for x in b.get('ids') or []]
    if not items:
        raise HTTPException(400, 'ids: [...] or items: [{id, images, version}]')
    job, staged, skipped = None, [], []
    for x in items:
        i = str(x.get('id') or '')
        try:
            d = it.load(i)
        except Exception:
            skipped.append(dict(id=i, why='no such iteration')); continue
        vers = d.get('versions') or []
        if not vers:
            skipped.append(dict(id=i, name=d.get('title'), why='no reworded copy yet')); continue
        v = next((y for y in vers if y['id'] == x.get('version')), vers[-1])
        imgs = x.get('images')
        if not imgs:
            vt = v.get('t') or 0
            imgs = [y['k'] for y in (d.get('images') or {}).values() if y.get('state') == 'done' and (y.get('t') or 0) >= vt]
        if not imgs:
            skipped.append(dict(id=i, name=d.get('title'), why='no finished images made after the newest copy version')); continue
        r = it.stage(i, dict(images=imgs, version=v['id'], job=job))
        job = r['job']
        staged.append(dict(id=i, name=d.get('title'), images=len(imgs), headline=v.get('headline')))
    if job:
        json.dump(dict(job=job, t=time.time(), by='grok', sets=len(staged)), open(STAGED_F, 'w'))
    return dict(job=job, launch_link=(f"{_base(req)}/launch?job={job}" if job else None), staged=staged, skipped=skipped,
                next=('Nothing was created in Meta. Text Benson the launch_link: he opens Launch, presses Continue, checks the copy, '
                      'schedules and presses Launch himself.') if job else 'Nothing staged; fix the skipped items first.')


@router.get('/api/grok/staged-launch')
def r_staged(req: Request):
    """the Launch tab asks this on open, to offer the batch Grokbot staged (if it has not been launched yet)"""
    _need(req)
    import launch
    try:
        s = json.load(open(STAGED_F))
        j = launch.load(s['job'])
    except Exception:
        return dict(job=None)
    if j.get('sets') or j.get('state') in ('running', 'done') or not j.get('prefill'):
        return dict(job=None)
    return dict(job=s['job'], t=s['t'], sets=len(j['prefill']), names=[p['name'] for p in j['prefill']])
