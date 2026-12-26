"""Song tab v2 (Pixar song ads, Benson's flow, 2026-11-05):
1 concept -> 2 lyrics line by line (editable) -> 3 Suno song (style, voice; 2 takes, word timings, clarity) -> each line gets its sung
time + a preview -> 4 characters and sets (GPT Image 2 model sheets / empty set plates, Resilia Pixar look) -> 5 storyboard one beat at a
time: lyric line (reference only) | his rough prompt -> Opus refines -> he approves -> Seedance 2 on Kie at the line's sung length, hard
cut or seamless (first frame = last frame of the previous clip) | the clip -> 6 stitch over the song (+ optional karaoke captions),
download, or push to CapCut. No lip-sync: the song is separate from the animation."""
import os, json, time, uuid, re, threading, math, subprocess, shutil
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse
import llm, native, song

router = APIRouter()
_ctx = {}
APP = os.path.dirname(os.path.abspath(__file__))
ENGINES = {    # Kie model ids and USD/second without video input (kie.ai model pages, 2026-11-05)
    # 11-19 Benson: "keep it as 480p for all models and upscaled with topaz": every model renders 480p, then Topaz 2x on fal
    # (~$0.02/s) to ~960x1708. The 720p/1080p rates stay only as history for the learned-rate keys.
    'mini': dict(model='bytedance/seedance-2-mini', label='Seedance 2 Mini', rates={'480p': 0.019, '720p': 0.041}, up=0.02, fixed='480p'),
    'fast': dict(model='bytedance/seedance-2-fast', label='Seedance 2 Fast', rates={'480p': 0.059, '720p': 0.124}, up=0.02, fixed='480p'),
    'std': dict(model='bytedance/seedance-2', label='Seedance 2', rates={'480p': 0.095, '720p': 0.205, '1080p': 0.51}, up=0.02, fixed='480p'),
    's25up': dict(model='bytedance/seedance-2-5', label='Seedance 2.5', rates={'480p': 0.14}, up=0.02, fixed='480p'),
}
RATE_EST = ENGINES['std']['rates']
MIN_S, MAX_S = 4, 15                                           # Seedance 2 clip length range


def init(need, upscale=None, gemini_video=None):
    _ctx['need'] = need
    _ctx['upscale'] = upscale
    _ctx['gemini_video'] = gemini_video


def _need(req):
    song._need(req)                   # same auth, and sets the public base URL Kie fetches files from


load, update, save, pub, _dir = song.load, song.update, song.save, song.pub, song._dir


def _clean(d):
    d = dict(d)
    d.pop('tok', None)
    try:
        d['reveal_idx'] = reveal_index(d)
    except Exception:
        d['reveal_idx'] = 0
    return d


def _rate(res, eng='mini'):
    e = ENGINES.get(eng) or ENGINES['mini']
    r = e.get('fixed') or (res if res in e['rates'] else '720p')
    return round((song._rates().get(f'seedance_{eng}_{r}') or e['rates'][r]) + e.get('up', 0), 4)


def _engine(d, b):
    return b.get('engine') or d.get('engine') or 'std'                 # 11-19 Benson + Milo: Seedance 2 Standard 480p + Topaz is the default


def _bg(sid, key, fn, apply):
    """run fn in the background; d[key] = {state, error}"""
    update(sid, lambda x: x.__setitem__(key, dict(state='running', t=time.time())))
    def run():
        try:
            r = fn()
            update(sid, lambda x: (apply(x, r), x.__setitem__(key, dict(state='done', t=time.time()))))
        except Exception as e:
            print(f'[pixsong] {key} failed:', e, flush=True)
            update(sid, lambda x: x.__setitem__(key, dict(state='failed', error=str(getattr(e, 'detail', e))[:400])))
    threading.Thread(target=run, daemon=True).start()


# ---------------- lyrics ----------------
AGGRESSION = """AGGRESSION (Benson's bar, same as the Native tab: match or beat it). This is NOT a sweet jingle; it is a gut-punch drama.
- Celani is mandatory for every pet owner, not a nice-to-have. Not having it is costing her right now.
- She is exhausted: on her knees scrubbing every night, cleaning that never ends, and nobody helps. Celani is the way out: pull a
  trigger, no scrubbing.
- She is lonely: the pet is her company, but people stopped coming over because of the smell. Make the listener feel it.
- Pee breaks down into ammonia; breathing it every day can irritate lungs and airways (her lungs, the grandkids' lungs).
- Twist the knife on a real, specific cost of the smell in nearly every verse line: the sister who moved the holiday, the grandkids who
  stopped sleeping over, what people say in the car after they leave, the date who made an excuse, the dignity, the energy, the money
  thrown at sprays that did nothing.
- Line 1 is a gut-punch hook sung like a confession (a betrayal, a humiliation or a shocking cost caused by the smell), never a
  greeting or a mood. The next 1-2 lines open a loop that makes them need the rest.
- Concrete and blunt beats pretty: names, days, numbers, exact quoted words people said to her. No soft filler ("love my home",
  "fresh and clean", "breathe easy"), no cute rhymes for their own sake.
- The payoff flips the hook with the same people and the same words. The close calls out the listener directly ("if you're the
  one who stopped inviting people over...") and makes doing nothing feel like the most expensive choice.
- No swear words in the lyrics (Suno sings them badly); get the heat from the stakes, the quoted dialogue and the blunt wording.
- No permanence or guarantee-of-result claims in the lyrics ("gone for good", "gone forever", "for keeps", "never comes back"):
  say what she noticed ("the rug smelled like nothing", "nothing came back that week") instead."""

def lyrics_text(d):
    """the tagged lyrics Suno sings, built from the editable lines"""
    out, sec = [], None
    for l in d.get('lines') or []:
        if not l['text'].strip():
            continue
        if l.get('sec') and l['sec'] != sec:
            sec = l['sec']
            out.append(f'\n[{sec}]')
        out.append(l['text'].strip())
    return '\n'.join(out).strip()


AWARENESS_ARC = """AWARENESS ARC (Benson's standing rule, 11-18): the song moves through these stages in order, never mixing them.
1 HOOK AND WORLD: the hook, who she is, the drama and the mystery. No odor talk beyond what the concept's hook says, no failed fixes,
  no product, no mechanism.
2 PROBLEM AWARE: the dog (pet) smell, and how it was impossible to get out: it was in the couch and the carpet, it kept coming back
  no matter what, and it was quietly costing her. Not her fault.
3 SOLUTION AWARE: the messenger tells what she watched her struggle with, in the messenger's own quoted words ("I used to see you
  struggling..."): candles everywhere, Febreze, harsh chemical cleaners that aren't safe for dogs, and why none of it worked (it sits
  on top; the smell is deep in the fabric). Keep the not-safe-for-dogs point on generic "harsh chemical cleaners", never attached to
  a named brand.
4 PRODUCT: only now the product is named and shown, as the way to reach the smell deep in the fabric and break it down; then the
  proof and the close with the offer and the link."""

NO_CHORUS = """NO REPEATING CHORUS (Benson's standing rule, 11-18; overrides the song rules and the playbook): there is NO chorus and NO
section is ever repeated. Every line is new and moves the story forward, start to finish, like one long sung story. Do not repeat or
recycle lines, couplets or a refrain anywhere. The mechanism is sung ONCE, in the story, at the moment it is revealed (if the concept
holds the product back, the mechanism comes after the reveal, never before). Name the sections Verse 1, Verse 2... (plus an Outro if
needed), never Chorus, Hook or Refrain."""

STORY_FIRST = """STORY PRIORITY (overrides every default above): Benson's concept is the story. If it names a story, a messenger or a
cast (a housekeeper, a neighbor, a groomer), the whole song stays on that story and those people from the hook to the close, and
that person carries the drama. The age-based fears in the song rules and the "specific cost in nearly every line" list in the
AGGRESSION bar are examples to draw from only when the concept leaves room: never add family members, kids or grandkids the concept
does not mention, and never let a side character take over the story. Keep his exact opening line, names and reveal order (if he
says hold the product back, it is not named or shown until the mechanism beat)."""

FAST_LYRICS = """FAST STYLE LYRIC RULES (the picked style is fast or upbeat, so these OVERRIDE the playbook's "long conversational lines,
not cute rhymes" talk-singing and the 1.6 words a second pace): write real pop lyrics. Every line rhymes with its pair (AABB or ABAB),
7 to 9 syllables a line with a steady beat, punchy and singable at speed, dialogue kept to short quoted bursts that fit the meter.
Keep the 10 direct response beats and the offer close; only the phrasing changes. Follow the LENGTH given (fast songs sing about 2 words a second, so they need more lines than a ballad for the same time)."""


