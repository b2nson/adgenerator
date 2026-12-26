"""Scenes tab (11-09 Benson): one brief -> outline + cast (shared cast library) -> each scene's spoken line + editor-style
prompt, generated ONE AT A TIME on Seedance 2.5 (cast pictures as reference images, dialogue spoken in the clip),
approve -> next scene -> stitch (dead air cut by the same word-level trim the UGC tab uses) -> Voiceover storyboard
(captions, music, CapCut). Projects are stored as talk projects (mode 'scenes') so the UGC stitch + storyboard hand-off is reused."""
import os, re, json, time, uuid, threading, urllib.request, subprocess
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

import talk, ugc, drama

router = APIRouter()
APP = os.path.dirname(os.path.abspath(__file__))
MODELS = {'seedance25_480up': ('480p', 'Seedance 2.5 480p + Topaz 2x upscale (default)'),     # 11-11 Benson: 480p then Topaz on fal
          'seedance25': ('720p', "Seedance 2.5 720p (editor's model)"), 'seedance25_480': ('480p', 'Seedance 2.5 480p (draft, no upscale)')}
DEFAULT_MODEL = 'seedance25_480up'
TOPAZ_USD_S = 0.02
_ctx = {}


def init(need, spend, upscale=None, video_qc=None):
    _ctx.update(need=need, spend=spend, upscale=upscale, video_qc=video_qc)
    threading.Thread(target=_resume, daemon=True).start()


# ---------------------------------------------------------------- shot sizes (StudioBinder shot list, 11-11 playbook)
SIZES = {
    'EST': ('Establishing shot', 'the place itself, people tiny or absent', 'where we are'),
    'MASTER': ('Master shot', 'everyone in the scene and the whole room in one frame', 'the group, who stands where'),
    'WS': ('Wide shot', 'whole body with lots of room around, the person small in the space', 'isolation, alone in the room'),
    'FS': ('Full shot', 'head to toe, the person fills the frame height', 'body language, movement'),
    'MFS': ('Medium full (cowboy) shot', 'head to mid-thigh', 'confrontation, standoff, authority'),
    'MS': ('Medium shot', 'head to waist', 'normal conversation'),
    'OTS': ('Over-the-shoulder medium shot', "over one person's shoulder onto the other's face, head to chest", 'one side of a conversation'),
    'MCU': ('Medium close-up', 'head to mid-chest', 'tension rising, a choice'),
    'CU': ('Close-up', 'the face, top of head to chin', 'inner feeling, crisis, confession'),
    'ECU': ('Extreme close-up', 'one facial detail: the eyes, a nose wrinkling, lips', 'shock, scrutiny'),
    'INSERT': ('Insert shot', 'one object or hand detail fills the frame', 'the clue, the product, the stain'),
}

SHOT_GRAMMAR = """SHOT SIZE GRAMMAR (StudioBinder shot-size playbook, adapted for feed ads). Every scene is 2 or 3 SHOTS, each with a size code:
""" + '\n'.join(f'- {k}: {v[0]} ({v[1]}): {v[2]}' for k, v in SIZES.items()) + """
Rules: size = emotional temperature; wide is distance and context, close is pressure and intimacy. Push in as the stakes rise.
Establish the room (MASTER or WS) before going tight in a new location. Reveal the clue with an INSERT or ECU at the exact moment it
matters. Alone in a WS = vulnerable; MFS = authority and threat. NEVER cut between two shots of the same size; change size at every cut,
and don't open a scene on the size the previous scene ended on. Feed-ad exception: the very first shot of the ad is TIGHT (CU, ECU or
INSERT on the most dramatic detail), then cut out to a MASTER to orient. Each scene has its own size arc (open wider, push in on the
turn, release). Product moments: INSERT of the trigger and the mist going into fabric (surfaces stay dry), MS on hands, FS walking room
to room. The payoff: MASTER with everyone back in the room, CU smile."""

LONG = """LONG-FORM STRUCTURE (this ad is {mins} minutes; long dramas convert better, so it must hold attention the whole way):
- Split it into 4 or 5 ACTS, each with a short title, about {per_act} seconds each: 1 the hook and the world, 2 the problem escalates and
  costs her something, 3 everything she tried fails and the low point, 4 the discovery and the mechanism, 5 the payoff with people back,
  and the call to action. Every act ends on a small open loop that pulls into the next.
- Scenes are 8 to 10 seconds each (about {n} scenes total), each with 2 or 3 shots. Alternate high and low intensity scenes so it
  never feels samey; vary locations and time of day across acts.
- Keep the cast small and recurring so the same faces carry 4-5 minutes."""


DIALOGUE = """DIALOGUE THAT SOUNDS LIKE REAL PEOPLE (Benson 11-11: "what does this even mean?"):
- Short, plain, specific. People talk in fragments and react to each other; they never announce their feelings ("I feel like a
  prisoner"), never explain the plot to someone who already knows it, never speak in metaphors ("it's in our skin", "in the walls").
- Every line is something only THIS person would say in THIS moment, and it moves the story: a specific detail (the couch, the
  curtains, the rug, what she tried and when, what his mother said), a choice, a jab, a confession.
- The smell lives in the fabrics (couch, curtains, rugs, cushions, clothes), never "in the walls". Fixes that failed are named plainly.
- Subtext beats speeches: the hurt shows in what they avoid saying. Max about 15 words a line; 0 to 1 line per scene is fine.
- Product moments sound like a person discovering it, not an ad ("Wait. It's not even wet." / "Smell that cushion."). No mechanism
  lectures in dialogue beyond one plain sentence, no slogans, no call-to-action line; the ad ends on the human payoff.
- How people address each other fits the cast (a daughter-in-law calls her mother-in-law by name or "your mom" unless the cast says
  otherwise). No em dashes; digits for numbers."""


