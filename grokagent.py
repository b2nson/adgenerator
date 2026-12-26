"""11-13 Benson: "i want to be able to talk to grokbot and it can act like a middle agent for me when im on the go and i come up with an ad
idea. give it the ability to generate an entire ad for me." + "give it zakaria's frameworks and learnings so it can judge whether
or not its a good ad".

One small API for an outside agent (Grokbot). It has its own key (x-agent-key) that only opens /api/grok/*. Every ad runs as a
pipeline of steps inside the app; free steps (writing) run straight away, and the pipeline STOPS before every step that costs money
and waits for /approve with the dollar amount (Benson's rule: ask him every time). The agent never touches Settings, keys, deletes,
Shopify or Meta, and every call is logged."""
import os, re, json, time, uuid, threading, secrets, hmac, traceback, urllib.request, urllib.error
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import PlainTextResponse

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
ADIR = DATA + '/agent'
os.makedirs(ADIR, exist_ok=True)
KEYF = DATA + '/agent.key'
LOG = ADIR + '/calls.log'
_LOCK = threading.Lock()
FORMATS = ['native', 'listicle', 'advertorial', 'voiceover', 'yapper', 'podcast', 'drama', 'animation', 'song']


def key():
    if not os.path.exists(KEYF):
        open(KEYF, 'w').write(secrets.token_urlsafe(24))
    return open(KEYF).read().strip()


def agent_ok(req):
    k = req.headers.get('x-agent-key') or ''
    return bool(k) and hmac.compare_digest(k, key())


def _need(req):
    if agent_ok(req) or _ctx['authed'](req):
        with open(LOG, 'a') as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {'agent' if agent_ok(req) else 'app'} {req.method} {req.url.path}\n")
        return
    raise HTTPException(401, 'send the x-agent-key header')


# ---------------- loopback into the app's own routes (same code the tabs use) ----------------
def call(method, path, body=None, timeout=900):
    port = os.environ.get('PORT', '8080')
    data = json.dumps(body or {}).encode() if method == 'POST' else None
    rq = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=data, method=method,
                                headers={'content-type': 'application/json', 'x-key': _ctx['ingest'](), 'x-user': 'grokbot'})
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            return json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get('detail')
        except Exception:
            msg = str(e)
        raise RuntimeError(f'{path}: {msg}')


def wait(path, done, every=6, limit=1800, what='step'):
    t0 = time.time()
    while time.time() - t0 < limit:
        d = call('GET', path)
        r = done(d)
        if r == 'failed' or (isinstance(r, str) and r.startswith('failed')):
            raise RuntimeError(f'{what} failed: {r[7:] or "see the app"}')
        if r:
            return d
        time.sleep(every)
    raise RuntimeError(f'{what} took too long')


def job_done(d):                       # native / presell / song style: d['job'] is None when idle
    j = d.get('job') or {}
    if j.get('state') == 'failed':
        return 'failed ' + str(j.get('error') or '')
    return not j or j.get('state') != 'running'


def talk_done(kind):
    def f(d):
        j = (d.get('jobs') or {}).get(kind) or {}
        if j.get('state') == 'failed':
            return 'failed ' + str(j.get('error') or '')
        return j.get('state') == 'done'
    return f


# ---------------- agent jobs ----------------
def _p(aid):
    return f'{ADIR}/{os.path.basename(aid)}.json'


def load(aid):
    if not os.path.exists(_p(aid)):
        raise HTTPException(404, 'no such ad')
    return json.load(open(_p(aid)))


def save(a):
    a['updated'] = time.time()
    tmp = _p(a['id']) + '.tmp'
    json.dump(a, open(tmp, 'w'), indent=1)
    os.replace(tmp, _p(a['id']))


def upd(aid, **kw):
    with _LOCK:
        a = load(aid); a.update(kw); save(a)
        return a


def note(aid, msg):
    with _LOCK:
        a = load(aid); a.setdefault('log', []).append(f"{time.strftime('%H:%M:%S')} {msg}"); a['log'] = a['log'][-40:]; save(a)


# A pipeline is a list of steps: ('free', name, fn) or ('paid', name, quote_fn, fn). fn(a) returns dict updates for the agent job.
def run(aid):
    a = load(aid)
    steps = PIPES[a['format']]
    try:
        while a['step'] < len(steps):
            st = steps[a['step']]
            if st[0] == 'paid':
                if (a.get('approved') or {}).get(str(a['step'])) is None:
                    usd, what = st[2](a)
                    if usd is None or float(usd) <= 0:      # nothing to pay for (already made, or free this time)
                        (a.setdefault('approved', {}))[str(a['step'])] = 0
                        save(a)
                    else:
                        upd(aid, stage='needs_approval', quote_usd=round(float(usd), 2), quote_for=what, waiting_step=st[1])
                        note(aid, f'waiting for approval: {what} (about ${float(usd):.2f})')
                        return
                fn = st[3]
            else:
                fn = st[2]
            upd(aid, stage='working', current=st[1], quote_usd=None, quote_for=None, waiting_step=None)
            note(aid, f'{st[1]}…')
            out = fn(load(aid)) or {}
            a = load(aid); a.update(out); a['step'] += 1; save(a)
            if st[1] == 'draft':                       # the free draft is ready: show it before any money is spent
                a['stage'] = 'review'
                save(a)
                if a.get('pause_after_draft', True):
                    note(aid, 'draft ready for review')
                    return
        a = load(aid); a.update(stage='done', current=None); save(a)
        note(aid, 'done')
    except Exception as e:
        print('[agent]', aid, traceback.format_exc()[-1500:], flush=True)
        upd(aid, stage='failed', error=str(e)[:600])
        note(aid, 'failed: ' + str(e)[:300])


