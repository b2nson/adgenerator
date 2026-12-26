"""UGC + Podcast tabs (2026-11-07): realistic AI talking-head ads.
Concept card -> script (one spoken sentence per line) -> character (JSON-prompt avatar, optionally from a reference screenshot)
+ background -> Google Gemini Omni Flash 1.1 on Kie speaks each take (character_id carries face + voice so every take is the same
person) -> auto-edit every take (ElevenLabs word timestamps: cut repeated words, extra words, dead air) -> stitch one A-roll ->
open it in the Voiceover storyboard (format 'talk') to lay b-roll over any line, render, Send to CapCut.

Look, method and rules come from Benson's 10 reference ads + the CEO_Vlad "hyper realistic AI UGC" guide:
face from a structured JSON prompt (not a vague description), the setting matches the claim, write actions not benefits,
natural hand gestures + blinks, eye contact holds on camera (UGC) or on the host (podcast), voice carries the room's acoustics."""
import os, re, json, time, uuid, base64, shutil, threading, subprocess, difflib, urllib.request, urllib.error
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

router = APIRouter()
_ctx = {'base': ''}
DATA = os.environ.get('ADGEN_DATA', '/data')
TDIR = DATA + '/talk'
APP = os.path.dirname(os.path.abspath(__file__))
OMNI = 'google/gemini-omni-flash-1-1'
WAN_USD_S = 0.04          # 11-10 Wan 3.0 480P on Kie: about 40 credits per 5 s (Kie example), learned from real runs below
def take_price(d, secs):
    return round(secs * WAN_USD_S, 3) if d.get('engine') == 'wan3' else OMNI_PRICE[secs]
OMNI_PRICE = {4: 0.315, 6: 0.42, 8: 0.525, 10: 0.63}          # Kie list price per take, same at 360p-1080p; we render 720p
IMG_EST = 0.03
_LOCK = threading.Lock()

# Gemini's 30 prebuilt voices (Omni audio presets). Genders per Google's voice list.
VOICES_F = ['achernar', 'aoede', 'autonoe', 'callirrhoe', 'despina', 'erinome', 'gacrux', 'kore', 'laomedeia', 'leda',
            'pulcherrima', 'sulafat', 'vindemiatrix', 'zephyr']
VOICES_M = ['achird', 'algenib', 'algieba', 'alnilam', 'charon', 'enceladus', 'fenrir', 'iapetus', 'orus', 'puck',
            'rasalgethi', 'sadachbia', 'sadaltager', 'schedar', 'umbriel', 'zubenelgenubi']

MODES = {
    'ugc': dict(
        label='UGC talking head',
        frame=('vertical 9:16 selfie video frame from an iPhone front camera held at arm\'s length, eye level, slight wide-angle '
               'front-camera perspective, the person fills the upper two thirds of the frame, looking straight into the lens'),
        perf=('talks straight into the phone lens like she is FaceTiming a close friend, eye contact holds on the lens through every '
              'line. Relaxed natural hand gestures with her free hand while she talks (an open palm, a small shrug, a hand to her chest, '
              'a loose wave toward the room); she never counts on her fingers or makes signs. Real blinks, small head tilts and '
              'eyebrow raises, a tiny bit of handheld phone sway'),
        audio='her voice sounds like an iPhone microphone in this room (close, slightly roomy, faint room tone), no music',
        setting_default='her own lived-in living room in the afternoon, beige couch behind her, a throw blanket, family photos, soft window light'),
    'podcast': dict(
        label='Podcast clip',
        frame=('vertical 9:16 crop of a professional video podcast shot on a cinema camera, medium close-up from a three-quarter side '
               'angle, shallow depth of field, the guest sits at a table with a black dynamic broadcast microphone on a boom arm in front '
               'of the mouth and over-ear headphones on'),
        perf=('talks to the host who sits off-camera to the side; NEVER looks at the camera. Animated, engaged, explaining something '
              'she knows well: natural hand gestures above the table, leans in on the key words, nods, real blinks, a quick smile'),
        audio='her voice sounds like a broadcast microphone in a treated podcast studio (close, warm, clean, no echo), no music',
        setting_default='a warm podcast studio: dark grey acoustic wall, soft practical lamp glow, a shelf with plants and books slightly out of focus'),
}


def init(need, keys, spend):
    _ctx.update(need=need, keys=keys, spend=spend)
    os.makedirs(TDIR, exist_ok=True)
    threading.Thread(target=_resume, daemon=True).start()


def _resume():
    """after a restart: takes whose Omni task was already submitted keep going; anything else that was running is marked failed"""
    boot = time.time()
    time.sleep(3)
    for pid in os.listdir(TDIR):
        try:
            d = load(pid)
        except Exception:
            continue
        for k, j in (d.get('jobs') or {}).items():
            if (j.get('t') or 0) >= boot:          # started after this boot: not a leftover
                continue
            if j.get('state') != 'running':
                continue
            if k.startswith('take_') and j.get('task'):
                tid, task, ref = k[5:], j['task'], j.get('ref')

                def run(pid=pid, tid=tid, task=task, ref=ref, k=k):
                    try:
                        finish_take(pid, tid, task, ref)
                        update(pid, lambda x: x['jobs'].update({k: dict(state='done', t=time.time())}))
                    except Exception as e:
                        update(pid, lambda x: x['jobs'].update({k: dict(state='failed', error=str(e)[:300], t=time.time())}))
                threading.Thread(target=run, daemon=True).start()
            elif k.startswith('scene_') and j.get('task'):   # 11-12: a submitted Drama clip; scenes._resume picks it up, never fail it here
                continue
            elif k == 'outline' and d.get('mode') == 'scenes':      # 11-11: a Drama outline cut off by a deploy starts again by itself
                import scenes
                _bg(pid, 'outline', lambda pid=pid: scenes.write_outline(pid))
            else:
                update(pid, lambda x, k=k: x['jobs'].update({k: dict(state='failed', error='interrupted by an app restart; run it again', t=time.time())}))


def busy():
    """running jobs a restart would cut off (outline, script, stitch...); Omni / Seedance tasks already submitted resume by themselves"""
    out = []
    for pid in os.listdir(TDIR):
        try:
            d = load(pid)
        except Exception:
            continue
        for k, j in (d.get('jobs') or {}).items():
            if j.get('state') == 'running' and (not j.get('task') or k.startswith('scene_')) and time.time() - (j.get('t') or 0) < 2400:   # 11-12: Drama clips block deploys too
                out.append(dict(id=f'{pid}:{k}', state='running'))
    return out


def _base(req):
    if not _ctx['base']:
        _ctx['base'] = str(req.base_url).rstrip('/').replace('http://', 'https://')


def _dir(pid):
    return f'{TDIR}/{os.path.basename(pid)}'


def load(pid):
    p = _dir(pid) + '/talk.json'
    if not os.path.exists(p):
        raise HTTPException(404, 'no such project')
    return json.load(open(p))


def _snapshot(p, every=600, keep=40):
    """11-13: a 1:15 AM overwrite wiped a Drama draft with no way back. Before a project file is replaced, keep a copy of the old
    one in <project>/history/ (at most one every 10 minutes, newest 40 kept), so any bad save can be rolled back."""
    try:
        if not os.path.exists(p):
            return
        h = os.path.join(os.path.dirname(p), 'history')
        os.makedirs(h, exist_ok=True)
        old = sorted(f for f in os.listdir(h) if f.startswith('talk-') and f.endswith('.json'))
        if old and time.time() - os.path.getmtime(os.path.join(h, old[-1])) < every:
            return
        shutil.copy2(p, os.path.join(h, time.strftime('talk-%Y%m%d-%H%M%S.json', time.gmtime())))
        for f in old[:max(0, len(old) + 1 - keep)]:
            os.remove(os.path.join(h, f))
    except Exception as e:
        print('[talk] snapshot failed', p, e, flush=True)


