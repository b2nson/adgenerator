"""Song tab: animated Pixar song ads. A native ad (or the research) -> sung lyrics (verses tell the story, the chorus carries the
mechanism) -> 5 avatar-fit styles -> a GPT Image 2 Pixar character -> the song on Kie Suno (2 takes, word timings, a clarity
check) -> one scene per sung line, timed to the song -> GPT Image 2 frames -> Kling 3.0 clips -> stitched over the song with lyric
captions. Built from Benson's Scale Society song-ad prompts, Zakaria's "the song is just how you deliver the message" teardown and the
3 Resilia winners (playbook at /data/song_refs/playbook.md)."""
import os, json, time, uuid, re, threading, urllib.request, asyncio, difflib, math, base64, subprocess
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse
import drama_api, llm, native, scriptgen

router = APIRouter()
DATA = os.environ.get('ADGEN_DATA', '/data')
SDIR = DATA + '/songads'
REFS = DATA + '/song_refs'
os.makedirs(SDIR, exist_ok=True)
APP = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.Lock()
_ctx = {'base': ''}
IMG_MODEL_T2I, IMG_MODEL_I2I = 'gpt-image-2-text-to-image', 'gpt-image-2-image-to-image'
IMG_EST = 0.05                                     # est USD per GPT Image 2 1K frame until Kie's bill teaches the real rate
CLIP_EST = 0.07                                    # est USD per second, Kling 3.0 std, no sound
SONG_EST = 0.06


def init(need):
    _ctx['need'] = need


def _need(req):
    _ctx['need'](req)
    if not _ctx['base']:
        _ctx['base'] = str(req.base_url).rstrip('/').replace('http://', 'https://')


def _rates():
    try:
        return json.load(open(DATA + '/song_rates.json'))
    except (OSError, ValueError):
        return {}


def _learn(k, v):
    r = _rates(); r[k] = round(v, 4); json.dump(r, open(DATA + '/song_rates.json', 'w'))


def img_rate():
    return _rates().get('img', IMG_EST)


CLIP_EST_PRO = 0.11                                # est USD per second, Kling 3.0 pro (learned from the first bill)
SING_EST = 0.12                                    # est USD per second, Kling AI Avatar Pro lip-sync


def clip_rate(mode='pro'):
    r = _rates()
    return r.get('clip_s_' + mode) or (r.get('clip_s') if mode == 'std' else None) or (CLIP_EST if mode == 'std' else CLIP_EST_PRO)


def sing_rate():
    return _rates().get('sing_s', SING_EST)


# ---------------- storage ----------------
def _dir(sid):
    return f'{SDIR}/{os.path.basename(sid)}'


def _p(sid):
    return _dir(sid) + '/song.json'


def load(sid):
    return json.load(open(_p(sid)))


def save(d):
    with _LOCK:
        os.makedirs(_dir(d['id']), exist_ok=True)
        json.dump(d, open(_p(d['id']) + '.tmp', 'w'), indent=1)
        os.replace(_p(d['id']) + '.tmp', _p(d['id']))


def update(sid, fn):
    with _LOCK:
        d = json.load(open(_p(sid)))
        fn(d)
        json.dump(d, open(_p(sid) + '.tmp', 'w'), indent=1)
        os.replace(_p(sid) + '.tmp', _p(sid))
        return d


def pub(sid, name):
    """public URL Kie can fetch (unguessable per-ad token)"""
    d = load(sid)
    return f"{_ctx['base']}/pub/song/{d['tok']}/{sid}/{name}"


def _fetch(url, path):
    urllib.request.urlretrieve(url, path)
    return path


def _bg(sid, kind, fn, apply):
    update(sid, lambda x: x.update(job=dict(kind=kind, state='running', t=time.time())))
    def run():
        try:
            r = fn()
            update(sid, lambda x: (apply(x, r), x.update(job=None)))
        except Exception as e:
            print(f'[song] {kind} failed:', e, flush=True)
            update(sid, lambda x: x.update(job=dict(kind=kind, state='failed', error=str(getattr(e, 'detail', e))[:400])))
    threading.Thread(target=run, daemon=True).start()
    return load(sid)


# ---------------- the rules ----------------
def playbook():
    try:
        return open(REFS + '/playbook.md').read()[:14000]
    except OSError:
        return ''


SONG_RULES = """HOW SONG ADS WIN (Zakaria's teardown of Resilia + Benson's Scale Society prompts; follow all of it):
- The song is only the delivery. Underneath it is a long native ad. The story sells; the song keeps them listening and the animation
  keeps them watching (something new on screen every few seconds).
- 10 beats in this order: 1 HOOK (the drama, opens the loop; lead with a sharp, concrete claim or a scene, never a vague benefit),
  2 AVATAR (who she/he is, so the viewer sees herself), 3 PROBLEM (symptom stacking in her exact words, repeated line starts like
  "Tired of..."), 4 EVERYTHING TRIED and why it failed ("it makes sense nothing worked, none of it went after the actual source"; kill
  the shame, never her fault), 5 MESSENGER (a believable person she'd naturally meet who already fixed it: neighbor, carpet cleaner,
  cousin, the woman at the rescue; never an invented doctor/vet/scientist), 6 MECHANISM (start from what she already believes, name the
  hidden cause, explain why everything failed, name the enemy, ONE visual a 10 year old would get), 7 PRODUCT (the delivery system for
  that fix, one job per step), 8 PROOF (small wins in the exact order the mechanism predicts, honest: "night one, I almost gave up"),
  9 PAYOFF (the longest part: the loop from the hook closes, callbacks to the hook's words flipped), 10 CLOSE (her story becomes the
  viewer's: "so if you're the one who...", not your fault, mechanism in one line, the offer, the guarantee, the link).
- Roughly 75-80% emotion and story, 20-25% selling. Emotion makes them want it, the mechanism makes them believe it.
- THE DRAMA MUST BE CAUSED BY THE PROBLEM (or by the result). Pick one fear that fits the avatar's age (women 60+: the kids stop
  bringing the grandkids, being the "smelly house", becoming a burden, being alone; women 45-59: judged, the family stops coming, losing
  her place). Random drama gets views, not sales.
- VERSES TELL THE STORY. THE CHORUS CARRIES THE MECHANISM and repeats at least 3 times, so by the third time she is singing the
  mechanism back to herself (the enzymes break the smell down on a molecular level). A chorus about how sad she was is wasted.
- Language: a 10 year old can read every line aloud without stumbling. Small words, short lines, contractions, spoken rhythm, real
  details (the recliner, the dog's name, Tuesday). Every line rhymes and flows as sung lyrics. Clarity beats vibe: every word must be
  understandable on the first listen, so avoid tongue twisters and stacked consonants.
- Each line should fit one 3-5 second visual moment. No instrumental breaks: it is sung start to finish.
- Like the Resilia winners: first person, storytelling, half-sung half-spoken verses, quoted dialogue sung inside the verses
  ("She said, '...'"), specific names, numbers, days and places. Lines can be conversational; rhyme loosely, never at the cost of
  sense. The chorus is the tight, rhyming, repeatable part."""