def start(aid):
    threading.Thread(target=run, args=(aid,), daemon=True).start()


# ---------------- per-format pipelines ----------------
def _avatar(a):
    return a.get('avatar') or 'nose-blind-homeowner'


def _focus(a):
    f = a['idea'].strip()
    if a.get('brief'):
        f += '\n\nRESEARCH BRIEF FROM THE CREATIVE STRATEGIST (real research; build the ad on it, use her words, never invent quotes):\n' + a['brief'][:9000]
    if a.get('notes'):
        f += '\n\nFounder notes: ' + a['notes']
    return f


def _map_avatar(a):
    """research avatar ids from the Research Map only; a new avatar from Grokbot's research rides in the brief instead"""
    try:
        import scriptgen
        ids = {x['id'] for x in scriptgen.research_store()['avatars']}
    except Exception:
        ids = set()
    return a.get('avatar') if a.get('avatar') in ids else ''


def _brief_from_row(row):
    c = row.get('context') or {}
    L = [f"Concept {row.get('batch','')}: {row.get('concept','')}", f"Avatar: {c.get('avatar_name') or row.get('avatar','')} {row.get('persona','')}".strip(),
         f"Angle: {row.get('angle','')}", f"Awareness: {row.get('awareness','')}"]
    if c.get('core'): L.append('Core desire/fear: ' + c['core'])
    if c.get('belief'): L.append('Belief to confirm and redirect: ' + c['belief'])
    for q in (c.get('quotes') or [])[:8]:
        L.append(f"Her words: \"{q.get('t','')}\" ({q.get('src','')})")
    for title, rows in (c.get('tables') or {}).items():
        xs = [r.get('theme') or r.get('q') for r in rows if (r.get('theme') or r.get('q'))]
        if xs: L.append(f"{title}: " + '; '.join(xs[:6]))
    for h in (c.get('hooks') or [])[:3]:
        L.append(f"Hook idea: {h.get('hook','')} / bridge: {h.get('bridge','')}")
    for w in (c.get('watchouts') or [])[:4]:
        L.append('Watch out: ' + w)
    return '\n'.join(L)


# NATIVE: diagnose(skip) -> write. All free (Claude/Gemini text only).
def native_draft(a):
    d = call('POST', '/api/native/diagnose', dict(avatar=_map_avatar(a) or _avatar(a), focus=_focus(a), concept_id=a.get('concept_id', ''), skip=True))
    sid = d['id']
    call('POST', f'/api/native/{sid}/write', dict(framework=a.get('framework') or 'auto', awareness=a.get('awareness') or 'auto'))
    d = wait(f'/api/native/{sid}', lambda d: ('failed ' + d['writing'].get('error', '')) if (d.get('writing') or {}).get('state') == 'failed'
             else (not d.get('writing') and bool(d.get('ad'))), what='writing the native ad', limit=900)
    ad = d['ad']
    copy = ad.get('copy') or '\n\n'.join(b.get('text', '') for b in ad.get('beats') or [])
    fw = ad.get('framework') or {}
    return dict(native_id=sid, links=dict(open=f'/native#{sid}'),
                draft=dict(title=ad.get('title'), framework=fw.get('name') if isinstance(fw, dict) else fw, words=ad.get('words'), copy=copy))


# LISTICLE / ADVERTORIAL: (native first unless one is given) -> session -> headlines -> write -> [paid] images
def presell_draft(a):
    nid = a.get('native_id')
    if not nid:
        nd = native_draft(a)
        nid = nd['native_id']
        note(a['id'], 'native ad written, now the page')
    n = call('GET', f'/api/pre/natives/{nid}')
    s = call('POST', '/api/pre/new', dict(kind=a['format'], design=a.get('design') or ('hacks' if a['format'] == 'listicle' else 'insider'),
                                         native_id=nid, style='handoff', awareness='product', adkind='native', ad_text=n['ad_text'],
                                         avatar=n.get('avatar') or _avatar(a), focus=((n.get('focus') or _focus(a)) + (('\n\nFounder notes for the page: ' + a['notes']) if a.get('notes') else '')),
                                         concept_id=n.get('concept_id', '')))
    sid = s['id']
    d = wait(f'/api/pre/{sid}', lambda d: job_done(d) if d.get('headlines') else ('failed ' + str((d.get('job') or {}).get('error', ''))
                                                                               if (d.get('job') or {}).get('state') == 'failed' else False),
             what='headlines', limit=600)
    hl = d['headlines']['list']
    pick = hl[0]
    call('POST', f'/api/pre/{sid}/write', dict(headline=pick))
    d = wait(f'/api/pre/{sid}', lambda d: job_done(d) and bool(d.get('page')) and (d.get('page') or {}).get('t', 0) >= 0, what='writing the page', limit=900)
    pg = d['page']
    return dict(native_id=nid, presell_id=sid, links=dict(open=f"/{a['format']}#{sid}", native=f'/native#{nid}'),
                draft=dict(headline=pick['headline'], other_headlines=[h['headline'] for h in hl[1:6]], words=pg.get('words'),
                           sections=[dict(title=x.get('subhead') or x.get('key'), text=x.get('text')) for x in pg.get('sections') or []]))