def save(d):
    with _LOCK:
        p = _dir(d['id']) + '/talk.json'
        _snapshot(p)
        json.dump(d, open(p + '.tmp', 'w'), indent=1)
        os.replace(p + '.tmp', p)


def update(pid, fn):
    with _LOCK:
        p = _dir(pid) + '/talk.json'
        d = json.load(open(p))
        fn(d)
        _snapshot(p)
        json.dump(d, open(p + '.tmp', 'w'), indent=1)
        os.replace(p + '.tmp', p)
        return d


def _not_scenes(d):
    """11-13: Drama (mode 'scenes') projects are stored as talk projects, but the Voiceover/Yapper take planner regroups their
    lines and throws away every scene's shots, blocking, prompts and clips. Those routes must never touch a Drama project."""
    if d.get('mode') == 'scenes':
        raise HTTPException(409, 'this is a Drama project; open it in the Drama tab (/drama?p=' + str(d.get('id')) + ')')


def pub(d, name):
    return f"{_ctx['base']}/pub/talk/{d['tok']}/{d['id']}/{name}"


def _kie(path, body=None):
    import drama_api
    return drama_api._kie(path, body)


def _bg(pid, kind, fn):
    """run fn() in a thread with a visible job state on the project"""
    update(pid, lambda x: x.setdefault('jobs', {}).update({kind: dict(state='running', t=time.time())}))

    def run():
        try:
            fn()
            update(pid, lambda x: x['jobs'].update({kind: dict(state='done', t=time.time())}))
        except Exception as e:
            msg = getattr(e, 'detail', None) or str(e) or repr(e)
            print(f'[talk] {kind} failed: {msg}', flush=True)
            update(pid, lambda x: x['jobs'].update({kind: dict(state='failed', error=str(msg)[:400], t=time.time())}))
    threading.Thread(target=run, daemon=True).start()


def words(t):
    return re.findall(r"[A-Za-z0-9'][A-Za-z0-9'\-]*", t or '')


_ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
_TENS = 'x x twenty thirty forty fifty sixty seventy eighty ninety'.split()


def _num(w):
    """'20' -> 'twenty', '35' -> 'thirtyfive' (matches 'thirty-five' after norm), '100' -> 'onehundred'"""
    try:
        n = int(w)
    except ValueError:
        return w
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (_ONES[n % 10] if n % 10 else '')
    if n < 1000 and n % 100 == 0:
        return _ONES[n // 100] + 'hundred'
    return w


def norm(w):
    w = re.sub(r"[^a-z0-9]", '', w.lower())
    return _num(w) if w.isdigit() else w


# ---------------------------------------------------------------- script
def script_prompt(d, notes=''):
    import native
    m = d['mode']
    secs = int(d.get('secs') or 40)
    who = ('a real woman in her 50s filming herself on her phone (organic UGC, a discovery she is sharing)' if m == 'ugc' else
           'a guest on a popular video podcast explaining something to the host, like an expert friend telling a story')
    research = ''
    if d.get('research_avatar'):                 # 11-09 Benson: real Research Map lines (Reddit + buyer surveys) for this avatar
        try:
            import scriptgen
            dg, _ = scriptgen.digest(d['research_avatar'], d.get('angle') or '')
            if dg:
                research = ('REAL CUSTOMER RESEARCH for this avatar (Reddit threads + our post-purchase surveys, ranked by how many people '
                            'said it). Build the hook and every pain, failed fix and objection from THESE, in the customers\' own plain words '
                            'rewritten as her own story. Never quote them as testimonials, never use health, grief or money-hardship details, '
                            'no invented numbers:\n' + dg[:11000] + '\n')
        except Exception as e:
            print('[talk] research digest failed', e, flush=True)
    prior = ''
    if notes and d.get('lines'):
        prior = '\nCURRENT SCRIPT (rewrite it following Benson\'s notes; keep what he did not ask to change):\n' + \
                '\n'.join(l['text'] for l in d['lines']) + f'\nBENSON\'S NOTES: {notes}\n'
    return f"""{native.PRODUCT}

{native.POSITIONING}

{native.AUDIENCE}

{native.AUTHORITY_RULE}

PROOF: no invented stats, studies, customer counts, star ratings or reviews. The offer is 3 free gifts with every order and a 30 day
money back guarantee. No UV, disinfect or sanitize claims. No em dashes.

Write a SPOKEN {('UGC talking-head' if m == 'ugc' else 'podcast clip')} ad script for Meta. The speaker is {who}.
BENSON'S AD CONCEPT CARD (build everything on it; keep his angle, names, details and emotion):
{d.get('concept', '')}
{('ANGLE / DIRECTION FROM BENSON (the whole script argues this one angle; his words win): ' + d['angle']) if d.get('angle') else ''}
{research}{prior}
RULES FOR A HUMAN READ (this is spoken by an AI video model; anything that reads as written gets clocked as AI):
- About {secs} seconds spoken at 2.6 words a second: {int(secs * 2.6 * 0.9)} to {int(secs * 2.6 * 1.05)} words total.
- One spoken sentence per line, 6 to 16 words each. Line 1 is the hook: a gut-punch first-person confession or a pattern-interrupt
  question that stops the avatar in the concept card mid-scroll (default: a 50+ pet owner).
- Talk like a real person to a friend in a car: contractions, plain words, short fragments, an occasional "honestly", "like",
  "okay so", a self-correction ("it was, no, it was worse than that"). No marketing words, no lists of benefits.
- Write ACTIONS and moments, not benefits ("I sprayed the couch and sat down", not "it eliminates odors").
- {('Podcast: the guest explains the WHY like an insider (why sprays and candles fail, what actually breaks the smell down), the host is off camera and never speaks.' if m == 'podcast' else 'UGC: she talks to camera about her own place (her house, or the RV, car or rental the concept card is about), her own pets if the concept has them, her own embarrassment, then the find.')}
- ZAKARIA'S MASTERCLASS (follow silently): line 1 does the 3 jobs in 3 seconds (attention, 'that's me', an open loop) and stacks 2+
  techniques (trigger phrase like 'my daughter asked', strange specificity, emotion, mid-scene). Lines 1-3 = hook, anchor, open loop.
  UGC is PAST tense about the problem, first person, spoken. Short UGC story arc: gut-punch hook with a loop ('I wish I knew this
  sooner') -> the problem so the viewer thinks 'that's my house' -> the dark feeling she wants out of -> the breaking point -> the
  find -> what changed, as moments you could film -> someone else noticing -> simple nudge. Specific (ages, names, dollars, days),
  sensory (name the smell, where it hits her), one damaging admission (it wasn't instant, the old spot took 3 rounds), rhythm mixes
  short punches with longer lines, zero copywriter voice.
- Mention the Celani Odor Gun by name once or twice. End with a natural nudge (the 3 free gifts and the 30 day guarantee), said like a person, not an announcer.
Return JSON: {{"title": "3-6 word title", "lines": ["...", "..."],
 "character": "one sentence: who should say this (age, look, vibe) so it is plausible",
 "setting": "one sentence: where she is filming (must suit the claim, e.g. her living room next to the dog bed)"}}"""


def write_script(pid, notes=''):
    import llm, scriptgen
    d = load(pid)
    r = llm.copy(script_prompt(d, notes) + __import__('learnings').block('video') + __import__('refs').block('yapper' if d['mode'] == 'ugc' else 'podcast'), 0.85, 'scripts')
    lines = [scriptgen.clean(x).strip() for x in r.get('lines') or [] if str(x).strip()]
    if not lines:
        raise RuntimeError('the writer returned no lines')

    def ap(x):
        x['title'] = x.get('title') or (r.get('title') or '')[:60]
        x['lines'] = [dict(id=uuid.uuid4().hex[:8], text=t) for t in lines]
        if not x.get('char', {}).get('desc'):
            x.setdefault('char', {})['desc'] = r.get('character', '')
        if not x.get('set', {}).get('desc'):
            x.setdefault('set', {})['desc'] = r.get('setting', '')
        x['clips'] = []
        x['clips'] = plan_takes(x)
    update(pid, ap)


# ---------------------------------------------------------------- character + background
JSON_RULES = """Write ONE structured JSON image prompt for a hyper-realistic photo (the "JSON prompt" method: every field separate so
nothing is left to interpretation). Keys: subject {age, gender, ethnicity, face (shape, features, skin texture with pores and fine
lines, no makeup or light everyday makeup), hair, expression, body}, wardrobe, pose, camera {device, lens, angle, distance, framing},
lighting, environment {location, background details, props}, color_and_texture, realism_notes, negative.
It must look like an unretouched real photo of an ordinary person, not a model: real skin, a little asymmetry, flyaway hairs,
natural under-eye, everyday clothes, a lived-in real place. No text, logos or watermarks anywhere. NEVER show any cleaning
product, spray bottle, spray gun or branded package in the photo (the product is added later from real footage); drop any product
the person or setting description mentions."""


def _gemini_vision(prompt, img_bytes, mime='image/jpeg', extra=None):
    import picker
    k = picker._key('gemini2') or picker._key('gemini')
    if not k:
        raise RuntimeError('no Gemini key in Settings')
    parts = [dict(inline_data=dict(mime_type=mime, data=base64.b64encode(img_bytes).decode()))]
    for b in extra or []:
        parts.append(dict(inline_data=dict(mime_type='image/jpeg', data=base64.b64encode(b).decode())))
    body = dict(contents=[dict(parts=parts + [dict(text=prompt)])],
                generationConfig=dict(responseMimeType='application/json', temperature=0.6))
    last = None
    for m in ('gemini-3.6-flash', 'gemini-3-flash-preview', 'gemini-3.5-flash', 'gemini-flash-latest', 'gemini-3.6-flash', 'gemini-2.5-flash'):
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}',
                                         data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=150))
            import scriptgen
            return scriptgen._loads(r['candidates'][0]['content']['parts'][0]['text'])
        except Exception as e:
            last = e
            time.sleep(8)
    raise RuntimeError(f'Gemini vision failed: {last}')