def _is_fast(style):
    t = (style or '').lower()
    m = re.search(r'(\d{2,3})\s*bpm', t)
    if m:
        return int(m.group(1)) >= 100
    return any(w in t for w in ('fast', 'upbeat', 'dance', 'disco', 'up-tempo', 'uptempo')) and 'ballad' not in t


def _song_rules():
    """the shared song rules minus the repeating mechanism chorus (Benson 11-18: no repeating chorus at all)"""
    r = song.SONG_RULES
    a = r.find('- VERSES TELL THE STORY')
    if a >= 0:
        b = r.find('\n- ', a + 2)
        r = r[:a] + ('- VERSES TELL THE WHOLE STORY: no chorus and no repeated section; the mechanism is sung once, in the story, '
                     'at the moment it is revealed.' + (r[b:] if b >= 0 else ''))
    return r


def _picks_block(d):
    out = []
    if d.get('avatar'):
        out.append(f"AVATAR BENSON PICKED (write every line to her: her want, her fear, the drama that moves her): {d['avatar']}")
    if d.get('drama'):
        out.append(f"MAIN DRAMA BENSON PICKED (the song's drama is this type, and it must be CAUSED by the smell problem or FIXED by the "
                   f"result; random drama gets views, not sales): {d['drama']}")
    if d.get('style_pref'):
        out.append(f"SONG STYLE BENSON PICKED: {d['style_pref']}\nWrite the lyrics for this style's tempo and phrasing (a fast style needs short, "
                   f"punchy, rhythmic lines with few syllables; a ballad can hold longer lines). The first of the 5 styles you return must be "
                   f"this exact style.")
    out.append(STORY_FIRST)
    out.append(NO_CHORUS)
    out.append(AWARENESS_ARC)
    if _is_fast(d.get('style_pref') or d.get('style') or ''):
        out.append(FAST_LYRICS)
    return '\n' + '\n\n'.join(out) + '\n'


def lyrics_prompt(d, notes=''):
    prior = ''
    if notes and d.get('lines'):
        prior = f"\nCURRENT LYRICS (rewrite them following Benson's notes; keep everything he did not ask to change):\n{lyrics_text(d)}\nBENSON'S NOTES: {notes}\n"
    return f"""{native.PRODUCT}

{native.POSITIONING}

{native.AUDIENCE}

{AGGRESSION}

{_song_rules()}

{native.AUTHORITY_RULE}

PROOF: no invented stats, studies, customer counts, star ratings or reviews. Proof is her own story, night by night or week by week,
honest and in the order the mechanism predicts. The offer is 3 free gifts with every order and a 30 day money back guarantee
(full terms in our return policy). No UV, disinfect or sanitize claims. No em dashes.

REFERENCE PLAYBOOK FROM 3 WINNING RESILIA SONG ADS (copy their structure and techniques, never their product or words):
{song.playbook() or '(not available)'}

BENSON'S AD CONCEPT (build the whole song on this; keep his names, details, deadline and drama):
{d.get('concept', '')}
{_picks_block(d)}{prior}
LENGTH: {d.get('length_hint') or 'a MEDIUM song ad, 3 to 4 minutes sung: 280 to 380 words, 40 to 55 lines'} (Suno sings slow storytelling
at about 1.6 words a second). One sung line per line, and every line is one visual beat of 3 to 6 seconds, so keep lines short
(6 to 12 words). No stage directions, speaker labels or notes inside the lines.

{song.STYLE_RULES}

Also plan the cast and sets the animation needs: every recurring character (the narrator first; the messenger; family members who
appear) and every recurring location, as Pixar feature-film design notes.

Reply JSON only:
{{"title": "song title, 2-5 words", "fear": "the one fear the drama runs on and how the problem causes it",
 "mechanism_visual": "the one picture the mechanism gets on screen",
 "vocal": "f or m",
 "sections": [{{"name": "Verse 1", "lines": ["sung line", "..."]}}, {{"name": "Verse 2", "lines": ["..."]}}, "...in song order; no chorus, no repeated section, every line new"],
 "styles": [{{"name": "short name", "prompt": "the finished Suno style prompt, ready to paste (genre, feel, BPM, instruments, vocal, no intro, no instrumental breaks)", "why": "one line"}}, x5],
 "characters": [{{"name": "Anna", "desc": "Pixar 3D character design: age, gender, ethnicity, face, hair, build, outfit, signature details; for a pet: breed, size, color, markings, age"}}],
 "sets": [{{"name": "Living room", "desc": "the location: architecture, furniture, colors, time of day and light, mood"}}]}}"""


def _apply_lyrics(x, r):
    ensure_product(x)
    lines = []
    for s in r.get('sections') or []:
        for t in s.get('lines') or []:
            if str(t).strip():
                lines.append(dict(id=uuid.uuid4().hex[:8], sec=s.get('name') or '', text=str(t).strip()))
    if not lines:
        raise RuntimeError('no lyrics came back, try again')
    x.update(lines=lines, title=r.get('title') or x.get('title') or 'Song ad', fear=r.get('fear', ''),
             mechanism_visual=r.get('mechanism_visual', ''), lyrics_model=r.get('_model'))
    if r.get('styles'):
        x['styles'] = r['styles'][:5]
        if not x.get('style'):
            x['style'] = x['styles'][0]['prompt']
    if x.get('style_pref'):
        sp = x['style_pref']
        x['styles'] = [dict(name='Your pick', prompt=sp, why='Chosen in step 1')] + [s for s in x.get('styles') or [] if s.get('prompt') != sp][:4]
        if not x.get('style') or x.get('style') in [s.get('prompt') for s in x['styles'][1:]]:
            x['style'] = sp
    if r.get('vocal') in ('f', 'm'):
        x['vocal'] = r['vocal']
    have = {c['name'].lower() for c in x.get('cast') or []}
    for kind, key in (('char', 'characters'), ('set', 'sets')):
        for c in r.get(key) or []:
            if c.get('name') and c['name'].lower() not in have:
                x.setdefault('cast', []).append(dict(id=uuid.uuid4().hex[:8], kind=kind, name=c['name'][:60], desc=c.get('desc', '')[:1500]))
                have.add(c['name'].lower())


def write_lyrics(sid, notes=''):
    r = llm.copy(lyrics_prompt(load(sid), notes), 0.85, 'scripts')
    if not r.get('sections'):
        raise RuntimeError('no lyrics came back, try again')
    return r


# ---------------- song ----------------
GAP_FLAG = 3.5     # a stretch with no singing this long, between the first and last sung word, is an instrumental gap
NO_GAPS = 'continuous vocals start to finish, no instrumental breaks, no silent gaps'


def find_gaps(t):
    """11-18: flag mid-song instrumental gaps (no auto-cutting: cuts break the groove). Benson regenerates instead."""
    w = [x for x in t.get('words') or [] if x.get('s') is not None and x.get('e') is not None]
    t['gaps'] = [dict(at=round(a['e'], 1), secs=round(b['s'] - a['e'], 1)) for a, b in zip(w, w[1:]) if b['s'] - a['e'] > GAP_FLAG]
    return t


def _no_gaps_style(x):
    st = x.get('style') or ''
    if 'instrumental break' not in st.lower() and 'silent gap' not in st.lower():
        x['style'] = (st.rstrip(' ,.') + ', ' + NO_GAPS).strip(', ')


def make_song(sid):
    """Suno via song.make_song on the lyrics built from the lines; every style asks for continuous vocals; gaps are flagged"""
    def pre(x):
        x['lyrics'] = lyrics_text(x)
        _no_gaps_style(x)
    update(sid, pre)
    r = song.make_song(sid)
    for t in r.get('takes') or []:
        find_gaps(t)
    return r


def _apply_song(x, r):
    takes = r['takes']
    best = max(takes, key=lambda t: (-len(t.get('gaps') or []), t.get('clarity') or 0))   # fewest gaps, then clearest
    x['song'] = dict(takes=takes, pick=best['n'], task=r.get('task'), usd=r.get('usd'), made=time.time(), lyrics=x['lyrics'])
    _time_lines(x)


def _take(x):
    s = x.get('song') or {}
    return next((t for t in s.get('takes') or [] if t['n'] == s.get('pick')), None)


