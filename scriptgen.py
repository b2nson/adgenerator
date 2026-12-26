"""Script generator for the Script ads page (the /video-ad-script-creator skill, built into the app).

Pulls the chosen avatar's research straight from the Celani Research Map (Reddit mining + buyer surveys), then Gemini writes
6 different hooks + one universal hold body in the skill's method. Benson edits and picks 1-3 hooks, it writes a bridge for each
that flows into the body, and each version drops into the Script card for editing and the storyboard.
"""
import os, json, re, time, uuid, threading, urllib.request, urllib.parse, http.cookiejar
from fastapi import APIRouter, Request, HTTPException
import picker

router = APIRouter()
DATA = os.environ.get('ADGEN_DATA', '/data')
SDIR = DATA + '/scripts'
os.makedirs(SDIR, exist_ok=True)
RM = 'https://research-map-production.up.railway.app'
_ctx = {}
_CACHE = {'t': 0, 'store': None}
_LOCK = threading.Lock()


def init(need, keys):
    _ctx.update(need=need, keys=keys)


# ---------------- research map ----------------
def research_store(force=False):
    with _LOCK:
        if _CACHE['store'] and not force and time.time() - _CACHE['t'] < 600:
            return _CACHE['store']
        pw = _ctx['keys']().get('research_pass')
        if not pw:
            raise HTTPException(400, 'Add the Research Map passcode in Settings first')
        cj = http.cookiejar.CookieJar()

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj), NoRedirect)
        try:
            op.open(urllib.request.Request(RM + '/login', data=urllib.parse.urlencode({'pass': pw}).encode()), timeout=30)
        except urllib.error.HTTPError as e:
            if e.code != 303:
                raise HTTPException(400, f'Research Map login failed ({e.code}); check the passcode in Settings')
        r = op.open(RM + '/api/store?lite=1', timeout=60)
        st = json.load(r)
        _CACHE.update(t=time.time(), store=st)
        return st


def avatars():
    st = research_store()
    cnt = {}
    for it in st['items']:
        cnt[it['avatar']] = cnt.get(it['avatar'], 0) + 1
    return [dict(id=a['id'], name=a['name'], lines=cnt.get(a['id'], 0)) for a in st['avatars'] if a['id'] != 'buyers']


LENS_TOP = {'language': 8, 'fears': 6, 'desires': 6, 'failed': 7, 'emotions': 6, 'triggers': 5, 'beliefs': 6, 'objections': 5,
            'behaviors': 4, 'benefits': 4, 'mechanisms': 4, 'avatars': 3}


def digest(avatar, angle=''):
    """the avatar's strongest research lines (+ buyer survey lines), ranked by how many people said it, with real quotes"""
    st = research_store()
    words = set(re.findall(r'[a-z]{4,}', (angle or '').lower()))
    out, refs = [], {}
    def rel(it):
        hay = (it.get('theme', '') + ' ' + ' '.join(q.get('t', '') for q in it.get('quotes', []))).lower()
        return sum(1 for w in words if w in hay)
    for who, tag in ((avatar, 'R'), ('buyers', 'B')):
        items = [it for it in st['items'] if it['avatar'] == who]
        by = {}
        for it in items:
            by.setdefault(it['lens'], []).append(it)
        for lens, its in by.items():
            k = LENS_TOP.get(lens, 4) if who == avatar else 3
            its.sort(key=lambda it: (rel(it) * 1000 + (it.get('n') or 0)), reverse=True)
            for it in its[:k]:
                rid = f'{tag}{len(refs) + 1}'
                qs = sorted(it.get('quotes', []), key=lambda q: -(q.get('up') or 0))[:3]
                refs[rid] = dict(theme=it.get('theme'), lens=lens, n=it.get('n'), who='buyers' if who == 'buyers' else 'reddit',
                                 quotes=[dict(t=q.get('t', '')[:280], up=q.get('up'), src=q.get('src'), url=q.get('url')) for q in qs])
                qtxt = ' | '.join(f'"{q["t"][:220]}"' + (f' ({q["up"]} upvotes)' if q.get('up') else '') for q in refs[rid]['quotes'])
                out.append(f"[{rid}] {('BUYER SURVEY ' if who == 'buyers' else '')}{lens.upper()} · {it.get('theme')} · said by {it.get('n')} · {qtxt}")
    try:                                                  # 11-13 avatar file (Zakaria's masterclass deep dive) leads the research
        import avatarfile
        af = avatarfile.text(avatar)
    except Exception as e:
        print('[digest] avatar file failed', e, flush=True)
        af = ''
    return ((af + '\n\nRESEARCH LINES:\n') if af else '') + '\n'.join(out), refs