def avatar_json(d):
    """the structured prompt for the keyframe: the person already in the setting, in the mode's framing"""
    import scriptgen
    M = MODES[d['mode']]
    c, s = d.get('char') or {}, d.get('set') or {}
    want = (f"MODE FRAMING (keep exactly): {M['frame']}.\nPERSON: {c.get('desc') or 'a believable woman in her 50s who owns a dog'}\n"
            f"SETTING / BACKGROUND: {s.get('desc') or M['setting_default']}\n"
            f"{'Her mouth is relaxed and slightly open as if mid-sentence; she is looking into the lens.' if d['mode'] == 'ugc' else 'She is mid-sentence, looking off to the side at the host, a hand slightly raised.'}")
    if c.get('ref'):        # reference screenshot: copy composition, lighting and type of person 1:1 from scratch (not the individual)
        img = open(_dir(d['id']) + '/' + c['ref'], 'rb').read()
        r = _gemini_vision(JSON_RULES + '\nRecreate this reference frame ONE TO ONE from scratch as a JSON prompt (same type of person, '
                           'same age range, pose, framing, lighting, wardrobe and environment) but a NEW person, not this individual. '
                           'Then apply these overrides where they conflict:\n' + want + '\nReturn {"json_prompt": {...}}', img)
    else:
        r = scriptgen._gem(JSON_RULES + '\n' + want + '\nReturn {"json_prompt": {...}}', 0.8)
    return r.get('json_prompt') or r


def make_avatars(pid, n=2):
    import song
    d = load(pid)
    jp = avatar_json(d)
    prompt = 'Hyper-realistic unretouched photo, vertical 9:16. ' + json.dumps(jp, ensure_ascii=False)
    out, errs = [], []

    def one(k):
        try:
            url, usd = song._task(song.IMG_MODEL_T2I, dict(prompt=prompt[:3900], aspect_ratio='9:16', resolution='2K'), f'talk {pid} avatar', 900)
            f = f'avatar_{uuid.uuid4().hex[:6]}.png'
            urllib.request.urlretrieve(url, _dir(pid) + '/' + f)
            out.append(f)
        except Exception as e:
            errs.append(str(e))
    th = [threading.Thread(target=one, args=(k,)) for k in range(n)]
    [t.start() for t in th]; [t.join() for t in th]
    if not out:
        raise RuntimeError('image generation failed: ' + '; '.join(errs)[:300])
    update(pid, lambda x: (x['char'].update(json=jp), x['char'].setdefault('options', []).extend(out),
                           x['char'].update(file=x['char'].get('file') or out[0])))


def make_angle2(pid):
    """podcast: a second camera angle of the same person in the same studio (the cut-away angle real podcasts use)"""
    import song
    d = load(pid)
    c = d['char']
    prompt = ('The SAME person in the SAME podcast studio, same clothes, same headphones and microphone, but the second camera: a tighter '
              'medium close-up from the other side (front three-quarter from the left), she is still looking at the host off camera, '
              'mid-sentence. Hyper-realistic unretouched photo, vertical 9:16, shallow depth of field, no text.')
    url, usd = song._task(song.IMG_MODEL_I2I, dict(prompt=prompt, input_urls=[pub(d, c['file'])], aspect_ratio='9:16', resolution='2K'),
                          f'talk {pid} angle 2', 900)
    f = f'angle2_{uuid.uuid4().hex[:6]}.png'
    urllib.request.urlretrieve(url, _dir(pid) + '/' + f)
    update(pid, lambda x: x['char'].update(angle2=f))


def ensure_character(pid):
    """Omni voice profile + character (both free on Kie). Re-made whenever the picked face or the voice changes."""
    d = load(pid)
    c = d['char']
    v = c.get('voice') or {}
    sig = f"{c.get('file')}|{v.get('base')}|{v.get('desc')}"
    if c.get('character_id') and c.get('sig') == sig:
        return c['character_id']
    if not c.get('file'):
        raise RuntimeError('pick a face first')
    # 11-09 Benson: no voice picker; the closest Google voice is picked from the person and locked for every take
    base = v.get('base') or ('charon' if re.search(r"\b(man|male|guy|husband|dad|father|grandpa|he|his)\b", c.get('desc') or '', re.I) else 'sulafat')
    vdesc = v.get('desc') or ('natural, warm, unpolished American conversational voice; real pacing with small pauses; '
                              + (c.get('desc') or ''))
    a = _kie('/api/v1/omni/audio/create', dict(audio_id=base, name=f"{(d.get('title') or 'talk')[:30]} voice",
                                               voice_description=vdesc[:2000],
                                               example_dialogue=(d['lines'][0]['text'] if d.get('lines') else 'Okay so listen to this.')[:118]))
    aid = a.get('audioId') or a.get('audio_id')
    ch = _kie('/api/v1/omni/character/create', dict(descriptions=(c.get('desc') or 'the person in the photo')[:2000],
                                                    image_urls=[pub(d, c['file'])], audio_ids=[aid],
                                                    character_name=re.sub(r'[^A-Za-z0-9 ]', '', d.get('title') or 'Speaker')[:30] or 'Speaker'))
    cid = ch.get('characterId') or ch.get('character_id')
    if not cid:
        raise RuntimeError(f'Kie did not return a character: {ch}')
    update(pid, lambda x: x['char'].update(character_id=cid, audio_id=aid, sig=sig))
    return cid