def _time_lines(x):
    """sung start/end per line; a beat runs from its line's start to the next line's start, so the clips tile the song with no gaps"""
    t = _take(x)
    if not t:
        return
    timed, total = song.line_times(t, x['song'].get('lyrics') or lyrics_text(x))
    live = [l for l in x['lines'] if l['text'].strip()]
    for i, l in enumerate(live):
        g = timed[i] if i < len(timed) else None
        l['s'], l['e'] = (g['s'], g['e']) if g else (None, None)
    sung = [l for l in live if l.get('s') is not None]
    # the ad starts on the first sung word (the hook lands at 0:00) and ends 3 s after the last one, unless he keeps the intro
    keep = x.get('keep_intro')
    start = 0.0 if keep or not sung else max(0.0, sung[0]['s'] - 0.15)
    end = float(total) if keep or not sung else min(float(total), (sung[-1]['e'] or total) + 3.0)
    for i, l in enumerate(live):
        nxt = next((m['s'] for m in live[i + 1:] if m.get('s') is not None), None)
        if l.get('s') is not None:
            a = start if l is sung[0] else l['s']
            b = nxt if nxt is not None else end
            l['bs'], l['be'] = round(a, 2), round(max(b, a + 0.5), 2)
            l['secs'] = int(min(MAX_S, max(MIN_S, math.ceil(l['be'] - l['bs'] + 0.15))))
    x['song'].update(total=round(float(total), 2), start=round(start, 2), end=round(end, 2))


# ---------------- cast ----------------
PRODUCT_DESC = ("The Celani Odor Gun: a cordless handheld nano-mist gun with a glossy white pistol-grip body, a rounded head whose round "
                "nozzle is ringed by small glowing blue lights, a clear cylindrical bottle under the head filled with amber enzyme liquid, "
                "and a small grey 'Celani' wordmark on the side of the head. It sprays a fine, soft white mist about 2 feet; nothing gets wet.")
PRODUCT_REFS = ['product_1.png', 'product_6.png', 'product_3.png']        # Shopify listing photos (text overlays are ignored)


def ensure_product(x):
    """every song ad gets the Odor Gun as a cast item, so it can be put in any shot like a character"""
    if not any(c.get('kind') == 'product' for c in x.get('cast') or []):
        x.setdefault('cast', []).insert(0, dict(id='product', kind='product', name='Celani Odor Gun', desc=PRODUCT_DESC))


def make_cast(sid, cid):
    d = load(sid)
    c = next(c for c in d['cast'] if c['id'] == cid)
    refs_extra = []
    if c['kind'] == 'product':
        for f in PRODUCT_REFS:
            if os.path.exists(f'{song.REFS}/{f}') and not os.path.exists(f'{_dir(sid)}/_{f}'):
                shutil.copy(f'{song.REFS}/{f}', f'{_dir(sid)}/_{f}')
        refs_extra = [pub(sid, '_' + f) for f in PRODUCT_REFS if os.path.exists(f'{_dir(sid)}/_{f}')]
        prompt = (f"{song.LOOK}\nPRODUCT MODEL SHEET for an animated feature, 9:16, clean soft grey studio backdrop, even key light: the "
                  f"exact product from the product photos, rendered as a high-end Pixar film prop (same shape, proportions, colors, parts and "
                  f"logo placement as the photos; slightly stylized materials, nothing redesigned). Top: side view, large; middle: three-quarter "
                  f"front view and back view; bottom: a close-up of the nozzle with its blue light ring glowing, and the gun held in a hand "
                  f"spraying a soft white mist. {c['desc']}\nIGNORE all text, badges, captions, other products and people in the photos: "
                  f"only the gun itself. No text on the sheet except the small 'Celani' wordmark on the gun.")
    elif c['kind'] == 'char':
        prompt = (f"{song.LOOK}\nCHARACTER MODEL SHEET for an animated feature, 9:16, neutral soft grey studio backdrop, even key light: top "
                  f"half = full body front view and three-quarter view side by side; bottom half = three head-and-shoulder close-ups of the "
                  f"same face: neutral, sad with a tear, beaming smile (for an animal: front, side, sitting, excited). Same face, hair, body "
                  f"and outfit in every view. The character, {c['name']}: {c['desc']}\nNo text, no labels, no logos, no products, no "
                  f"spray bottles.")
    else:
        # 11-18: a set whose name/description mentions a drawn character gets that character's sheet as a reference, so the
        # person in it is the same character (not an invented stranger); otherwise the set stays empty
        txt = (c['name'] + ' ' + c['desc']).lower()
        named = [x for x in d['cast'] if x.get('kind') == 'char' and x.get('file') and x['name'].strip()
                 and re.search(r'\b' + re.escape(x['name'].strip().lower()) + r"\b(?!['\u2019]s)", txt)]
        if named:
            refs_extra = [pub(sid, x['file']) for x in named[:2]]
            who = ' and '.join(x['name'] for x in named[:2])
            prompt = (f"{song.LOOK}\nA shot of a set from the film, 9:16 vertical. The only person in it is {who}, drawn EXACTLY as the "
                      f"character model sheet reference image(s) (same face, skin tone, hair, glasses, build and outfit); ONE single full-frame "
                      f"shot from one camera, never a collage, split screen, inset or stacked panels; no other people "
                      f"and no animals unless named. The set, {c['name']}: {c['desc']}\nNo text, no signs, no logos, no products, no "
                      f"spray bottles.")
        else:
            prompt = (f"{song.LOOK}\nAn empty establishing shot of a set from the film, 9:16 vertical, ONE single full-frame shot from one camera "
                      f"(never a collage, split screen or stacked panels), no people and no animals, ready for "
                      f"characters to be placed in it. Show the whole room/place clearly with its key furniture and props. The set, "
                      f"{c['name']}: {c['desc']}\nNo text, no signs, no logos, no products, no spray bottles.")
    refs = ([pub(sid, c['ref_name'])] if c.get('ref_name') else []) + refs_extra + song._style_refs(sid)[:2 if refs_extra else 4]
    url, usd = song._task(song.IMG_MODEL_I2I, dict(prompt=prompt, input_urls=refs[:6], aspect_ratio='9:16', resolution='1K'),
                          f'song {sid} cast {c["name"]}', 900)
    if usd:
        song._learn('img', usd)
    fn = f'cast_{cid}_{uuid.uuid4().hex[:4]}.png'
    song._fetch(url, _dir(sid) + '/' + fn)
    return dict(cid=cid, file=fn, usd=round(usd, 3))


def _apply_cast(x, r):
    for c in x['cast']:
        if c['id'] == r['cid']:
            c.update(file=r['file'], usd=r['usd'], state='done', error='')


# ---------------- storyboard ----------------
REFINE_RULES = """You are the director of a Pixar feature, turning Benson's rough note for ONE beat of an animated SONG AD into a Seedance 2
prompt. The song is a separate track: NOBODY SINGS, TALKS OR LIP-SYNCS on screen. Mouths stay closed or move only naturally (a sigh,
a gasp, a smile). The note is the boss: keep every story idea, gag and attitude in it (if he says the cat pees on the couch on
purpose, it does, with a smug look); you add the craft, you never water it down or swap in your own idea.
EXAGGERATE EVERYTHING HE ASKS FOR, cartoon-style, and make it extremely visual. Push every idea in the note 2-3x bigger than real
life, the way a Pixar gag or a Pixar heartbreak is staged: a pee puddle becomes a spreading yellow lake that soaks the whole cushion,
a smell becomes visible green stink lines curling through the room and making a houseplant wilt, a sad face becomes huge wet eyes,
a trembling chin and a single fat tear, shock becomes eyes popping wide and the phone slipping from her hand, joy becomes her
spinning with arms out while sunlight floods in. Big readable silhouettes, broad squash-and-stretch acting, clear cause and effect
in every shot, props and set dressing that tell HIS story (if his note is about failed fixes: stacks of failed air freshener cans,
a scrub brush worn to the nub). Every shot must read in one glance with the sound off.
STAY INSIDE HIS NOTE (11-19 Benson: "why do we need a air freshener can, look at my rough prompt"): exaggerate what he wrote, never add
to it. No people, pets, smells, stink lines, props or story points he did not write or pick for the shot. You add only the craft that
stages his idea: camera, light, framing, pose, expression, timing. If his note is "she counts cash and hands it to Lupe in the living
room", the clip is exactly that, done beautifully, with no beagle, no stink and no can on the side table.

STRUCTURE BY LENGTH (Seedance follows "Shot 1 / Cut to" literally, so plan the cuts yourself):
- clip of 4-5 s: ONE shot.
- clip of 6-9 s: TWO or THREE shots, each 2-4 s, written as "Shot 1 (0-3s): ... Cut to Shot 2 (3-6s): ...". Same location and
  light across the shots unless the note moves us.
- clip of 10-15 s: THREE or FOUR shots.
Typical Resilia grammar: open wide or medium on the situation, cut to an insert (hands, phone, the pet, the stain), land on a close-up
reaction. Every shot: size and angle, the acting with weight and micro-expressions (eyes, brows, breath, shoulders), one camera move
with easing (slow push-in, static, slow pan, track, rack focus), secondary motion (hair, cloth, tail, dust in light).

LIGHT MUST MATCH THE EMOTION (never default bright daylight): pain, shame, loneliness = night or dusk, cool blue window light, one warm
practical lamp, phone glow on the face, deep shadows; realization = cold grey morning; payoff and joy = warm golden light, open curtains.
Say the time of day and the light sources explicitly.

ON-SCREEN TEXT: none by default (no captions, subtitles, signs, labels, logos). If the note asks for text (a text message, a review,
a notification), keep it: put the exact words in double quotes, at most 8 words, and describe it as large, clean, high-contrast UI
text on the phone screen, filling the frame in a close insert, held still for at least 1.5 s, spelled exactly as given. Star ratings
are drawn as star shapes, not words. No other text anywhere.

REFERENCES: name them ("the woman from the first reference image", "the cat from the second reference image", "the Celani Odor Gun
from the product reference image", "the room from the set reference"). Keep their exact faces, fur, outfits, products and the
Pixar rendering. If a character in the note has no reference image, describe it fully once (species, breed, color, size, look).
THE PRODUCT: when the Celani Odor Gun is in the shot it must look exactly like its product reference (white pistol-grip body, blue
light ring around the round nozzle, clear bottle of amber liquid, small 'Celani' wordmark). Show it used correctly: held in one hand
about 2 feet from the fabric, a quick pull of the trigger, a fine soft white mist drifting down into the couch, rug or bed and
settling in; nothing gets wet, no dripping, no scrubbing. Never point it at a pet or a person, never spray a pet. The blue ring is
just a light, never a beam or a UV effect. Magic-realism only if the beat calls for it (the mist sinking into the fibers, a dark
stain-shadow fading), never glowing chemicals. Other cleaning products (the failed fixes) are plain, unbranded cans and bottles.
Look: modern Pixar feature film (Soul, Inside Out, Elemental), cinematic, shallow depth of field, rich contrast; never flat or toy-like.
No UV light. 110-220 words. Plain prose with the Shot labels, no bullet points."""