# ---------------- the skill, condensed ----------------
SKILL = """You are an elite direct-response video ad copywriter (Eugene Schwartz, Breakthrough Advertising). Copy is not written, it is
assembled from the research. You are channeling desire that already exists toward the product, not inventing it.
COLD TRAFFIC: the viewer does not know Celani, is not shopping and will scroll in 1 second. Never open with the brand, the product or
features (except for product aware / most aware audiences, who already know it). The first 3 seconds are about THEIR world: mirror their inner world so they think "how did they know?", or hijack an
interest they already love, then bridge.
AD TYPES: GENERAL = brand-told mini-documentary (fascinating fact/story > tension > revelation > bridge to their life > product as the
modern answer). ORGANIC = looks like a real person sharing a discovery in their own words ("okay so...", "I was like, okay but why
though?", "wish someone told me sooner"), benefits mentioned almost by accident.
HOOKS: each targets a DIFFERENT emotional trigger (fear, recognition, curiosity, anger at fake fixes, shame, desire, identity), calls
out the right buyer, passes the test of emotional intensity + personal relevance + curiosity gap, and works with the same body.
Lead with exact moments from their life, challenge what they believe, plot-twist turning points, honest power words (truth, hidden,
mistake, actually). If you promise something, deliver it.
BODY (universal hold): validate the struggle in their words, sit in the problem, name the failed fixes and WHY they fail, a belief ladder
(gradualization: an accepted truth > small logical step > mechanism > product), identification (who they get to be), intensify the
desire from several angles (functional > emotional > social > identity), a mechanism that shows how it works, risk-free first step,
emotional CTA. Open loops and close them.
VOICE: sounds spoken, not written. One clear narrator. Short plain words, contractions, natural rhythm. No stitched strangers' quotes,
no fake-human tics, no em dashes, no hyphens inside sentences. Use only feeling words the research shows they use."""

PRODUCT = """PRODUCT: the Celani Odor Gun, a cordless handheld nano-mist sprayer. APPROVED CLAIMS (use this wording or plainly close to it):
- Nano-mist carries an enzyme formula deep into the fabric, and the enzymes break down the odor on a molecular level (urine, skin
  flakes, drool, dander), so the smell has nothing to come back from.
- Gets the smell out for good, even on old spots you gave up on. After, the room smells like nothing.
- Real features: brass nozzle, Deep and Fine mist settings, 300 ml tank, USB-C charging, 2 x 240 ml bottles of formula included.
- Cat pee doesn't fade, it gets worse: bacteria keep feeding on it and it sinks deeper into the couch.
- Sprays and candles only cover it up or sit on the top fibers; nothing stays wet, no scrubbing.
- Guarantee: 30-day money-back guarantee (return required). Offer: $100 for the Celani Odor Gun with 2 bottles of the enzyme formula, plus a free pet hair brush glove and a pack of activated charcoal bags.
BANNED: UV, blue light doing anything to odor, disinfect/sanitize/kill germs, "in 3 seconds", "100% safe", medical/health claims,
"vet recommended" / "doctor approved" / "clinically proven" (a vet or doctor CHARACTER in the story is fine), studies or statistics, made-up customer counts. Anything you cannot back with
the approved claims above: mark it NEEDS PROOF in the claims check instead of writing it as fact."""

AWARE = {'unaware': 'UNAWARE: they do not think of it as a solvable problem. Enter through a story, fact or identity, reveal the problem.',
         'problem': 'PROBLEM AWARE: they know the smell and hate it but do not know a real fix exists. Agitate, then the mechanism.',
         'solution': 'SOLUTION AWARE: they know sprays, enzyme cleaners, odor guns exist and are skeptical. Lead with why the others fail, then the unique mechanism.',
         'product': 'PRODUCT AWARE: they have seen the Celani Odor Gun (likely in our ads or on the site) but have not bought. They doubt it works on THEIR smell, '
                    'or that it beats the cheaper odor guns. Hooks may name the product. Answer the main objection with the mechanism and proof '
                    '(buyer survey words), what makes it different (the enzymes break down the odor on a molecular level, the mist reaches where sprays cannot), and remove the risk.',
         'most': 'MOST AWARE: they know it, want it, and are waiting for the right deal or a nudge. Lead with the product and the offer (3 free gifts, '
                 '30-day money-back guarantee), a fast reminder of the payoff in buyer words, and urgency. Short and direct.'}
LATE = ('product', 'most')


_BUSY, _LAST_OK = {}, []


def _loads(t):
    """model JSON with the usual slips repaired: code fences, raw newlines/tabs in strings, trailing commas"""
    t = t.strip()
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t)
    try:
        return json.loads(t, strict=False)
    except ValueError:
        t2 = re.sub(r',\s*([}\]])', r'\1', t)
        i, j = t2.find('{'), t2.rfind('}')
        return json.loads(t2[i:j + 1] if i >= 0 and j > i else t2, strict=False)


def _gem(prompt, temperature=0.9):
    ks = [x for x in (picker._key('gemini2'), picker._key('gemini')) if x]
    if not ks:
        raise HTTPException(400, 'no Gemini key in Settings')
    last = None
    # Gemini 503s ("overloaded") come in waves: more attempts across models, waiting longer between them
    chain = ['gemini-3.6-flash', 'gemini-3-flash-preview', 'gemini-3.8-flash', 'gemini-3.5-flash', 'gemini-pro-latest',
             'gemini-3.7-flash', 'gemini-3.1-pro-preview', 'gemini-3-flash-preview', 'gemini-3.6-flash', 'gemini-flash-latest']
    # models that just returned 503 sit out for 5 minutes, so the next call goes straight to one that is answering
    now = time.time()
    fresh = [m for m in chain if now - _BUSY.get(m, 0) > 300]
    ok_first = [m for m in dict.fromkeys([_LAST_OK[0]] if _LAST_OK and _LAST_OK[0] in fresh else [])]
    chain = (ok_first + [m for m in fresh if m not in ok_first] + [m for m in chain if m not in fresh])[:10] if fresh else chain
    for attempt, m in enumerate(chain):
        gc = dict(responseMimeType='application/json', temperature=temperature, maxOutputTokens=16000)
        if '3.' in m:
            gc['thinkingConfig'] = {'thinkingLevel': 'medium' if attempt == 0 else 'low'}
        t0 = time.time()
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={ks[attempt % len(ks)]}',
                                         data=json.dumps(dict(contents=[dict(parts=[dict(text=prompt)])], generationConfig=gc)).encode(),
                                         headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=150))
            out = _loads(r['candidates'][0]['content']['parts'][0]['text'])
            print(f'[gem] ok {m} attempt {attempt + 1} in {time.time() - t0:.0f}s', flush=True)
            _LAST_OK[:] = [m]
            return out
        except Exception as e:
            last = f'{m}: {e}'
            print(f'[gem] FAIL {m} attempt {attempt + 1} after {time.time() - t0:.0f}s: {str(e)[:160]}', flush=True)
            if '503' in str(e) or '429' in str(e):
                _BUSY[m] = time.time()
            time.sleep(min(30, 4 * (attempt + 1)) if '503' in str(e) or '429' in str(e) else 2)
    raise HTTPException(502, f'script writer failed: {last}')