# ---------------------------------------------------------------- outline
OUTLINE = """You are the head writer AND director of short vertical AI ads for Celani Odor Gun (a cordless gun that mists an
enzyme odor eliminator deep into couches, rugs, beds and car seats; a blue light shows where you sprayed). You write in the style
of our editor's best-performing AI dramas / UGC ads, which are generated scene by scene on Seedance 2.5 with the dialogue spoken
inside each clip.

FOUNDER'S BRIEF (this is the whole direction; follow it exactly, his words win over any rule below):
{brief}

TARGET LENGTH: about {secs} seconds in total. Each scene is 4 to 10 seconds; a natural speaking pace is ~2.5 words/second plus a beat.
CAMERA LOOK: {look}
{long}
{grammar}
{dialogue}

STORY RULES
- Scene 1 is the HOOK: open mid-moment on the most dramatic, specific beat. No setup, no greetings.
- One speaker per scene, one spoken line (it can be empty for a pure action / reaction scene). Lines sound like real people, short,
  specific, emotional. No em dashes. No hype words. Never claim the product is a medicine or disinfects; it eliminates odor.
- If the founder wants the product shown, mark "product": true on the 1-3 scenes where someone holds or uses the Celani Odor Gun.
  Otherwise the product is only talked about.
- This is a dramatization with fictional characters, never a real customer, doctor, study or statistic.

STORY & DRAMA (Zakaria's masterclass, Part 5; follow silently):
- Story bypasses skepticism: never let it turn into a pitch. Drop the viewer INTO the worst moment (no build-up), then reveal the
  'before' through that scene. Hit 4 layers: the physical reality, the private pain, the social cost, identity erosion.
- A witness raises the stakes (a grandchild who won't sit on the couch, a guest who cracks a window, a husband's face).
- Failed fixes are named with what they cost, in a character's own words, with a touch of humor; the total anchors the reveal.
- The mechanism is ONE plain sentence from a believable person (a carpet cleaner, a neighbor), never a lecture.
- The discovery feels accidental; authority SURPRISE beats endorsement ('what did you do in here?').
- Put the viewer's doubt in a character's mouth as a joke, then show the result anyway.
- The after mirrors every before wound 1:1 (the window that stays shut, the grandkid back on the couch). The emotional peak is
  someone else noticing. Every act ends on an open loop; a micro loop every 2-3 scenes.
- Dialogue passes the masterclass checks: specific (names, times, dollar amounts), sensory (the smell named exactly), zero
  copywriter voice (no amazing, game changer, life changing).

{craft}

CAST: list every recurring person, pet and place the story needs (2-5 people, 0-2 pets, 1-3 places). Each gets a concrete visual
description so a picture can be made of it: people = age, ethnicity, build, face, hair, specific wardrobe colors, one distinctive
detail; pets = breed, coat color and length, size, collar; places = room, furniture, colors, light, 4-6 lived-in props, ALWAYS in its
normal everyday state (no mess, damage or crisis: story events happen in the scenes, never in the set picture).

DIRECT IT LIKE A FILM (11-11 Benson: "this does not look like a movie clip"):
- BLOCKING for every scene: for EVERY person in frame, where they are, their body position (kneeling, sitting on the edge of the tub,
  leaning on the counter), and what they physically DO from start to end. Nobody just stands there: a listener rushes in, kneels to hold
  her hair, backs away with a hand over her mouth, grips the doorframe. Physical, specific, motivated by the moment.
- Each shot's action must match its size: ECU/CU = a face; INSERT = a hand or object; MS/MCU = upper body action; WS/MASTER = the whole
  blocking. Each shot also gets "camera": lens and movement (e.g. "85mm, slow push-in", "35mm handheld following her", "low angle, static").
- Performances are fully committed and physical (someone being sick is on her knees, shoulders heaving, then looks up exhausted),
  real people in a real crisis, never posed or theatrical.
- Continuity: details in actions must match the cast descriptions (wardrobe, props); nothing in a scene contradicts the scene before.
People also get a voice description (age, accent, tone, pace).

Reply with JSON only:
{{"title": "short title",
 "cast": [{{"name": "Heather", "kind": "person|pet|place", "desc": "visual description", "voice": "43-year-old American woman, warm, slightly husky, fast but clear"}}],
 "scenes": [{{"act": 1, "act_title": "The visit", "speaker": "Heather", "line": "exact spoken words", "to_camera": false, "in_frame": ["Heather", "Max"], "place": "Kitchen",
   "seconds": 8, "blocking": {{"Heather": "enters from the hallway carrying a laundry basket, stops by the counter, drops the basket on 'TIRED'", "Max": "trots after the kids, then sits by the fridge"}},
   "shots": [{{"size": "CU", "action": "Heather's nose wrinkles as she walks in", "camera": "85mm, slight push-in"}}, {{"size": "MASTER", "action": "the whole kitchen: kids chase the dog past her, she drops the laundry basket", "camera": "28mm, static, eye level"}}, {{"size": "MCU", "action": "on 'TIRED' she leans toward her husband, a tiny exhausted breath", "camera": "50mm handheld"}}],
   "camera": "about 1 m away, chest height, slightly off-center", "delivery": "fast but clear, stress 'TIRED', exasperated not theatrical",
   "emotion": "the feeling this scene must land", "product": false}}]}}
in_frame lists the people and pets visible (max 3) plus never the place; place is one of the cast places.
shots: 2 or 3 per scene (1 only for a 4-5 s scene), size is one of the codes above, action is what we see in that shot.
act and act_title: for long ads only (otherwise act 1)."""

def _craft():
    """the editor's performance rules already written for the Drama tab (timed beats, eye-line, camera as a person...)"""
    import inspect
    src = inspect.getsource(drama)
    m = re.search(r'PERFORMANCE CRAFT \(from our editor.*?(?=""")', src, re.S)
    return m.group(0) if m else ''


def write_outline(pid):
    import llm, scriptgen
    d = talk.load(pid)
    look = ('raw phone footage (old iPhone rear camera, handheld by someone in the room); scene 1 may use a cinematic micro-drama look'
            if d['sc'].get('look', 'phone') == 'phone' else 'grounded cinematic film look')
    secs = int(d['secs'])
    long = LONG.format(mins=round(secs / 60, 1), per_act=secs // 5, n=round(secs / 9)) if secs >= 120 else ''
    prompt = OUTLINE.format(brief=d['sc']['brief'], secs=secs, look=look, craft=_craft(), long=long, grammar=SHOT_GRAMMAR, dialogue=DIALOGUE)
    if secs >= 120:
        prompt += (f"\n\nLENGTH CHECK (strict): write at least {round(secs / 10)} scenes and make the scene seconds add up to {secs} "
                   f"(within 10%). Count them before you reply.")
    prompt = prompt + __import__('learnings').block('video') + __import__('refs').block('drama')
    r = llm.copy(prompt, 0.8, 'scripts')
    tot = lambda r: sum(max(4, min(10, int(x.get('seconds') or 6))) for x in (r.get('scenes') or []) if isinstance(x, dict))
    if secs >= 120 and tot(r) < 0.85 * secs:                     # 11-11: a long ad came back at 144 of 240 s: one more pass, longer
        r2 = llm.copy(prompt + f"\n\nYour last outline only added up to {tot(r)} seconds with {len(r.get('scenes') or [])} scenes. "
                      f"That is too short. Write the full {secs} seconds: more scenes in every act, deeper escalation and payoff.", 0.8, 'scripts')
        if tot(r2) > tot(r):
            r = r2
    scenes = [s for s in (r.get('scenes') or []) if isinstance(s, dict)]
    if not scenes:
        raise RuntimeError('the writer returned no scenes')
    cast = [c for c in (r.get('cast') or []) if isinstance(c, dict) and c.get('name')]
    ids = _ensure_cast(cast)
    prod = next((c['id'] for c in ugc.load() if c.get('kind') == 'product' and c.get('file')), None)

    def ap(x):
        x['title'] = (r.get('title') or x.get('title') or '')[:60]
        x['sc']['cast'] = {c['name']: ids.get(c['name']) for c in cast}
        x['sc']['voices'] = {c['name']: c.get('voice', '') for c in cast if c.get('kind', 'person') == 'person'}
        x['lines'], x['clips'] = [], []
        for k, s in enumerate(scenes):
            lid = uuid.uuid4().hex[:8]
            line = scriptgen.clean(str(s.get('line') or '')).strip()
            x['lines'].append(dict(id=lid, text=line or '…'))
            cids = [ids[n] for n in (s.get('in_frame') or []) if ids.get(n)][:3]
            if ids.get(s.get('place')):
                cids.append(ids[s['place']])
            if s.get('product') and prod and x['sc'].get('product', True):
                cids = cids[:3] + [prod]
            shots = [dict(size=str(h.get('size', 'MS')).upper() if str(h.get('size', '')).upper() in SIZES else 'MS', action=str(h.get('action') or ''),
                          camera=str(h.get('camera') or ''))
                     for h in (s.get('shots') or []) if isinstance(h, dict)][:3]
            x['clips'].append(dict(id=uuid.uuid4().hex[:8], n=k + 1, text=line, line_ids=[lid], secs=max(4, min(10, int(s.get('seconds') or 6))),
                                   act=int(s.get('act') or 1), act_title=str(s.get('act_title') or '')[:60], shots=shots,
                                   blocking={str(k): str(v) for k, v in (s.get('blocking') or {}).items()} if isinstance(s.get('blocking'), dict) else {},
                                   speaker=s.get('speaker', ''), to_camera=bool(s.get('to_camera')), beats=s.get('beats') or [],
                                   camera=s.get('camera', ''), delivery=s.get('delivery', ''), emotion=s.get('emotion', ''),
                                   cast_ids=cids[:4], versions=[], pick=-1, approved=False, prompt=''))
    talk.update(pid, ap)
    _wait_cast(pid)
    talk.update(pid, lambda x: [c.update(prompt=build_prompt(x, c)) for c in x['clips']])
    # 11-11 Benson ("this is perfect, make it consistent"): every scene gets the director pass by default, with the real cast in hand
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda c: _safe_direct(pid, c['id']), talk.load(pid)['clips']))