# 11-18 Benson: the product must not show early. Every beat before the reveal line is locked: no product reference image, no
# product in the cast list the refiner sees, and an explicit hide rule. The reveal line is auto-detected (first line that mentions
# the odor gun, Celani, mist, spray or the trigger) unless he sets it on the storyboard.
REVEAL_WORDS = ('odor gun', 'celani', 'mist', 'spray', 'trigger')
HIDE_RULE = """THE PRODUCT IS NOT REVEALED YET (hard rule, the ad holds it back for suspense): the Celani Odor Gun must not appear, be named
or be described in this shot. Never show its white body, its clear bottle or its blue lights, and no mist or spray. If the lyric
mentions a gun or something she pulls out, keep it a mystery: grainy night-vision doorbell-camera footage, the object hidden by her
hand, her body or the bag, or a dark silhouette, and cut on the reaction (wide eyes, a hand over the mouth, a dropped phone).
Do not write the words spray, mist, Celani, odor gun or blue light anywhere in this prompt, not even for other things in the room:
an air freshener is "a pastel air freshener can", a haze is "a haze" (11-19: "a plain spray can" on a side table blocked a clip)."""


def reveal_index(d):
    ids = [l['id'] for l in d.get('lines') or []]
    if d.get('reveal_line') in ids:
        return ids.index(d['reveal_line'])
    for i, l in enumerate(d.get('lines') or []):
        t = (l.get('text') or '').lower()
        if any(w in t for w in REVEAL_WORDS):
            return i
    return 0


def is_hidden(d, lid):
    ids = [l['id'] for l in d.get('lines') or []]
    return lid in ids and ids.index(lid) < reveal_index(d)


def _strip_product(d, chars):
    prod = {c['id'] for c in d.get('cast') or [] if c.get('kind') == 'product'}
    return [c for c in chars or [] if c not in prod]


def _shot_rule(b, line, st, st2):
    """11-19 Benson: "Shot 1:" / "Shot 2:" typed in the rough note means that many shots, in that order, even in a 4-5 s clip"""
    n = len(re.findall(r'(?im)(?:^|\n|\.)\s*shot\s*\d+\s*:', b.get('rough') or ''))
    if n < 2:
        return ''
    secs = line.get('secs') or 5
    cut = round(secs / n, 1)
    return (f"HIS NOTE IS SPLIT INTO {n} SHOTS (he typed \"Shot 1:\", \"Shot 2:\"...). This overrides the one-shot rule for short clips: write "
            f"exactly {n} shots in his order, each with its own framing as he describes it, as 'Shot 1 (0-{cut}s): ... Cut to Shot 2 "
            f"({cut}-{round(cut * 2, 1)}s): ...', splitting the {secs} seconds by how much happens in each (about {cut}s each). "
            + ('' if st2 else 'All shots are in the same set unless his note names another one. ')
            + "Keep every shot's action exactly as he wrote it; a close-up stays a close-up. His shot split also overrides any lesson "
            "that says 'one continuous shot, no cuts': never write that phrase in this prompt; use 'static camera' for a still shot.")


LESSONS_F = song.DATA + '/pixsong_lessons.json'
FIX_TAGS = {'face': 'the face that carries the beat is hidden or turned away (wrong camera position)',
            'cut': 'it added a cut or a second shot nobody asked for',
            'place': 'it jumped to the wrong location or the set changed mid-clip',
            'much': 'too much happens for the clip length, so actions are rushed or skipped',
            'model': 'a character is off-model (face, hair, outfit or age changed)',
            'motion': 'weird or broken motion (warping, morphing, limbs, sliding)',
            'light': 'wrong time of day or lighting',
            'boring': 'the key action is flat or boring, no energy',
            'product': 'the product or a spray showed up before the reveal',
            'text': 'text, captions or logos appeared'}


def _lessons():
    try:
        return json.load(open(LESSONS_F))
    except Exception:
        return []


def _lessons_block():
    L = _lessons()[-25:]
    return ('LESSONS FROM BAD TAKES (from Benson fixing earlier clips; follow them):\n' + '\n'.join('- ' + x['rule'] for x in L)) if L else ''


def _add_lessons(rules):
    L = _lessons()
    have = {x['rule'].lower() for x in L}
    for r in rules or []:
        r = str(r).strip()[:220]
        if r and r.lower() not in have:
            L.append(dict(rule=r, t=time.time()))
            have.add(r.lower())
    json.dump(L[-40:], open(LESSONS_F, 'w'), indent=1)


REVIEW_PROMPT = """You are checking one AI-generated {secs}-second animated ad clip against the prompt it was made from.
THE PROMPT:
{prompt}

Watch the whole clip. Be concrete and short. Reply in plain text, max 140 words, with these lines:
WORKED: what matches the prompt and looks good (to keep).
FAILED: each thing that went wrong or differs from the prompt, one per line, with roughly when (e.g. 0-1.5s camera is behind her, face never visible; 2s an unasked cut to the front door; car exit is slow, no bounce; low sun with long shadows instead of noon).
WHY: the most likely prompt causes (too many actions for the length, camera placed where the face can't be seen, two locations described, vague action)."""


def fix_prompt(d, line, b, v, review, tags, note):
    tag_txt = '\n'.join('- ' + FIX_TAGS[t] for t in tags if t in FIX_TAGS)
    return f"""{refine_prompt(d, line)}

=== THIS IS A FIX, NOT A FIRST DRAFT ===
The prompt below was already used and the clip came out bad. Rewrite it so the next take works.
THE PROMPT THAT WAS USED:
{v.get('prompt') or b.get('refined') or ''}

WHAT BENSON SAYS WENT WRONG:
{tag_txt or '- (no tags picked)'}
{('- His words: ' + note) if note else ''}

WHAT THE REVIEWER SAW IN THE CLIP:
{review or '(no review)'}

How to fix: keep everything that worked (same look, people, set, idea). Fix each failure at its cause:
- face hidden -> put the camera in front or three-quarter front of whoever reacts, never behind them;
- extra cut or location jump -> write ONE continuous shot in ONE place (unless his note has Shot 1:/Shot 2:) and say "one continuous shot, no cuts";
- too much / rushed -> cut it to one action and one reaction that fit the length, and give each a time;
- flat action -> name one specific, physical, exaggerated motion (speed, squash and stretch, what moves and how far);
- wrong light -> state the light plainly (sun position, shadow length);
- off-model -> point back to the reference image ("exactly as in the first reference image");
- weird motion -> fewer, slower, simpler movements.
Shorter and clearer beats longer. Then write 1 to 3 general lessons that would have prevented this in ANY beat (one sentence each, no names from this ad).

Reply JSON only: {{"prompt": "the fixed Seedance 2 prompt", "changed": "one short sentence: what you changed and why", "lessons": ["..."]}}"""