def _pre_slots(a):
    d = call('GET', f"/api/pre/{a['presell_id']}")
    have = {v.get('slot') for v in (d.get('images') or {}).values() if v.get('state') in ('done', 'generating') and v.get('use', True)}
    secs = (d.get('page') or {}).get('sections') or []
    want = [(s['key'], s['image']) for s in secs if s.get('image') and s['key'].startswith('item') and s['key'] not in have]
    if d.get('kind') == 'advertorial':
        want = [(s['key'], s['image']) for s in secs if s.get('image') and s['key'] not in have and s['key'] not in ('faq', 'guarantee', 'close')]
    return d, want


def presell_img_quote(a):
    d, want = _pre_slots(a)
    est = call('GET', '/api/pre/meta').get('img_est') or 0.09
    return len(want) * est, f'{len(want)} page images on Kie'


def presell_imgs(a):
    d, want = _pre_slots(a)
    for k, pr in want:
        call('POST', f"/api/pre/{a['presell_id']}/image", dict(slot=k, prompt=pr))
    wait(f"/api/pre/{a['presell_id']}", lambda d: not any(v.get('state') == 'generating' for v in (d.get('images') or {}).values()),
         every=8, what='images', limit=1200)
    return dict(links=dict(a['links'], preview=f"/api/pre/{a['presell_id']}/preview"))


# VOICEOVER: hooks+body from the research -> storyboard (real Celani footage) -> [paid ElevenLabs credits] render
def vo_draft(a):
    r = call('POST', '/api/sg/hooks', dict(avatar=_avatar(a), angle=_focus(a), seconds=int(a.get('secs') or 45),
                                           type=a.get('ad_type') or 'general', awareness=a.get('awareness') or 'problem', emotion=a.get('emotion', '')))
    res = r.get('result') or {}
    hooks = [h for h in res.get('hooks') or [] if h.get('spoken')]
    body = [x for x in res.get('body') or [] if x.strip()]
    if not hooks or not body:
        raise RuntimeError('the script writer came back empty')
    sb = call('POST', '/api/plan', dict(hook=hooks[0]['spoken'], box=hooks[0].get('on_screen', ''), lines=body, angle=a['idea'], format='cna',
                                       alts=[dict(hook=h['spoken'], box=h.get('on_screen', '')) for h in hooks[1:3]]))
    return dict(sg_id=r['id'], storyboard=sb, links=dict(open='/'),
                draft=dict(hooks=[dict(spoken=h['spoken'], on_screen=h.get('on_screen')) for h in hooks[:3]], body=body,
                           note='Hook A/B/C each get their own cut; body is shared. Clips are real Celani footage picked line by line.'))


def vo_quote(a):
    sb = a['storyboard']
    q = call('POST', '/api/quote', dict(hook=sb['hook'], lines=sb['lines'], alts=sb.get('alts') or [], voice=a.get('voice') or 'narrator'))
    a2 = load(a['id']); a2['vo_credits'] = q.get('max_credits'); save(a2)
    usd = round((q.get('max_credits') or 0) / 1000 * 0.30, 2)            # ElevenLabs ~ $0.30 per 1k credits on the current plan
    return (usd if q.get('max_credits') else 0), f"ElevenLabs voiceover, about {q.get('max_credits')} credits"


def vo_render(a):
    sb = a['storyboard']
    j = call('POST', '/api/render', dict(hook=sb['hook'], lines=sb['lines'], alts=sb.get('alts') or [], voice=a.get('voice') or 'narrator',
                                         approved_credits=int(a.get('vo_credits') or 0), title=a['idea'][:60], by='Grokbot', format='cna'))
    jid = j.get('id') or j.get('jid')
    wait(f'/api/jobs/{jid}', lambda d: ('failed ' + str(d.get('error', ''))) if d.get('state') == 'failed' else d.get('state') == 'done',
         every=10, what='render', limit=2400)
    return dict(job_id=jid, links=dict(open=f'/#edit={jid}', video=f'/api/jobs/{jid}/video'))