STYLE_RULES = """MUSIC STYLE RULES: pick the style for the avatar (a 50-70 year old American woman with pets), not for taste. The music sits
under the vocal at all times and never fights it. No instrumental intro, no instrumental break in the middle; singing the whole way.
It builds gently toward the offer, then settles on the final line. Clear, front-of-mix vocal, every word intelligible. Give genre, feel,
BPM, instrumentation, vocal description. No artist, song or brand names. At least 2 of the 5 should be storytelling soul / R&B with
half-sung, half-spoken verses (what the Resilia winners use); the others can be country storytelling, gospel-tinged ballad, warm folk
pop, whatever fits her."""


def _source(d):
    s = d.get('source') or {}
    if s.get('type') == 'native':
        nd = native.load(s['id'])
        return f"THE NATIVE AD TO TURN INTO A SONG (keep its story, names, details and drama; only adapt lines so they can be sung):\n{(nd.get('ad') or {}).get('copy', '')[:14000]}"
    dg, _ = scriptgen.digest(s.get('avatar') or '', s.get('focus') or '')
    return f"WRITE A NEW STORY FROM THE RESEARCH (avatar: {s.get('avatar_name')}; focus: {s.get('focus') or 'none'}). Research lines:\n{dg[:9000]}"


def lyrics_prompt(d, notes=''):
    prior = f"\nCURRENT LYRICS (rewrite them following Benson's notes, keep what he did not ask to change):\n{d.get('lyrics')}\nBENSON'S NOTES: {notes}\n" if notes else ''
    return f"""{native.PRODUCT}

{native.AUDIENCE}

{SONG_RULES}

{native.AUTHORITY_RULE}

PROOF: no invented stats, studies, customer counts, star ratings or reviews. Proof is her own story, week by week or night by night,
honest and in the order the mechanism predicts. The offer is 3 free gifts with every order and a 30 day money back guarantee.

REFERENCE PLAYBOOK FROM 3 WINNING RESILIA SONG ADS (copy their structure and techniques, never their product or words):
{playbook() or '(not available)'}

{_source(d)}
{prior}
LENGTH: a MEDIUM song ad, 3 to 4 minutes sung. Suno sings slow storytelling at about 1.6 words a second, so write 280 to 380 words
of lyrics, 40 to 55 lines, max 3000 characters (longer comes out 5-6 minutes). Tag sections for Suno with
[Verse 1], [Pre-Chorus], [Chorus], [Verse 2], [Bridge], [Final Chorus], [Outro] etc. One sung line per line. No stage directions, no
speaker labels, no notes inside the lyrics.

{STYLE_RULES}

Reply JSON only:
{{"title": "song title, 2-5 words", "fear": "the one fear the drama runs on and how the problem causes it",
 "mechanism_visual": "the one picture the mechanism gets on screen (for the hero scene)",
 "character": "the main character as an animated Pixar 3D character: name, age 50+, gender, ethnicity, hair, build, outfit, the pet (breed, color), their home",
 "vocal": "f or m", "lyrics": "the full tagged lyrics",
 "styles": [{{"name": "short name", "prompt": "the finished Suno style prompt, ready to paste (genre, feel, BPM, instruments, vocal, no intro, no instrumental breaks)", "why": "one line"}}, x5],
 "dropped": "if you skipped a beat, which and why, else empty"}}"""


# ---------------- lyrics ----------------
def write_lyrics(d, notes=''):
    r = llm.copy(lyrics_prompt(d, notes) + __import__('learnings').block('song'), 0.85, 'scripts')
    if not (r.get('lyrics') or '').strip():
        raise RuntimeError('no lyrics came back, try again')
    return r


def _apply_lyrics(x, r):
    x.update(title=r.get('title') or x.get('title'), lyrics=r['lyrics'].strip()[:4900], fear=r.get('fear', ''),
             mechanism_visual=r.get('mechanism_visual', ''), dropped=r.get('dropped', ''), lyrics_model=r.get('_model'))
    if r.get('styles'):
        x['styles'] = r['styles'][:5]
        if not x.get('style'):
            x['style'] = x['styles'][0]['prompt']
    if r.get('vocal') in ('f', 'm'):
        x['vocal'] = r['vocal']
    if r.get('character') and not (x.get('character') or {}).get('url'):
        x['character'] = dict(desc=r['character'])


def lyric_lines(text):
    return [l.strip() for l in (text or '').splitlines() if l.strip() and not re.match(r'^\s*[\[(].*[\])]\s*$', l)]


# ---------------- Kie helpers ----------------
def _task(model, inp, note, timeout=1800):
    return drama_api._task(model, inp, note, timeout)


def _task_raw(model, inp, note, timeout=900):
    """Kie task -> (resultJson dict, usd)"""
    tid = drama_api._kie('/api/v1/jobs/createTask', dict(model=model, input=inp))['taskId']
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(6)
        r = drama_api._kie('/api/v1/jobs/recordInfo?taskId=' + tid) or {}
        if r.get('state') == 'success':
            usd = float(r.get('creditsConsumed') or 0) * drama_api.KIE_USD_PER_CREDIT
            if usd:
                drama_api._ctx['spend']('kie', usd, r.get('creditsConsumed') or 0, note)
            return json.loads(r.get('resultJson') or '{}'), usd, tid
        if r.get('state') == 'fail':
            raise RuntimeError(r.get('failMsg') or 'Kie task failed')
    raise RuntimeError('Kie task timed out')


