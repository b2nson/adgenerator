"""Realistic AI-UGC b-roll (reverse-engineered from the editor's "Hook A" ad, 2026-11-07) + a Cast library that keeps
people and places consistent: each person/place is one saved photoreal reference image that is sent to Seedance 2 as a
reference image on every clip that uses it, together with the same written description."""
import os, re, json, time, uuid, threading, subprocess, urllib.request
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
CAST_DIR = DATA + '/cast'
CAST = CAST_DIR + '/cast.json'
_lock = threading.Lock()

# Reverse-engineered from Hook_A.mp4 (Gemini 2.5 + frame review): candid family drama shot like real life on a phone.
UGC_STYLE = ('photorealistic candid UGC footage that looks filmed on an iPhone by someone in the room: handheld with a gentle natural '
             'sway and tiny micro-shakes, standard 26-35mm phone lens, moderate depth of field with a softly blurred background, '
             'natural slightly warm color, accurate white balance, real skin texture with pores and fine lines, faint digital noise '
             'in dim light. Lit by soft window daylight with ordinary lamps and overhead lights; at night warm practical lamps only. '
             'Real lived-in American homes (throws and pillows on a fabric couch, clutter on counters, dog beds, toys, family photos), '
             'everyday casual clothes (hoodies, flannel, jeans, pajamas). Naturalistic understated acting, people look at each other '
             'or at what they are doing, never at the camera. Mix of close-ups on faces and hands, medium two-shots and a few wide room shots')
# "Cinematic (real movie)": same cast + consistency system, but it reads like a frame from a grounded prestige drama
CINE_STYLE = ('photorealistic live-action film footage, like a still from a grounded prestige TV drama or indie feature: shot on a cinema '
              'camera with 35-50mm prime lenses, shallow depth of field with soft bokeh, motivated natural light (window light, practical '
              'lamps) with real contrast and soft shadows, subtle film grain, a restrained naturalistic color grade, real skin texture, '
              'real lived-in home, composed frames with foreground depth, controlled camera moves (slow push-in, gentle dolly, steady '
              'handheld follow), naturalistic understated acting, actors never look into the lens')
CINE_NEG = ('no phone-video look, no selfie framing, no glossy commercial lighting, no plastic or airbrushed skin, no oversaturated colors, '
            'no fast whip pans, nobody talks to camera, no text, no captions, no logos, no watermark, no static posed shot, no frozen or '
            'mannequin-still people, no stiff holding of a pose, no slow motion')
UGC_NEG = ('no film look, no cinematic color grade, no slow motion, no drone or dolly moves, no studio lighting, no glossy or plastic skin, '
           'no perfect showroom home, nobody looks into the lens, nobody talks to camera, no text, no captions, no logos, no watermark, '
           'no static posed shot, no frozen or mannequin-still people')


def init(need, keys):
    _ctx.update(need=need, keys=keys)
    os.makedirs(CAST_DIR, exist_ok=True)


def load():
    try:
        return json.load(open(CAST))
    except Exception:
        return []


def save(items):
    with _lock:
        json.dump(items, open(CAST + '.tmp', 'w'), indent=1)
        os.replace(CAST + '.tmp', CAST)


def get(cid):
    return next((c for c in load() if c['id'] == cid), None)


def base():
    return _ctx.get('base') or (('https://' + os.environ['RAILWAY_PUBLIC_DOMAIN']) if os.environ.get('RAILWAY_PUBLIC_DOMAIN') else 'https://adgen-production-7ac6.up.railway.app')


def _base(req):
    if not _ctx.get('base'):
        _ctx['base'] = str(req.base_url).rstrip('/').replace('http://', 'https://')


def pub_url(c):
    return f"{base()}/pub/cast/{c['file']}"