# YAPPER / PODCAST: script -> [paid] face -> [paid] takes -> stitch
def talk_draft(a):
    mode = 'ugc' if a['format'] == 'yapper' else 'podcast'
    d = call('POST', '/api/talk/new', dict(concept=_focus(a), mode=mode, secs=int(a.get('secs') or 40)))
    pid = d['id']
    call('POST', f'/api/talk/{pid}/script', dict(concept=_focus(a), notes=a.get('notes', ''), research_avatar=_map_avatar(a), secs=int(a.get('secs') or 40)))
    d = wait(f'/api/talk/{pid}', talk_done('script'), what='script', limit=600)
    import refs
    used = [x['title'] for x in sorted([r for r in refs.summary(a['format']) if not r['off']], key=lambda r: -(r['days'] or 0))[:3]]
    return dict(talk_id=pid, links=dict(open=f"/{a['format']}?p={pid}"),
                draft=dict(references_used=used, title=d.get('title'), character=(d.get('char') or {}).get('desc'), setting=(d.get('set') or {}).get('desc'),
                           lines=[l.get('text') for l in d.get('lines') or []]))


def talk_face_quote(a):
    d = call('GET', f"/api/talk/{a['talk_id']}")
    return (0 if (d.get('char') or {}).get('file') else 0.06), 'the creator face (2 options)'


def talk_face(a):
    call('POST', f"/api/talk/{a['talk_id']}/avatars", dict(n=2))
    wait(f"/api/talk/{a['talk_id']}", talk_done('avatars'), what='faces', limit=600)
    d = call('GET', f"/api/talk/{a['talk_id']}")
    if d.get('mode') == 'podcast':
        try:
            wait(f"/api/talk/{a['talk_id']}", lambda d: talk_done('angle2')(d) or 'angle2' not in (d.get('jobs') or {}), what='second angle', limit=600)
        except Exception:
            pass
    return {}


def talk_takes_quote(a):
    import talk
    d = talk.update(a['talk_id'], lambda x: x.update(clips=talk.plan_takes(x)))
    todo = [c for c in d['clips'] if not c['versions']]
    return round(sum(talk.take_price(d, c['secs']) for c in todo), 2), f'{len(todo)} talking takes'


def talk_takes(a):
    q, _ = talk_takes_quote(a)
    r = call('POST', f"/api/talk/{a['talk_id']}/takes", dict(approved_usd=q + 0.05))

    def done(d):
        js = {k: v for k, v in (d.get('jobs') or {}).items() if k.startswith('take_')}
        if any(v.get('state') == 'running' for v in js.values()):
            return False
        bad = [k for k, v in js.items() if v.get('state') == 'failed']
        return ('failed ' + ', '.join(bad)) if bad and any(not c['versions'] for c in d['clips']) else True
    wait(f"/api/talk/{a['talk_id']}", done, every=10, what='takes', limit=2400)
    call('POST', f"/api/talk/{a['talk_id']}/stitch")
    wait(f"/api/talk/{a['talk_id']}", talk_done('stitch'), what='stitch', limit=1200)
    return dict(links=dict(a['links'], storyboard=f"/api/talk/{a['talk_id']}/storyboard"))


# DRAMA (scene by scene): brief -> outline (free) -> [paid] every act -> stitch
def drama_draft(a):
    d = call('POST', '/api/sc/new', dict(brief=_focus(a), secs=int(a.get('secs') or 45), look=a.get('look') or 'phone', product=True))
    pid = d['id']
    d = wait(f'/api/sc/{pid}', talk_done('outline'), what='outline', limit=900)
    return dict(talk_id=pid, links=dict(open=f'/drama?p={pid}'),
                draft=dict(title=d.get('title'), scenes=[dict(n=c.get('n'), act=c.get('act'), secs=c.get('secs'), line=c.get('text'),
                                                              action=(c.get('prompt') or '')[:300]) for c in d.get('clips') or []]))


def drama_quote(a):
    d = call('GET', f"/api/sc/{a['talk_id']}")
    rate = d.get('rate') or 0.1
    todo = [c for c in d['clips'] if not c['versions']]
    return round(sum(c['secs'] for c in todo) * rate, 2), f'{len(todo)} scenes on {d.get("model")}'


def drama_make(a):
    pid = a['talk_id']
    wait(f'/api/sc/{pid}', lambda d: all(v.get('img') or v.get('state') == 'failed' for v in (d.get('castinfo') or {}).values()),
         every=8, what='cast pictures', limit=900)
    d = call('GET', f'/api/sc/{pid}')
    for act in sorted({int(c.get('act') or 1) for c in d['clips'] if not c['versions']}):
        est = round(sum(c['secs'] for c in d['clips'] if int(c.get('act') or 1) == act and not c['versions']) * (d.get('rate') or 0.1), 2)
        call('POST', f'/api/sc/{pid}/act/{act}/generate', dict(approved_usd=est + 0.05))

    def done(d):
        js = {k: v for k, v in (d.get('jobs') or {}).items() if k.startswith('scene_')}
        if any(v.get('state') == 'running' for v in js.values()):
            return False
        return True if all(c['pick'] >= 0 for c in d['clips']) else 'failed some scenes did not render; re-roll them in the Drama tab'
    wait(f'/api/sc/{pid}', done, every=12, what='scenes', limit=3600)
    call('POST', f'/api/sc/{pid}/stitch')
    wait(f'/api/sc/{pid}', talk_done('stitch'), what='stitch', limit=1200)
    return {}