def _ensure_cast(cast):
    """match each outline character / pet / place to the shared cast library by name; create (and picture) the missing ones"""
    lib = ugc.load()
    by = {c['name'].strip().lower(): c for c in lib}
    out, new = {}, []
    for c in cast:
        hit = by.get(c['name'].strip().lower())
        if hit:
            out[c['name']] = hit['id']
            continue
        cid = uuid.uuid4().hex[:8]
        kind = c.get('kind') if c.get('kind') in ('person', 'pet', 'place') else 'person'
        new.append(dict(id=cid, kind=kind, name=c['name'][:40], desc=(c.get('desc') or '')[:600], state='making', t=time.time(), file=''))
        out[c['name']] = cid
    if new:
        ugc.save(ugc.load() + new)
        for c in new:
            threading.Thread(target=ugc._make, args=(c['id'],), daemon=True).start()
    return out


def _wait_cast(pid, timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = talk.load(pid)
        ids = {i for c in d['clips'] for i in c['cast_ids']}
        st = [(ugc.get(i) or {}).get('state') for i in ids]
        if all(s != 'making' for s in st):
            return
        time.sleep(4)


# ---------------------------------------------------------------- the editor-style prompt for one scene
def build_prompt(d, c):
    items = [x for x in (ugc.get(i) for i in c.get('cast_ids') or []) if x]
    people = [x for x in items if x['kind'] in ('person', 'pet')]
    place = next((x for x in items if x['kind'] == 'place'), None)
    prod = any(x['kind'] == 'product' for x in items)
    secs = int(c.get('secs') or 6)
    phone = d['sc'].get('look', 'phone') == 'phone'
    hook = c.get('n') == 1
    look = drama.HOOK_STYLE if (phone and hook) else drama.PHONE_STYLE if phone else drama.STYLE
    refn = {x['id']: k + 1 for k, x in enumerate(x for x in items if x.get('file'))}
    ids = '\n'.join(f"{x['name']}: exact reference image {refn.get(x['id'], '?')}. {x.get('desc', '').strip().rstrip('.')}. Preserve the identical face, hair, "
                    f"outfit, age and proportions{' (coat, markings, size)' if x['kind'] == 'pet' else ''}." for x in people) or 'No people in frame.'
    shots_in = [h for h in (c.get('shots') or []) if h.get('size') in SIZES][:3]
    beats = [b for b in (c.get('beats') or []) if str(b).strip()]
    if shots_in and len(shots_in) > 1 and secs < 6:
        shots_in = shots_in[:1]
    n = len(shots_in) if shots_in else (min(3, len(beats)) if secs >= 6 and len(beats) >= 2 else 1)
    f = lambda v: ('%.1f' % v).rstrip('0').rstrip('.')
    cuts = [secs * k / n for k in range(n + 1)]
    setups = [c.get('camera') or 'medium shot, about 1 m away, chest height, slightly off-center',
              'tight close-up, about 60 cm, eye level, on the face carrying this beat', 'wider angle, about 2 m away, showing the people and the room']
    if shots_in and n > 1:
        shots = '\n'.join(f"SHOT {k + 1} — {f(cuts[k])}–{f(cuts[k + 1])}s | {SIZES[h['size']][0].upper()}: {SIZES[h['size']][1]}"
                           f"{(' | CAMERA: ' + h['camera']) if h.get('camera') else ''}\n{h.get('action') or ''}"
                           for k, h in enumerate(shots_in))
        cam = (f'{n} distinct camera setups at the shot sizes below, joined by simple hard cuts inside this one clip. Each shot is framed exactly '
               'at its size. Keep screen direction, positions, light and background consistent across the cuts.')
    elif shots_in:
        h = shots_in[0]
        shots = f"{SIZES[h['size']][0].upper()}: {SIZES[h['size']][1]}\n- {h.get('action') or c.get('emotion') or 'natural action already in motion'}"
        cam = f"One continuous {SIZES[h['size']][0].lower()}; the camera breathes with the person holding it."
    elif n > 1:
        per = [' / '.join(beats[k * len(beats) // n:(k + 1) * len(beats) // n]) for k in range(n)]
        shots = '\n'.join(f"SHOT {k + 1} — {f(cuts[k])}–{f(cuts[k + 1])}s | {setups[k].upper()}\n{per[k]}" for k in range(n))
        cam = (f'{n} distinct natural camera setups joined by simple hard cuts inside this one clip (a real person moving the phone). '
               'Keep screen direction, positions, light and background consistent across the cuts.')
    else:
        shots = '\n'.join('- ' + b for b in beats) or '- ' + (c.get('emotion') or 'natural action already in motion')
        cam = 'One continuous take; the camera breathes with the person holding it.'
    sp = c.get('speaker') or ''
    voice = (d['sc'].get('voices') or {}).get(sp, '') or 'natural American conversational voice'
    line = (c.get('text') or '').replace('"', "'").strip()
    eye = (f'{sp} talks straight into the lens like venting to a close friend.' if c.get('to_camera')
           else f'Nobody looks into the lens. {(sp + " talks to the others in the scene") if sp else "People look at each other"}; eyes go to each other, the room or the problem spot.')
    dia = (f"""DIALOGUE — EXACT, SPEAK EVERY WORD
{sp}: "{line}"
Delivery: {c.get('delivery') or 'natural, conversational'}. Every word clearly and completely within {secs} seconds, accurate lip sync. Only {sp} speaks; everyone else keeps their mouth closed.

VOICE LOCK
{sp}: {voice}. Same voice, pitch, accent and pace as every other scene of this ad. A real person talking, not a voice actor.
""" if line else 'DIALOGUE\nNobody speaks in this scene. Mouths closed or natural quiet reactions only.\n')
    product = ('\nPRODUCT LOCK\nThe Celani Odor Gun is copied EXACTLY from its reference image: ' + ugc.PRODUCT_RULES + '.\n') if prod else ''
    no_prod = '' if prod else ' No spray bottles, sprayers or cleaning products in frame.'
    blk = '\n'.join(f'{k}: {v}' for k, v in (c.get('blocking') or {}).items() if str(v).strip())
    blk_s = ('\nBLOCKING (where everyone is and what their body does the whole time)\n' + blk + '\n') if blk else ''
    film = ('' if phone else '\nFILM LANGUAGE: a scene from a prestige streaming drama. Motivated practical light (window, vanity bulbs, hallway '
            'spill), real depth with foreground and background, lens and camera move chosen per shot as listed, actors fully inside the '
            'moment. Every shot is composed, never a security-camera view.')
    return f"""SCENE {c.get('n', '')} — {('HOOK' if hook else (c.get('emotion') or 'SCENE')).upper()} | {secs} SECONDS | VERTICAL 9:16
Create a realistic live-action moment using the exact reference images. {'It must look like an ordinary moment filmed on a phone by someone in the room, never like a commercial.' if phone else 'Grounded, natural performances.'}

CHARACTER IDENTITY LOCK
{ids}
Never change or swap identities, outfits, ages or proportions. No extra people.

ENVIRONMENT LOCK
{(place['name'] + ' (reference image ' + str(refn.get(place['id'], '?')) + '): ' + place.get('desc', '')) if place else 'An ordinary lived-in American home.'}
Same walls, furniture, decor and light as the reference, filmed from the camera position below, not the reference photo's viewpoint.

CAMERA AND VISUAL STYLE
{look}{film}
{cam}
{blk_s}
{'SHOT BREAKDOWN' if n > 1 else 'ACTION AND PERFORMANCE'} ({secs} seconds)
{shots}
Everyone is already moving in the first frame; nobody holds a pose or stands idle. Listeners react physically and specifically (see BLOCKING). Pets move like real animals.

EYE-LINE
{eye}

{dia}{product}
AUDIO RULES
Only the spoken line and quiet natural room tone. ABSOLUTELY NO MUSIC of any kind: no score, no soundtrack, no tension drone, no heartbeat, no stingers, no hum. No sound effects, no whooshes, no narration.

STRICT NEGATIVE PROMPT
No music or score. No text, captions, subtitles, labels, logos or watermarks. No posing, no idle standing, no theatrical acting (committed, physical, real performances are wanted). No identity or outfit changes, no duplicated people, no extra fingers, no morphing.{no_prod}{(' ' + drama.PHONE_NEG[0].upper() + drama.PHONE_NEG[1:] + '.') if phone and not hook else ''}

MAIN DIRECTION
{c.get('emotion') or 'Land the feeling in the faces, small and true.'}"""


# ---------------------------------------------------------------- generate one scene
def _base_model(model):
    return 'seedance25_480' if model == 'seedance25_480up' else model


def _rate(model):
    import drama_api
    b = _base_model(model)
    r = drama_api.rate(b)[0] if b in drama_api.VIDEO_MODELS else 0.14
    return round(r + (TOPAZ_USD_S if model.endswith('up') else 0), 4)


def _model(d):
    m = d['sc'].get('model')
    return m if m in MODELS else 'seedance25'


def _gen(pid, cid, model):
    import drama_api
    d = talk.load(pid)
    c = next(x for x in d['clips'] if x['id'] == cid)
    items = [x for x in (ugc.get(i) for i in c.get('cast_ids') or []) if x and x.get('file')]
    refs = [ugc.pub_url(x) for x in items]
    inp = dict(prompt=c['prompt'] or build_prompt(d, c), reference_image_urls=refs, generate_audio=True,
               resolution=MODELS.get(model, MODELS['seedance25'])[0], aspect_ratio='9:16', duration=int(c['secs']))
    tid = drama_api._kie('/api/v1/jobs/createTask', dict(model='bytedance/seedance-2-5', input=inp))['taskId']
    print(f'[scenes] submitted {pid} {cid} task={tid} model={model}', flush=True)   # 11-12: task id in the log so a paid clip is never lost
    talk.update(pid, lambda x: x['jobs'].setdefault('scene_' + cid, {}).update(task=tid, model=model))
    _finish(pid, cid, tid, model)


def _finish(pid, cid, tid, model):
    import drama_api
    t0 = time.time()
    while time.time() - t0 < 1800:
        time.sleep(8)
        r = drama_api._kie('/api/v1/jobs/recordInfo?taskId=' + tid) or {}
        if r.get('state') == 'success':
            rj = json.loads(r.get('resultJson') or '{}')
            url = (rj.get('resultUrls') or [None])[0]
            usd = float(r.get('creditsConsumed') or 0) * drama_api.KIE_USD_PER_CREDIT
            _ctx['spend']('kie', usd, r.get('creditsConsumed') or 0, f'scenes {pid} {cid}')
            break
        if r.get('state') == 'fail':
            raise RuntimeError(r.get('failMsg') or 'Seedance task failed')
    else:
        raise RuntimeError('Seedance timed out')
    d = talk.load(pid)
    c = next(x for x in d['clips'] if x['id'] == cid)
    drama_api.learn(_base_model(model), usd, c['secs'])
    raw = f"scene{c['n']:02d}_{uuid.uuid4().hex[:5]}_raw.mp4"
    D = talk._dir(pid)
    urllib.request.urlretrieve(url, D + '/' + raw)
    v = dict(raw=raw, usd=round(usd, 3), t=time.time(), prompt=c['prompt'])
    if model.endswith('up') and _ctx.get('upscale'):                 # 11-11: 480p from Seedance, then Topaz 2x on fal
        g = {}
        try:
            v['usd'] = round(v['usd'] + _ctx['upscale'](g, D + '/' + raw, talk.pub(d, raw)), 3)
            v['upscaled'] = g.get('upscaled', '')
        except Exception as e:
            v['upscale_error'] = str(e)[:200]
    multi = len([h for h in (c.get('shots') or []) if h.get('size')]) > 1
    if (c.get('text') or '').strip():
        try:
            v.update(talk.edit_take(pid, raw, c['text'], gap=0.6))   # 11-11 Benson: looser trim, natural pauses (0.6 s kept)
        except Exception as e:
            v.update(error='trim failed: ' + str(e)[:200])
        if multi and v.get('edited'):       # 11-11: a 2-3 shot scene keeps every shot (reactions, inserts); the word check stays as a note
            v['trim_edit'] = v.pop('edited')
    if not v.get('edited'):                                        # silent scene (or trim failed): keep the whole clip, conformed
        out = raw.replace('_raw.mp4', '_edit.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', D + '/' + raw, '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo',
                        '-vf', 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p',
                        '-map', '0:v', '-map', '0:a?', '-map', '1:a', '-shortest', '-c:v', 'libx264', '-crf', '17', '-preset', 'fast',
                        '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', D + '/' + out], capture_output=True)
        if not os.path.exists(D + '/' + out):
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', D + '/' + raw, '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo',
                            '-vf', 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,setsar=1,format=yuv420p',
                            '-map', '0:v', '-map', '1:a', '-shortest', '-c:v', 'libx264', '-crf', '17', '-preset', 'fast',
                            '-c:a', 'aac', '-ar', '48000', D + '/' + out], check=True, capture_output=True)
        v.update(edited=out, words=[], dur=round(talk._dur(D + '/' + out), 2))

    def ap(x):
        cc = next(y for y in x['clips'] if y['id'] == cid)
        cc['versions'].append(v); cc['pick'] = len(cc['versions']) - 1
    talk.update(pid, ap)
    talk._bg(pid, 'qc_' + cid, lambda: qc(pid, cid, v.get('edited') or raw))


def _resume():
    """after an app restart: scenes whose Seedance task was already submitted keep going"""
    time.sleep(1)
    for pid in os.listdir(talk.TDIR):
        try:
            d = talk.load(pid)
        except Exception:
            continue
        if d.get('mode') != 'scenes':
            continue
        for k, j in (d.get('jobs') or {}).items():
            if k.startswith('scene_') and j.get('task') and j.get('state') == 'running':
                def run(pid=pid, cid=k[6:], j=j, k=k):
                    try:
                        _finish(pid, cid, j['task'], j.get('model', 'seedance25'))
                        talk.update(pid, lambda x: x['jobs'].update({k: dict(state='done', t=time.time())}))
                    except Exception as e:
                        talk.update(pid, lambda x: x['jobs'].update({k: dict(state='failed', error=str(e)[:300], t=time.time())}))
                threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- routes
@router.get('/drama', response_class=HTMLResponse)
@router.get('/scenes', response_class=HTMLResponse)
def page(req: Request):
    try:
        _ctx['need'](req)
    except HTTPException:
        return RedirectResponse('/login')
    return HTMLResponse(open(APP + '/scenes.html').read(), headers={'Cache-Control': 'no-store'})


@router.get('/api/sc/list')
def lst(req: Request):
    _ctx['need'](req)
    out = []
    for pid in sorted(os.listdir(talk.TDIR), reverse=True):
        try:
            d = json.load(open(f'{talk.TDIR}/{pid}/talk.json'))
        except Exception:
            continue
        if d.get('mode') == 'scenes':
            out.append(dict(id=pid, title=d.get('title') or d['sc']['brief'][:50], scenes=len(d['clips']),
                            done=sum(1 for c in d['clips'] if c.get('approved'))))
    return out[:40]


@router.get('/api/sc/meta')
def meta(req: Request):
    _ctx['need'](req)
    return dict(models={k: dict(label=v[1], usd_per_s=_rate(k)) for k, v in MODELS.items()}, default=DEFAULT_MODEL, sizes={k: v[0] for k, v in SIZES.items()},
                product=next((dict(id=c['id'], name=c['name'], img=f"/pub/cast/{c['file']}") for c in ugc.load()
                              if c.get('kind') == 'product' and c.get('file')), None))


@router.post('/api/sc/new')
async def new(req: Request):
    _ctx['need'](req); talk._base(req); ugc._base(req)
    b = await req.json()
    brief = (b.get('brief') or '').strip()
    if len(brief) < 10:
        raise HTTPException(400, 'write the brief first')
    pid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    os.makedirs(talk._dir(pid))
    d = dict(id=pid, tok=uuid.uuid4().hex, mode='scenes', title='', concept=brief[:200], secs=int(b.get('secs') or 45), created=time.time(),
             lines=[], clips=[], jobs={}, char=dict(desc=''), set=dict(desc=''),
             sc=dict(brief=brief, look=b.get('look') or 'phone', model=b.get('model') if b.get('model') in MODELS else DEFAULT_MODEL, model_set=True,
                     product=bool(b.get('product', True))))
    talk.save(d)
    talk._bg(pid, 'outline', lambda: write_outline(pid))
    return d


def _view(d):
    cast = {}
    for c in d['clips']:
        for i in c.get('cast_ids') or []:
            x = ugc.get(i)
            if x:
                cast[i] = dict(id=i, name=x['name'], kind=x['kind'], state=x.get('state'), img=f"/pub/cast/{x['file']}" if x.get('file') else '',
                               desc=x.get('desc', ''), voice=(d['sc'].get('voices') or {}).get(x['name'], ''))
    return dict(d, castinfo=cast, rate=_rate(_model(d)), model=_model(d))


@router.post('/api/sc/{pid}/cast/{cid}')
async def edit_cast(req: Request, pid: str, cid: str):
    """11-11 Benson: change a cast member (name, look) and remake the picture; a new name is carried into every scene's
    speaker, voice, line and prompt, and every prompt is rebuilt once the new picture is in"""
    _ctx['need'](req); talk._base(req); ugc._base(req)
    b = await req.json()
    c = ugc.get(cid)
    if not c:
        raise HTTPException(404)
    old, new = c['name'], re.sub(r'\s+', ' ', str(b.get('name') or c['name'])).strip()[:40]
    desc = re.sub(r'\s+', ' ', str(b.get('desc') or c.get('desc') or '')).strip()[:600]
    ugc._set(cid, name=new, desc=desc)
    if b.get('voice') is not None or new != old:
        def ap(x):
            v = x['sc'].setdefault('voices', {})
            if old in v:
                v[new] = v.pop(old)
            if b.get('voice') is not None:
                v[new] = str(b['voice'])[:300]
            if old in (x['sc'].get('cast') or {}):
                x['sc']['cast'][new] = x['sc']['cast'].pop(old)
            if new != old:
                rx = re.compile(r'\b' + re.escape(old) + r'\b')
                for cl in x['clips']:
                    if cl.get('speaker') == old:
                        cl['speaker'] = new
                    cl['text'] = rx.sub(new, cl.get('text') or '')
                    for h in cl.get('shots') or []:
                        h['action'] = rx.sub(new, h.get('action') or '')
                    cl['beats'] = [rx.sub(new, str(t)) for t in cl.get('beats') or []]
                for l in x['lines']:
                    l['text'] = rx.sub(new, l['text'])
        talk.update(pid, ap)
    if b.get('remake', True):
        ugc._set(cid, state='making', error=None)

        def run():
            ugc._make(cid, f"{ugc.base()}/pub/cast/{c['src']}" if c.get('src') else None)
            talk.update(pid, lambda x: [cl.update(prompt=build_prompt(x, cl)) for cl in x['clips']])
        threading.Thread(target=run, daemon=True).start()
    else:
        talk.update(pid, lambda x: [cl.update(prompt=build_prompt(x, cl)) for cl in x['clips']])
    return _view(talk.load(pid))


DIRECT = """You are the director of a prestige streaming drama, shot for a vertical 9:16 ad. Re-direct ONE scene so it plays like a real
movie scene. Keep the spoken line, the speaker and the story beat exactly; change only staging, shots and camera.
STORY BRIEF: {brief}
THE SCENES AROUND IT: {around}
CAST IN THIS SCENE (their real look; actions must match it): {cast}
THE SCENE: {scene}
FOUNDER'S NOTE (if any, it wins): {note}
""" + SHOT_GRAMMAR + """
Rules: blocking for EVERY person in frame (position, body posture, what they physically do start to end, nobody idle); 2 or 3 shots
(1 if under 6 s) whose action matches the size (ECU/CU = a face, INSERT = hand or object, MASTER/WS = the whole blocking); each shot
gets a lens + camera move; performances committed and physical but real; nothing that contradicts the cast's wardrobe or the room.
Reply JSON only: {{"blocking": {{"Name": "..."}}, "shots": [{{"size": "CODE", "action": "...", "camera": "lens, movement"}}],
"delivery": "how the line is said", "emotion": "the feeling this scene must land"}}"""


def direct(pid, cid, note=''):
    import llm
    d = talk.load(pid)
    i = next(k for k, x in enumerate(d['clips']) if x['id'] == cid)
    c = d['clips'][i]
    cast = [x for x in (ugc.get(j) for j in c.get('cast_ids') or []) if x]
    around = ' | '.join(f"{x['n']}: {x.get('speaker', '')}: {x.get('text', '')}" for x in d['clips'][max(0, i - 2):i + 3])
    scene = dict(n=c['n'], seconds=c['secs'], speaker=c.get('speaker'), line=c.get('text'), shots=c.get('shots'), blocking=c.get('blocking'),
                 emotion=c.get('emotion'), delivery=c.get('delivery'))
    r = llm.copy(DIRECT.format(brief=d['sc']['brief'][:3000], around=around, cast='; '.join(f"{x['name']} ({x['kind']}): {x.get('desc', '')}" for x in cast),
                               scene=json.dumps(scene), note=note or 'none'), 0.7, 'scripts')
    shots = [dict(size=str(h.get('size', 'MS')).upper() if str(h.get('size', '')).upper() in SIZES else 'MS', action=str(h.get('action') or ''),
                  camera=str(h.get('camera') or '')) for h in (r.get('shots') or []) if isinstance(h, dict)][:3]

    def ap(x):
        cc = next(y for y in x['clips'] if y['id'] == cid)
        if shots:
            cc['shots'] = shots
        if isinstance(r.get('blocking'), dict):
            cc['blocking'] = {str(k): str(v) for k, v in r['blocking'].items()}
        for k in ('delivery', 'emotion'):
            if r.get(k):
                cc[k] = str(r[k])
        cc['prompt'] = build_prompt(x, cc)
    talk.update(pid, ap)


def _safe_direct(pid, cid):
    try:
        direct(pid, cid)
    except Exception as e:
        print('[scenes] direct failed', pid, cid, e, flush=True)


QC = """You are the director checking one AI-generated clip of a vertical drama ad before it goes in the edit. The plan was:
SHOTS (in order, with sizes): {shots}
BLOCKING: {blocking}
SPOKEN LINE ({speaker}): "{line}"
Watch and listen. Judge: is each shot there at the planned size and showing the planned action; does everyone do what the blocking
says (nobody idle, positions and postures right); is the line spoken word for word with lip sync by the right person; any music,
text, extra people, morphing faces, wrong wardrobe, mess or objects that shouldn't be there; does it look like a real movie scene.
Reply JSON only: {{"score": 1-10, "issues": ["short concrete problem", ...], "fix_note": "one or two sentences of direction to fix it
on a re-roll (empty if nothing to fix)"}}"""


def qc(pid, cid, raw):
    """11-11: Gemini watches every new clip against its plan; score + issues show on the tile and in the scene"""
    if not _ctx.get('video_qc'):
        return
    import scriptgen
    d = talk.load(pid)
    c = next(x for x in d['clips'] if x['id'] == cid)
    try:
        txt = _ctx['video_qc'](talk._dir(pid) + '/' + raw, QC.format(
            shots=json.dumps(c.get('shots') or []), blocking=json.dumps(c.get('blocking') or {}), speaker=c.get('speaker') or 'nobody',
            line=c.get('text') or ''))
        r = scriptgen._loads(txt)
        res = dict(score=int(r.get('score') or 0), issues=[str(i) for i in (r.get('issues') or [])][:6], fix=str(r.get('fix_note') or ''))
    except Exception as e:
        res = dict(error=str(e)[:200])

    def ap(x):
        cc = next(y for y in x['clips'] if y['id'] == cid)
        for v in cc['versions']:
            if raw in (v.get('raw'), v.get('edited')):
                v['qc'] = res
    talk.update(pid, ap)


POLISH = """You are a screenwriter doing a dialogue pass on a vertical drama ad before it is shot. Rewrite the spoken lines of EVERY
scene so the whole thing reads like a real movie and the story is crystal clear on mute-free first watch.
STORY BRIEF: {brief}
CAST (who they are): {cast}
FOUNDER'S NOTE (wins if given): {note}
""" + DIALOGUE + """
Keep the same number of scenes, their order, their story beats and seconds. You may change who speaks or leave a scene silent (empty
line) when a look says more. Each line must fit its scene's seconds (about 2.5 words per second). Fix anything that contradicts the
cast or the product truth (the smell lives in fabrics; Celani mists an enzyme formula deep into them; no invented claims).
THE SCRIPT NOW (id, seconds, speaker, line, what happens):
{script}
Reply JSON only: {{"scenes": [{{"id": "...", "speaker": "Name or empty", "line": "..."}}], "notes": "2-3 sentences on what you changed"}}"""


def polish(pid, note=''):
    import llm
    d = talk.load(pid)
    cast = '; '.join(f"{x['name']}: {x.get('desc', '')}" for x in (ugc.get(i) for i in (d['sc'].get('cast') or {}).values()) if x and x['kind'] == 'person')
    script = '\n'.join(f"{c['id']} | {c['secs']}s | {c.get('speaker') or '-'} | {c.get('text') or ''} | "
                       + ' / '.join(h.get('action', '') for h in c.get('shots') or [])[:300] for c in d['clips'])
    r = llm.copy(POLISH.format(brief=d['sc']['brief'][:3000], cast=cast, note=note or 'none', script=script), 0.8, 'scripts')
    new = {str(x.get('id')): x for x in (r.get('scenes') or []) if isinstance(x, dict)}

    def ap(x):
        x['sc']['polish_note'] = str(r.get('notes') or '')[:600]
        for c in x['clips']:
            n = new.get(c['id'])
            if not n:
                continue
            c['text'] = str(n.get('line') or '').strip()
            c['speaker'] = str(n.get('speaker') or '').strip()
            for l in x['lines']:
                if l['id'] in c.get('line_ids', []):
                    l['text'] = c['text']
    talk.update(pid, ap)
    from concurrent.futures import ThreadPoolExecutor              # lines changed: re-stage every scene around them
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda c: _safe_direct(pid, c['id']), talk.load(pid)['clips']))