MULTI_SHOT = """
SHOTS: write it as a short MOVIE SCENE with {n} shots and hard cuts, labelled exactly like:
"Shot 1 (0-{a}s): ... Cut to Shot 2 ({a}-{b}s): ..."{c}
- Shot 1 matches the opening frame (wide or medium, establishing who is where).
- Then cut to DIFFERENT angles that tell the story: a close-up on a face reacting, an over-the-shoulder, an insert of hands / a door
  handle / the couch, a low angle down the hallway. Every shot stays in the same house with the same people, clothes and light.
- Each shot has one clear action already in motion. Motivated camera: slow push-in, gentle handheld follow or a slow drift. Never a locked-off still frame. No whip pans."""


AUTO_SHOTS = """
SHOTS (you decide, like a director): pick how many shots this moment needs to read like a real movie scene: 1 to {mx}.
A single reaction or action = 1 shot; something happening plus someone reacting = 2; a setup, an action and a reaction = 3.
IF BENSON GAVE A ROUGH DIRECTION: it defines the whole clip. Plan shots ONLY for what he wrote (one action he wrote = shots of
that one action: e.g. a wide, then a close-up of the same action). Never add other actions from the voiceover line.
MONTAGE (only with no rough direction): when THE WORDS THIS SHOT COVERS (not the full line) LIST several actions ("vacuum, wipe the counters, make the beds"), give EACH action its own quick shot
(about 1.2 to 1.5 s each, a tight angle on the hands or the action), cut hard on the rhythm of the list, like a movie montage.
Never more than one shot per 1.2 seconds ({secs} s here: up to {mx}). Never show the odor gun (unless his product is tagged) even if the words mention it:
stop the montage before that beat (real footage covers it). If you use more than one, label them exactly like
"Shot 1 (0-2s): ... Cut to Shot 2 (2-4s): ..." with hard cuts to DIFFERENT angles (wide establishing, close-up reaction,
over-the-shoulder, an insert of hands or an object), all in the same house with the same people, clothes and light.
Also return "shots": the number you chose."""


def multi_block(b):
    if str(b.get('shots') or '') in ('auto', '0'):
        secs = int(b.get('seconds') or 5)
        return AUTO_SHOTS.format(secs=secs, mx=max(1, min(4, int(secs / 1.2))))
    n = int(b.get('shots') or 1)
    if n < 2:
        return ''
    secs = int(b.get('seconds') or 5)
    n = max(1, min(n, 4, int(secs / 1.2)))
    if n < 2:
        return ''
    f = lambda x: ('%.1f' % x).rstrip('0').rstrip('.')
    cuts = [0] + [secs * k / n for k in range(1, n + 1)]
    lab = ' Cut to '.join(f'Shot {k} ({f(cuts[k - 1])}-{f(cuts[k])}s): ...' for k in range(1, n + 1))
    return MULTI_SHOT.replace('{n}', str(n)).replace('"Shot 1 (0-{a}s): ... Cut to Shot 2 ({a}-{b}s): ..."{c}', '"' + lab + '"')


PRODUCT_RULES = ('the product is copied EXACTLY from its reference image (same shape, colors, parts, label; never redesigned). If it is '
                 'the odor gun: it is cordless (no cord or cable), held and fired with ONE hand on the grip with a finger on the trigger, '
                 'no hand ever touches or holds the bottle; it only releases a fine airborne mist from the nozzle (never a stream, drips, '
                 'leaks or beads of liquid); the mist itself is a VIVID, BRIGHT GLOWING BLUE cloud (electric blue, lit from inside by the ring of '
                 'blue LEDs around the nozzle), clearly blue all the way to the surface it lands on, never plain white or grey; misted surfaces stay completely dry (no darkening, sheen, droplets or damp patches); it is '
                 'never aimed at a pet or a person')


def has_product(ids):
    return any((get(i) or {}).get('kind') == 'product' for i in (ids or [])[:4])