def refine_prompt(d, line):
    i = [l['id'] for l in d['lines']].index(line['id'])
    b = (d.get('beats') or {}).get(line['id']) or {}
    prev = [(l, (d.get('beats') or {}).get(l['id']) or {}) for l in d['lines'][max(0, i - 2):i]]
    hidden = is_hidden(d, line['id'])
    cast = {c['id']: c for c in d.get('cast') or [] if not (hidden and c.get('kind') == 'product')}
    who = [cast[c] for c in b.get('chars') or [] if c in cast]
    st = cast.get(b.get('set'))
    st2 = cast.get(b.get('set2')) if b.get('set') else None
    ctx = '\n'.join(f"- previous beat \"{l['text']}\": {pb.get('refined') or pb.get('rough') or '(not written)'}" for l, pb in prev)
    return f"""{REFINE_RULES}

THE AD: {d.get('title')}. Concept: {d.get('concept', '')[:1500]}
THIS BEAT'S LYRIC (for meaning only; nobody sings it): "{line['text']}"
CLIP LENGTH: {line.get('secs') or 5} seconds (plan the shots for exactly this length).
{'CONTINUITY: this clip continues seamlessly from the last frame of the previous clip; start exactly where it ended and keep the same set, light and camera side.' if b.get('seamless') else 'This is a hard cut from the previous shot: a fresh framing that still fits the story.'}
CHARACTERS AND PRODUCT IN THIS SHOT (reference images, in this order): {'; '.join(f"{c['name']}: {c['desc'][:300]}" + ('' if c.get('file') else ' [NO reference image: describe it fully]') for c in who) or 'none chosen'}
OTHER CAST (no reference image attached; include one ONLY if the note names them): {'; '.join(f"{c['name']}: {c['desc'][:200]}" for c in cast.values() if c['id'] not in (b.get('chars') or []) and c['kind'] in ('char', 'product')) or 'none'}
{_shot_rule(b, line, st, st2)}
{(f"TWO SHOTS IN THIS ONE CLIP (Benson picked 2 sets): SHOT 1 in {st['name']}: {st['desc'][:300]} | SHOT 2 in {st2['name']}: {st2['desc'][:300]}. Their reference images come after the characters, shot 1's first. Write the prompt as 'Shot 1 (0-Xs): ... ' then 'Shot 2 (Xs-end): ...', splitting the clip length between them. Between the shots: " + ('ONE CONTINUOUS CAMERA MOVE, no cut: the camera physically travels from shot 1 into shot 2 (for example a push-in through a phone screen into the feed), so the end of shot 1 flows straight into the start of shot 2.' if b.get('between') == 'move' else 'a clean hard cut.') + " Characters appear only in the shot where they belong.") if st2 else ('SET (reference image after the characters): ' + (f"{st['name']}: {st['desc'][:400]}" if st else 'none chosen'))}
RECENT BEATS FOR CONTINUITY:
{ctx or '- this is the first beat'}
{_lessons_block()}

{HIDE_RULE if hidden else ''}

{('BENSON' + chr(39) + 'S ROUGH DIRECTION FOR THIS BEAT (keep his idea; make it a precise, cinematic, animatable shot):' + chr(10) + b.get('rough', '')) if (b.get('rough') or '').strip() else
 'NO ROUGH DIRECTION: design this beat yourself. Show what this lyric line means in the story (the picture, not the words), continue from the recent beats, keep the suspense and reveal order of the concept, and make it a precise, cinematic, animatable shot.'}

{'' if b.get('chars') or b.get('set') else 'NOTHING PICKED FOR THIS SHOT YET: also choose who is in it and the set, from these ids only. Cast: ' + '; '.join(c['id'] + ' = ' + c['name'] for c in cast.values() if c['kind'] in ('char', 'product')) + '. Sets: ' + '; '.join(c['id'] + ' = ' + c['name'] for c in cast.values() if c['kind'] == 'set') + '.'}

Words starting with @ name a character, the product or a set from the cast above (@Marlene, @Ring cam feed): use them as those exact
cast members and sets, and write the names without the @ in your prompt.

Reply JSON only: {{"prompt": "the finished Seedance 2 prompt", "chars": ["cast ids in the shot, only if you were asked to choose"], "set": "set id, only if you were asked to choose"}}"""


def _last_frame(sid, file):
    out = f'{os.path.splitext(file)[0]}_last.png'
    p = _dir(sid) + '/' + out
    if not os.path.exists(p):
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-sseof', '-0.08', '-i', _dir(sid) + '/' + file, '-frames:v', '1', '-q:v', '2', p],
                       check=True)
    return out


def _beat_refs(sid, d, b):
    cast = {c['id']: c for c in d.get('cast') or []}
    files = [cast[c]['file'] for c in b.get('chars') or [] if cast.get(c, {}).get('file')]   # characters and the product, in the order picked
    for k in ('set', 'set2'):                                # 11-18: a beat can be 2 shots, each with its own set
        if cast.get(b.get(k), {}).get('file'):
            files.append(cast[b[k]]['file'])
    return files[:9]


def make_clip(sid, lid):
    d = load(sid)
    line = next(l for l in d['lines'] if l['id'] == lid)
    b = d['beats'][lid]
    secs = int(line.get('secs') or 5)
    eng = _engine(d, b)
    E = ENGINES[eng]
    res = E.get('fixed') or d.get('res') or '720p'
    if res not in E['rates']:
        res = '720p'                                         # Mini and Fast stop at 720p
    hit = _product_word(b.get('refined') or '')
    if is_hidden(d, lid) and hit:
        m = re.search(r'[^.]*\b' + hit + r'[^.]*\.?', b.get('refined') or '', re.I)
        raise RuntimeError(f'this beat is before the product reveal, but the prompt says "{hit}": "{(m.group(0).strip() if m else hit)[:160]}". '
                           'Take that out of the final prompt (an air freshener can be "a pastel air freshener can"), or move the reveal '
                           'earlier on the storyboard.')
    inp = dict(prompt=re.sub(r'@(?=[A-Za-z0-9])', '', b['refined']), duration=secs, resolution=res, aspect_ratio='9:16', generate_audio=False)
    first = None
    if b.get('frame') and not b.get('seamless') and os.path.exists(_dir(sid) + '/' + b['frame']):
        first = b['frame']                                   # 11-19 "frame first": the picked still is the opening frame, so the
        inp['first_frame_url'] = pub(sid, first)             # camera, framing and who-is-where are locked before animating
        if E['model'] == 'bytedance/seedance-2-5':
            inp['aspect_ratio'] = 'adaptive'
    if b.get('seamless'):
        live = [l for l in d['lines'] if l['text'].strip()]
        k = [l['id'] for l in live].index(lid)
        if k > 0:
            pb = (d.get('beats') or {}).get(live[k - 1]['id']) or {}
            pv = (pb.get('versions') or [None])[pb.get('pick', -1)] if pb.get('versions') else None
            if not pv:
                raise RuntimeError('seamless needs the previous beat to have a clip; make that one first or switch to hard cut')
            first = _last_frame(sid, pv['file'])
            inp['first_frame_url'] = pub(sid, first)        # Seedance cannot mix a first frame with reference images
            if E['model'] == 'bytedance/seedance-2-5':
                inp['aspect_ratio'] = 'adaptive'             # 2.5 rejects 9:16 with a first frame; the frame is 9:16, so the clip is too
    if not first:
        refs = [pub(sid, f) for f in _beat_refs(sid, d, dict(b, chars=_strip_product(d, b.get('chars'))) if is_hidden(d, lid) else b)]
        if refs:
            inp['reference_image_urls'] = refs
    url, usd = song._task(E['model'], inp, f'song {sid} {eng} {lid}', 2400)
    if usd:
        song._learn(f'seedance_{eng}_{res}', usd / secs)
    fn = f'clip_{lid}_{uuid.uuid4().hex[:4]}.mp4'
    song._fetch(url, _dir(sid) + '/' + fn)
    up = ''
    if ENGINES[eng].get('up') and _ctx.get('upscale'):      # 480p clip -> Topaz 2x on fal, the file is replaced in place
        g = {}
        try:
            usd += _ctx['upscale'](g, _dir(sid) + '/' + fn, pub(sid, fn))
            up = g.get('upscaled') or 'upscaled'
        except Exception as e:
            up = 'upscale failed, kept the 480p clip: ' + str(e)[:160]
    return dict(lid=lid, file=fn, usd=round(usd, 3), secs=secs, res=res, prompt=b['refined'], seamless=bool(b.get('seamless')),
                first=first, t=time.time(), engine=eng, upscaled=up)