@router.post('/api/sc/{pid}/polish')
async def polish_route(req: Request, pid: str):
    """dialogue pass on the whole script (real-people lines), then every scene is re-directed around the new lines; free"""
    _ctx['need'](req)
    b = await req.json()
    talk._bg(pid, 'polish', lambda: polish(pid, str(b.get('note') or '')[:800]))
    return {'ok': True}


@router.post('/api/sc/{pid}/scene/{cid}/qc')
def qc_route(req: Request, pid: str, cid: str):
    """run the director check again on the picked version (free)"""
    _ctx['need'](req)
    c = next(x for x in talk.load(pid)['clips'] if x['id'] == cid)
    v = c['versions'][c['pick']] if c['pick'] >= 0 else None
    if not v:
        raise HTTPException(400, 'no clip yet')
    talk._bg(pid, 'qc_' + cid, lambda: qc(pid, cid, v.get('edited') or v['raw']))
    return {'ok': True}


@router.post('/api/sc/{pid}/scene/{cid}/direct')
async def direct_scene(req: Request, pid: str, cid: str):
    """re-direct one scene like a film (blocking for everyone, shots that match their size, lens and camera moves); free"""
    _ctx['need'](req)
    b = await req.json()
    talk._bg(pid, 'direct_' + cid, lambda: direct(pid, cid, str(b.get('note') or '')[:600]))
    return {'ok': True}