# ---------------------------------------------------------------- takes
def group_lines(lines, short=False):
    """pack lines into Omni takes of up to 10 s (about 22 words), never splitting a line.
    short=True (11-09 Benson: Omni fumbles long reads): one line per take, so each take is a 4-6 s read"""
    if short:
        return [[l] for l in lines]
    takes, cur, cw = [], [], 0
    for l in lines:
        w = len(words(l['text']))
        if cur and (cw + w > 22 or len(cur) >= 3):
            takes.append(cur); cur, cw = [], 0
        cur.append(l); cw += w
    if cur:
        takes.append(cur)
    return takes


def take_secs(text):
    need = len(words(text)) / 2.6 + 1.3
    return next((s for s in (4, 6, 8, 10) if s >= need), 10)


CLAUSE = re.compile(r",\s+(?=(?:which|that|who|because|so|but|and|then|until|since|while|even)\b)|[;:]\s+|\s+[-\u2013\u2014]\s+", re.I)


def chunk_line(text, max_w=16, hard=22):
    """11-10 Benson: Omni fumbles long reads, so a line over ~16 words is split at its most natural break
    (', which / , because / , but ...' first, then a comma, then ' and '), keeping each piece 4+ words.
    A piece is split again only if it is still over ~22 words (about 9 s)."""
    w = words(text)
    if len(w) <= max_w:
        return [text]
    def cuts(rx):
        out = []
        for m in rx.finditer(text):
            keep = 1 if text[m.start()] in ',;:' else 0
            a, b = text[:m.start() + keep].strip(), text[m.end():].strip()
            if len(words(a)) >= 4 and len(words(b)) >= 4:
                out.append((a, b))
        return out
    for rx in (CLAUSE, re.compile(r",\s+"), re.compile(r"\s+(?=(?:and|but|so|which|because|before|after|until)\s)", re.I)):
        c = cuts(rx)
        if c:
            a, b = min(c, key=lambda ab: abs(len(words(ab[0])) - len(w) / 2))
            return [p for part in (a, b) for p in (chunk_line(part, hard, hard) if len(words(part)) > hard else [part])]
    return [text]


def chunk_lines(lines, max_w=16):
    out = []
    for l in lines:
        parts = chunk_line(l['text'], max_w)
        for j, t in enumerate(parts):
            out.append(dict(l, text=t, id=l['id'] if j == 0 else uuid.uuid4().hex[:8]))
    return out


def plan_takes(d):
    if d.get('mode') == 'scenes':          # 11-13: Drama scenes are planned by scenes.py; regrouping them here wiped a whole draft
        return d.get('clips') or []
    old = {tuple(c['line_ids']): c for c in d.get('clips') or []}
    out = []
    for k, grp in enumerate(group_lines(d['lines'], bool(d.get('short_takes')))):
        ids = tuple(l['id'] for l in grp)
        text = ' '.join(l['text'] for l in grp)
        c = old.get(ids)
        if c and c.get('text') == text:
            out.append(c)
        else:
            out.append(dict(id=uuid.uuid4().hex[:8], line_ids=list(ids), text=text, secs=take_secs(text), versions=[], pick=-1))
    return out


def _perf_beats(d, say, secs):
    """11-09 Benson: the editor's 'Performance and Natural Actions': one natural gesture / expression tied to each phrase"""
    try:
        import drama
        r = drama._gem(f"""You direct a {secs}-second {'selfie UGC' if d['mode'] == 'ugc' else 'video podcast'} take. The person says:
"{say}"
Write how a REAL person would perform it, tied to the words, like a good director's notes. Small and true, never theatrical:
real blinks, a subtle nod, a tiny shrug, a hand to the chest, a short exhale, a half smile, eyebrows lifting on a question,
leaning in on the key word. Name the ONE word to stress. Overall emotion in a few words.
Return JSON: {{"beats": [{{"on": "a few words of the line", "do": "the gesture / expression"}}], "stress": "word", "emotion": "...",
"delivery": "pace + feeling, e.g. slightly fast but clear, relieved and warm"}}  (2 to 4 beats)""", 0.6)
        b = [x for x in (r.get('beats') or []) if isinstance(x, dict) and x.get('on') and x.get('do')][:4]
        if b:
            return b, r.get('stress') or '', r.get('emotion') or '', r.get('delivery') or ''
    except Exception as e:
        print('[talk] perf beats failed', e, flush=True)
    return [], '', '', ''


def take_prompt(d, c, k):
    """11-09 Benson: the talking-head take in our editor's Flow/Omni format: identity lock, environment lock, camera,
    exact script, per-phrase performance, voice + audio rules, strict negatives"""
    M = MODES[d['mode']]
    s = d.get('set') or {}
    say = c['text'].replace('"', "'")
    secs = int(c.get('secs') or 8)
    setting = re.sub(r'[^,.;]*\b(celani|odor gun|spray\w*|bottle|product)\b[^,.;]*[,.;]?', '', s.get('desc') or '', flags=re.I).strip()
    jp = (d.get('char') or {}).get('json') or {}
    look = ''
    if isinstance(jp, dict):
        sub = jp.get('subject') or {}
        bits = [sub.get('hair'), jp.get('wardrobe') if isinstance(jp.get('wardrobe'), str) else json.dumps(jp.get('wardrobe'))[:300] if jp.get('wardrobe') else '']
        look = '; '.join(str(b) for b in bits if b)
    if 'perf' not in c:                         # Gemini writes the per-phrase performance for this take
        b, st, em, dl = _perf_beats(d, say, secs)
        c['perf'] = dict(beats=b, stress=st, emotion=em, delivery=dl)
    P = c.get('perf') or {}
    beats = '\n'.join(f'On "{x["on"]}": {x["do"]}.' for x in P.get('beats') or []) or M['perf'] + '.'
    ugc = d['mode'] == 'ugc'
    cam_fx = ('Raw iPhone footage: slight natural handheld sway, imperfect framing, soft phone lens, mild autofocus breathing, '
              'occasional exposure shifts, muted natural colors, realistic skin pores and fine lines. Never like a commercial.') if ugc else \
             'Clean cinema-camera podcast look, natural skin texture, never glossy.'
    return f"""TALKING HEAD — TAKE {k + 1} | {secs} SECONDS | VERTICAL 9:16
CLEAN FRAME: raw unedited camera original, straight off the phone before any editing app. Absolutely no on-screen text of any kind: no subtitles, no captions, no burned-in words, no lower thirds. The picture contains only the person and the room.

CHARACTER LOCK
The person is the character exactly as in the reference image: same face, hair, skin texture, body proportions{(', wearing exactly: ' + look) if look else ' and clothes'}. Never change or swap identity or outfit.

ENVIRONMENT LOCK
{setting or M['setting_default']}. Same room, same camera position and same lighting as the reference image.

CAMERA
{M['frame']}. One continuous take, no cuts, no zoom. {cam_fx}

EXACT SCRIPT — SPEAK EVERY WORD
"{say}"
{'Pronounce "Celani" as "seh-LAH-nee". ' if 'celani' in say.lower() else ''}She says exactly these words once, nothing else: no intro, no repeats. Then she stops and holds a natural relaxed look for a moment.

PERFORMANCE AND NATURAL ACTIONS
She {M['perf']}.
{beats}
{('Stress "' + P['stress'] + '" naturally, without shouting. ') if P.get('stress') else ''}Delivery: {P.get('delivery') or 'natural conversational pace, clear'}{('; feeling: ' + P['emotion']) if P.get('emotion') else ''}. A real person talking to a friend, not a voice actor.

VOICE AND AUDIO
Her own natural voice, the same voice in every take of this ad, accurate lip sync, believable breathing. {M['audio']}. No other voices, no sound effects.

STRICT NEGATIVE PROMPT
No subtitles, no captions, no burned-in words, no on-screen text of any kind, no labels, logos or watermarks. No music. No exaggerated acting, no posing, no beauty filter, no glossy or AI-smooth skin, no distorted hands, no extra fingers, no face morphing, no outfit change{', no cinematic lighting, no DSLR, no gimbal' if ugc else ''}."""