def _apply_clip(x, r):
    b = x['beats'][r['lid']]
    b.setdefault('versions', []).append({k: r.get(k) for k in ('file', 'usd', 'secs', 'res', 'prompt', 'seamless', 'first', 't', 'engine', 'upscaled')})
    b['pick'] = len(b['versions']) - 1
    b['state'], b['error'] = 'done', ''


def _beat_bg(sid, lid, field, fn, apply):
    """per-beat background job, state on beats[lid][field + '_state']"""
    sk = field + '_state'
    update(sid, lambda x: x['beats'][lid].update({sk: 'running', 'error': '', field + '_t': time.time()}))
    def run():
        try:
            r = fn()
            update(sid, lambda x: (apply(x, r), x['beats'][lid].update({sk: 'done'})))
        except Exception as e:
            print(f'[pixsong] beat {lid} {field} failed:', e, flush=True)
            update(sid, lambda x: x['beats'][lid].update({sk: 'failed', 'error': str(getattr(e, 'detail', e))[:400]}))
    threading.Thread(target=run, daemon=True).start()


# ---------------- routes ----------------
def _blank(sid, concept):
    return dict(id=sid, v=2, tok=uuid.uuid4().hex, created=time.time(), title='', concept=concept, lines=[], styles=[], style='',
                vocal='f', cast=[], beats={}, song={}, res='720p', captions=True, render={})


@router.get('/api/ps')
def r_list(req: Request):
    _need(req)
    out = []
    for sid in sorted(os.listdir(song.SDIR), reverse=True)[:60]:
        try:
            d = load(sid)
        except Exception:
            continue
        if d.get('v') == 2:
            done = sum(1 for b in (d.get('beats') or {}).values() if b.get('versions'))
            out.append(dict(id=sid, title=d.get('title') or (d.get('concept') or '')[:60] or 'untitled', beats=done,
                            lines=len([l for l in d.get('lines') or [] if l['text'].strip()]),
                            rendered=(d.get('render') or {}).get('state') == 'done'))
    return out


@router.get('/api/ps/meta')
def r_meta(req: Request):
    _need(req)
    return dict(rates={k: _rate(k) for k in RATE_EST}, engines={k: dict(label=e['label'], rates={r: _rate(r, k) for r in e['rates']})
                                                                  for k, e in ENGINES.items()}, img=song.img_rate(), song=song.SONG_EST, min_s=MIN_S, max_s=MAX_S,
                claude=llm.has_claude())


@router.post('/api/ps/new')
async def r_new(req: Request):
    _need(req)
    b = await req.json()
    concept = (b.get('concept') or '').strip()
    if len(concept) < 20:
        raise HTTPException(400, 'write the ad concept first (a few sentences)')
    sid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    d = _blank(sid, concept[:6000])
    d['length_hint'] = b.get('length_hint') or ''
    for k in ('drama', 'avatar', 'style_pref'):
        d[k] = str(b.get(k) or '')[:1500]
    save(d)
    for i in range(1, 5):
        if os.path.exists(f'{song.REFS}/style_{i}.png'):
            shutil.copy(f'{song.REFS}/style_{i}.png', f'{_dir(sid)}/_style_{i}.png')
    _bg(sid, 'lyrics_job', lambda: write_lyrics(sid), _apply_lyrics)
    return _clean(load(sid))


@router.get('/api/ps/{sid}')
def r_get(req: Request, sid: str):
    _need(req)
    d = load(sid)
    if d.get('v') == 2 and d.get('lines') and not any(c.get('kind') == 'product' for c in d.get('cast') or []):
        d = update(sid, ensure_product)
    if d.get('v') == 2 and (d.get('song') or {}).get('takes') and 'start' not in d['song']:
        d = update(sid, _time_lines)                     # songs made before the intro trim: retime once
    return _clean(d)


@router.post('/api/ps/{sid}/save')
async def r_save(req: Request, sid: str):
    """autosave: concept, lines, style, vocal, cast text, beat fields, settings"""
    _need(req)
    b = await req.json()
    def fn(x):
        for k in ('concept', 'title', 'style', 'vocal', 'res', 'captions', 'engine', 'keep_intro', 'drama', 'avatar', 'style_pref', 'reveal_line'):
            if k in b:
                x[k] = b[k]
        if 'keep_intro' in b and (x.get('song') or {}).get('takes'):
            _time_lines(x)
        if isinstance(b.get('lines'), list):
            old = {l['id']: l for l in x.get('lines') or []}
            new = []
            for l in b['lines']:
                o = dict(old.get(l.get('id')) or {}, id=l.get('id') or uuid.uuid4().hex[:8])
                o.update(sec=str(l.get('sec') or '')[:40], text=str(l.get('text') or '')[:300])
                new.append(o)
            x['lines'] = new
        if isinstance(b.get('cast'), list):
            by = {c['id']: c for c in b['cast'] if c.get('id')}
            for c in x.get('cast') or []:
                if c['id'] in by:
                    for k in ('name', 'desc'):
                        if k in by[c['id']]:
                            c[k] = str(by[c['id']][k])[:1500]
        if isinstance(b.get('beat'), dict) and b['beat'].get('lid'):
            bb = x.setdefault('beats', {}).setdefault(b['beat']['lid'], {})
            for k in ('rough', 'refined', 'seamless', 'chars', 'set', 'set2', 'between', 'real', 'pick', 'approved', 'engine', 'frame'):
                if k in b['beat']:
                    bb[k] = b['beat'][k]
    return _clean(update(sid, fn))


@router.post('/api/ps/{sid}/lyrics')
async def r_lyrics(req: Request, sid: str):
    """rewrite the lyrics with Benson's notes (keeps the cast he already has)"""
    _need(req)
    b = await req.json()
    if (load(sid).get('song') or {}).get('takes') and not b.get('confirm'):
        raise HTTPException(409, 'A song already exists for these lyrics. Rewriting means making the song again.')
    _bg(sid, 'lyrics_job', lambda: write_lyrics(sid, b.get('notes') or 'improve it'), _apply_lyrics)
    return _clean(load(sid))


@router.post('/api/ps/{sid}/song')
async def r_song(req: Request, sid: str):
    _need(req)
    b = await req.json()
    d = load(sid)
    if not any(l['text'].strip() for l in d.get('lines') or []):
        raise HTTPException(400, 'write the lyrics first')
    if not (b.get('style') or d.get('style')):
        raise HTTPException(400, 'pick a music style')
    update(sid, lambda x: x.update(style=b.get('style') or x['style'], vocal=b.get('vocal') or x.get('vocal') or 'f'))
    _bg(sid, 'song_job', lambda: make_song(sid), _apply_song)
    return _clean(load(sid))


@router.post('/api/ps/{sid}/pick')
async def r_pick(req: Request, sid: str):
    _need(req)
    b = await req.json()
    def fn(x):
        x['song']['pick'] = int(b['n'])
        _time_lines(x)
    return _clean(update(sid, fn))


@router.post('/api/ps/{sid}/cast')
async def r_cast_add(req: Request, sid: str):
    _need(req)
    b = await req.json()
    kind = 'set' if b.get('kind') == 'set' else 'char'
    def fn(x):
        x.setdefault('cast', []).append(dict(id=uuid.uuid4().hex[:8], kind=kind, name=(b.get('name') or ('New set' if kind == 'set' else 'New character'))[:60],
                                             desc=(b.get('desc') or '')[:1500]))
    return _clean(update(sid, fn))


@router.post('/api/ps/{sid}/cast/{cid}/delete')
async def r_cast_del(req: Request, sid: str, cid: str):
    _need(req)
    return _clean(update(sid, lambda x: x.__setitem__('cast', [c for c in x['cast'] if c['id'] != cid])))


@router.post('/api/ps/{sid}/cast/{cid}/ref')
async def r_cast_ref(req: Request, sid: str, cid: str, name: str = 'ref.png'):
    """optional reference image for one character or set (raw body)"""
    _need(req)
    ext = os.path.splitext(name)[1].lower() if os.path.splitext(name)[1].lower() in ('.png', '.jpg', '.jpeg', '.webp') else '.png'
    fn = f'ref_{cid}{ext}'
    with open(_dir(sid) + '/' + fn, 'wb') as f:
        async for ch in req.stream():
            f.write(ch)
    def fx(x):
        for c in x['cast']:
            if c['id'] == cid:
                c['ref_name'] = fn
    return _clean(update(sid, fx))