CONTRACT = [('do not', "don't"), ('does not', "doesn't"), ('did not', "didn't"), ('is not', "isn't"), ('are not', "aren't"),
            ('was not', "wasn't"), ('cannot', "can't"), ('can not', "can't"), ('will not', "won't"), ('have not', "haven't"),
            ('you are', "you're"), ('we are', "we're"), ('they are', "they're"), ('I am', "I'm"), ('it is', "it's"),
            ('that is', "that's"), ('there is', "there's"), ('what is', "what's"), ('here is', "here's"), ('let us', "let's"), ('they will', "they'll"), ('you will', "you'll"), ('it will', "it'll"), ('I will', "I'll"), ('we will', "we'll")]


def _copy(prompt, temperature):
    """copywriting steps go to Claude Opus 5.5 when its key is set (Gemini backup); see llm.py"""
    import llm
    return llm.copy(prompt, temperature, 'scripts')


BRANDS = re.compile(r"\b(febreze|febreeze|glade|lysol|air ?wick|clorox|bissell|resolve|nature'?s miracle|rocco ?(?:&|and) ?roxie|oxiclean|"
                    r"swiffer|arm ?(?:&|and) ?hammer|zero odor|ozium|yankee|bath ?(?:&|and) ?body works|scentsy|dyson|hoover|"
                    r"shark|febreze air)\b", re.I)


def debrand(t):
    """real brand names in a video prompt put real logos on screen: swap them for plain unbranded items"""
    t = BRANDS.sub('unbranded', str(t or ''))
    return re.sub(r'\b(an?) unbranded\b', lambda m: 'a plain unbranded', t, flags=re.I).replace('unbranded unbranded', 'unbranded')


def clean(t):
    t = re.sub(r'\s*[—–]\s*', ', ', str(t or '')).strip()
    for a, b in CONTRACT:            # spoken, not written (the model keeps writing "do not")
        t = re.sub(r'\b' + a + r'\b', b, t)
        t = re.sub(r'\b' + a[0].upper() + a[1:] + r'\b', b[0].upper() + b[1:], t)
    return t


def write_hooks(b):
    secs = int(b.get('seconds') or 45)
    b['seconds'] = secs
    words = round(secs * 2.9)
    dg, refs = digest(b['avatar'], b.get('angle', ''))
    name = next((a['name'] for a in research_store()['avatars'] if a['id'] == b['avatar']), b['avatar'])
    prompt = f"""{SKILL}

{PRODUCT}

AVATAR: {name}
ANGLE TO FOCUS ON (from the founder): {b.get('angle') or 'pick the strongest angle the research supports'}
AD TYPE: {(b.get('type') or 'general').upper()} · FORMAT: VOICEOVER (+ a short on-screen hook caption) · LENGTH: {secs}s
AWARENESS: {AWARE.get(b.get('awareness') or 'problem')}
EMOTION TO HIT: {b.get('emotion') or 'the strongest one the research shows'}

RESEARCH (from the Celani Research Map, ranked by how many people said it; R = Reddit, B = buyer post-purchase survey):
{dg}

Before writing, answer from the research: their exact pain words, what they tried and why it failed, what they believe causes it,
what identity they want, their emotional state, what would make them feel understood. Build every key line on these refs.

Reply JSON only:
{{"core_idea": "one sentence",
 "research_answers": {{"pain_words": "...", "failed_fixes": "...", "beliefs": "...", "identity": "...", "state": "..."}},
 "hooks": [{{"spoken": "the hook line the narrator says (max 22 words)", "on_screen": "caption on screen from frame one (max 8 words)",
   "trigger": "fear|recognition|curiosity|anger|shame|desire|identity", "visual": "what the first 2 seconds show (real Celani footage: a home, a pet, a couch, a person reacting; never AI)",
   "refs": ["R3"]}}],
 "body": ["sentence 1", "sentence 2", "..."],
 "line_refs": [{{"line": 1, "refs": ["R2", "B1"]}}],
 "claims": [{{"claim": "product claim as written in the body", "status": "approved|NEEDS PROOF", "note": "which approved claim it maps to"}}]}}
Rules: exactly 6 hooks, each a different trigger. The body does NOT repeat the hook; it starts right after a bridge (written later),
so its first sentence must work after any of the 6 hooks. HARD LENGTH LIMIT: the body is at most {words - 30} words (count them before replying) so hook + bridge + body = ~{words} words
({secs}s of brisk voiceover); cut words inside each beat rather than going over, one spoken sentence per item. BODY BEATS IN ORDER (compress each beat for shorter ads, never skip one):
1) validate: say what they're thinking but won't admit, in their words; 2) failed fixes: name 2-3 things they tried (from the research)
and why each fails; 3) the real cause (unique mechanism of the problem) in one or two plain sentences; 4) the product, named once, as
the answer built for that cause; 5) how it works (approved mechanism); 6) the after: identity and social payoff (guests, family, the
walk-in moment); 7) CTA with the 30-day money-back guarantee + 3 free gifts. {'For this PRODUCT/MOST AWARE audience, reorder: name the product early (it can be in the hook), then the objection they still have and why it is wrong, how it works, buyer payoff, offer + guarantee + urgency. Skip the long problem build-up.' if (b.get('awareness') in LATE) else 'At least 40% of the body comes before the product name.'}
ALWAYS use contractions (it's, don't, you're, that's, doesn't): written-sounding "It is / does not" is wrong. Every hook and every body
sentence obeys the voice rules and banned claims. If the founder gave an emotion, use their word or the closest word the research uses."""
    s = _copy(prompt + __import__('learnings').block('video') + __import__('refs').block('voiceover'), 0.9)
    for h in s.get('hooks', []):
        h['spoken'], h['on_screen'] = clean(h.get('spoken')), clean(h.get('on_screen'))
    s['body'] = [clean(x) for x in s.get('body', []) if str(x).strip()]
    s['refs'] = refs
    return s