@router.post('/api/sc/{pid}/direct_all')
def direct_all(req: Request, pid: str):
    """re-direct every scene of the ad (free; a few minutes)"""
    _ctx['need'](req)
    d = talk.load(pid)

    def run():
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda c: direct(pid, c['id']), d['clips']))
    talk._bg(pid, 'direct_all', run)
    return {'ok': True}


@router.post('/api/sc/{pid}/outline')
def redo_outline(req: Request, pid: str):
    _ctx['need'](req); talk._base(req); ugc._base(req)
    talk._bg(pid, 'outline', lambda: write_outline(pid))
    return {'ok': True}


@router.get('/api/sc/{pid}')
def get(req: Request, pid: str):
    _ctx['need'](req); talk._base(req); ugc._base(req)
    return _view(talk.load(pid))


@router.post('/api/sc/{pid}/scene/{cid}/save')
async def save_scene(req: Request, pid: str, cid: str):
    """edit a scene: line, seconds, cast in frame, prompt. rebuild=true rewrites the prompt from the scene fields"""
    _ctx['need'](req)
    b = await req.json()

    def ap(x):
        c = next(y for y in x['clips'] if y['id'] == cid)
        if 'text' in b:
            c['text'] = str(b['text']).strip()
            for l in x['lines']:
                if l['id'] in c['line_ids']:
                    l['text'] = c['text'] or '…'
        if 'secs' in b:
            c['secs'] = max(4, min(10, int(b['secs'] or 6)))
        if 'cast_ids' in b:
            c['cast_ids'] = [i for i in b['cast_ids'] if ugc.get(i)][:4]
        for k in ('delivery', 'emotion', 'camera'):
            if k in b:
                c[k] = str(b[k])
        if isinstance(b.get('blocking'), dict):
            c['blocking'] = {str(k): str(v)[:400] for k, v in b['blocking'].items()}
        if isinstance(b.get('shots'), list):
            c['shots'] = [dict(size=h.get('size') if h.get('size') in SIZES else 'MS', action=str(h.get('action') or '')[:400], camera=str(h.get('camera') or '')[:120])
                          for h in b['shots'] if isinstance(h, dict)][:3]
        if 'prompt' in b and not b.get('rebuild'):
            c['prompt'] = str(b['prompt'])
        if b.get('rebuild'):
            c['prompt'] = build_prompt(x, c)
    if isinstance(b.get('text'), str):                   # 11-13 edit learning
        __import__('threading').Thread(target=__import__('editlearn').user_saved, args=('drama', [b['text']]), daemon=True).start()
    return _view(talk.update(pid, ap))