def legend(ids, multi=False):
    """[(cast item)] for the ids, in order, plus the text that names each reference image for the video model"""
    items = [c for c in (get(i) for i in ids[:4]) if c and c.get('file')]
    txt = ' '.join(f"Reference image {n + 1} is {c['name']} ({c['desc']})." for n, c in enumerate(items))
    if txt:
        place = next((c['name'] for c in items if c['kind'] == 'place'), None)
        if any(c['kind'] == 'product' for c in items):
            txt += ' Product: ' + PRODUCT_RULES + '.'
        txt += (' Use the person and pet reference images ONLY for how they look (face, hair, clothes, coat); ignore their backgrounds. '
                + (f'The whole shot happens in {place}: same walls, furniture, decor and light as its reference image, but filmed from the '
                   'camera position this prompt describes, NOT the reference photo\'s viewpoint. ' if place else '')
                + ('Several shots with hard cuts between camera angles, all in the same house with the same people, clothes and light; '
                   'never cut to a plain backdrop or a reference photo.' if multi else 'One continuous shot, no cut to a different room or backdrop.'))
    return items, txt


def _set(cid, **kw):
    items = load()
    for c in items:
        if c['id'] == cid:
            c.update(kw)
    save(items)


def _sheet_prompt(c, from_photo):
    if c['kind'] == 'product':
        return (f"This exact product from the reference photo, alone: {c['desc']}. Keep the exact same shape, colors, parts and label. "
                'Centered on a plain light grey studio background, soft even light, no hands, no people, vertical 9:16. No added text.')
    if c['kind'] == 'place' and c.get('house'):
        return (f"A DIFFERENT room of the SAME house as the reference photo: {c['desc']}. Keep the house identical: the same wall paint "
                'colors, the same white trim and crown molding, the same door and window style, the same flooring, the same decor taste, '
                'the same time of day and soft daylight, the same camera and color look. No people and no animals in frame. Shot on an '
                'iPhone at eye level from the doorway, real lived-in home, vertical 9:16. No text.')
    if c['kind'] == 'place':
        return (f"{'The same room as the reference photo, empty' if from_photo else 'A photo of a real room'}: {c['desc']}. "
                'The room in its normal everyday state: tidy, nothing broken, no mess, no damage, no spills, no clutter on the floor. '
                'No people and no animals in frame. Shot on an iPhone at eye level from the doorway, natural soft window daylight, real '
                'lived-in home, slightly warm natural color, vertical 9:16. No text.')
    if c['kind'] == 'pet':
        return (f"{'This exact animal from the reference photo' if from_photo else 'A real dog'}: {c['desc']}. Same coat color, length "
                'and markings. Full body, standing on a living room rug, natural window light, candid iPhone photo, vertical 9:16. No people, no text.')
    return (f"{'This exact person from the reference photo, alone' if from_photo else 'A candid photo of a real person'}: {c['desc']}. "
            f"{'Keep the same face, age, hair, build and clothes. ' if from_photo else ''}"
            'Waist-up, standing in a plain, softly lit living room, relaxed neutral expression, looking slightly off camera, real skin '
            'texture, natural iPhone photo, slightly warm daylight, vertical 9:16. Only this one person in frame, no text.')


def _make(cid, src=None):
    import song
    c = get(cid)
    try:
        if src:
            url, usd = song._task(song.IMG_MODEL_I2I, dict(prompt=_sheet_prompt(c, True), input_urls=[src], aspect_ratio='9:16', resolution='1K'),
                                  f'cast {c["name"]}', 900)
        else:
            url, usd = song._task(song.IMG_MODEL_T2I, dict(prompt=_sheet_prompt(c, False), aspect_ratio='9:16', resolution='1K'),
                                  f'cast {c["name"]}', 900)
        f = f'{cid}_{uuid.uuid4().hex[:6]}.png'
        urllib.request.urlretrieve(url, f'{CAST_DIR}/{f}')
        old = c.get('file')
        _set(cid, file=f, state='ready', usd=round((c.get('usd') or 0) + usd, 3), error=None)
        if old and old != f and not old.startswith('src_'):
            try:
                os.remove(f'{CAST_DIR}/{old}')
            except OSError:
                pass
    except Exception as e:
        _set(cid, state='failed', error=str(e)[:300])


@router.get('/api/cast')
def cast_list(req: Request):
    _ctx['need'](req)
    return [dict(c, img=f"/pub/cast/{c['file']}" if c.get('file') else '') for c in load()]