def write_bridges(sess, hooks):
    body = '\n'.join(sess['result']['body'])
    hl = '\n'.join(f'{i + 1}. spoken: "{h["spoken"]}" / on screen: "{h.get("on_screen", "")}"' for i, h in enumerate(hooks))
    prompt = f"""{SKILL}

{PRODUCT}

These hooks were chosen (possibly edited by the founder) for one {sess['brief'].get('type', 'general')} voiceover ad:
{hl}

The shared body that follows every hook:
{body}

Write a BRIDGE for each hook: 1 to 3 short spoken sentences (max 40 words total) that pay off the hook's specific promise or curiosity
gap, keep its emotional trigger alive, and hand off naturally into the body's first sentence ("{sess['result']['body'][0] if sess['result']['body'] else ''}")
without repeating it. The bridge must sound like the same narrator. No product name in the bridge.
Reply JSON only: {{"bridges": ["bridge for hook 1", "..."]}}"""
    r = _copy(prompt, 0.8)
    return [clean(x) for x in r.get('bridges', [])][:len(hooks)]


# ---------------- storage + HTTP ----------------
def _save(s):
    json.dump(s, open(f"{SDIR}/{s['id']}.json.tmp", 'w'), indent=1); os.replace(f"{SDIR}/{s['id']}.json.tmp", f"{SDIR}/{s['id']}.json")


def _load(sid):
    p = f'{SDIR}/{os.path.basename(sid)}.json'
    if not os.path.exists(p):
        raise HTTPException(404)
    return json.load(open(p))


@router.get('/api/sg/models')
def gem_models(req: Request):
    """which Gemini text models this key can call (names only), to pick working fallbacks"""
    _ctx['need'](req)
    k = (picker._key('gemini2') or picker._key('gemini'))
    out = json.load(urllib.request.urlopen(f'https://generativelanguage.googleapis.com/v1beta/models?pageSize=200&key={k}', timeout=30))
    return [m['name'].split('/')[-1] for m in out.get('models', []) if 'generateContent' in m.get('supportedGenerationMethods', [])]


@router.get('/api/sg/meta')
def meta(req: Request, refresh: int = 0):
    _ctx['need'](req)
    if refresh:
        research_store(True)
    hist = []
    for f in sorted(os.listdir(SDIR), reverse=True)[:20]:
        try:
            s = json.load(open(f'{SDIR}/{f}'))
            hist.append(dict(id=s['id'], avatar=s['brief'].get('avatar_name'), angle=s['brief'].get('angle'), core=s['result'].get('core_idea')))
        except Exception:
            pass
    return dict(avatars=avatars(), history=hist, updated=research_store().get('updatedAt'))


@router.post('/api/sg/hooks')
async def hooks(req: Request):
    _ctx['need'](req)
    b = await req.json()
    if not b.get('avatar'):
        raise HTTPException(400, 'pick an avatar')
    import asyncio
    r = await asyncio.to_thread(write_hooks, b)
    b['avatar_name'] = next((a['name'] for a in research_store()['avatars'] if a['id'] == b['avatar']), b['avatar'])
    s = dict(id=time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4], created=time.time(), brief=b, result=r, versions=[])
    _save(s)
    return s


@router.get('/api/sg/{sid}')
def get(req: Request, sid: str):
    _ctx['need'](req)
    return _load(sid)