def kie_upload(path):
    """put a local file on Kie's own file host (some Kie models, e.g. InfiniTalk, time out fetching from our domain)"""
    import base64, mimetypes, urllib.request
    k = drama_api._ctx['keys']().get('kie')
    mt = mimetypes.guess_type(path)[0] or 'application/octet-stream'
    body = dict(base64Data=f'data:{mt};base64,' + base64.b64encode(open(path, 'rb').read()).decode(), uploadPath='songads',
                fileName=f'{uuid.uuid4().hex[:10]}_{os.path.basename(path)}')
    req = urllib.request.Request('https://kieai.redpandaai.co/api/file-base64-upload', data=json.dumps(body).encode(),
                                 headers={'Authorization': 'Bearer ' + k, 'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    if not r.get('success') and r.get('code') != 200:
        raise RuntimeError(f"Kie upload: {r.get('code')} {r.get('msg')}")
    return r['data'].get('downloadUrl') or r['data'].get('fileUrl')


# ---------------- character ----------------
STYLE_REFS = ['_style_1.png', '_style_2.png', '_style_3.png', '_style_4.png']   # frames from the 3 Resilia winners (STYLE only)
LOOK = ("Cinematic Pixar feature-film look, exactly like the style reference frames (modern Pixar: Soul, Inside Out, Elemental): "
        "believable stylized humans with detailed skin, pores and subsurface scattering, expressive realistic eyes with wet highlights, "
        "fine hair strands, real fabric weave; motivated cinematic lighting (practical lamps, window light, phone glow, golden hour, night "
        "blues), strong key-to-fill contrast, rim light, shallow depth of field with creamy bokeh, subtle film grain. NOT bright flat "
        "cartoon, NOT Disney Junior, NOT toy-like, NOT evenly lit. The reference frames are for look only: never copy their people.")


def _style_refs(sid):
    return [pub(sid, f) for f in STYLE_REFS if os.path.exists(_dir(sid) + '/' + f)]


def make_character(sid):
    """a model sheet (turnaround + expressions) so every shot keeps the same person"""
    d = load(sid)
    c = d['character']
    prompt = (f"{LOOK}\nCHARACTER MODEL SHEET for an animated feature, 9:16, neutral soft grey studio backdrop, even key light: top half "
              f"= the character full body front view and three-quarter view side by side in their everyday outfit; bottom half = three "
              f"head-and-shoulder close-ups of the same face: neutral, crying with a tear, beaming smile; their pet sitting at their feet. "
              f"Same face, hair, glasses, body and outfit in every view. The character: {c['desc']}\nNo text, no labels, no logos, no "
              f"products, no spray bottles.")
    refs = ([pub(sid, c['ref_name'])] if c.get('ref_name') else []) + _style_refs(sid)
    url, usd = _task(IMG_MODEL_I2I, dict(prompt=prompt, input_urls=refs, aspect_ratio='9:16', resolution='1K'), f'song {sid} character', 900)
    if usd:
        _learn('img', usd)
    _fetch(url, _dir(sid) + '/character.png')
    return dict(url=url, file='character.png', usd=round(usd, 3), sheet=True)


# ---------------- song + timings ----------------
def make_song(sid):
    d = load(sid)
    inp = dict(custom_mode=True, instrumental=False, model='V5_5', title=(d.get('title') or 'Song')[:80], style=d['style'][:1000],
               prompt=d['lyrics'][:4900], lyrics=d['lyrics'][:4900], vocal_gender=d.get('vocal') or 'f',
               negative_tags='instrumental intro, instrumental break, interlude, instrumental bridge, guitar solo, sax solo, breakdown, rap, screaming, heavy metal, explicit')
    rj, usd, tid = _task_raw('ai-music-api/generate', inp, f'song {sid} suno', 900)
    items = rj.get('data') or rj.get('resultUrls') or []
    if isinstance(items, dict):
        items = items.get('data') or []
    takes = []
    for i, it in enumerate(items[:2]):
        url = it.get('audio_url') if isinstance(it, dict) else it
        if not url:
            continue
        fn = f'take{i + 1}.mp3'
        _fetch(url, _dir(sid) + '/' + fn)
        takes.append(dict(n=i + 1, file=fn, audio_id=(it or {}).get('id') if isinstance(it, dict) else None,
                          duration=(it or {}).get('duration') if isinstance(it, dict) else None))
    if not takes:
        raise RuntimeError(f'Suno returned no audio: {str(rj)[:200]}')
    for t in takes:
        try:
            t.update(_timings(sid, tid, t, d['lyrics']))
        except Exception as e:
            t['timing_error'] = str(e)[:200]
        try:
            t.update(_clarity(sid, t, d['lyrics']))
        except Exception as e:
            t['clarity_error'] = str(e)[:200]
    return dict(task=tid, takes=takes, usd=round(usd, 3))


def _timings(sid, tid, t, lyrics=''):
    """word timings: Kie's market alignment, then the classic Suno endpoint, then Gemini line timings (fills words evenly per line)"""
    errs = []
    if t.get('audio_id'):
        try:
            rj, _, _ = _task_raw('ai-music-api/timeStamped-lyrics', dict(task_id=tid, audio_id=t['audio_id']), f'song {sid} timings', 300)
            w = _parse_words(rj)
            if w:
                return dict(words=w, timing_src='suno')
        except Exception as e:
            errs.append(f'market: {str(e)[:120]}')
        try:
            r = drama_api._kie('/api/v1/generate/get-timestamped-lyrics', dict(taskId=tid, audioId=t['audio_id']))
            w = _parse_words(r)
            if w:
                return dict(words=w, timing_src='suno classic')
        except Exception as e:
            errs.append(f'classic: {str(e)[:120]}')
    if lyrics:
        w = _gemini_line_words(sid, t, lyrics)
        if w:
            return dict(words=w, timing_src='gemini lines', timing_note='; '.join(errs)[:300])
    raise RuntimeError('; '.join(errs) or 'no timing source')


def _parse_words(rj):
    dd = rj
    for _ in range(3):
        if isinstance(dd, dict) and not (dd.get('alignedWords') or dd.get('aligned_words')) and isinstance(dd.get('data'), dict):
            dd = dd['data']
    words = (dd or {}).get('alignedWords') or (dd or {}).get('aligned_words') or []
    out = []
    for w in words:
        s, e = w.get('startS', w.get('start_s')), w.get('endS', w.get('end_s'))
        if s is None or e is None:
            continue
        raw = w.get('word', '')
        word = re.sub(r'\[[^\]]*\]', ' ', raw).strip()
        if word:
            out.append(dict(w=word, s=round(float(s), 2), e=round(float(e), 2)))
            if re.search(r'\n\s*$', re.sub(r'\[[^\]]*\]', '', raw)) or raw.rstrip(' ').endswith('\n'):
                out[-1]['eol'] = True
    return out


def _gemini_line_words(sid, t, lyrics):
    lines = lyric_lines(lyrics)
    listing = '\n'.join(f'{i + 1}. {l}' for i, l in enumerate(lines))
    txt = _gemini_audio(_dir(sid) + '/' + t['file'], f"""Listen to this song. For each numbered lyric line below, give the time in seconds when the singer
starts and finishes singing it. Lines are sung in order. If a line is not sung, give null. Reply JSON only:
{{"lines": [{{"i": 1, "start": 0.0, "end": 0.0}}, ...]}}

{listing}""")
    m = re.search(r'\{.*\}', txt, re.S)
    if not m:
        return []
    try:
        got = {int(x['i']): x for x in json.loads(m.group(0)).get('lines', []) if x.get('start') is not None}
    except Exception:
        return []
    out = []
    for i, l in enumerate(lines, 1):
        g = got.get(i)
        if not g:
            continue
        toks = l.split()
        a, b = float(g['start']), max(float(g['end']), float(g['start']) + 0.5)
        for k, tok in enumerate(toks):
            out.append(dict(w=tok, s=round(a + (b - a) * k / len(toks), 2), e=round(a + (b - a) * (k + 1) / len(toks), 2)))
        if out:
            out[-1]['eol'] = True
    return out


def _gemini_audio(path, prompt):
    ks = [x for x in (drama_api._ctx['keys']().get('gemini'), drama_api._ctx['keys']().get('gemini2')) if x]
    if not ks:
        raise RuntimeError('no Gemini key')
    data = base64.b64encode(open(path, 'rb').read()).decode()
    body = dict(contents=[dict(parts=[dict(inline_data=dict(mime_type='audio/mp3', data=data)), dict(text=prompt)])],
                generationConfig=dict(temperature=0.1, maxOutputTokens=8000))
    last = None
    for m in ['gemini-3.6-flash', 'gemini-3-flash-preview', 'gemini-3.5-flash', 'gemini-flash-latest']:
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={ks[0]}',
                                         data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=300))
            return ''.join(p.get('text', '') for p in r['candidates'][0]['content']['parts'])
        except Exception as e:
            last = e
    raise RuntimeError(f'Gemini could not hear the take: {last}')