# ANIMATION (Pixar / claymation): script (free) -> [paid] cast -> [paid] shots -> render
def anim_draft(a):
    d = call('POST', '/api/drama/script', dict(avatar=a.get('audience') or 'dog', seconds=int(a.get('secs') or 60), idea=_focus(a),
                                              offer='3 FREE gifts with every order', style=a.get('style') or 'pixar', format=a.get('anim_format') or 'narrator',
                                              research_avatar=_map_avatar(a), angle=a['idea']))
    s = d.get('script') or {}
    return dict(drama_id=d['id'], links=dict(open=f"/animation#{d['id']}"),
                draft=dict(title=s.get('title'), cast=[c.get('name') for c in s.get('cast') or []],
                           shots=[dict(n=x.get('n'), line=x.get('line') or x.get('vo') or x.get('text'), see=(x.get('action') or x.get('visual') or '')[:200])
                                  for x in s.get('shots') or []]))


def anim_cast_quote(a):
    q = call('POST', f"/api/drama/{a['drama_id']}/cast/quote")
    return q.get('usd') or 0, f"{q.get('images')} character pictures"


def anim_cast(a):
    q = call('POST', f"/api/drama/{a['drama_id']}/cast/quote")
    call('POST', f"/api/drama/{a['drama_id']}/cast", dict(approved_usd=(q.get('usd') or 0) + 0.05))
    wait(f"/api/drama/{a['drama_id']}", lambda d: all((d['cast'].get(c['name']) or {}).get('character_id') or (d['cast'].get(c['name']) or {}).get('state') == 'failed'
                                                       for c in d['script']['cast']), every=8, what='cast', limit=1200)
    return {}


def anim_shots_quote(a):
    q = call('POST', f"/api/drama/{a['drama_id']}/shots/quote", dict(model=a.get('model') or 'seedance25'))
    return q.get('usd') or 0, f"{q.get('shots') or q.get('n') or ''} animated shots".strip()


def anim_shots(a):
    q = call('POST', f"/api/drama/{a['drama_id']}/shots/quote", dict(model=a.get('model') or 'seedance25'))
    call('POST', f"/api/drama/{a['drama_id']}/shots", dict(approved_usd=(q.get('usd') or 0) + 0.05, model=a.get('model') or 'seedance25'))
    wait(f"/api/drama/{a['drama_id']}", lambda d: all((d['shots'].get(str(s['n'])) or {}).get('state') in ('done', 'failed') for s in d['script']['shots']),
         every=12, what='shots', limit=3600)
    d = call('GET', f"/api/drama/{a['drama_id']}")
    call('POST', f"/api/drama/{a['drama_id']}/render", dict(allow_missing=True, tts_credits=4000, music='safe'))
    wait(f"/api/drama/{a['drama_id']}", lambda d: ('failed ' + str((d.get('render') or {}).get('error', ''))) if (d.get('render') or {}).get('state') == 'failed'
         else (d.get('render') or {}).get('state') == 'done', every=10, what='render', limit=2400)
    return {}


# SONG: lyrics (free) -> [paid] character + song -> scenes -> [paid] frames + clips -> render
def song_draft(a):
    d = call('POST', '/api/songad/new', dict(avatar=_avatar(a), focus=_focus(a), native_id=a.get('native_id') or None))
    sid = d['id']
    d = wait(f'/api/songad/{sid}', job_done, what='lyrics', limit=600)
    return dict(song_id=sid, links=dict(open=f'/song#{sid}'), draft=dict(title=d.get('title'), style=d.get('style'), lyrics=d.get('lyrics')))


def song_a_quote(a):
    return 0.35, 'the character picture and the song (2 takes)'


def song_a(a):
    sid = a['song_id']
    d = call('GET', f'/api/songad/{sid}')
    call('POST', f'/api/songad/{sid}/character', dict(desc=a.get('character') or (d.get('character') or {}).get('desc') or
                                                     'a warm 60-year-old pet owner in her lived-in living room with her dog'))
    wait(f'/api/songad/{sid}', job_done, what='character', limit=900)
    call('POST', f'/api/songad/{sid}/song')
    d = wait(f'/api/songad/{sid}', lambda d: job_done(d) and bool((d.get('song') or {}).get('takes')), every=10, what='song', limit=1500)
    call('POST', f'/api/songad/{sid}/pick', dict(take=0))
    call('POST', f'/api/songad/{sid}/scenes')
    wait(f'/api/songad/{sid}', lambda d: job_done(d) and bool(d.get('scenes')), what='scenes', limit=900)
    return {}


def song_b_quote(a):
    f = call('POST', f"/api/songad/{a['song_id']}/quote", dict(what='frames'))
    c = call('POST', f"/api/songad/{a['song_id']}/quote", dict(what='clips'))
    return (f.get('usd') or 0) + (c.get('usd') or 0), f"{f.get('count')} frames + {c.get('count')}s of animated clips"