SYNC = """You keep a video prompt for one scene of a vertical drama ad in step with the script. The writer changed the script.
NEW SPOKEN LINE ({speaker}): "{line}"
NEW DELIVERY: {delivery}
SCENE SECONDS: {secs}

CURRENT PROMPT (the writer may have hand-edited the visuals; those edits must survive):
<<<
{prompt}
>>>

Update the prompt so it matches the new script:
- Put the new line, word for word, wherever the old spoken line appears (the DIALOGUE block and any other quote of it).
- If the old line was empty and there is now a line, replace the no-dialogue block with a DIALOGUE block and a VOICE LOCK in the same
  format the prompt already uses; if the new line is empty, make the scene silent.
- Change an action, reaction, blocking or MAIN DIRECTION sentence ONLY where it now contradicts or no longer fits what is said
  (e.g. she now asks a question, so the listener reacts to a question). Keep every other word, shot, camera move, lens, lock and
  rule exactly as written.
Reply JSON only: {{"prompt": "the full updated prompt", "delivery": "the delivery note rewritten for the new line (same style, one or two sentences)", "changed": ["short note per change"]}}"""

EDIT = """You edit one part of a video prompt for a scene of a vertical drama ad (Seedance 2.5, live action, 9:16).
FULL PROMPT for context:
<<<
{prompt}
>>>
SELECTED PART the writer wants changed:
<<<
{sel}
>>>
WRITER'S INSTRUCTION: {ask}

Rewrite only the selected part to do what the writer asks. Write it like a film director describing exactly what the camera sees:
concrete bodies, positions, hands, eye-lines, props, light and camera, nothing vague. Keep the same format as the selected text
(labels, line breaks, SHOT headers and timings). Do not contradict the rest of the prompt (cast looks, wardrobe, room, product rules,
the spoken line); if the instruction truly needs another part changed too, say so in "note" instead of changing it.
Reply JSON only: {{"text": "the replacement for the selected part", "note": "anything else the writer should change, or empty"}}"""