def _norm(s):
    return re.findall(r"[a-z0-9']+", s.lower())


def _clarity(sid, t, lyrics):
    """how much of the lyrics a listener actually hears: Gemini transcribes the take blind, we diff it word by word"""
    heard = _gemini_audio(_dir(sid) + '/' + t['file'], 'Transcribe exactly the sung words you hear, as plain text, one sung line per '
                          'line. Do not guess or fix words you cannot make out: write [unclear] instead. No timestamps, no commentary.')
    want, got = _norm(' '.join(lyric_lines(lyrics))), _norm(heard)
    sm = difflib.SequenceMatcher(None, want, got, autojunk=False)
    score = round(100 * sum(b.size for b in sm.get_matching_blocks()) / max(1, len(want)))
    bad = []
    for line in lyric_lines(lyrics):
        lw = _norm(line)
        if len(lw) < 3:
            continue
        m = difflib.SequenceMatcher(None, lw, got, autojunk=False)
        hit = sum(b.size for b in m.get_matching_blocks()) / len(lw)
        if hit < 0.6:
            bad.append(line)
    return dict(clarity=score, unclear_lines=bad[:12], heard=heard[:6000])


# ---------------- scenes ----------------
def line_times(take, lyrics):
    """map each sung lyric line to [start, end] using Suno's word alignment (sequential word matching)"""
    words = [w for w in take.get('words') or [] if _norm(w['w'])]
    flat = []
    for w in words:
        for tok in _norm(w['w']):
            flat.append((tok, w['s'], w['e']))
    lines, i = [], 0
    for line in lyric_lines(lyrics):
        toks = _norm(line)
        if not toks:
            continue
        j0 = i
        for tok in toks:                           # find each token within a small look-ahead window
            for k in range(i, min(len(flat), i + 6)):
                if flat[k][0] == tok:
                    i = k + 1
                    break
        seg = flat[j0:i] if i > j0 else []
        if seg:
            lines.append(dict(text=line, s=seg[0][1], e=seg[-1][2]))
        else:
            lines.append(dict(text=line, s=None, e=None))
    # fill unmatched lines by interpolation
    total = float(take.get('duration') or (flat[-1][2] if flat else 180))
    for k, l in enumerate(lines):
        if l['s'] is None:
            prev = next((lines[j]['e'] for j in range(k - 1, -1, -1) if lines[j]['e'] is not None), 0.0)
            nxt = next((lines[j]['s'] for j in range(k + 1, len(lines)) if lines[j]['s'] is not None), total)
            l['s'], l['e'] = prev, max(prev + 1.0, (prev + nxt) / 2)
    return lines, total


SHOT_MIN, SHOT_MAX = 1.4, 3.2        # Resilia: about 1.8s a shot (0.8-3.5); we cut every 1.5-3s


def build_scene_slots(take, lyrics):
    """shots tile the song with no gaps; each sung line is cut into 1-3 shots of 1.4-3.2s, cutting on word boundaries"""
    lines, total = line_times(take, lyrics)
    words = [w for w in take.get('words') or []]
    slots = []
    for k, l in enumerate(lines):
        s0 = 0.0 if k == 0 else l['s']
        e0 = lines[k + 1]['s'] if k + 1 < len(lines) else total
        du = e0 - s0
        if slots and du < SHOT_MIN:                       # too short for its own shot: extend the previous one
            slots[-1]['e'] = round(e0, 2); slots[-1]['lyric'] += ' / ' + l['text']
            continue
        parts = max(1, math.ceil(du / SHOT_MAX))
        cuts = [s0 + du * p / parts for p in range(1, parts)]
        # snap internal cuts to the nearest word start inside the line so a cut lands on a sung word
        ws = [w['s'] for w in words if s0 + 0.6 < w['s'] < e0 - 0.6]
        cuts = [min(ws, key=lambda t: abs(t - c)) if ws else c for c in cuts]
        edges = [s0] + sorted(set(round(c, 2) for c in cuts)) + [e0]
        for p in range(len(edges) - 1):
            slots.append(dict(s=round(edges[p], 2), e=round(edges[p + 1], 2), lyric=l['text'], part=p + 1 if len(edges) > 2 else None,
                              of=len(edges) - 1, pivotal=False))
    for n, sc in enumerate(slots, 1):
        sc['n'] = n
    return slots, total, lines