def song_b(a):
    sid = a['song_id']
    f = call('POST', f'/api/songad/{sid}/quote', dict(what='frames'))
    call('POST', f'/api/songad/{sid}/frames', dict(approved_usd=(f.get('usd') or 0) + 0.05))
    wait(f'/api/songad/{sid}', job_done, every=10, what='frames', limit=1800)
    c = call('POST', f'/api/songad/{sid}/quote', dict(what='clips'))
    call('POST', f'/api/songad/{sid}/clips', dict(approved_usd=(c.get('usd') or 0) + 0.05))
    wait(f'/api/songad/{sid}', job_done, every=12, what='clips', limit=3600)
    call('POST', f'/api/songad/{sid}/render')
    wait(f'/api/songad/{sid}', lambda d: job_done(d) and (d.get('render') or {}).get('state') in ('done', None) and bool((d.get('render') or {}).get('file')),
         every=10, what='render', limit=2400)
    return {}


PIPES = {
    'native': [('free', 'draft', native_draft)],
    'listicle': [('free', 'draft', presell_draft), ('paid', 'images', presell_img_quote, presell_imgs)],
    'advertorial': [('free', 'draft', presell_draft), ('paid', 'images', presell_img_quote, presell_imgs)],
    'voiceover': [('free', 'draft', vo_draft), ('paid', 'voice + render', vo_quote, vo_render)],
    'yapper': [('free', 'draft', talk_draft), ('paid', 'face', talk_face_quote, talk_face), ('paid', 'takes', talk_takes_quote, talk_takes)],
    'podcast': [('free', 'draft', talk_draft), ('paid', 'face', talk_face_quote, talk_face), ('paid', 'takes', talk_takes_quote, talk_takes)],
    'drama': [('free', 'draft', drama_draft), ('paid', 'scenes', drama_quote, drama_make)],
    'animation': [('free', 'draft', anim_draft), ('paid', 'cast', anim_cast_quote, anim_cast), ('paid', 'shots + render', anim_shots_quote, anim_shots)],
    'song': [('free', 'draft', song_draft), ('paid', 'character + song', song_a_quote, song_a), ('paid', 'frames + clips + render', song_b_quote, song_b)],
}


def view(a, base):
    out = {k: a.get(k) for k in ('id', 'format', 'idea', 'stage', 'current', 'error', 'quote_usd', 'quote_for', 'draft', 'created', 'updated', 'spent_usd')}
    out['links'] = {k: base + v for k, v in (a.get('links') or {}).items()}
    out['steps'] = [dict(name=s[1], paid=s[0] == 'paid', status='done' if i < a['step'] else ('next' if i == a['step'] else 'later'))
                    for i, s in enumerate(PIPES[a['format']])]
    out['log'] = (a.get('log') or [])[-8:]
    out['next'] = {'review': 'Show Benson the draft and your Zakaria score. Then POST /approve (after his yes on the price), /revise with notes, or stop.',
                   'needs_approval': f"Ask Benson: approve about ${a.get('quote_usd')} for {a.get('quote_for')}? On his yes, POST /approve with approved_usd.",
                   'working': 'Wait 30-60 seconds and GET again.', 'done': 'Send Benson the open link.',
                   'failed': 'Tell Benson what failed (error) and send the open link so he can finish it in the app.'}.get(a.get('stage'), '')
    return out


def _base(req):
    return str(req.base_url).rstrip('/').replace('http://', 'https://')


# ---------------- routes ----------------
@router.get('/api/grok/guide', response_class=PlainTextResponse)
def r_guide(req: Request):
    _need(req)
    return open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'agent_guide.md')).read()


@router.get('/api/grok/options')
def r_options(req: Request):
    _need(req)
    import scriptgen
    av = [dict(id=x['id'], name=x['name']) for x in scriptgen.research_store()['avatars']]
    natives = call('GET', '/api/pre/natives')[:15]
    return dict(formats=FORMATS, avatars=av, voices=['narrator', 'erin'],
                designs=dict(listicle=['hacks (Pet Owner Hacks, the lp1 look)', 'classic'], advertorial=['insider (Home Health Insider look)', 'classic']),
                recent_native_ads=[dict(id=n['id'], title=n.get('title'), words=n.get('words')) for n in natives],
                iterations=dict(sources=['ours', 'competitor'], reword_levels=['light', 'medium'], reword_versions=[1, 2],
                                picks=list(__import__('griter').PICKS), count=[1, 2, 3, 4], max_images_per_step=__import__('griter').MAX_IMAGES,
                                product_modes=list(__import__('griter').PRODUCT_MODES), text_on_image=list(__import__('griter').TEXT_MODES),
                                shapes=list(__import__('griter').SHAPES), usd_per_image=__import__('iter').IMG_USD))