@router.post('/api/sg/{sid}/bridges')
async def bridges(req: Request, sid: str):
    _ctx['need'](req)
    b = await req.json()
    s = _load(sid)
    hooks = [dict(spoken=clean(h.get('spoken')), on_screen=clean(h.get('on_screen'))) for h in (b.get('hooks') or [])][:3]
    if not hooks:
        raise HTTPException(400, 'pick 1 to 3 hooks')
    if b.get('body'):
        s['result']['body'] = [clean(x) for x in b['body'] if str(x).strip()]
    import asyncio
    br = await asyncio.to_thread(write_bridges, s, hooks)
    s['versions'] = [dict(hook=h, bridge=br[i] if i < len(br) else '') for i, h in enumerate(hooks)]
    _save(s)
    return s


def write_angles(b):
    dg, refs = digest(b['avatar'], '')
    name = next((a['name'] for a in research_store()['avatars'] if a['id'] == b['avatar']), b['avatar'])
    prompt = f"""{SKILL}

{PRODUCT}

AVATAR: {name}. AWARENESS WE ARE WRITING FOR: {AWARE.get(b.get('awareness') or 'problem')}
RESEARCH (ranked by how many people said it; R = Reddit, B = buyer post-purchase survey):
{dg}

Find the 8 strongest AD ANGLES in this research. An angle = one specific situation + the emotion it carries + the belief to flip,
that a whole ad can be built around (e.g. "Guests smell it and nobody tells you", "Every enzyme spray failed, here is why it comes back").
Rank by how many people mention the underlying pain/desire (add up the 'said by' counts of the lines it rests on), favour angles that
competitors do not own (identity/shame and the proxy buyer are open; "sprays only reach the top fibers" is used by everyone), and
make every angle usable with the approved claims. Write each angle in the avatar's own words, plain, no em dashes.
Reply JSON only: {{"angles": [{{"angle": "one line, max 16 words", "emotion": "their word for the feeling",
 "awareness": "unaware|problem|solution|product|most", "why": "one sentence: what the research shows", "refs": ["R3", "B2"],
 "example_hook": "one spoken hook line for it"}}]}}"""
    r = _gem(prompt, 0.7)
    out = []
    for a in r.get('angles', [])[:8]:
        rs = [x for x in a.get('refs', []) if x in refs]
        a['mentions'] = sum(refs[x].get('n') or 0 for x in rs)
        a['buyers'] = any(refs[x]['who'] == 'buyers' for x in rs)
        a['refs'] = rs
        a['quote'] = next((q['t'] for x in rs for q in refs[x]['quotes'] if q.get('t')), '')[:200]
        for k in ('angle', 'emotion', 'why', 'example_hook'):
            a[k] = clean(a.get(k))
        out.append(a)
    out.sort(key=lambda a: -a['mentions'])
    return out


@router.post('/api/sg/angles')
async def angles(req: Request):
    _ctx['need'](req)
    b = await req.json()
    if not b.get('avatar'):
        raise HTTPException(400, 'pick an avatar')
    import asyncio
    return {'angles': await asyncio.to_thread(write_angles, b)}


# ---------------- ITERATE: pillar breakdown of a pasted script + 3 variants that each change 1-2 pillars ----------------
PILLARS = """THE 8 CREATIVE PILLARS (+ sophistication):
1 Desire: the pre-existing mass want; drill "and so?" to the LF8 drive (survival/health, food, freedom from fear/pain, companionship,
  comfort, superiority, protect loved ones, social approval).
2 Avatar: the person by situation, belief and failed attempts (not demographics); narrator vs target if different; trigger moment.
3 Angle: the specific argument connecting this avatar's desire to the product, with a short reusable name. The hook is its first-line expression.
4 Mechanism: UMP (why past fixes failed) and UMS (why this works); named, plainly explained, shown.
5 Authority: lived, expert, industry, data, peer, demo, guarantee, certification (only use what the approved claims allow).
6 Awareness: entry level of the hook (Unaware/Problem/Solution/Product/Most Aware) and exit level; when the product is first named.
7 Emotion: arc as emotion (valence +/-, intensity); hook emotion, peak, close.
8 Positioning: the category frame and what it is set against (candles, sprays, carpet shampoo, cheap odor guns, doing nothing).
9 Sophistication: Schwartz stage S1-S5 (claim, bigger claim, mechanism, deeper mechanism, identification)."""


def iterate(b):
    hook, body = clean(b.get('hook', '')), clean(b.get('body', ''))
    words = len((hook + ' ' + body).split())
    prompt = f"""{SKILL}

{PRODUCT}

{PILLARS}

TASK: Benson wrote this ad script (hook + body). First break it down into the 9 pillars with short evidence quoted from the script.
Then write 3 ITERATIONS. Each iteration changes only 1 or 2 pillars (a controlled test) and keeps everything else, including the voice,
length (about {words} words, within 10%), and as many of his exact lines as possible. The 3 iterations must test DIFFERENT pillars
from each other (for example: one rotates the angle/hook, one changes the avatar or awareness entry, one changes the authority or
emotion arc). Pick the changes most likely to beat the original, based on where the breakdown scores weakest. Never change the
product claims beyond the approved list; nothing banned. Spoken style, contractions, no em dashes.
Angle/audience note from Benson: {b.get('angle') or '(none)'}

HOOK: {hook}
BODY:
{body}

Return JSON:
{{"breakdown": {{"log_line": "Desire: ... | Avatar: ... | Angle: ... | Mechanism: UMP / UMS | Authority: ... | Awareness: X -> Y | Emotion: a (+,med) -> b (-,high) -> c | Positioning: ... | Sophistication: S#",
  "pillars": [{{"pillar": "Desire", "value": "...", "evidence": "short quote", "score": 1-5, "why": "one line"}}, ... all 9 ...],
  "weakest": "the 1-2 weakest pillars and why, one sentence"}},
 "variants": [{{"name": "short name", "changed": ["Angle", "Hook"], "what_changed": "1-2 sentences: what pillar(s) changed, from what to what, and why it may win",
   "hook": "...", "body": "one sentence per line", "log_line": "the variant's 9-pillar log line"}}, x3],
 "claims_check": ["any line in the original or variants that needs proof or breaks a rule, else empty"]}}"""
    r = _copy(prompt, 0.8)
    for v in r.get('variants', []):
        v['hook'] = clean(v.get('hook')); v['body'] = '\n'.join(clean(x) for x in str(v.get('body', '')).split('\n') if x.strip())
    return r