def scene_prompt(d, slots, prior=''):
    listing = '\n'.join(f"{s['n']}. [{s['s']:.1f}-{s['e']:.1f}s, {s['e'] - s['s']:.1f}s]{f' (shot {s[chr(112)+chr(97)+chr(114)+chr(116)]}/{s[chr(111)+chr(102)]} of this line)' if s.get('part') else ''} \"{s['lyric']}\"" for s in slots)
    return f"""You are the director and story artist on a Pixar feature, boarding an animated SONG AD for the Celani Odor Gun. Board it like
a movie, not a slideshow: every shot is a moving, acted moment. Study of the Resilia winners you are matching:
- average shot 1.8s; cuts land on sentence breaks and beats; constant variety: wide establishing shots when the place changes,
  medium shots of interaction, close-up and extreme close-up reactions (eyes, mouth, a tear), inserts and macro shots of objects
  (hands, a phone screen glow, the cushion, a cat's paw, a photo frame, the reflection of the screen in an eye), POV and
  over-the-shoulder shots, low and high angles.
- camera: about 40% slow eased push-ins on emotional realization, 35% static inserts/close-ups, 25% slow pans, tracks, tilts,
  crane-downs, rack focus. Never two identical framings in a row.
- acting: micro-expressions and physical weight: pupils widen, a tear rolls, brows furrow, a forced smile twitches, heavy tired
  breathing, shoulders drop, a head turns, hands pick things up, she walks into a room, sits down hard, hugs, laughs. Something
  physically changes in every shot.
- secondary motion: steam, curtains, hair strands, candle flicker, phone glow, dust in a light beam, the cat's tail.
- lighting follows the emotion: night blues + phone/lamp glow for the pain, cold grey morning for the realization, warm golden
  light for the payoff.
- about 15-20% of shots are LIP-SYNCED: the character sings that line on camera (close-up or medium close-up, facing camera or
  three-quarter). Use it on pivotal lines (the hook, the confession, the messenger's key line, the payoff, the last line).
  Everything else plays as voiceover over action, mouths closed.

MAIN CHARACTER (identical in every shot; use the model sheet): {d['character']['desc']}
THE DRAMA: {d.get('fear', '')}
MECHANISM HERO VISUAL (give it 4-8 macro shots inside the cushion: the smell blob soaked deep in the fibers, the enzyme as a glowing
character breaking it apart on a molecular level, the foam turning clean): {d.get('mechanism_visual', '')}

RULES
- "kind": "anim" (acted animated shot), "sing" (lip-synced close-up of the character singing that exact line), "insert" (object /
  macro / mechanism shot, usually no face), or "product" (when the line is about using the gun, spraying, the product name, the
  offer or the guarantee: the editor uses REAL Celani footage; set "surface": couch / rug / dog bed / recliner / carpet / curtains /
  car seat / mattress). 6-12% product shots. AI must never draw the gun, a sprayer, a bottle or cleaning products.
- "location": an id like "living_room_night"; shots in the same location keep the same room, furniture, time of day and outfit.
- "frame": the FIRST FRAME as a precise film still: shot size, lens feel, angle, subject placement, what she is doing at the start
  of the action, expression, set dressing, light sources and mood. No readable text anywhere (phone screens show only blurred
  glow / shapes).
- "motion": what happens over the shot for the animator and camera: the camera move with speed ("slow eased push-in"), the acting
  beat from start to end ("her eyes widen, she lowers the phone, a tear falls"), secondary motion. One or two sentences, specific.
- "end": for about a third of the shots where the change matters (a turn, standing up, the cushion turning clean), describe the
  LAST FRAME; else "".

SHOTS:
{listing}
{prior}
Reply JSON only: {{"shots": [{{"n": 1, "kind": "anim|sing|insert|product", "location": "...", "surface": "", "frame": "...", "motion": "...", "end": ""}}, ...one per shot, same n]}}"""


def write_scenes(sid):
    d = load(sid)
    take = next(t for t in d['song']['takes'] if t['n'] == d['song'].get('pick', 1))
    slots, total, lines = build_scene_slots(take, d['lyrics'])
    vis = {}
    for i in range(0, len(slots), 25):                 # chunks keep the JSON reply reliable
        chunk = slots[i:i + 25]
        prior = ''
        if vis:
            last = [vis[k] for k in sorted(vis)[-4:]]
            prior = ('\nCONTINUITY: earlier shots used these locations: ' + ', '.join(sorted(set(v.get('location', '') for v in vis.values())))
                     + '\nThe last shots before this chunk were: ' + ' | '.join(f"{v.get('kind')} {v.get('location')}: {v.get('frame', '')[:120]}" for v in last))
        r = llm.copy(scene_prompt(d, chunk, prior), 0.75, 'scripts')
        for x in r.get('shots', r.get('scenes', [])):
            if isinstance(x, dict) and x.get('n'):
                vis[int(x['n'])] = x
    scenes = []
    for sl in slots:
        v = vis.get(sl['n'], {})
        kind = v.get('kind') if v.get('kind') in ('anim', 'sing', 'insert', 'product') else 'anim'
        scenes.append(dict(sl, kind=kind, location=v.get('location', ''), surface=v.get('surface', ''),
                           image=v.get('frame') or v.get('image') or sl['lyric'], motion=v.get('motion') or 'slow eased push-in, she breathes and blinks',
                           end=v.get('end') or ''))
    return dict(scenes=scenes, total=round(total, 2), lines=lines)