def gen_take(pid, tid):
    import drama_api
    d = load(pid)
    c = next(x for x in d['clips'] if x['id'] == tid)
    k = d['clips'].index(c)
    cid = ensure_character(pid)
    d = load(pid)
    ref = d['char']['file']
    if d['mode'] == 'podcast' and d['char'].get('angle2') and k % 2 == 1:
        ref = d['char']['angle2']                                # alternate the two podcast cameras take by take
    if d.get('engine') == 'wan3':
        return gen_take_wan(pid, d, c, k, tid, ref)
    inp = dict(prompt=take_prompt(d, c, k), character_ids=[cid], image_urls=[pub(d, ref)], duration=str(c['secs']),
               aspect_ratio='9:16', resolution='720p')   # 11-09 Benson: always 720p
    tid_k = drama_api._kie('/api/v1/jobs/createTask', dict(model=OMNI, input=inp))['taskId']
    update(pid, lambda x: x['jobs'].setdefault('take_' + tid, {}).update(task=tid_k, ref=ref))
    finish_take(pid, tid, tid_k, ref)


def voice_ref(pid, d):
    """a 6-12 s mp3 of the speaker from the best finished take, so every Wan take keeps the same voice"""
    D = _dir(pid)
    if d.get('voice_ref') and os.path.exists(D + '/' + d['voice_ref']):
        return d['voice_ref']
    vs = [c['versions'][c['pick']] for c in d['clips'] if c['versions'] and c['pick'] >= 0]
    vs.sort(key=lambda v: -(v.get('dur') or 0))
    if not vs:
        return None
    src = vs[0].get('edited') or vs[0]['raw']
    name = 'voice_ref_' + uuid.uuid4().hex[:5] + '.mp3'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', D + '/' + src, '-t', '12', '-vn', '-ac', '1', '-b:a', '128k', D + '/' + name], check=True)
    update(pid, lambda x: x.update(voice_ref=name))
    return name


def gen_take_wan(pid, d, c, k, tid, ref):
    """11-10 Benson: cheaper takes on Kie's Wan 3.0 at 480P (about $0.04/s vs Omni's ~$0.07): the face as Image1,
    and once a take exists, that take's voice as Audio1 so the voice stays the same across takes"""
    import drama_api
    vr = voice_ref(pid, d)
    p = take_prompt(d, c, k)
    p = ('Image1 is the person and the room. ' + ('Audio1 is her exact voice: same timbre, pitch and accent. ' if vr else '')
         + 'She speaks the line below out loud with accurate lip sync.\n\n' + p)
    inp = dict(prompt=p[:19000], reference_image_urls=[pub(d, ref)], resolution='480P', aspect_ratio='9:16',
               duration=int(c['secs']), audio=True)
    if vr:
        inp['reference_audio_urls'] = [pub(d, vr)]
    tid_k = drama_api._kie('/api/v1/jobs/createTask', dict(model='wan/3-0-video', input=inp))['taskId']
    update(pid, lambda x: x['jobs'].setdefault('take_' + tid, {}).update(task=tid_k, ref=ref, engine='wan3'))
    finish_take(pid, tid, tid_k, ref)


def finish_take(pid, tid, tid_k, ref):
    """poll the Omni task, download, auto-edit, add the version (also used to resume after an app restart)"""
    import drama_api
    d = load(pid)
    c = next(x for x in d['clips'] if x['id'] == tid)
    k = d['clips'].index(c)
    t0 = time.time()
    while time.time() - t0 < 1800:
        time.sleep(8)
        r = drama_api._kie('/api/v1/jobs/recordInfo?taskId=' + tid_k) or {}
        if r.get('state') == 'success':
            rj = json.loads(r.get('resultJson') or '{}')
            url = (rj.get('resultUrls') or [None])[0]
            usd = float(r.get('creditsConsumed') or 0) * drama_api.KIE_USD_PER_CREDIT
            _ctx['spend']('kie', usd, r.get('creditsConsumed') or 0, f'talk {pid} take {k + 1}')
            break
        if r.get('state') == 'fail':
            raise RuntimeError(r.get('failMsg') or 'Kie task failed')
    else:
        raise RuntimeError('Omni timed out')
    raw = f'take{k + 1}_{uuid.uuid4().hex[:5]}_raw.mp4'
    urllib.request.urlretrieve(url, _dir(pid) + '/' + raw)
    v = dict(raw=raw, usd=round(usd, 3), t=time.time(), ref=ref)
    v.update(edit_take(pid, raw, c['text']))
    try:
        v['match'] = match_check(pid, raw, ref)
    except Exception as e:
        print('[talk] match check failed', e, flush=True)

    def ap(x):
        cc = next(y for y in x['clips'] if y['id'] == tid)
        cc['versions'].append(v); cc['pick'] = len(cc['versions']) - 1
    update(pid, ap)


def match_check(pid, raw, ref):
    """does the take still show the same person, clothes and room as the picked face? (Gemini looks at both pictures)"""
    D = _dir(pid)
    fr = D + '/' + raw + '.jpg'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '1.5', '-i', D + '/' + raw, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=540:-2', '-q:v', '4', fr], check=True)
    rb = D + '/' + ref + '.small.jpg'
    if not os.path.exists(rb):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', D + '/' + ref, '-vf', 'scale=540:-2', '-q:v', '4', rb], check=True)
    r = _gemini_vision('Image 1 is the reference (the picked person and room). Image 2 is a frame from a new video take. Would a viewer '
                       'see the same person (face, hair), the same clothes and the same room/background? Small pose or framing changes are '
                       'fine. Return {"same_person": true/false, "same_clothes": true/false, "same_room": true/false, "diff": "what changed, '
                       'max 15 words, empty if nothing"}', open(rb, 'rb').read(), extra=[open(fr, 'rb').read()])
    os.remove(fr)
    return dict(ok=bool(r.get('same_person') and r.get('same_clothes') and r.get('same_room')), diff=str(r.get('diff') or '')[:120])


# ---------------------------------------------------------------- auto-edit
def _dur(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout or 0)


def stt_words(path):
    """ElevenLabs Scribe word timestamps -> [(word, start, end)]"""
    import sys
    sys.path.insert(0, APP + '/engine')
    import el
    if not el.KEY:
        el.KEY = el._key('elevenlabs')
    mp3 = path + '.stt.mp3'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', path, '-vn', '-ac', '1', '-ar', '22050', '-b:a', '96k', mp3], check=True)
    try:
        r = el.stt(mp3)
    finally:
        os.remove(mp3)
    return [(w['text'], float(w['start']), float(w['end'])) for w in r.get('words', []) if w.get('type', 'word') == 'word' and w.get('text', '').strip()]


GAP_KEEP, PAD_IN, PAD_OUT, TAIL = 0.14, 0.08, 0.10, 0.35