@router.post('/api/sc/{pid}/scene/{cid}/sync_line')
async def sync_line(req: Request, pid: str, cid: str):
    """11-11 Benson: 'update' next to the prompt: carry a script change into the prompt, keep his visual edits"""
    _ctx['need'](req)
    import llm, asyncio
    b = await req.json()
    d = talk.load(pid)
    c = next((x for x in d['clips'] if x['id'] == cid), None)
    if not c:
        raise HTTPException(404)
    line = str(b.get('text', c.get('text') or '')).strip()
    prompt = str(b.get('prompt') or c.get('prompt') or '')
    r = await asyncio.to_thread(llm.copy, SYNC.format(speaker=c.get('speaker') or 'nobody', line=line.replace('"', "'"),
                                                      delivery=c.get('delivery') or 'natural', secs=c.get('secs'), prompt=prompt), 0.3, 'scripts')
    newp = str((r or {}).get('prompt') or '').strip()
    if len(newp) < len(prompt) * 0.6:
        raise HTTPException(502, 'The rewrite came back too short; nothing changed. Try again.')

    def ap(x):
        cc = next(y for y in x['clips'] if y['id'] == cid)
        cc['text'] = line
        for l in x['lines']:
            if l['id'] in cc['line_ids']:
                l['text'] = line or '…'
        cc['prompt'] = newp
        if str(r.get('delivery') or '').strip():
            cc['delivery'] = str(r['delivery']).strip()[:600]
    out = _view(talk.update(pid, ap))
    out['changed'] = [str(z) for z in (r.get('changed') or [])][:8]
    return out