# ---------------- frames + clips ----------------
def _frame_prompt(d, sc, which='start'):
    desc = sc['image'] if which == 'start' else sc['end']
    return (f"{LOOK}\nA single frame from the film, vertical 9:16 full-bleed (no borders, no split screen unless described).\n"
            f"SHOT: {desc}\nLocation: {sc.get('location')} (keep the room, furniture, light and outfit identical to any reference "
            f"frame from this location).\nACTING: the face and body must play exactly the emotion this shot describes, as a Pixar animator "
            f"would: in sad, hurt, lonely or shocked beats she does NOT smile (mouth soft or turned down, brows pinched up, wet eyes, "
            f"heavy posture); only smile where the shot says she is happy.\nThe character must match the model sheet exactly (same face, hair, glasses, body, outfit, pet)"
            f"{'' if sc['kind'] != 'insert' else ' when they appear at all'}.\nNo readable text, no captions, no logos, no signs, no spray "
            f"bottles, no sprayers, no cleaning products.")


def _frame_one(sid, n):
    d = load(sid)
    sc = next(s for s in d['scenes'] if s['n'] == n)
    key = str(n)
    try:
        update(sid, lambda x: x['frames'].__setitem__(key, dict(state='generating', t=time.time())))
        refs = [pub(sid, 'character.png')] + _style_refs(sid)[:2]
        prev = [s for s in d['scenes'] if s['n'] < n and s.get('location') == sc.get('location') and (d['frames'].get(str(s['n'])) or {}).get('file')]
        if prev:                                       # same room as an earlier frame: keep layout and light consistent
            refs.append(pub(sid, d['frames'][str(prev[-1]['n'])]['file']))
        url, usd = _task(IMG_MODEL_I2I, dict(prompt=_frame_prompt(d, sc), input_urls=refs, aspect_ratio='9:16', resolution='1K'), f'song {sid} frame {n}', 900)
        if usd:
            _learn('img', usd)
        fn = f'frame_{n:03d}.png'
        _fetch(url, _dir(sid) + '/' + fn)
        out = dict(state='done', url=url, file=fn, usd=round(usd, 3))
        if sc.get('end') and sc['kind'] in ('anim', 'insert'):
            url2, usd2 = _task(IMG_MODEL_I2I, dict(prompt=_frame_prompt(d, sc, 'end') + '\nThis is the LAST frame of the same shot: same '
                                                   'camera position unless the move says otherwise, same light.', input_urls=[pub(sid, fn)] + refs[:2],
                                                   aspect_ratio='9:16', resolution='1K'), f'song {sid} end frame {n}', 900)
            fn2 = f'frame_{n:03d}_end.png'
            _fetch(url2, _dir(sid) + '/' + fn2)
            out.update(end_file=fn2, usd=round(usd + usd2, 3))
        update(sid, lambda x: x['frames'].__setitem__(key, out))
    except Exception as e:
        update(sid, lambda x: x['frames'].__setitem__(key, dict(state='failed', error=str(e)[:300])))


def _clip_secs(sc):
    return int(min(10, max(3, math.ceil(sc['e'] - sc['s'] + 0.3))))


def _song_slice(sid, d, sc):
    """the sung audio for one lip-sync shot (with 0.25s handles), as an mp3 Kie can fetch"""
    take = next(t for t in d['song']['takes'] if t['n'] == d['song'].get('pick', 1))
    fn = f'sing_{sc["n"]:03d}.mp3'
    a = max(0.0, sc['s'] - 0.25)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{a:.2f}', '-t', f'{sc["e"] - a + 0.25:.2f}', '-i', _dir(sid) + '/' + take['file'],
                    '-ac', '1', '-b:a', '128k', _dir(sid) + '/' + fn], check=True)
    return fn, sc['s'] - a


def _clip_one(sid, n):
    d = load(sid)
    sc = next(s for s in d['scenes'] if s['n'] == n)
    fr = d['frames'].get(str(n)) or {}
    key = str(n)
    try:
        if not fr.get('file'):
            raise RuntimeError('make the frame first')
        update(sid, lambda x: x['clips'].__setitem__(key, dict(state='generating', t=time.time())))
        mode = d.get('clip_mode') or 'pro'
        if sc['kind'] == 'sing':
            afn, lead = _song_slice(sid, d, sc)
            prompt = (f"Pixar feature-film character singing this line with real emotion, perfectly lip-synced to the audio: \"{sc['lyric']}\". "
                      f"{sc['motion']} Natural blinks, breathing, subtle head and brow movement, eased camera. Keep the exact character, "
                      f"rendering and lighting of the image. No subtitles, no captions, no on-screen text or letters of any kind.")
            sm = d.get('sing_model') or 'infinitalk'     # Kling Avatar Pro burns gibberish subtitles into the picture, so InfiniTalk leads
            if sm == 'kling':
                url, usd = _task('kling/ai-avatar-pro', dict(image_url=pub(sid, fr['file']), audio_url=pub(sid, afn), prompt=prompt),
                                 f'song {sid} lipsync {n}', 2400)
            else:
                url, usd = _task('infinitalk/from-audio', dict(image_url=kie_upload(_dir(sid) + '/' + fr['file']),
                                                               audio_url=kie_upload(_dir(sid) + '/' + afn), prompt=prompt,
                                                               resolution='720p'), f'song {sid} lipsync {n}', 2400)
            secs = sc['e'] - sc['s'] + 0.5
            if usd:
                _learn('sing_s', usd / secs)
            extra = dict(lead=round(lead, 2), lipsync=True)
        else:
            secs = _clip_secs(sc)
            imgs = [pub(sid, fr['file'])] + ([pub(sid, fr['end_file'])] if fr.get('end_file') else [])
            prompt = (f"Pixar feature-film animation, appealing grounded performance with weight and easing. {sc['motion']} "
                      f"{'The character does not speak; mouth closed or natural breathing only. ' if sc['kind'] != 'insert' else ''}"
                      f"Keep the exact character, rendering, palette and lighting of the image. No warping, no morphing, no style change, no text.")
            url, usd = _task('kling-3.0/video', dict(prompt=prompt, image_urls=imgs, sound=False, duration=str(secs), mode=mode,
                                                     multi_shots=False), f'song {sid} clip {n}', 1800)
            if usd:
                _learn('clip_s_' + mode, usd / secs)
            extra = {}
        fn = f'clip_{n:03d}.mp4'
        _fetch(url, _dir(sid) + '/' + fn)
        update(sid, lambda x: x['clips'].__setitem__(key, dict(state='done', url=url, file=fn, usd=round(usd, 3), secs=secs, **extra)))
    except Exception as e:
        update(sid, lambda x: x['clips'].__setitem__(key, dict(state='failed', error=str(e)[:300])))