@router.get('/pub/cast/{name}')
def cast_img(name: str):
    if not re.fullmatch(r'[0-9a-z_]{8,60}\.(png|jpg)', name) or not os.path.exists(f'{CAST_DIR}/{name}'):
        raise HTTPException(404)
    return FileResponse(f'{CAST_DIR}/{name}', headers={'Cache-Control': 'max-age=86400'})


@router.post('/api/cast/add')
async def cast_add(req: Request, kind: str = 'person', name: str = '', desc: str = '', mode: str = 'make', fname: str = '',
                   house: str = ''):
    """mode=make: generate from the description (GPT Image 2, ~$0.03). mode=clean: uploaded photo/frame -> clean single-subject
    reference made from it. mode=asis: use the uploaded image exactly as it is."""
    _ctx['need'](req)
    _base(req)
    kind = kind if kind in ('person', 'pet', 'place', 'product') else 'person'
    name, desc = re.sub(r'\s+', ' ', name).strip()[:40], re.sub(r'\s+', ' ', desc).strip()[:600]
    if mode in ('clean', 'asis') and name and len(desc) < 8:   # a photo is enough: describe it from the name
        desc = (desc + ' ' if desc else '') + {'product': f'{name}, exactly as in the photo', 'place': f'{name}, the room in the photo',
                                               'pet': f'{name}, the animal in the photo'}.get(kind, f'{name}, the person in the photo')
    if not name or len(desc) < 8:
        raise HTTPException(400, 'give it a name and a short description (age, hair, clothes / what the room looks like)')
    cid = uuid.uuid4().hex[:12]
    c = dict(id=cid, kind=kind, name=name, desc=desc, state='making', t=time.time(), file='')
    src = None
    h = get(house) if house else None
    if h and h.get('file') and kind == 'place' and mode == 'make':   # another room of the same house: built from that room's picture
        c['house'] = h['id']
        src = f"{base()}/pub/cast/{h['file']}"
    if mode in ('clean', 'asis'):
        raw = await req.body()
        if len(raw) < 2000:
            raise HTTPException(400, 'upload an image (a photo or a screenshot of a frame)')
        sf = f'src_{cid}.jpg'
        p = f'{CAST_DIR}/tmp_{cid}{os.path.splitext(fname)[1][:5] or ".img"}'
        open(p, 'wb').write(raw)
        r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-frames:v', '1', '-pix_fmt', 'yuvj420p', '-vf', 'scale=min(1440\\,iw):-2', '-q:v', '2',
                            f'{CAST_DIR}/{sf}'], capture_output=True, text=True)
        os.remove(p)
        if r.returncode:
            raise HTTPException(400, 'could not read that image')
        if mode == 'asis':
            c.update(file=sf, state='ready')
        else:
            c['src'] = sf
            src = f"{base()}/pub/cast/{sf}"
    items = load(); items.append(c); save(items)
    if c['state'] == 'making':
        threading.Thread(target=_make, args=(cid, src), daemon=True).start()
    return c


@router.post('/api/cast/{cid}/redo')
async def cast_redo(req: Request, cid: str):
    _ctx['need'](req)
    _base(req)
    b = await req.json()
    c = get(cid)
    if not c:
        raise HTTPException(404)
    if b.get('desc'):
        _set(cid, desc=re.sub(r'\s+', ' ', b['desc']).strip()[:600])
    if b.get('name'):
        _set(cid, name=re.sub(r'\s+', ' ', b['name']).strip()[:40])
    if b.get('remake'):
        _set(cid, state='making', error=None)
        hh = get(c['house']) if c.get('house') else None
        src = (f"{base()}/pub/cast/{c['src']}" if c.get('src') else
               f"{base()}/pub/cast/{hh['file']}" if hh and hh.get('file') else None)
        threading.Thread(target=_make, args=(cid, src), daemon=True).start()
    return get(cid)


@router.post('/api/cast/{cid}/delete')
def cast_delete(req: Request, cid: str):
    _ctx['need'](req)
    items = load()
    c = next((x for x in items if x['id'] == cid), None)
    if not c:
        raise HTTPException(404)
    save([x for x in items if x['id'] != cid])
    for f in (c.get('file'), c.get('src')):
        if f:
            try:
                os.remove(f'{CAST_DIR}/{f}')
            except OSError:
                pass
    return dict(ok=True)