@router.post('/api/sc/{pid}/scene/{cid}/edit_prompt')
async def edit_prompt(req: Request, pid: str, cid: str):
    """11-11 Benson: highlight part of the prompt, say what to change (visuals, actions), AI rewrites just that part"""
    _ctx['need'](req)
    import llm, asyncio
    b = await req.json()
    prompt, a, z, ask = str(b.get('prompt') or ''), int(b.get('start') or 0), int(b.get('end') or 0), str(b.get('ask') or '').strip()[:1500]
    if not ask or not (0 <= a < z <= len(prompt)):
        raise HTTPException(400, 'select part of the prompt and say what to change')
    r = await asyncio.to_thread(llm.copy, EDIT.format(prompt=prompt, sel=prompt[a:z], ask=ask), 0.6, 'scripts')
    t = str((r or {}).get('text') or '').strip('\n')
    if not t.strip():
        raise HTTPException(502, 'No rewrite came back. Try again.')
    newp = prompt[:a] + t + prompt[z:]
    out = _view(talk.update(pid, lambda x: next(y for y in x['clips'] if y['id'] == cid).update(prompt=newp)))
    out['note'] = str(r.get('note') or '')
    out['sel'] = [a, a + len(t)]
    return out


@router.post('/api/sc/{pid}/scene/{cid}/generate')
async def generate(req: Request, pid: str, cid: str):
    _ctx['need'](req); talk._base(req); ugc._base(req)
    b = await req.json()
    d = talk.load(pid)
    c = next((x for x in d['clips'] if x['id'] == cid), None)
    if not c:
        raise HTTPException(404)
    model = b.get('model') if b.get('model') in MODELS else _model(d)
    est = round(c['secs'] * _rate(model), 2)
    if b.get('approved_usd') is None or float(b['approved_usd']) + 0.01 < est:
        raise HTTPException(400, f'approve about ${est} first')
    missing = [(ugc.get(i) or {}).get('name') for i in c['cast_ids'] if not (ugc.get(i) or {}).get('file')]
    if missing:
        raise HTTPException(400, 'still making the picture for: ' + ', '.join(m or '?' for m in missing))
    if b.get('prompt'):
        talk.update(pid, lambda x: next(y for y in x['clips'] if y['id'] == cid).update(prompt=b['prompt']))
    talk._bg(pid, 'scene_' + cid, lambda: _gen(pid, cid, model))
    return {'started': cid, 'usd': est}


@router.post('/api/sc/{pid}/act/{act}/generate')
async def generate_act(req: Request, pid: str, act: int):
    """11-11 Benson: generate a whole act at once (every scene in it that has no clip yet, or all of them with redo=true)"""
    _ctx['need'](req); talk._base(req); ugc._base(req)
    b = await req.json()
    d = talk.load(pid)
    model = _model(d)
    run = {k[6:] for k, j in (d.get('jobs') or {}).items() if k.startswith('scene_') and j.get('state') == 'running'}
    todo = [c for c in d['clips'] if int(c.get('act') or 1) == act and c['id'] not in run and (b.get('redo') or not c['versions'])]
    if not todo:
        raise HTTPException(400, 'nothing to generate in this act')
    est = round(sum(c['secs'] for c in todo) * _rate(model), 2)
    if b.get('approved_usd') is None or float(b['approved_usd']) + 0.05 < est:
        raise HTTPException(400, f'approve about ${est} first')
    missing = {(ugc.get(i) or {}).get('name') for c in todo for i in c['cast_ids'] if not (ugc.get(i) or {}).get('file')}
    if missing:
        raise HTTPException(400, 'still making the picture for: ' + ', '.join(m or '?' for m in missing))
    for c in todo:
        talk._bg(pid, 'scene_' + c['id'], lambda cid=c['id']: _gen(pid, cid, model))
    return {'started': [c['id'] for c in todo], 'usd': est}


@router.post('/api/sc/{pid}/act/{act}/approve')
async def approve_act(req: Request, pid: str, act: int):
    _ctx['need'](req)

    def ap(x):
        for c in x['clips']:
            if int(c.get('act') or 1) == act and c['pick'] >= 0:
                c['approved'] = True
    return _view(talk.update(pid, ap))


@router.post('/api/sc/{pid}/scene/{cid}/pick')
async def pick(req: Request, pid: str, cid: str):
    _ctx['need'](req)
    b = await req.json()

    def ap(x):
        c = next(y for y in x['clips'] if y['id'] == cid)
        if 'i' in b and 0 <= int(b['i']) < len(c['versions']):
            c['pick'] = int(b['i'])
        if 'approved' in b:
            c['approved'] = bool(b['approved']) and c['pick'] >= 0
    return _view(talk.update(pid, ap))


@router.post('/api/sc/{pid}/stitch')
def stitch(req: Request, pid: str):
    _ctx['need'](req)
    d = talk.load(pid)
    todo = [c['n'] for c in d['clips'] if c['pick'] < 0]
    if todo:
        raise HTTPException(400, 'generate these scenes first: ' + ', '.join(map(str, todo)))
    talk._bg(pid, 'stitch', lambda: talk.stitch(pid))
    return {'ok': True}