def _pool(fn, sid, ns, workers=4):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(lambda n: fn(sid, n), ns))


def _resume():
    """after a deploy restart, anything left 'generating' is marked failed so it can be retried"""
    for sid in os.listdir(SDIR):
        try:
            d = load(sid)
        except Exception:
            continue
        def fix(x):
            for grp in ('frames', 'clips'):
                for v in (x.get(grp) or {}).values():
                    if v.get('state') == 'generating':
                        v.update(state='failed', error='Interrupted by an app update. Click make again.')
            if (x.get('job') or {}).get('state') == 'running':
                x['job'] = dict(kind=x['job']['kind'], state='failed', error='Interrupted by an app update. Try again.')
            for k in ('character_job', 'song_job'):
                if (x.get(k) or {}).get('state') == 'running':
                    x[k] = dict(state='failed', error='Interrupted by an app update. Try again.')
            if (x.get('render') or {}).get('state') == 'rendering':
                x['render'] = dict(state='failed', error='Interrupted by an app update. Render again.')
        try:
            update(sid, fix)
        except Exception:
            pass


threading.Thread(target=_resume, daemon=True).start()


# ---------------- routes ----------------
@router.get('/api/songad')
def r_list(req: Request):
    _need(req)
    out = []
    for sid in sorted(os.listdir(SDIR), reverse=True)[:40]:
        try:
            d = load(sid)
            out.append(dict(id=sid, title=d.get('title') or 'untitled', src=(d.get('source') or {}).get('label', ''),
                            rendered=(d.get('render') or {}).get('state') == 'done'))
        except Exception:
            pass
    return out


@router.get('/api/songad/meta')
def r_meta(req: Request):
    _need(req)
    natives = []
    for sid in sorted(os.listdir(native.NDIR), reverse=True)[:40]:
        try:
            nd = native.load(sid)
            if nd.get('ad'):
                natives.append(dict(id=sid, title=nd['ad'].get('title') or (nd.get('angle') or {}).get('name') or sid,
                                    words=nd['ad'].get('words'), avatar=nd.get('avatar_name')))
        except Exception:
            pass
    avatars = [dict(id=a['id'], name=a['name']) for a in scriptgen.research_store()['avatars']]
    return dict(natives=natives, avatars=avatars, img_est=img_rate(), clip_est=clip_rate('std'), sing_est=sing_rate(), clip_est_pro=clip_rate('pro'), song_est=SONG_EST,
                playbook=bool(playbook()), claude=llm.has_claude())


@router.post('/api/songad/new')
async def r_new(req: Request):
    _need(req)
    b = await req.json()
    sid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    if b.get('native_id'):
        nd = native.load(b['native_id'])
        src = dict(type='native', id=b['native_id'], label='Native: ' + ((nd.get('ad') or {}).get('title') or b['native_id']))
    elif b.get('avatar'):
        name = next((a['name'] for a in scriptgen.research_store()['avatars'] if a['id'] == b['avatar']), b['avatar'])
        src = dict(type='research', avatar=b['avatar'], avatar_name=name, focus=b.get('focus', ''), label='Research: ' + name)
    else:
        raise HTTPException(400, 'pick a native ad or a research avatar')
    d = dict(id=sid, tok=uuid.uuid4().hex, created=time.time(), source=src, title='', lyrics='', styles=[], style='', vocal='f',
             character={}, song={}, scenes=[], frames={}, clips={}, render={})
    save(d)
    import shutil
    if os.path.exists(REFS + '/style_ref.png'):
        shutil.copy(REFS + '/style_ref.png', _dir(sid) + '/_style.png')
        for i in range(1, 5):
            if os.path.exists(f'{REFS}/style_{i}.png'):
                shutil.copy(f'{REFS}/style_{i}.png', f'{_dir(sid)}/_style_{i}.png')
    return _bg(sid, 'lyrics', lambda: write_lyrics(load(sid)), _apply_lyrics)


@router.get('/api/songad/{sid}')
def r_get(req: Request, sid: str):
    _need(req)
    d = load(sid)
    d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/save')
async def r_save(req: Request, sid: str):
    _need(req)
    b = await req.json()
    def fn(x):
        for k in ('lyrics', 'style', 'vocal', 'title', 'clip_mode', 'sing_model'):
            if k in b:
                x[k] = b[k]
        if 'character_desc' in b:
            x.setdefault('character', {})['desc'] = b['character_desc']
        if 'scenes' in b:                              # edits to scene prompts / kind
            by = {s['n']: s for s in b['scenes']}
            for s in x['scenes']:
                e = by.get(s['n'])
                if e:
                    for k in ('image', 'motion', 'kind', 'surface', 'location', 'end'):
                        if k in e:
                            s[k] = e[k]
    d = update(sid, fn)
    d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/lyrics')
async def r_lyrics(req: Request, sid: str):
    _need(req)
    b = await req.json()
    notes = (b.get('notes') or '').strip()
    return _bg(sid, 'lyrics', lambda: write_lyrics(load(sid), notes), _apply_lyrics)


@router.post('/api/songad/{sid}/character_ref')
async def r_char_ref(req: Request, sid: str):
    """optional: Benson's own reference image for the character's look (base64)"""
    _need(req)
    b = await req.json()
    raw = base64.b64decode(b['image_b64'].split(',')[-1])
    open(_dir(sid) + '/charref.png', 'wb').write(raw)
    d = update(sid, lambda x: x.setdefault('character', {}).update(ref_name='charref.png'))
    d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/character')
async def r_character(req: Request, sid: str):
    _need(req)
    b = await req.json()
    if b.get('desc'):
        update(sid, lambda x: x.setdefault('character', {}).update(desc=b['desc']))
    if not (load(sid).get('character') or {}).get('desc'):
        raise HTTPException(400, 'describe the character first')
    update(sid, lambda x: x.update(character_job=dict(state='running', t=time.time())))
    def run():
        try:
            r = make_character(sid)
            update(sid, lambda x: (x['character'].update(r), x.update(character_job=None, frames={}, clips={})))
        except Exception as e:
            update(sid, lambda x: x.update(character_job=dict(state='failed', error=str(e)[:300])))
    threading.Thread(target=run, daemon=True).start()
    d = load(sid); d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/song')