ROOM_ANGLES = ['eye-level medium close-up on 50mm, the room soft and out of focus behind her, slow dolly in',
               'over-the-shoulder from behind one person toward the other person\'s face, shoulder soft in the foreground',
               'clean profile medium shot near the window, side light carving the face, deep room falling off behind',
               'wide establishing shot from the doorway with the person on the left third, then a slow push in',
               'tight insert close-up on hands doing the action, then rack focus up to the face',
               'medium shot through a doorframe, the person framed on the right third with depth behind',
               'slow lateral tracking shot following the person as they cross the room, at chest height',
               'close-up at eye level with a lamp or plant soft in the near foreground edge of frame',
               'medium two-shot at eye level, both people in focus, staged in depth (one near, one further back)']
CAMERA = '''CAMERA (make it look like a real film, the subject comes first):
- Frame the PERSON, not the furniture: the face and the action are the subject. Camera at eye level or chest height.
- Use real film shot sizes: medium close-up, close-up, over-the-shoulder, profile, a wide that pushes in, an insert of the hands.
- Rule of thirds, natural headroom, depth: something soft in the near foreground edge, the room falling out of focus behind.
- 35-85mm lens look, shallow depth of field, motivated soft window light shaping the face, gentle contrast.
- NEVER: a camera on the floor looking up, shooting over or from behind a couch or chair back, furniture covering half the frame,
  a tiny person far away in an empty room, straight-on flat security-camera framing, wide-angle distortion.
- The room reference picture shows what the room LOOKS like, not where the camera goes; never reuse its viewpoint.
- A good setup to adapt here: {angle}. In multi-shot scenes every shot is a different setup (wide push-in, then a close-up, then an insert).'''

# 11-09 Benson: "i hate how static some of the cinematic shots are": every shot must move like real life
MOTION = '''MOTION AND REALISM (most important, the shot must never feel static or posed):
- People are ALREADY MOVING in the first frame, mid-action: walking in, reaching, turning, sitting down, wiping, picking something up.
  Never a person standing still holding a pose, never a frozen tableau, never a product-shot pose aimed at the lens.
- Write the action as 2-3 beats across the seconds (start, middle, end), e.g. "she steps in, stops, sniffs, wrinkles her nose and
  turns toward the couch". Something visibly changes by the end of the shot.
- Human, imperfect, natural: weight shifts, breathing, blinking, glancing around, a hand brushing hair back, small fidgets,
  natural walking speed. Real reaction timing, never exaggerated cartoon faces or held grimaces.
- The camera is never perfectly locked: a slow push-in, a gentle handheld drift or a follow, at real-life speed (no slow motion).
- Pets move like real animals the whole time (sniffing, shifting, tail moving), never statue-still.
- Background has life where it fits: a curtain moving, light changing as she passes a window, a dog crossing behind.'''