def edit_take(pid, raw, text, gap=None):
    """Keep only the scripted words, in order: repeated words, stray extra words and dead air are cut (video + audio together).
    Returns the edited file, word timings in the edited file, and what was missed or cut."""
    D = _dir(pid)
    src = D + '/' + raw
    L = _dur(src)
    said = stt_words(src)
    want = [norm(w) for w in words(text)]
    got = [norm(w[0]) for w in said]
    sm = difflib.SequenceMatcher(None, got, want, autojunk=False)
    pairs = []                                                    # (said index, script index)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            pairs += list(zip(range(i1, i2), range(j1, j2)))
        elif op == 'replace':                                    # misheard / accented words ("Solani" for "Celani") still count
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if difflib.SequenceMatcher(None, got[i], want[j]).ratio() >= 0.55:
                    pairs.append((i, j))
    keep_idx = [i for i, _ in pairs]
    matched = len(pairs)
    cut_words = [said[i][0] for i in range(len(said)) if i not in set(keep_idx)]
    mw = {j for _, j in pairs}
    missed = [words(text)[i] for i in range(len(want)) if i not in mw]
    if not keep_idx:
        return dict(edited=None, words=[], missed=missed, cut=cut_words, coverage=0.0, error='no scripted words were heard')
    # runs of kept words that are contiguous in what was said
    runs, cur = [], [keep_idx[0]]
    for i in keep_idx[1:]:
        if i == cur[-1] + 1:
            cur.append(i)
        else:
            runs.append(cur); cur = [i]
    runs.append(cur)
    segs = []                                                     # (start, end) in the raw take
    GK, PI, PO, TL = (GAP_KEEP, PAD_IN, PAD_OUT, TAIL) if gap is None else (gap, 0.3, 0.3, 0.9)   # 11-11 drama: looser, natural breaths
    for r in runs:
        a = max(0.0, said[r[0]][1] - PI)
        for j in range(len(r) - 1):                               # inside a run: shrink long pauses
            e0, s1 = said[r[j]][2], said[r[j + 1]][1]
            if s1 - e0 > GK + 0.08:
                segs.append((a, e0 + GK / 2)); a = s1 - GK / 2
        segs.append((a, min(L, said[r[-1]][2] + PO)))
    s0, s1 = segs[-1]
    segs[-1] = (s0, min(L, s1 + TL))                            # let the face settle after the last word
    # never overlap / never start a segment before the previous one ends
    clean = []
    for a, b in segs:
        if clean and a < clean[-1][1]:
            a = clean[-1][1]
        if b - a > 0.05:
            clean.append((round(a, 3), round(b, 3)))
    out = raw.replace('_raw.mp4', '_edit.mp4')
    fc = ''.join(f'[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS,'
                 f'afade=t=in:d=0.01,afade=t=out:st={max(0, b - a - 0.012):.3f}:d=0.012[a{i}];' for i, (a, b) in enumerate(clean))
    fc += ''.join(f'[v{i}][a{i}]' for i in range(len(clean))) + f'concat=n={len(clean)}:v=1:a=1[vc][a];'
    fc += '[vc]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p[v]'
    open(D + '/fc.txt', 'w').write(fc)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-filter_complex_script', D + '/fc.txt', '-map', '[v]', '-map', '[a]',
                    '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-c:a', 'aac', '-b:a', '192k',
                    '-ar', '48000', D + '/' + out], check=True, capture_output=True)

    def m(t):                                                     # raw time -> edited time
        acc = 0.0
        for a, b in clean:
            if t < a:
                return acc
            if t <= b:
                return acc + t - a
            acc += b - a
        return acc
    wt = [(said[i][0], round(m(said[i][1]), 3), round(m(said[i][2]), 3)) for i in keep_idx]
    cov = round(matched / max(1, len(want)), 3)
    return dict(edited=out, words=wt, missed=missed, cut=cut_words, coverage=cov, cuts=len(clean) - 1, dur=round(_dur(D + '/' + out), 2),
                raw_dur=round(L, 2))


# ---------------------------------------------------------------- stitch + hand-off to the storyboard
def stitch(pid):
    d = load(pid)
    D = _dir(pid)
    parts, lines_map, t = [], {}, 0.0
    for c in d['clips']:
        if c.get('pick', -1) < 0 or not c['versions']:
            raise RuntimeError('every take needs a version first')
        v = c['versions'][c['pick']]
        if not v.get('edited'):
            raise RuntimeError(f"take for \"{c['text'][:40]}\" has no usable edit; regenerate it")
        parts.append(D + '/' + v['edited'])
        # line ranges inside this take: each line runs from its first word to the next line's first word
        ws = v['words']
        idx, starts = 0, []
        line_objs = [l for l in d['lines'] if l['id'] in c['line_ids']]
        flat = [norm(w[0]) for w in ws]
        pos = 0
        for l in line_objs:
            lw = [norm(x) for x in words(l['text'])]
            k = pos
            while k < len(flat) and lw and flat[k] != lw[0]:
                k += 1
            if k >= len(flat):
                k = pos
            starts.append(k); pos = k + max(1, len(lw)) if k < len(flat) else pos
        vd = v['dur']
        for j, l in enumerate(line_objs):
            a = 0.0 if j == 0 else ws[starts[j]][1] - 0.04 if starts[j] < len(ws) else vd
            b = vd if j == len(line_objs) - 1 else (ws[starts[j + 1]][1] - 0.04 if starts[j + 1] < len(ws) else vd)
            nxt = starts[j + 1] if j + 1 < len(line_objs) else len(ws)
            wst = [round(t + w[1] - (t + a), 3) for w in ws[starts[j]:nxt]]
            lines_map[l['id']] = [round(t + a, 3), round(t + b, 3), wst]
        t += vd
    lst = D + '/concat.txt'
    open(lst, 'w').write(''.join(f"file '{p}'\n" for p in parts))
    tmp = D + '/aroll_cat.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', tmp], check=True)
    # pad 1 s of the last frame so the storyboard can always read a little past the last line
    aid = uuid.uuid4().hex[:10]
    gen = DATA + '/lib/generated'
    os.makedirs(gen, exist_ok=True)
    out = f'{gen}/{aid[:6]}.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-vf', 'tpad=stop_mode=clone:stop_duration=1,fps=30,format=yuv420p',
                    '-af', 'apad=pad_dur=1,loudnorm=I=-16:TP=-2:LRA=9', '-c:v', 'libx264', '-crf', '17', '-preset', 'fast',
                    '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', out], check=True)
    os.remove(tmp)
    du = _dur(out)
    gp = DATA + '/generated.json'
    with _LOCK:
        lib = json.load(open(gp)) if os.path.exists(gp) else {}
        lib[aid] = dict(kind='video', pool='talk', source_type='ai', usage='manual-talk', shot='talk', path=out, dur=du,
                        title=f"{MODES.get(d['mode'], {'label': 'Scenes'})['label']} A-roll: {d.get('title') or ''}"[:80], desc=' '.join(l['text'] for l in d['lines']),
                        id=aid, talk=pid)
        json.dump(lib, open(gp, 'w'))
        cp = DATA + '/cuts.json'                               # jump cuts inside the A-roll are intended: never "fix" them
        cuts = json.load(open(cp)) if os.path.exists(cp) else {}
        cuts[aid[:6]] = []
        json.dump(cuts, open(cp, 'w'))
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '1', '-i', out, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=240:-2', f'{DATA}/thumbs_gen/{aid[:6]}.jpg'])
    update(pid, lambda x: x.update(aroll=dict(id=aid[:6], file=out, dur=du, lines=lines_map, t=time.time())))
    if not load(pid).get('broll_ideas'):
        try:
            broll_ideas(pid)
        except Exception as e:
            print('[talk] broll ideas failed', e, flush=True)