async def r_song(req: Request, sid: str):
    _need(req)
    d = load(sid)
    if not d.get('lyrics') or not d.get('style'):
        raise HTTPException(400, 'lyrics and a style first')
    update(sid, lambda x: x.update(song_job=dict(state='running', t=time.time())))
    def run():
        try:
            r = make_song(sid)
            best = max(r['takes'], key=lambda t: t.get('clarity') or 0)['n']
            update(sid, lambda x: x.update(song=dict(r, pick=best), song_job=None, scenes=[], frames={}, clips={}, render={}))
        except Exception as e:
            update(sid, lambda x: x.update(song_job=dict(state='failed', error=str(e)[:300])))
    threading.Thread(target=run, daemon=True).start()
    d = load(sid); d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/retime')
async def r_retime(req: Request, sid: str):
    """re-run word timing + clarity for the existing takes (no new song)"""
    _need(req)
    def fn():
        d = load(sid)
        takes = d['song']['takes']
        for t in takes:
            for k in ('words', 'timing_error', 'timing_src', 'timing_note'):
                t.pop(k, None)
            try:
                t.update(_timings(sid, d['song']['task'], t, d['lyrics']))
            except Exception as e:
                t['timing_error'] = str(e)[:200]
            try:
                t.update(_clarity(sid, t, d['lyrics']))
            except Exception as e:
                t['clarity_error'] = str(e)[:200]
        return takes
    return _bg(sid, 'retime', fn, lambda x, r: x['song'].update(takes=r))


@router.post('/api/songad/{sid}/pick')
async def r_pick(req: Request, sid: str):
    _need(req)
    b = await req.json()
    d = update(sid, lambda x: (x['song'].update(pick=int(b['take'])), x.update(scenes=[], frames={}, clips={}, render={})))
    d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/scenes')
async def r_scenes(req: Request, sid: str):
    _need(req)
    d = load(sid)
    if not (d.get('character') or {}).get('file'):
        raise HTTPException(400, 'make the character first')
    if not (d.get('song') or {}).get('takes'):
        raise HTTPException(400, 'make the song first')
    return _bg(sid, 'scenes', lambda: write_scenes(sid), lambda x, r: x.update(r, frames={}, clips={}, render={}))


def _quote(d, what, only=None):
    sc = [s for s in d['scenes'] if s['kind'] != 'product' and (not only or s['n'] in only)]
    if what == 'frames':
        todo = [s for s in sc if only or (d['frames'].get(str(s['n'])) or {}).get('state') != 'done']
        imgs = sum(2 if (s.get('end') and s['kind'] in ('anim', 'insert')) else 1 for s in todo)
        return len(todo), round(imgs * img_rate(), 2), [s['n'] for s in todo]
    todo = [s for s in sc if only or (d['clips'].get(str(s['n'])) or {}).get('state') != 'done']
    mode = d.get('clip_mode') or 'pro'
    usd = sum(_clip_secs(s) * clip_rate(mode) if s['kind'] != 'sing' else (s['e'] - s['s'] + 0.5) * sing_rate() for s in todo)
    secs = sum(_clip_secs(s) for s in todo)
    return secs, round(usd, 2), [s['n'] for s in todo]


@router.post('/api/songad/{sid}/quote')
async def r_quote(req: Request, sid: str):
    _need(req)
    b = await req.json()
    d = load(sid)
    n, usd, ns = _quote(d, b.get('what', 'frames'), set(b.get('only') or []))
    return dict(count=n, usd=usd, scenes=ns, learned=b.get('what') in _rates() or ('img' in _rates() if b.get('what') == 'frames' else 'clip_s' in _rates()))


@router.post('/api/songad/{sid}/frames')
async def r_frames(req: Request, sid: str):
    _need(req)
    b = await req.json()
    d = load(sid)
    n, usd, ns = _quote(d, 'frames', set(b.get('only') or []))
    if float(b.get('approved_usd') or 0) < usd - 0.01:
        raise HTTPException(400, f'approve about ${usd} first')
    for k in ns:
        update(sid, lambda x: x['frames'].__setitem__(str(k), dict(state='queued')))
    # frames go in scene order 4 at a time, so later frames in the same room can reference the earlier one
    threading.Thread(target=_pool, args=(_frame_one, sid, ns, 4), daemon=True).start()
    d = load(sid); d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/clips')
async def r_clips(req: Request, sid: str):
    _need(req)
    b = await req.json()
    d = load(sid)
    secs, usd, ns = _quote(d, 'clips', set(b.get('only') or []))
    ns = [k for k in ns if (d['frames'].get(str(k)) or {}).get('file')]
    if float(b.get('approved_usd') or 0) < usd - 0.01:
        raise HTTPException(400, f'approve about ${usd} first')
    for k in ns:
        update(sid, lambda x: x['clips'].__setitem__(str(k), dict(state='queued')))
    threading.Thread(target=_pool, args=(_clip_one, sid, ns, 4), daemon=True).start()
    d = load(sid); d.pop('tok', None)
    return d


@router.post('/api/songad/{sid}/render')
async def r_render(req: Request, sid: str):
    _need(req)
    d = load(sid)
    missing = [s['n'] for s in d['scenes'] if s['kind'] != 'product' and (d['clips'].get(str(s['n'])) or {}).get('state') != 'done']
    if missing:
        raise HTTPException(400, f'every shot needs its animated clip first (no still frames in the final). Missing: {missing[:20]}')
    update(sid, lambda x: x.update(render=dict(state='rendering', t=time.time(), step='starting')))
    log = open(_dir(sid) + '/render.log', 'w')
    subprocess.Popen([os.sys.executable, APP + '/engine/song_render.py', sid], cwd=APP + '/engine', stdout=log, stderr=subprocess.STDOUT,
                     env=dict(os.environ, ADGEN_DATA=DATA, ADGEN_LIB=DATA + '/lib', PYTHONUNBUFFERED='1'))
    d = load(sid); d.pop('tok', None)
    return d


@router.get('/api/songad/{sid}/file/{name}')
def r_file(req: Request, sid: str, name: str, dl: int = 0):
    _need(req)
    p = _dir(sid) + '/' + os.path.basename(name)
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, filename=os.path.basename(name) if dl else None)


@router.get('/pub/song/{tok}/{sid}/{name}')
def r_pub(tok: str, sid: str, name: str):
    try:
        d = load(sid)
    except Exception:
        raise HTTPException(404)
    p = _dir(sid) + '/' + os.path.basename(name)
    if tok != d.get('tok') or not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)