@router.post('/api/sg/iterate')
async def iterate_api(req: Request):
    _ctx['need'](req)
    b = await req.json()
    if len((b.get('hook', '') + b.get('body', '')).split()) < 8:
        raise HTTPException(400, 'paste a hook and body first')
    import asyncio
    r = await asyncio.to_thread(iterate, b)
    os.makedirs(DATA + '/iterations', exist_ok=True)
    rid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    json.dump(dict(id=rid, created=time.time(), input=b, result=r), open(f'{DATA}/iterations/{rid}.json', 'w'))
    return r


# ---------------- animated b-roll: a Seedance scene prompt for one highlighted line ----------------
ANIM_STYLES = {
    'pixar': 'Pixar-style 3D animated film look: soft global illumination, glossy rounded shapes, subsurface scattering, rich saturated color, '
             'expressive cute characters with big eyes, cinematic depth of field',
    'clay': 'stop-motion claymation look: handmade plasticine characters and sets, visible thumbprints and clay texture, slightly choppy '
            'stop-motion movement, warm practical lighting, miniature-set depth of field',
    'mech': '3D animation: polished realistic CGI explainer look like a premium "how it works" commercial, clean studio-quality '
            'renders, realistic materials, soft volumetric light, shallow depth of field, smooth slow camera moves, glowing cyan-blue '
            'particles for the formula and translucent amber-yellow residue for odor',
    'adult2d': 'crude 2D adult-cartoon look: thick wobbly black outlines, flat saturated colors, simple shading, exaggerated gross-out '
               'expressions, jittery hand-drawn animation (an original style, no existing show or characters)',
}
NO_PRODUCT = re.compile(r'\b(gun|spray\w*|sprayer|mist\w*|bottle|nozzle|product|celani|trigger|aerosol|can of)\b', re.I)


ROUGH = """
BENSON'S ROUGH DIRECTION (he is the director; this is the boss and overrides every default rule below wherever they conflict, except
the product/brand/text rules): "{r}"
ACCURACY FIRST:
- Every person, animal, object, action, place and effect he names MUST appear, in his order, doing exactly what he said.
- Do NOT add new objects, props, effects, gases, colors, characters or events he did not ask for. If he did not mention a green haze,
  there is no green haze. If he says someone sprays, they spray; nothing else comes out unless he said so.
- You MAY only add: shot sizes and lens, camera position and move, lighting, timing, and small realistic acting details (a wince, a
  glance) that support what he wrote. Make the performance clear and readable with the sound off, not a different idea.
- If his direction conflicts with the voiceover line, his direction wins."""


def rough_block(b):
    r = re.sub(r'\s+', ' ', str(b.get('rough') or '')).strip()[:1200]
    return ROUGH.format(r=r.replace('"', "'")) if r else ''


def product_block(b):
    import ugc
    prods = [c for c in (ugc.get(i) for i in (b.get('cast') or [])[:4]) if c and c.get('kind') == 'product']
    if not prods:
        return ''
    return (f"\nPRODUCT (Benson tagged it; this OVERRIDES every rule below that says never show a product, gun, spray, mist, bottle, "
            f"person or hands): show {', '.join(c['name'] + ' (' + c['desc'] + ')' for c in prods)} in this shot, exactly as its reference "
            f"image, rendered in this look. {ugc.PRODUCT_RULES}. A hand holding it is fine. You may write gun, trigger and mist.")


SAFE_WORD = {'spraying': 'spritzing', 'sprays': 'spritzes', 'sprayed': 'spritzed', 'spray': 'spritz', 'sprayer': 'spritzer',
             'mist': 'haze', 'mists': 'hazes', 'misting': 'puffing', 'misted': 'puffed', 'bottle': 'container', 'nozzle': 'top',
             'product': 'item', 'aerosol': 'freshener', 'can of': 'canister of'}


def _swap(m):
    w = m.group(0)
    r = SAFE_WORD.get(w.lower(), '')
    return (r[:1].upper() + r[1:]) if r and w[:1].isupper() else r


def strip_product(b, p):
    """no product tagged: swap product words for safe ones (deleting them broke sentences: "frantically a can")"""
    import ugc
    return p if ugc.has_product(b.get('cast')) else re.sub(r' {2,}', ' ', NO_PRODUCT.sub(_swap, p))