@router.post('/api/ps/{sid}/cast/{cid}/make')
async def r_cast_make(req: Request, sid: str, cid: str):
    _need(req)
    def mark(x, st, err=''):
        for c in x['cast']:
            if c['id'] == cid:
                c.update(state=st, error=err)
    update(sid, lambda x: mark(x, 'running'))
    def run():
        try:
            r = make_cast(sid, cid)
            update(sid, lambda x: _apply_cast(x, r))
        except Exception as e:
            update(sid, lambda x: mark(x, 'failed', str(e)[:300]))
    threading.Thread(target=run, daemon=True).start()
    return _clean(load(sid))


@router.post('/api/ps/{sid}/beat/{lid}/refine')
async def r_refine(req: Request, sid: str, lid: str):
    _need(req)
    b = await req.json()
    def pre(x):
        bb = x.setdefault('beats', {}).setdefault(lid, {})
        for k in ('rough', 'seamless', 'chars', 'set', 'set2', 'between'):
            if k in b:
                bb[k] = b[k]
        if is_hidden(x, lid):
            bb['chars'] = _strip_product(x, bb.get('chars'))
    d = update(sid, pre)
    line = next(l for l in d['lines'] if l['id'] == lid)
    def fn():
        r = llm.copy(refine_prompt(load(sid), line), 0.6, 'scripts')
        if not (r.get('prompt') or '').strip():
            raise RuntimeError('the prompt came back empty, try again')
        return r
    def apply(x, r):
        bb = x['beats'][lid]
        bb['refined'] = r['prompt'].strip()
        ids = {c['id']: c for c in x.get('cast') or []}
        if not bb.get('chars') and isinstance(r.get('chars'), list):
            ch = [c for c in r['chars'] if c in ids and ids[c]['kind'] in ('char', 'product')]
            bb['chars'] = _strip_product(x, ch) if is_hidden(x, lid) else ch
        if not bb.get('set') and r.get('set') in ids and ids[r['set']]['kind'] == 'set':
            bb['set'] = r['set']
    _beat_bg(sid, lid, 'refine', fn, apply)
    return _clean(load(sid))


def _product_word(t):
    """the product showing in a pre-reveal prompt. "mistake" and dusk window light are fine (11-19: "deep cool blue light from the
    window" blocked a clip); a blue light only counts when it sits next to the device (gun, spray, beam, nozzle, UV...)."""
    t = t.lower()
    for w in ('celani', 'odor gun', 'mist', 'spray'):
        if re.search(r'\b' + w + r'(s|ed|ing|y)?\b', t):
            return w
    for m in re.finditer(r'\bblue (light|glow|beam)', t):
        near = t[max(0, m.start() - 60):m.end() + 60]
        if re.search(r'\b(gun|spray|device|nozzle|flashlight|torch|uv|bottle|trigger|wand|scanner|beam)\b', near) and \
                not re.search(r'\b(window|dusk|twilight|tv|television|moon|evening|night|screen)\b', t[max(0, m.start() - 40):m.end() + 40]):
            return 'blue light'
    return None


def _apply_refine(x, lid, r):
    bb = x['beats'][lid]
    bb['refined'] = r['prompt'].strip()
    ids = {c['id']: c for c in x.get('cast') or []}
    if not bb.get('chars') and isinstance(r.get('chars'), list):
        ch = [c for c in r['chars'] if c in ids and ids[c]['kind'] in ('char', 'product')]
        bb['chars'] = _strip_product(x, ch) if is_hidden(x, lid) else ch
    if not bb.get('set') and r.get('set') in ids and ids[r['set']]['kind'] == 'set':
        bb['set'] = r['set']


@router.post('/api/ps/{sid}/prompts_all')
async def r_prompts_all(req: Request, sid: str):
    """11-19 Benson: "preload all the beats' prompts; I click Generate and confirm each clip". Writes the prompt for every beat that has
    none yet, in order (each one sees the beats before it, so the story flows), and picks the cast and set where nothing is picked.
    Free apart from the AI writing (a few cents); no clip is made."""
    _need(req)
    d = load(sid)
    if (d.get('prompts_all') or {}).get('state') == 'running':
        return _clean(d)
    todo = [l['id'] for l in d['lines'] if (l.get('text') or '').strip()
            and not ((d['beats'].get(l['id']) or {}).get('refined') or '').strip()
            and not (d['beats'].get(l['id']) or {}).get('versions') and not (d['beats'].get(l['id']) or {}).get('real')]
    def start(x):
        x['prompts_all'] = dict(state='running', done=0, total=len(todo), t=time.time())
        for lid in todo:
            x.setdefault('beats', {}).setdefault(lid, {}).update(refine_state='queued', error='')
            if is_hidden(x, lid):
                x['beats'][lid]['chars'] = _strip_product(x, x['beats'][lid].get('chars'))
    update(sid, start)
    def run():
        for n, lid in enumerate(todo):
            cur = load(sid)
            bb = cur['beats'].get(lid) or {}
            if (bb.get('refined') or '').strip() or bb.get('refine_state') == 'running':
                continue                                     # he wrote or refined this one meanwhile
            update(sid, lambda x: x['beats'][lid].update(refine_state='running'))
            try:
                line = next(l for l in cur['lines'] if l['id'] == lid)
                r = llm.copy(refine_prompt(cur, line), 0.6, 'scripts')
                if not (r.get('prompt') or '').strip():
                    raise RuntimeError('the prompt came back empty')
                update(sid, lambda x: (_apply_refine(x, lid, r), x['beats'][lid].update(refine_state='done')))
            except Exception as e:
                msg = str(getattr(e, 'detail', e))[:300]
                update(sid, lambda x: x['beats'][lid].update(refine_state='failed', error=msg))
            update(sid, lambda x: x['prompts_all'].update(done=n + 1))
        update(sid, lambda x: x['prompts_all'].update(state='done'))
    threading.Thread(target=run, daemon=True).start()
    return _clean(load(sid))


FRAME_ASK = """{look}
THE OPENING FRAME of one shot from the film, vertical 9:16, ONE single full-bleed image from one camera (never a collage, split screen,
inset or stacked panels). Draw ONLY the very first instant (0.0 s) of the FIRST shot described below, before anything moves:
- the camera EXACTLY as written: shot size (wide / medium / close-up / POV), height and angle (low, eye level, high, three-quarter
  front, over the shoulder), and what is in the foreground and background;
- each character exactly as their model sheet reference (same face, skin tone, hair, glasses, build, outfit, pet markings), placed where
  the shot puts them, with the pose and expression they have at the start of the shot;
- the set exactly as its reference image, with the light the shot describes.
Leave room for the action that follows (a car about to reverse is still parked; a tear not yet fallen).
THE SHOT DESCRIPTION:
{prompt}
No readable text, no captions, no logos, no signs{extra}."""


def make_frame(sid, lid):
    d = load(sid)
    b = d['beats'][lid]
    hidden = is_hidden(d, lid)
    bb = dict(b, chars=_strip_product(d, b.get('chars'))) if hidden else b
    refs = [pub(sid, f) for f in _beat_refs(sid, d, bb)][:4] + song._style_refs(sid)[:2]
    txt = re.sub(r'@(?=[A-Za-z0-9])', '', b.get('refined') or '')
    m = re.search(r'(?i)(cut to |then |\. )?shot 2\b', txt)
    if m:                                                    # two-shot beat: only shot 1 is drawn (11-19 test mixed in shot 2)
        txt = txt[:m.start()].rstrip(' ,;') + '.'
    prompt = FRAME_ASK.format(look=song.LOOK, prompt=txt,
                              extra=', no spray bottles, no sprayers, no cleaning products' if hidden else '')
    url, usd = song._task(song.IMG_MODEL_I2I, dict(prompt=prompt, input_urls=refs[:6], aspect_ratio='9:16', resolution='1K'),
                          f'song {sid} first frame {lid}', 900)
    fn = f'frame_{lid}_{uuid.uuid4().hex[:5]}.png'
    song._fetch(url, _dir(sid) + '/' + fn)
    return dict(file=fn, usd=round(usd or 0, 3), t=time.time())