@router.post('/api/grok/ads')
async def r_new(req: Request):
    _need(req)
    b = await req.json()
    fmt = str(b.get('format') or '').lower()
    if fmt not in FORMATS:
        raise HTTPException(400, f'format must be one of {FORMATS}')
    idea = str(b.get('idea') or '').strip()
    if len(idea) < 15 and not b.get('native_id') and not b.get('concept_id'):
        raise HTTPException(400, 'describe the idea in a sentence or two (who, the smell, what they tried, the moment)')
    aid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    keep = ('avatar', 'secs', 'voice', 'native_id', 'design', 'notes', 'awareness', 'emotion', 'framework', 'style', 'audience', 'look', 'character',
            'ad_type', 'anim_format', 'model', 'concept_id', 'brief')
    if b.get('concept_id') and not b.get('brief'):
        import roadmap
        row = next((r for r in roadmap._load()['rows'] if r.get('id') == b['concept_id'] or r.get('batch') == b['concept_id']), None)
        if not row:
            raise HTTPException(404, 'no concept with that id or code')
        b['brief'] = _brief_from_row(row)
        b['concept_id'] = row.get('id')
        b.setdefault('avatar', row.get('avatar'))
        idea = idea or f"{row.get('concept','')}: {row.get('angle','')}"
    if b.get('brief'):
        b['brief'] = str(b['brief'])[:12000]
    a = dict(id=aid, format=fmt, idea=idea, created=time.time(), step=0, stage='working', log=[], approved={},
             **{k: b[k] for k in keep if b.get(k) not in (None, '')})
    save(a)
    start(aid)
    return view(load(aid), _base(req))


@router.get('/api/grok/ads')
def r_list(req: Request):
    _need(req)
    out = []
    for f in sorted(os.listdir(ADIR), reverse=True)[:30]:
        if f.endswith('.json'):
            try:
                a = json.load(open(f'{ADIR}/{f}'))
                out.append(dict(id=a['id'], format=a['format'], idea=a['idea'][:120], stage=a.get('stage'), quote_usd=a.get('quote_usd')))
            except Exception:
                pass
    return out


@router.get('/api/grok/ads/{aid}')
def r_get(req: Request, aid: str):
    _need(req)
    return view(load(aid), _base(req))


@router.post('/api/grok/ads/{aid}/approve')
async def r_approve(req: Request, aid: str):
    """Benson said yes to the quoted price: continue to the next stop. Before a paid step the job is 'needs_approval';
    at 'review' (draft ready) this quotes the next paid step first, so the price is always seen before money is spent."""
    _need(req)
    b = await req.json()
    a = load(aid)
    if a['stage'] == 'review':
        a['stage'] = 'working'; save(a); start(aid)        # computes the quote, stops at needs_approval
        return view(load(aid), _base(req))
    if a['stage'] != 'needs_approval':
        raise HTTPException(400, f"nothing to approve (stage is {a['stage']})")
    usd = float(b.get('approved_usd') or 0)
    if usd + 0.01 < float(a.get('quote_usd') or 0):
        raise HTTPException(400, f"approve at least ${a.get('quote_usd')} (what Benson said yes to)")
    a.setdefault('approved', {})[str(a['step'])] = usd
    a['spent_usd'] = round(float(a.get('spent_usd') or 0) + usd, 2)
    a['stage'] = 'working'
    save(a)
    start(aid)
    return view(load(aid), _base(req))


@router.post('/api/grok/ads/{aid}/revise')
async def r_revise(req: Request, aid: str):
    """rewrite the free draft with Benson's notes (only before money is spent)"""
    _need(req)
    b = await req.json()
    a = load(aid)
    if a['step'] > 1 or a['stage'] not in ('review', 'needs_approval', 'failed'):
        raise HTTPException(400, 'the draft can only be rewritten before any paid step; open the link and edit it in the app')
    notes = str(b.get('notes') or '').strip()
    if not notes:
        raise HTTPException(400, 'say what to change')
    a.update(notes=((a.get('notes') or '') + '\n' + notes).strip(), step=0, stage='working', draft=None, error=None, approved={})
    if b.get('idea'):
        a['idea'] = str(b['idea'])
    if a['format'] in ('listicle', 'advertorial') and not b.get('rewrite_native'):
        pass
    else:
        a.pop('native_id', None) if a['format'] in ('listicle', 'advertorial') else None
    save(a)
    start(aid)
    return view(load(aid), _base(req))


@router.post('/api/grok/ads/{aid}/stop')
def r_stop(req: Request, aid: str):
    _need(req)
    return view(upd(aid, stage='stopped'), _base(req))


_BOOT = time.time()


def _resume():
    """after an app restart: free steps start again; a paid step that was running is never re-run (no double spend)"""
    time.sleep(20)
    for f in os.listdir(ADIR):
        if not f.endswith('.json'):
            continue
        try:
            a = json.load(open(f'{ADIR}/{f}'))
            if a.get('stage') != 'working' or (a.get('updated') or 0) >= _BOOT:   # started after this boot: its own thread is running it
                continue
            st = PIPES[a['format']][a['step']] if a['step'] < len(PIPES[a['format']]) else None
            if st and st[0] == 'free':
                note(a['id'], 'the app restarted; starting this step again')
                start(a['id'])
            elif st and (a.get('approved') or {}).get(str(a['step'])) is not None and a.get('current') == st[1]:
                upd(a['id'], stage='failed', error=f"the app restarted while '{st[1]}' was running; open the link to see what finished (nothing was re-run, so nothing was paid twice)")
            else:
                start(a['id'])                       # it was only quoting; quoting is free
        except Exception as e:
            print('[grok] resume', f, e, flush=True)