def ugc_scene_prompt(b, gem, clean):
    """Gemini writes one realistic b-roll shot for the highlighted words, using the chosen cast. style 'cine' = movie scene"""
    cine = b.get('style') == 'cine'
    secs = int(b.get('seconds') or 5)
    multi = multi_block(b)
    items, leg = legend(b.get('cast') or [], bool(multi) and str(b.get('shots')) not in ('auto', '0'))
    cast_txt = '\n'.join(f"- {c['name']} ({c['kind']}): {c['desc']}" for c in items) or '- none picked: invent ordinary everyday people that fit the line'
    cont = ''
    if b.get('prev_prompt'):
        cont = (f'\nSEAMLESS: this shot starts on the last frame of the previous shot ("{str(b["prev_prompt"])[:600]}"): same room, same '
                'people in the same clothes, same light. Do not re-establish; continue the action. Begin with "Continuing from the first frame,".')
    import scriptgen
    rough = scriptgen.rough_block(b)
    cam = CAMERA.replace('{angle}', __import__('random').choice(ROOM_ANGLES))
    look = ("""LOOK: a scene from a real movie. You are the director and cinematographer: name the shot size and lens feel for every shot
(wide establishing, medium, close-up, extreme close-up insert, over-the-shoulder, low angle), a motivated camera move, blocking (where each
person stands and moves), light that sets the mood (late-afternoon window light, a TV glow on a face, a shadow in a doorway), and the
tiny performance beats that sell it (a held breath, eyes flicking, a hand tightening on a bag). Build tension like a thriller or a comedy
beat like a sitcom, whichever the line calls for. Grounded and believable, never glossy.""" if cine else '')
    prompt = f"""You write one text-to-video prompt for Seedance 2.0: a {'cinematic, photorealistic movie-scene' if cine else 'realistic AI-UGC'} b-roll shot inside a pet-odor ad. A voiceover plays over it,
so it is silent acting (nobody speaks to camera, mouths mostly closed or natural quiet reactions).
{look}
{cam}
THE WORDS THIS SHOT COVERS: "{b.get('phrase') or b.get('line')}"
Full line (context only): "{b.get('line', '')}"
{('FOCUS: Benson highlighted ONLY these words. Show ONLY this moment. The rest of the line is covered by OTHER clips, so do not show any other action, object or room from the full line (no montage of the other items).' if (b.get('phrase') or '').strip() and (b.get('phrase') or '').strip() != (b.get('line') or '').strip() else '')}
Whole script for context: {b.get('script', '')[:1500]}
CAST AND PLACES TO USE (they are also given to the video model as reference images; refer to them by name and keep them EXACTLY as
described, same faces, hair and clothes). If Benson's rough direction names a room or a person, his words win over this list:
{cast_txt}
{MOTION}
LENGTH: {secs} seconds, vertical 9:16. {'Shot count: see SHOTS.' if multi else ('One continuous shot with a motivated camera move and the action moving the whole time.' if cine else 'One continuous handheld shot with the action moving the whole time.')}{cont}{multi}{rough}
RULES:
- Show exactly what the words say as a real moment in a real home: a specific action, a specific emotion on a face, a specific object.
  Example: "guests smell it" = a friend at the door subtly wrinkling her nose while the mom forces a smile.
- Describe: shot size and angle, what each person physically does second by second, one facial expression beat, the room and light.
- Dogs and cats behave like real animals (sniffing, flopping on the couch, scratching the rug).
- {('PRODUCT: Benson tagged his product, so it IS in this shot, exactly as its reference image. ' + PRODUCT_RULES + '. You may write gun, trigger and mist.') if has_product(b.get('cast')) else 'Never show the odor gun or any spray-gun device (it is cut in from real footage), and do not write the words gun, mist, nozzle or trigger. Everyday items he asks for ARE allowed and must be shown doing what he said: an air freshener can being spritzed (write spritz, not spray), candles, plug-ins, rags, a vacuum, as plain unbranded items.'}
- No text, signs, captions or logos in frame. NEVER write a real brand name (Febreze, Glade, Lysol, etc.): any other product (air
  freshener, candle, cleaner, spray can) is a plain UNBRANDED generic item with no logo or label.
- ODOR LOGIC (only when the shot shows stink at all; never add stink he did not ask for): visible stink (a green haze, wavy fumes) always comes FROM the odor source (the couch, a dog bed,
  the carpet, the pet) and wins. An air freshener, candle or other old fix only gives off a thin, pale, flowery puff that does nothing
  and the stink stays or comes back. Never show stink or green gas coming out of a can, spray or freshener.
- {'Under 170 words.' if multi else 'Under 120 words.'} Plain, concrete, visual.
Return JSON: {{"prompt": "...", "beats": ["0-2s ...", "2-{secs}s ..."], "shots": 1}}"""
    r = gem(prompt, temperature=0.7)
    p = clean(r.get('prompt', ''))
    try:
        ns = int(r.get('shots') or 0)
    except (TypeError, ValueError):
        ns = 0
    ns = ns or (len(re.findall(r'\bShot \d', p)) or 1)
    return dict(prompt=p, beats=r.get('beats', []), style='cine' if cine else 'ugc', legend=leg, shots=ns)