@router.post('/api/ps/{sid}/beat/{lid}/frames')
async def r_frames(req: Request, sid: str, lid: str):
    """11-19 Benson: "camera shots are hit or miss" -> "do frame first". Draws n stills of the opening frame (camera, framing,
    who-is-where) from the final prompt with the cast and set references; he picks one and the clip animates from it."""
    _need(req)
    body = await req.json()
    n = max(1, min(4, int(body.get('n') or 3)))
    d = load(sid)
    b = d['beats'].get(lid) or {}
    if not (b.get('refined') or '').strip():
        raise HTTPException(400, 'Write the prompt first; the frames are drawn from it.')
    if b.get('frame_state') == 'running':
        return _clean(d)
    update(sid, lambda x: x['beats'][lid].update(frame_state='running', frame_error='', frame_t=time.time()))
    def one():
        try:
            r = make_frame(sid, lid)
            update(sid, lambda x: x['beats'][lid].setdefault('frames', []).append(r))
        except Exception as e:
            msg = str(getattr(e, 'detail', e))[:200]
            update(sid, lambda x: x['beats'][lid].update(frame_error=msg))
    def run():
        ts = [threading.Thread(target=one, daemon=True) for _ in range(n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        update(sid, lambda x: x['beats'][lid].update(frame_state='done'))
    threading.Thread(target=run, daemon=True).start()
    return _clean(load(sid))


@router.post('/api/ps/{sid}/beat/{lid}/fix')
async def r_fix(req: Request, sid: str, lid: str):
    """11-19 Benson: "this clip is ass, what feature could refine the prompt so I can avoid it when I regenerate".
    {tags:[...], note, review:true} -> Gemini watches the picked take against its prompt, the writer rewrites the prompt to fix what
    failed (keeping what worked) and saves the general lessons for every future prompt. No clip is made."""
    _need(req)
    body = await req.json()
    d = load(sid)
    b = d['beats'].get(lid) or {}
    vs = b.get('versions') or []
    if not vs:
        raise HTTPException(400, 'Make a clip first, then fix it.')
    v = vs[b.get('pick') if isinstance(b.get('pick'), int) and b['pick'] < len(vs) else -1]
    tags = [t for t in body.get('tags') or [] if t in FIX_TAGS]
    note = str(body.get('note') or '').strip()[:600]
    line = next(l for l in d['lines'] if l['id'] == lid)
    update(sid, lambda x: x['beats'][lid].update(fix=dict(state='running', tags=tags, note=note, t=time.time(), file=v['file'])))
    def run():
        try:
            review = ''
            if body.get('review', True) and _ctx.get('gemini_video'):
                try:
                    review = _ctx['gemini_video'](_dir(sid) + '/' + v['file'],
                                                  REVIEW_PROMPT.format(secs=v.get('secs') or line.get('secs') or 5, prompt=v.get('prompt') or b.get('refined') or ''))
                except Exception as e:
                    review = f'(the video review failed: {str(e)[:120]})'
            cur = load(sid)
            r = llm.copy(fix_prompt(cur, line, cur['beats'][lid], v, review, tags, note), 0.5, 'scripts')
            if not (r.get('prompt') or '').strip():
                raise RuntimeError('the fixed prompt came back empty')
            _add_lessons(r.get('lessons'))
            def done(x):
                bb = x['beats'][lid]
                bb['fix'] = dict(state='done', tags=tags, note=note, review=review.strip()[:1500], changed=str(r.get('changed') or '')[:300],
                                 lessons=r.get('lessons') or [], prev=bb.get('refined') or v.get('prompt') or '', t=time.time(), file=v['file'])
                bb['refined'] = r['prompt'].strip()
            update(sid, done)
        except Exception as e:
            msg = str(getattr(e, 'detail', e))[:300]
            update(sid, lambda x: x['beats'][lid]['fix'].update(state='failed', error=msg))
    threading.Thread(target=run, daemon=True).start()
    return _clean(load(sid))


@router.post('/api/ps/{sid}/beat/{lid}/fix_undo')
def r_fix_undo(req: Request, sid: str, lid: str):
    _need(req)
    def f(x):
        bb = x['beats'][lid]
        if (bb.get('fix') or {}).get('prev'):
            bb['refined'] = bb['fix']['prev']
            bb['fix']['state'] = 'undone'
    update(sid, f)
    return _clean(load(sid))


@router.post('/api/ps/{sid}/beat/{lid}/generate')
async def r_generate(req: Request, sid: str, lid: str):
    _need(req)
    b = await req.json()
    d = load(sid)
    line = next((l for l in d['lines'] if l['id'] == lid), None)
    if not line or line.get('secs') is None:
        raise HTTPException(400, 'this line has no sung timing yet; make the song first')
    def pre(x):
        bb = x['beats'].setdefault(lid, {})
        for k in ('refined', 'rough', 'seamless', 'chars', 'set', 'set2', 'between'):
            if k in b:
                bb[k] = b[k]
        if is_hidden(x, lid):
            bb['chars'] = _strip_product(x, bb.get('chars'))
    d = update(sid, pre)
    bb = d['beats'][lid]
    if not (bb.get('refined') or '').strip() and not (bb.get('rough') or '').strip():
        raise HTTPException(400, 'write a rough direction first')
    usd = round(line['secs'] * _rate(d.get('res') or '720p', _engine(d, bb)), 2)
    if usd > 3 and not b.get('approved_usd'):
        raise HTTPException(402, f'this clip costs about ${usd}; confirm')
    def job():
        if not (load(sid)['beats'][lid].get('refined') or '').strip():          # never send a rough note raw: refine it first
            r = llm.copy(refine_prompt(load(sid), line), 0.6, 'scripts')
            p = (r.get('prompt') or '').strip()
            if not p:
                raise RuntimeError('the refine came back empty, try again')
            update(sid, lambda x: x['beats'][lid].update(refined=p))
        return make_clip(sid, lid)
    _beat_bg(sid, lid, 'clip', job, _apply_clip)
    return _clean(load(sid))


@router.post('/api/ps/{sid}/render')
async def r_render(req: Request, sid: str):
    _need(req)
    b = await req.json()
    d = load(sid)
    live = [l for l in d['lines'] if l['text'].strip()]
    missing = [i + 1 for i, l in enumerate(live) if not ((d['beats'].get(l['id']) or {}).get('versions') or (d['beats'].get(l['id']) or {}).get('real'))]
    if missing and not b.get('allow_gaps'):
        raise HTTPException(400, f'beats without a clip: {missing[:30]}')
    if 'captions' in b:
        update(sid, lambda x: x.__setitem__('captions', bool(b['captions'])))
    update(sid, lambda x: x.__setitem__('render', dict(state='rendering', step='starting', t=time.time())))
    def run():
        r = subprocess.run([os.sys.executable, APP + '/engine/pixsong_render.py', sid], capture_output=True, text=True, cwd=APP + '/engine',
                           env=dict(os.environ, ADGEN_DATA=song.DATA), timeout=3600)
        if r.returncode or (load(sid).get('render') or {}).get('state') == 'rendering':
            update(sid, lambda x: x.__setitem__('render', dict(state='failed', error=(r.stderr or r.stdout)[-500:])))
    threading.Thread(target=run, daemon=True).start()
    return _clean(load(sid))


@router.post('/api/ps/{sid}/capcut')
async def r_capcut(req: Request, sid: str):
    _need(req)
    if (load(sid).get('render') or {}).get('state') != 'done':
        raise HTTPException(400, 'render the ad first')
    import asyncio
    def run():
        r = subprocess.run([os.sys.executable, APP + '/engine/pixsong_capcut.py', sid], capture_output=True, text=True, cwd=APP + '/engine',
                           env=dict(os.environ, ADGEN_DATA=song.DATA), timeout=1800)
        if r.returncode:
            raise HTTPException(500, (r.stderr or r.stdout)[-500:])
        return json.loads(r.stdout.strip().splitlines()[-1])
    return await asyncio.to_thread(run)


def _resume():
    for sid in os.listdir(song.SDIR):
        try:
            d = load(sid)
        except Exception:
            continue
        if d.get('v') != 2:
            continue
        def fix(x):
            for k in ('lyrics_job', 'song_job'):
                if (x.get(k) or {}).get('state') == 'running':
                    x[k] = dict(state='failed', error='Interrupted by an app update. Try again.')
            for c in x.get('cast') or []:
                if c.get('state') == 'running':
                    c.update(state='failed', error='Interrupted by an app update. Make it again.')
            for b in (x.get('beats') or {}).values():
                for k in ('refine_state', 'clip_state'):
                    if b.get(k) == 'running':
                        b[k] = 'failed'
                        b['error'] = 'Interrupted by an app update. Try again.'
                if b.get('refine_state') == 'queued':
                    b['refine_state'] = ''
                if b.get('frame_state') == 'running':
                    b['frame_state'] = 'done'
                if (b.get('fix') or {}).get('state') == 'running':
                    b['fix'].update(state='failed', error='Interrupted by an app update. Try again.')
            if (x.get('prompts_all') or {}).get('state') == 'running':
                x['prompts_all']['state'] = 'stopped'            # the button shows again for the beats still empty
            if (x.get('render') or {}).get('state') == 'rendering':
                x['render'] = dict(state='failed', error='Interrupted by an app update. Render again.')
        try:
            update(sid, fix)
        except Exception:
            pass


threading.Thread(target=_resume, daemon=True).start()