def anim_prompt(b):
    if b.get('style') in ('ugc', 'cine'):                        # realistic people with Cast references (phone UGC or movie scene)
        import ugc
        r = ugc.ugc_scene_prompt(b, _gem, clean)
        lead = 'Cinematic photorealistic movie scene. ' if b.get('style') == 'cine' else 'Photorealistic candid iPhone UGC footage. '
        r['prompt'] = debrand(lead + strip_product(b, r['prompt'])).replace('  ', ' ').strip()
        return r
    style = b.get('style') if b.get('style') in ANIM_STYLES else 'pixar'
    secs = int(b.get('seconds') or 5)
    if style == 'mech':
        return mech_prompt(b, secs)
    CONT = ''
    if b.get('prev_prompt'):
        CONT = f"""
SEAMLESS CHAIN: this shot STARTS on the exact last frame of the previous shot, whose prompt was:
"{str(b['prev_prompt'])[:900]}"
Same world, same fibers, same camera position and lens, same lighting and color, same character designs. Open on that frame with the
camera still, then the story MOVES ON to this line's action within the first second (new characters may roll in). Do not restart or
re-establish the scene, and do not describe a new location. Begin the prompt with: "Continuing from the first frame,"."""
    prompt = f"""You write one text-to-video prompt for Seedance 2.0 (animated b-roll inside a pet-odor ad).
THE LINE THIS SHOT COVERS (voiceover): "{b.get('phrase') or b.get('line')}"
Full line (context only): "{b.get('line', '')}"
{('FOCUS: Benson highlighted ONLY these words. Show ONLY this moment. The rest of the line is covered by OTHER clips, so do not show any other action, object or room from the full line (no montage of the other items).' if (b.get('phrase') or '').strip() and (b.get('phrase') or '').strip() != (b.get('line') or '').strip() else '')}
Whole script for context: {b.get('script', '')[:1500]}
STYLE: {ANIM_STYLES[style]}.
LENGTH: {secs} seconds, {'shots as decided below (see SHOTS)' if str(b.get('shots')) in ('auto', '0') else 'a multi-shot scene (see SHOTS)' if int(b.get('shots') or 1) > 1 else 'ONE continuous shot (no cuts)'}, vertical 9:16.{CONT}{__import__('ugc').multi_block(b)}{rough_block(b)}{product_block(b)}
RULES:
- Show exactly what the line says, literally and visually. If it talks about fabric, couches, carpets or odor, go MICROSCOPIC: a giant
  world inside the fabric, huge woven fibers like tree trunks or ropes, deep padding underneath.
- Bad bacteria (when they appear) are cute-gross little round germ characters with faces (greedy grins, chomping mouths), clearly feeding: chomping on sticky
  yellow-green odor blobs (old urine, dander, drool) tangled in the fibers, multiplying, burping visible wavy stink clouds that rise.
- Show what THIS line says. If it describes the problem (odor, bacteria, smell coming back), show the problem only: no cleaning, no rescue.
  If it describes the fix working (enzymes breaking the odor down), show it with characters: a friendly enzyme crew snipping and
  dissolving the odor blobs until nothing is left, the stink clouds fading.
- Never show a product, a person or hands. Never mention or show a gun, spray, mist, bottle or any brand (do not use those words at all).
- No text, letters, captions or logos anywhere in the frame.
- Describe a camera move (slow push in, drift through the fibers) and 2 to 3 beats across the {secs} seconds.
- Keep it under 110 words, concrete and visual. Mood: gross but funny and watchable.
Return JSON: {{"prompt": "...", "beats": ["0-2s ...", "2-4s ...", "4-{secs}s ..."], "shots": 1}}"""
    r = _gem(prompt, temperature=0.8)
    p = debrand(strip_product(b, clean(r.get('prompt', '')))).replace('  ', ' ').strip()
    try:
        ns = int(r.get('shots') or 0)
    except (TypeError, ValueError):
        ns = 0
    ns = ns or (len(re.findall(r'\bShot \d', p)) or 1)
    return dict(prompt=f"{ANIM_STYLES[style].split(':')[0]}. {p}", beats=r.get('beats', []), style=style, shots=ns)


@router.post('/api/sg/anim_prompt')
async def anim_prompt_api(req: Request):
    _ctx['need'](req)
    b = await req.json()
    if not (b.get('phrase') or b.get('line')):
        raise HTTPException(400, 'highlight the words this shot should show')
    import asyncio
    return await asyncio.to_thread(anim_prompt, b)


# ---------------- Mechanism 3D: macro CGI dive inside a surface (blue particles vs yellow urine/bacteria residue) ----------------
MECH_SURFACES = {
    'floor': 'the dark gap between two hardwood floorboards: giant walls of oak wood grain on both sides, a deep narrow canyon going down',
    'couch': 'deep inside a couch cushion: giant woven fabric threads like thick ropes and tree trunks, soft foam padding far below',
    'carpet': 'down inside a carpet: a dense forest of giant twisted carpet fibers rising like pillars, the backing far below',
    'mattress': 'inside a mattress top: giant quilted fabric threads over a deep spongy foam layer full of pores',
}