def storyboard(d):
    """the Voiceover storyboard for this A-roll: every line starts with its own A-roll segment; add b-roll on top in the storyboard"""
    A = d.get('aroll')
    if not A:
        raise HTTPException(400, 'stitch the takes first')
    rows = []
    for l in d['lines']:
        a, b, _ = A['lines'][l['id']]
        rows.append(dict(text=l['text'], lid=l['id'], box='', clips=[[A['id'], round(a, 2), round(b - a, 2)]]))
    ideas = d.get('broll_ideas') or {}
    for r in rows:
        if ideas.get(r['lid']):
            r['rough'] = ideas[r['lid']]
    return dict(title=d.get('title') or '', talk=d['id'], aroll=A['id'], mode=d['mode'], hook=rows[0], lines=rows[1:])


def broll_ideas(pid):
    """11-09 Benson: a rough b-roll idea for the few lines where a visual helps (the rest stay on her face)"""
    d = load(pid)
    if not d.get('lines'):
        return
    import llm
    script = '\n'.join(f"[{l['id']}] {l['text']}" for l in d['lines'])
    r = llm.copy(f"""This is a spoken UGC ad for the Celani Odor Gun (cordless gun that mists an enzyme odor eliminator into couches, rugs,
beds; a blue light shows where you sprayed). The talking-head clip of her saying it is the main layer. Pick ONLY the 3 to 5 lines where
a short b-roll cutaway would show something her face can't (the smelly couch, the dog on the bed, a guest's reaction, the failed sprays
and candles, misting the cushion, the dog jumping back on the couch). Leave the hook and emotional confessions on her face.
For each picked line write a ROUGH b-roll idea in plain words (one or two sentences, realistic phone footage in her home, what happens,
who is in it). Never invent claims. No brand names except Celani.
SCRIPT (line ids in brackets):
{script}
Reply JSON only: {{"ideas": [{{"id": "line id", "rough": "..."}}]}}""", 0.6, 'scripts')
    ideas = {i['id']: i['rough'] for i in (r.get('ideas') or []) if isinstance(i, dict) and i.get('id') and i.get('rough')}
    update(pid, lambda x: x.update(broll_ideas=ideas))


# ---------------------------------------------------------------- routes
@router.get('/ugc', response_class=HTMLResponse)
@router.get('/yapper', response_class=HTMLResponse)
@router.get('/podcast', response_class=HTMLResponse)
def page(req: Request):
    try:
        _ctx['need'](req)
    except HTTPException:
        return RedirectResponse('/login')
    return HTMLResponse(open(APP + '/talk.html').read(), headers={'Cache-Control': 'no-store'})


@router.get('/pub/talk/{tok}/{pid}/{name}')
def pub_file(tok: str, pid: str, name: str):
    p = _dir(pid) + '/talk.json'
    if not os.path.exists(p) or not re.fullmatch(r'[A-Za-z0-9_.-]+', name):
        raise HTTPException(404)
    if json.load(open(p)).get('tok') != tok or not os.path.exists(_dir(pid) + '/' + name):
        raise HTTPException(404)
    return FileResponse(_dir(pid) + '/' + name)


@router.get('/api/talk/file/{pid}/{name}')
def file(req: Request, pid: str, name: str):
    _ctx['need'](req)
    p = _dir(pid) + '/' + os.path.basename(name)
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


@router.get('/api/talk/list')
def lst(req: Request, mode: str = ''):
    _ctx['need'](req)
    out = []
    for pid in sorted(os.listdir(TDIR), reverse=True):
        try:
            d = json.load(open(f'{TDIR}/{pid}/talk.json'))
        except Exception:
            continue
        if mode and d.get('mode') != mode:
            continue
        out.append(dict(id=pid, title=d.get('title') or d.get('concept', '')[:50], t=d.get('created'), mode=d.get('mode')))
    return out[:60]


@router.get('/api/talk/meta')
def meta(req: Request):
    _ctx['need'](req)
    return dict(voices_f=VOICES_F, voices_m=VOICES_M, price=OMNI_PRICE, wan_s=WAN_USD_S, img=IMG_EST,
                modes={k: dict(label=v['label'], setting=v['setting_default']) for k, v in MODES.items()})


@router.post('/api/talk/new')
async def new(req: Request):
    _ctx['need'](req); _base(req)
    b = await req.json()
    mode = b.get('mode') if b.get('mode') in MODES else 'ugc'
    pid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    os.makedirs(_dir(pid))
    d = dict(id=pid, tok=uuid.uuid4().hex, mode=mode, title='', concept=(b.get('concept') or '').strip(), secs=int(b.get('secs') or 40),
             created=time.time(), lines=[], char=dict(desc='', voice=dict(base='sulafat', desc='')), set=dict(desc=''), clips=[], jobs={})
    save(d)
    return d


@router.get('/api/talk/{pid}')
def get(req: Request, pid: str):
    _ctx['need'](req); _base(req)
    d = load(pid)
    if d.get('mode') == 'scenes':          # 11-13: read-only for Drama projects, never re-planned or saved from here
        return d
    if d.get('lines'):
        new = plan_takes(d)
        if [c['id'] for c in new] != [c['id'] for c in d.get('clips') or []]:
            d = update(pid, lambda x: x.update(clips=plan_takes(x)))
    return d


@router.post('/api/talk/{pid}/save')
async def save_api(req: Request, pid: str):
    _ctx['need'](req); _base(req)
    b = await req.json()
    _not_scenes(load(pid))

    def ap(x):
        for k in ('title', 'concept', 'secs', 'short_takes', 'engine'):
            if k in b:
                x[k] = b[k]
        if 'lines' in b:
            old = {l['id']: l for l in x.get('lines') or []}
            x['lines'] = [dict(id=l.get('id') or uuid.uuid4().hex[:8], text=re.sub(r'\s+', ' ', l.get('text', '')).strip())
                          for l in b['lines'] if (l.get('text') or '').strip()]
        if 'char' in b:
            for k in ('desc', 'file'):
                if k in b['char']:
                    x['char'][k] = b['char'][k]
            if 'voice' in b['char']:
                x['char'].setdefault('voice', {}).update({k: v for k, v in b['char']['voice'].items() if k in ('base', 'desc')})
        if 'set' in b:
            x['set']['desc'] = b['set'].get('desc', x['set'].get('desc', ''))
        if x.get('lines'):
            x['clips'] = plan_takes(x)
    out = update(pid, ap)
    if isinstance(b.get('lines'), list):                 # 11-13 edit learning
        _el = [str(l.get('text') or '') for l in b['lines'] if isinstance(l, dict)]
        _el.append('\n\n'.join(_el))
        __import__('threading').Thread(target=__import__('editlearn').user_saved, args=('podcast' if (out or {}).get('mode') == 'podcast' else ('drama' if (out or {}).get('mode') == 'scenes' else 'yapper'), _el), daemon=True).start()
    return out


@router.post('/api/talk/{pid}/chunk')
def chunk_api(req: Request, pid: str):
    """split every long line at a natural clause break and switch to one line per take"""
    _ctx['need'](req)
    _not_scenes(load(pid))
    def ap(x):
        n = len(x['lines'])
        if not x.get('pre_chunk'):                       # 11-15 Benson: keep the original lines so the split can be undone
            x['pre_chunk'] = dict(lines=[dict(l) for l in x['lines']], short_takes=x.get('short_takes'))
        x['lines'] = chunk_lines(x['lines'])
        x['short_takes'] = True
        x['clips'] = plan_takes(x)
        x['chunked'] = len(x['lines']) - n
    return update(pid, ap)