threading.Thread(target=_resume, daemon=True).start()


AWARE = ('Unaware', 'Problem Aware', 'Solution Aware', 'Product Aware', 'Most Aware')


@router.post('/api/grok/concepts')
async def r_concept(req: Request):
    """Grokbot's research brief -> a Concept Roadmap row (next C### code), so it shows in every tab's concept dropdown
    and any ad can be built on it (POST /api/grok/ads with concept_id)."""
    _need(req)
    b = await req.json()
    for f in ('concept', 'avatar', 'angle', 'awareness'):
        if not str(b.get(f) or '').strip():
            raise HTTPException(400, 'a concept needs: concept (name), avatar, angle, awareness')
    aw = next((x for x in AWARE if x.lower() == str(b['awareness']).strip().lower()), None)
    if not aw:
        raise HTTPException(400, f'awareness must be one of {AWARE}')
    import roadmap
    quotes = [dict(t=str(q.get('t') or q.get('quote') or '')[:300], src=str(q.get('src') or q.get('url') or '')[:300], theme=str(q.get('theme') or ''), n=q.get('n'))
              for q in (b.get('quotes') or []) if isinstance(q, dict) and (q.get('t') or q.get('quote'))][:12]
    tables = {}
    for key, title in (('failed', 'Failed solutions'), ('objections', 'Objections'), ('beliefs', 'Beliefs'), ('fears', 'Fears'), ('triggers', 'Triggers'), ('desires', 'Desires')):
        rows = []
        for x in (b.get(key) or [])[:8]:
            rows.append(dict(theme=str(x.get('theme') if isinstance(x, dict) else x)[:200], n=(x.get('n') if isinstance(x, dict) else 0) or 0,
                             q=str(x.get('q') or x.get('quote') or '') if isinstance(x, dict) else ''))
        if rows:
            tables[title] = rows
    hooks = [dict(hook=str(h.get('hook') or '')[:200], bridge=str(h.get('bridge') or '')[:200]) for h in (b.get('hooks') or []) if isinstance(h, dict)][:6]
    name = str(b['concept'])[:80]
    ctx = dict(code='', name=name, avatar=str(b['avatar'])[:60], avatar_name=str(b.get('avatar_name') or b['avatar'])[:80], persona=str(b.get('persona') or '')[:300],
               awareness=aw, core=str(b.get('core') or '')[:300], belief=str(b.get('belief') or '')[:300], big_idea=str(b['angle'])[:400],
               emotion=str(b.get('emotion') or '')[:120], lead=str(b.get('lead') or b['angle'])[:400],
               sheet=[['Avatar', str(b.get('avatar_name') or b['avatar'])], ['Who', str(b.get('persona') or '')], ['Angle', str(b['angle'])], ['Awareness', aw],
                      ['Core desire or fear', str(b.get('core') or '')]],
               quotes=quotes, tables=tables, hooks=hooks, angles=[str(x)[:200] for x in (b.get('angles') or [])][:6],
               watchouts=[str(x)[:240] for x in (b.get('watchouts') or [])][:8], sources=[str(x)[:300] for x in (b.get('sources') or [])][:20], grok=True)
    with roadmap._lock:
        d = roadmap._load()
        code = roadmap._next_code(d['rows'])
        ctx['code'] = code
        r = roadmap._clean(dict(status='Working', batch=code, concept=name, avatar=str(b['avatar'])[:60], persona=ctx['persona'], angle=ctx['big_idea'],
                                awareness=aw, type='💡 Ideation', creator='', brief=str(b.get('brief_url') or ''),
                                why=str(b.get('why') or 'Built by the creative strategist (Grokbot) from fresh research.')[:500], context=ctx))
        d['rows'].insert(0, r)
        roadmap._save(d)
    return dict(code=code, concept_id=r.get('id'), concept=name, open=_base(req) + '/roadmap')


@router.get('/api/grok/concepts')
def r_concepts(req: Request):
    _need(req)
    import roadmap
    return [dict(code=r.get('batch'), concept_id=r.get('id'), concept=r.get('concept'), avatar=r.get('avatar'), awareness=r.get('awareness'), status=r.get('status'))
            for r in roadmap._load()['rows'][:40]]


@router.get('/api/grok/refs')
def r_refs(req: Request, format: str = ''):
    """the winning reference ads (from the swipe folders) the Studio feeds its writer for each format"""
    _need(req)
    import refs
    d = refs.load()
    return dict(items=[dict(format=x['format'], title=x['title'], days=x.get('days'), video_url=x.get('video_url'), doc_url=x.get('doc_url'),
                            hook=(x.get('sections') or {}).get('hook', '')[:600], beats=(x.get('sections') or {}).get('beats', '')[:900],
                            watched=x.get('watch', '')[:1500])
                       for x in d['items'] if (not format or x['format'] == format) and not x.get('off')],
                notes=(d.get('notes') or {}).get(format, '')[:2000] if format else '')