def mech_prompt(b, secs):
    surf = MECH_SURFACES.get(b.get('surface') or '', '')
    surf = (surf + ' (only where the line takes place on a surface)') if surf else (
        'whatever this line describes, chosen by you: e.g. odor molecules floating in the air of a room, a cutaway of fabric or '
        'carpet, a fine cloud of blue particles spreading through a space, molecules being broken apart in close-up. Not always a crack.')
    CONT = ''
    if b.get('prev_prompt'):
        CONT = f"""
SEAMLESS DIVE: this shot STARTS on the exact last frame of the previous clip ("{str(b['prev_prompt'])[:500]}"). Open on that frame,
then the camera pushes down INTO the surface in the first 1-2 seconds and the macro world takes over. Begin with: "Continuing from the first frame,"."""
    prompt = f"""You write one text-to-video prompt for Seedance 2.5 (a realistic 3D CGI animation b-roll inside a pet-odor ad).
THE LINE THIS SHOT COVERS (voiceover): "{b.get('phrase') or b.get('line')}"
Full line (context only): "{b.get('line', '')}"
{('FOCUS: Benson highlighted ONLY these words. Show ONLY this moment.' if (b.get('phrase') or '').strip() and (b.get('phrase') or '').strip() != (b.get('line') or '').strip() else '')}
Whole script for context: {b.get('script', '')[:1500]}
STYLE: {ANIM_STYLES['mech']}.
SCENE: {surf}.
LENGTH: {secs} seconds, {'shots as decided below (see SHOTS)' if str(b.get('shots')) in ('auto', '0') else 'a multi-shot scene (see SHOTS)' if int(b.get('shots') or 1) > 1 else 'ONE continuous shot (no cuts)'}, vertical 9:16.{CONT}{__import__('ugc').multi_block(b)}{rough_block(b)}{product_block(b)}
FIXED VISUAL VOCABULARY (never change it, so every clip matches):
- Old pet urine, bacteria and odor = sticky translucent amber-yellow residue: branching crusty veins and gooey webs clinging to the
  surface, with tiny pale specks moving inside like bacteria, a faint murky haze around it. Realistic and gross, no faces, no cartoon.
- The fix = a swarm of small glowing cyan-blue spheres pouring down from above like bright beads of light, flooding the space.
- The enzymes: the blue spheres latch onto the yellow veins and break them apart on a molecular level; the residue cracks, shrinks
  and dissolves until nothing is left.
- Clean = the bare material texture, crisp and fresh, a few blue glints fading, clear air.
RULES:
- Show what THIS line says. Problem lines (smell, bacteria, it sinks deeper, gets worse) show ONLY the yellow residue spreading and
  soaking deeper, no blue at all. Fix lines show the blue attack (step 1 and/or 2). Result lines show the clean state.
- Odor molecules (when the line names molecules) = small amber-yellow clustered molecule models (balls and sticks), slightly murky.
- Camera: one clear move (slow push in, drift through, orbit). Match the scale to the line: room scale, close-up or microscopic.
- Never show a person, hands, a device, a bottle or any brand. Never use the words gun, spray, mist, bottle, nozzle or product.
- No text, letters, captions or logos anywhere in the frame.
- Describe 2 to 3 beats across the {secs} seconds. Under 110 words, concrete and visual. Mood: satisfying, high-end, a little gross.
Return JSON: {{"prompt": "...", "beats": ["0-2s ...", "2-4s ...", "4-{secs}s ..."], "shots": 1}}"""
    r = _gem(prompt, temperature=0.7)
    p = debrand(strip_product(b, clean(r.get('prompt', '')))).replace('  ', ' ').strip()
    try:
        ns = int(r.get('shots') or 0)
    except (TypeError, ValueError):
        ns = 0
    ns = ns or (len(re.findall(r'\bShot \d', p)) or 1)
    return dict(prompt=f"{ANIM_STYLES['mech'].split(':')[0]}. {p}", beats=r.get('beats', []), style='mech', shots=ns)


@router.post('/api/sg/rough_idea')
async def rough_idea_api(req: Request):
    """highlight words -> a short plain-words rough prompt Benson can edit (tags cast by exact name)"""
    _ctx['need'](req)
    b = await req.json()
    ph = (b.get('phrase') or b.get('line') or '').strip()
    if not ph:
        raise HTTPException(400, 'highlight the words first')
    import ugc, asyncio
    real = b.get('style') in ('ugc', 'cine')
    cast = [c for c in ugc.load() if c.get('file') and (real or c.get('kind') == 'product')]
    names = '\n'.join(f"- {c['name']} ({c['kind']}): {c['desc'][:120]}" for c in cast) or '- (none saved)'
    look = {'ugc': 'realistic phone UGC with real people', 'cine': 'a realistic movie scene with real people',
            'mech': 'realistic 3D CGI explainer animation (blue glowing particles = the formula, yellow residue = odor)',
            'pixar': 'Pixar-style 3D cartoon', 'clay': 'claymation', 'adult2d': '2D adult cartoon'}.get(b.get('style'), 'animation')
    prompt = f"""Benson is making b-roll for a pet-odor ad (Celani odor gun, a cordless gun that fires a fine blue-lit mist). Write HIS rough
idea for ONE short b-roll clip that shows these voiceover words: "{ph}"
Full line: "{b.get('line', '')}"
Script context: {str(b.get('script', ''))[:1200]}
Look: {look}.
Saved cast he can use (write a name EXACTLY as listed when you use it, only if it clearly fits; never invent new names):
{names}
Write it like a director's quick note: 1-2 plain sentences, concrete and visual, what we see and what happens. No camera jargon lists,
no style words, no quotes. Only include the product if the words are about using it or the fix and a product is in the cast list.
Return JSON: {{"rough": "..."}}"""
    r = await asyncio.to_thread(_gem, prompt, 0.8)
    return dict(rough=clean(r.get('rough', '')).strip())