def _rejoin(lines):
    """for splits made before the backup existed: a piece that does not end a sentence was cut from the next one"""
    out = []
    for l in lines:
        if out and not re.search(r'[.?!]["\u201d\')]*$', out[-1]['text'].strip()):
            out[-1] = dict(out[-1], text=out[-1]['text'].rstrip() + ' ' + l['text'].lstrip())
        else:
            out.append(dict(l))
    return out


@router.post('/api/talk/{pid}/unchunk')
def unchunk_api(req: Request, pid: str):
    """11-15 Benson: undo 'Split long lines' (puts the lines back and turns short takes off)"""
    _ctx['need'](req)
    _not_scenes(load(pid))
    def ap(x):
        pc = x.pop('pre_chunk', None)
        if pc:
            x['lines'] = pc['lines']
            x['short_takes'] = pc.get('short_takes') or False
        else:
            x['lines'] = _rejoin(x['lines'])
            x['short_takes'] = False
        x['chunked'] = 0
        x['clips'] = plan_takes(x)
    return update(pid, ap)


@router.post('/api/talk/{pid}/revise')
async def revise_api(req: Request, pid: str):
    """11-09 Benson: highlight part of a script line, say what to change, get 3 rewrites of just that part"""
    _ctx['need'](req)
    b = await req.json()
    if not (b.get('selection') or '').strip() or not (b.get('feedback') or '').strip():
        raise HTTPException(400, 'highlight some words and say what to change')
    d = load(pid)
    import asyncio, llm, native
    script = '\n'.join(l['text'] for l in d.get('lines') or [])
    prompt = f"""You are editing one part of a SPOKEN {'UGC talking-head' if d['mode'] == 'ugc' else 'podcast'} ad script for Meta. A real person says it
on camera to a friend: plain words, contractions, short, specific, human. No em dashes, no hype words, no invented stats or reviews,
no UV / disinfect / sanitize claims. Approved safety wording is "safe to use around pets and kids", never "pet-safe" or "100% safe".
{native.PRODUCT}
THE WHOLE SCRIPT (context only):
{script[:6000]}

THE LINE IT IS IN: {b.get('line') or ''}
THE WORDS BENSON HIGHLIGHTED (rewrite only these): <<<{b['selection']}>>>
HIS NOTE: {b['feedback']}

Write 3 genuinely different rewrites of ONLY the highlighted words, each doing exactly what he asked and reading naturally with the rest
of the line around it (same tense and voice, roughly the same length unless he asked otherwise).
Reply JSON only: {{"options": [{{"text": "rewritten words", "note": "one short line on what this version does"}}, x3]}}"""
    r = await asyncio.to_thread(llm.copy, prompt, 0.8, 'scripts')
    opts = [o for o in (r.get('options') or []) if isinstance(o, dict) and o.get('text')]
    return dict(options=opts[:3], model=r.get('_model'))


@router.post('/api/talk/{pid}/script')
async def script_api(req: Request, pid: str):
    _ctx['need'](req)
    b = await req.json()
    if 'concept' in b:
        update(pid, lambda x: x.update(concept=b['concept'], secs=int(b.get('secs') or x.get('secs') or 40)))
    if 'angle' in b or 'research_avatar' in b:
        update(pid, lambda x: x.update(angle=(b.get('angle') or '').strip(), research_avatar=b.get('research_avatar') or ''))
    _bg(pid, 'script', lambda: write_script(pid, b.get('notes', '')))
    return dict(ok=True)


@router.post('/api/talk/{pid}/ref')
async def ref_api(req: Request, pid: str, fname: str = 'ref.jpg'):
    """reference screenshot of the kind of creator/framing wanted (from TikTok etc.)"""
    _ctx['need'](req)
    raw = await req.body()
    if len(raw) < 2000:
        raise HTTPException(400, 'upload an image')
    f = f'ref_{uuid.uuid4().hex[:6]}.jpg'
    p = _dir(pid) + '/tmp_' + os.path.basename(fname)
    open(p, 'wb').write(raw)
    r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=min(1280\\,iw):-2', '-q:v', '3',
                        _dir(pid) + '/' + f], capture_output=True)
    os.remove(p)
    if r.returncode:
        raise HTTPException(400, 'could not read that image')
    update(pid, lambda x: x['char'].update(ref=f))
    return dict(ref=f)


@router.post('/api/talk/{pid}/ref/clear')
def ref_clear(req: Request, pid: str):
    _ctx['need'](req)
    update(pid, lambda x: x['char'].pop('ref', None))
    return dict(ok=True)


@router.post('/api/talk/{pid}/avatars')
async def avatars_api(req: Request, pid: str):
    _ctx['need'](req); _base(req)
    b = await req.json()
    if b.get('char') or b.get('set'):
        update(pid, lambda x: (x['char'].update(desc=(b.get('char') or {}).get('desc', x['char'].get('desc', ''))),
                               x['set'].update(desc=(b.get('set') or {}).get('desc', x['set'].get('desc', '')))))
    _bg(pid, 'avatars', lambda: make_avatars(pid, int(b.get('n') or 2)))
    return dict(ok=True, est=round(IMG_EST * int(b.get('n') or 2), 2))


@router.post('/api/talk/{pid}/pick')
async def pick_api(req: Request, pid: str):
    _ctx['need'](req); _base(req)
    b = await req.json()

    def ap(x):
        if b.get('file'):
            x['char']['file'] = b['file']; x['char'].pop('angle2', None)
        if 'take' in b:
            c = next(y for y in x['clips'] if y['id'] == b['take'])
            c['pick'] = int(b['version'])
    d = update(pid, ap)
    if b.get('file') and d['mode'] == 'podcast':
        _bg(pid, 'angle2', lambda: make_angle2(pid))
    return d


@router.post('/api/talk/{pid}/takes')
async def takes_api(req: Request, pid: str):
    """generate takes: {ids: [...]} or every take without a version. Over $3 needs approved_usd."""
    _ctx['need'](req); _base(req)
    b = await req.json()
    d = update(pid, lambda x: x.update(clips=plan_takes(x)))
    ids = b.get('ids') or [c['id'] for c in d['clips'] if not c['versions']]
    cost = sum(take_price(d, c['secs']) for c in d['clips'] if c['id'] in ids)
    if cost > 3 and float(b.get('approved_usd') or 0) + 0.01 < cost:
        raise HTTPException(402, f'approve ${cost:.2f} first')
    if not d['char'].get('file'):
        raise HTTPException(400, 'pick a face first')
    import asyncio
    await asyncio.to_thread(ensure_character, pid)                # once, before the takes run in parallel

    for tid in ids:
        def job(tid=tid):
            gen_take(pid, tid)
        _bg(pid, 'take_' + tid, job)
    return dict(ok=True, usd=round(cost, 2), n=len(ids))


@router.post('/api/talk/{pid}/reedit/{tid}')
def reedit(req: Request, pid: str, tid: str):
    _ctx['need'](req)
    d = load(pid)
    c = next(x for x in d['clips'] if x['id'] == tid)
    v = c['versions'][c['pick']]
    r = edit_take(pid, v['raw'], c['text'])
    update(pid, lambda x: next(y for y in x['clips'] if y['id'] == tid)['versions'][c['pick']].update(r))
    return r


@router.post('/api/talk/{pid}/stitch')
def stitch_api(req: Request, pid: str):
    _ctx['need'](req)
    _bg(pid, 'stitch', lambda: stitch(pid))
    return dict(ok=True)


@router.get('/api/talk/{pid}/storyboard')
def sb_api(req: Request, pid: str):
    _ctx['need'](req)
    return storyboard(load(pid))
