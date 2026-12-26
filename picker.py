"""Clip library filters and the script -> storyboard clip picker (Gemini, with a keyword fallback).

House footage rules (claude/FOOTAGE-RULES-REAL-PRODUCT-ONLY-2026-10-24.md):
  * any shot with the gun in it must be REAL product footage (AI renders the wrong gun)
  * AI clips only when no product is in frame, as problem / reaction / pet shots
  * no product on screen before the first line that talks about the product
  * banned: swipes_fix pool, AI cat set, wet-looking fabric, AmyW no-text smudges
"""
import math, os, re, json, random, urllib.request, urllib.error

DATA = os.environ.get('ADGEN_DATA', '/data')
LIBROOT = DATA + '/lib'

BANNED = set('47941b 78cda8 c3e951 7646a4 793ec2 9d769c a66d5f 297ca2 eeaa8b 9e1bfc 7ad60a a2d16a 75466f b3477b 6396d5 aec149 '
             '3b1d89 3b430d 67428e 76ca4c 90aea8 6c31c9'.split())
BANNED_POOLS = {'swipes_fix', 'finals_queue', 'finals_reel', 'finals_live', 'finals_original'}
REAL_SOURCES = {'phone_footage', 'erin_ugc', 'creator_ugc', 'product_broll', 'winner'}
REAL_POOL = set(('2fa7ab 09aec9 34c81b c295a2 24e5f4 759111 0e15e5 1bd380 5f713f 0ec6e4 766794 066adc 2de613 bb356e 7977f0 '
                 '60392f 65ce63 fd23ef a14f69 c63949 0d697f 3600d1 110604').split())
AI_OPENERS = set('e59d17 db2d66 3af15f 79504b 102cb8 fe1c01 2fbccf 9875cf 12f732 81c985 2fa7ab'.split()) - REAL_POOL
PRODUCT_SHOTS = {'spray', 'product-closeup', 'reveal-unbox', 'light-scan', 'store', 'finished-ad'}
NOPROD_SHOTS = {'problem-reaction', 'pet', 'lifestyle', 'talking-head', 'other', 'kie'}
OPENER_DESC = {'e59d17': 'guest recoils at the front door from the smell (proven hook opener)',
               'db2d66': 'woman flips a couch cushion and recoils (proven hook opener)',
               '3af15f': 'woman lifts a rug and reacts to the smell underneath (proven hook opener)',
               '79504b': 'woman re-sniffs the couch, unsure (proven hook opener)',
               '102cb8': 'close-up: liquid soaking deep into carpet padding',
               'fe1c01': 'a ring of old stain on fabric',
               '2fbccf': 'woman in scrubs sniffs a couch cushion and recoils (nursing-home look)',
               '9875cf': 'woman in scrubs scrubbing a couch cushion',
               '12f732': 'lineup of ordinary cleaning bottles and air fresheners (not our product)'}
# start offsets that skip known bad frames (blown-out starts, AI morph flips, internal cuts)
DEFAULT_SS = {'c295a2': 3.9, '09aec9': 0.5, 'db2d66': 2.3, '5b54d0': 5.5, '34c81b': 6.5, '6c31c9': 0.35, 'e59d17': 0.9,
              '3af15f': 1.2, 'a17418': 1.0, '79504b': 1.0, '5cfce3': 0.5, 'fe1c01': 0.5, '6d5559': 0.5, '102cb8': 1.0}
PRODUCT_WORDS = re.compile(r'\b(celani|selani|odor gun|this gun|the gun|our formula|enzyme formula)\b', re.I)


def load_lib():
    lib = json.load(open(LIBROOT + '/Studio/index/library.json'))
    for extra in ('/generated.json', '/cliplib.json'):      # Kie shots + uploads, then Benson's Clip Library app
        g = DATA + extra
        if os.path.exists(g):
            lib.update(json.load(open(g)))
    return lib


def present(r):
    p = r['path'] if r['path'].startswith('/') else LIBROOT + '/' + r['path']
    return os.path.exists(p)


CLIPLIB_REAL = {'product-in-use', 'product-close-up', 'cleaning-action', 'before-after'}


def classify_cliplib(r, reel=False):
    """Clip Library clips: its own Gemini category + products decide what the auto-picker may do with them"""
    prods = [p.lower() for p in r.get('products') or []]
    if prods and not any('celani' in p for p in prods) and not r.get('favorite') and not reel:
        return None                    # competitor product (GeniKiss etc.) on screen: manual use only, unless Benson starred it
    if r.get('category') in ('talking-head', 'text-graphic') or (r.get('on_screen_text') and not r.get('clean') and not reel):
        return None                    # talking to camera / burned-in text with no text-free version
    text = ((r.get('title') or '') + ' ' + (r.get('desc') or '')).lower()
    if re.search(r'\buv\b|ultraviolet|black ?light', text):
        return None
    if r.get('category') in CLIPLIB_REAL or prods or re.search(r'gun|spray|mist|sprayer|device|bottle', text):
        return 'real'
    return 'noprod_real'


def classify(k, r, reel=False):
    """-> 'real' (may show the gun), 'noprod' (no product in frame), or None (never use)"""
    k6 = k[:6]
    if r.get('pool') == 'cliplib':
        return classify_cliplib(r, reel)
    if r.get('kind') != 'video' or k6 in BANNED or r.get('pool') in BANNED_POOLS:
        return None
    usage = str(r.get('usage') or '')
    if not (usage.startswith('ok') or usage.startswith('caution')) or 'talking-head' in usage:
        return None
    if k6 in REAL_POOL:
        return 'real'
    src, shot = r.get('source_type'), r.get('shot')
    if r.get('pool') == 'kie':
        return 'noprod'
    if k6 in AI_OPENERS:
        return 'noprod'
    text = ((r.get('title') or '') + ' ' + (r.get('desc') or '') + ' ' + (r.get('spoken') or '')).lower()
    if re.search(r'\buv\b|ultraviolet|black ?light', text):
        return None                    # UV stain-reveal footage implies a UV claim (banned in copy)
    if src in REAL_SOURCES and shot not in ('talking-head', 'junk', 'finished-ad'):
        if shot in PRODUCT_SHOTS:
            return 'real'
        # real footage without the product: only when the description proves no gun / no one talking to camera
        if not (r.get('desc') or '').strip() or re.search(r'gun|spray|mist|device|bottle|sprayer|talk|speak|says|explain|camera', text):
            return 'real' if re.search(r'gun|spray|mist|sprayer', text) else None
        return 'noprod_real'
    if src == 'ai' and shot in NOPROD_SHOTS and r.get('pool') not in ('swipes_build',):
        return 'noprod'
    return None


def load_cuts():
    try:
        return json.load(open(DATA + '/cuts.json'))
    except (FileNotFoundError, ValueError):
        return {}


def clean_window(cid, dur, ss0, cuts):
    """longest stretch of the clip with no internal cut, starting at or after ss0 -> (ss, usable_len)"""
    pts = [0.0] + [c for c in cuts.get(cid, []) if 0.05 < c < dur - 0.05] + [dur]
    best = (ss0, max(0.0, dur - ss0)) if len(pts) == 2 else (ss0, 0.0)
    for a, b in zip(pts, pts[1:]):
        a2, b2 = max(a + 0.12, ss0), b - 0.12          # stay clear of the cut frames
        if b2 - a2 > best[1]:
            best = (round(a2, 2), round(b2 - a2, 2))
    return best


def load_audit():
    try:
        return json.load(open(DATA + '/audit.json'))
    except (FileNotFoundError, ValueError):
        return {}


def candidates(lib=None, only_present=True, require_audit=True, reel=False):
    lib = lib or load_lib()
    audit = load_audit()
    cuts = load_cuts()
    out = {}
    for k, r in lib.items():
        c = classify(k, r, reel)
        if c in ('noprod', 'noprod_real') and k[:6] not in AI_OPENERS:
            a = audit.get(k[:6])
            if a is None and require_audit and audit and r.get('pool') != 'cliplib':
                continue                   # not vision-checked yet: keep it out of no-product lines
            if a and (a.get('product_visible') or a.get('talking_to_camera') or a.get('wet_fabric') or a.get('text_on_screen')):
                continue
            if a and not (r.get('desc') or '').strip():
                r = dict(r, desc=a.get('desc', ''))
        if not c or (only_present and not present(r)):
            continue
        d = float(r.get('dur') or 0)
        ss, use = clean_window(k[:6], d, DEFAULT_SS.get(k[:6], 0.0), cuts)
        if use < 1.5:
            continue
        out[k[:6]] = dict(id=k[:6], key=k, cat=c, dur=round(ss + use, 2), use=use, cut_free=not cuts.get(k[:6]), src=r.get('source_type') or r.get('pool'), shot=r.get('shot'),
                          room=r.get('room'), surface=r.get('surface'), pet=r.get('pet'), person=r.get('person'),
                          title=(r.get('title') or '')[:70], desc=(OPENER_DESC.get(k[:6]) or r.get('desc') or r.get('prompt') or '')[:160],
                          thumb=r.get('thumb'), ss=ss, ai=r.get('source_type') == 'ai' or r.get('pool') == 'kie',
                          star=bool(r.get('favorite')), btype=r.get('btype'), pool=r.get('pool'),
                          source=r.get('source') or os.path.dirname(str(r.get('path') or '')) + '/' + re.sub(r'[_-]?(\d+|clip\d+)$', '', os.path.splitext(os.path.basename(str(r.get('path') or '')))[0]))
    return out


def full_library():
    """every video clip on the server, usable or not, with the reason the auto-picker skips it (for the manual browser)"""
    lib = load_lib(); audit = load_audit(); cuts = load_cuts(); ok = candidates(lib)
    out = []
    for k, r in lib.items():
        if r.get('kind') != 'video' or not present(r):
            continue
        k6 = k[:6]
        if k6 in ok:
            out.append(dict(ok[k6], flags=[]))
            continue
        c = classify(k, r); a = audit.get(k6) or {}
        flags = []
        if a.get('product_visible') or (c == 'real'):
            flags.append('shows the gun')
        if a.get('talking_to_camera') or r.get('shot') == 'talking-head':
            flags.append('talking to camera')
        if a.get('text_on_screen'):
            flags.append('text on screen')
        if a.get('wet_fabric'):
            flags.append('wet look')
        text = ((r.get('title') or '') + ' ' + (r.get('desc') or '')).lower()
        if re.search(r'\buv\b|ultraviolet|black ?light', text):
            flags.append('UV')
        if r.get('shot') in ('finished-ad', 'junk'):
            flags.append(r.get('shot'))
        if k6 in BANNED or r.get('pool') in BANNED_POOLS:
            flags.append('banned')
        if r.get('pool') == 'cliplib':
            prods = [p.lower() for p in r.get('products') or []]
            if prods and not any('celani' in p for p in prods) and not r.get('favorite'):
                flags.append('competitor product')
            if r.get('on_screen_text') and not r.get('clean'):
                flags.append('text on screen')
            if r.get('category') == 'talking-head' and 'talking to camera' not in flags:
                flags.append('talking to camera')
        d = float(r.get('dur') or 0)
        ss, use = clean_window(k6, d, DEFAULT_SS.get(k6, 0.0), cuts)
        if use < 1.5:
            ss, use = 0.0, d
            flags.append('has cuts inside')
        if not flags:
            flags.append('not checked')
        out.append(dict(id=k6, key=k, cat=c or 'other', dur=round(d, 2), use=use, ss=ss, src=r.get('source_type') or r.get('pool'),
                        shot=r.get('shot'), room=r.get('room'), surface=r.get('surface'), pet=r.get('pet'), person=r.get('person'),
                        title=(r.get('title') or '')[:70], desc=(r.get('desc') or a.get('desc') or r.get('prompt') or '')[:160],
                        thumb=r.get('thumb'), ai=r.get('source_type') == 'ai' or r.get('pool') == 'kie', flags=flags,
                        star=bool(r.get('favorite')), btype=r.get('btype'), pool=r.get('pool')))
    return out


def is_product_line(text):
    return bool(PRODUCT_WORDS.search(text))


def est_seconds(text):
    return max(1.6, len(text.split()) / 2.6)


def allowed(cand, product_ok):
    return cand['cat'] in ('noprod', 'noprod_real') or (product_ok and cand['cat'] == 'real')


# ---------------- Gemini ----------------
def _key(name):
    try:
        return json.load(open(DATA + '/keys.json')).get(name, '')
    except FileNotFoundError:
        return ''


def gemini(prompt, model=None):
    key = _key('gemini')
    if not key:
        raise RuntimeError('no Gemini key set')
    models = [model] if model else [os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash'), 'gemini-flash-lite-latest']
    last = None
    for m in models:
        body = dict(contents=[dict(parts=[dict(text=prompt)])],
                    generationConfig=dict(responseMimeType='application/json', temperature=0.4))
        req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={key}',
                                     data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=75))
            txt = r['candidates'][0]['content']['parts'][0]['text']
            return json.loads(txt)
        except urllib.error.HTTPError as e:
            last = f'{m}: HTTP {e.code} {e.read()[:200]!r}'
            if e.code in (400, 401, 403):
                break
        except Exception as e:
            last = f'{m}: {e}'
    raise RuntimeError('Gemini failed: ' + str(last))


def _brief(c):
    bits = [c['shot'] or '', c['room'] or '', c['surface'] or '', c['pet'] or '', c['person'] or '', c['title'], c['desc']]
    return f"{c['id']} | {c['cat']} | {c['use']:.1f}s | src {abs(hash(c.get('source'))) % 10000} | " + ('STARRED | ' if c.get('star') else '') + ' / '.join(b for b in bits if b)


REEL_RULES = """- REEL FORMAT: every line may show the product. Pick real footage of the gun being used on exactly the thing each line names
  (the couch, the dog bed, the bathroom floor, the rug); close-ups of the gun for lines about how it works. Short, punchy clips,
  one per ~1.2 seconds. Avoid talking-to-camera shots unless the line is a reaction ("it's crazy").
"""


def pick(lines, angle='', avoid=(), fmt='cna', alt_from=None, alt_sizes=None):
    """lines: [text, ...] (index 0 = hook). Returns [{'clips': [[id, ss], ...], 'spares': [[id, ss], ...]}, ...]"""
    reel = fmt == 'reel'
    cands = candidates(reel=reel)
    if reel:      # gun in every shot
        cands = {k: dict(v, use=min(v['use'], 2.6)) for k, v in cands.items() if v['cat'] == 'real'}   # ~1.2s shots: never lean on one long clip
    nmain = alt_from if alt_from is not None else len(lines)
    first_prod = 0 if reel else next((i for i, t in enumerate(lines[:nmain]) if is_product_line(t)), len(lines))
    # alternative hooks (B, C) come after the body but each OPENS the ad: hook at even offset, its bridge after it
    prod_lines = [reel or i >= first_prod for i in range(nmain)]
    # 11-09: a bridge is optional, so each alt is 1 (hook only) or 2 (hook + bridge) lines
    sizes = list(alt_sizes) if alt_sizes else [2] * ((len(lines) - nmain) // 2)
    pos = {}                                   # line index -> (alt number, offset inside the alt, alt start)
    i0 = nmain
    for g, sz in enumerate(sizes):
        for o in range(sz):
            pos[i0 + o] = (g, o, i0)
        i0 += sz
    for i in range(nmain, len(lines)):
        g, o, h = pos.get(i, (0, 0, i))
        prod_lines.append(reel or any(is_product_line(lines[j]) for j in range(h, i + 1)))
    tag = {i: (f'alternative hook {"BCDEF"[pos.get(i, (0,))[0]]}, opens the ad like line 0' if pos.get(i, (0, 0))[1] == 0 else
               f'bridge after alternative hook {"BCDEF"[pos.get(i, (0,))[0]]}') for i in range(nmain, len(lines))}
    if reel:      # Benson's reel: a hard cut every ~1.2s, the gun in every shot
        want = [max(1, min(6, int(len(t.split()) / 2.9 / 1.32))) for t in lines]   # VO runs ~2.9 words/s; shots 1.32s+ (engine merges <1.2s)
    else:
        want = [max(2 if i else 2, min(3, round(est_seconds(t) / 2.0))) for i, t in enumerate(lines)]
    rows = '\n'.join(f'{i}. [{"product allowed" if prod_lines[i] else "NO product"}]{" (" + tag[i] + ")" if i in tag else ""} '
                     f'(~{est_seconds(t):.0f}s, {want[i]} clips) {t}' for i, t in enumerate(lines))
    lib_txt = '\n'.join(_brief(c) for c in cands.values() if c['id'] not in avoid)
    prompt = f"""You are the editor for Celani, a DTC brand selling the Celani Odor Gun (a handheld sprayer that turns an enzyme
odor formula into a fine mist). You pick b-roll for a vertical voiceover ad. Angle / audience: {angle or 'pet and home odor'}.

SCRIPT LINES (line 0 is the hook):
{rows}

CLIP LIBRARY (id | category | length | tags / title / description). Categories:
  real = real product footage, may show the gun. Only on lines marked "product allowed".
  noprod / noprod_real = no product in frame (problems, reactions, pets, rooms, people). Any line.
{lib_txt}

RULES
{REEL_RULES if reel else ''}- Show exactly what each line is talking about (the surface, the pet, the person, the room, the action).
- Lines marked "alternative hook" are other openings of the same ad: treat them exactly like line 0.
- Line 0 (hook) gets the most scroll-stopping, emotional problem or reaction shot that matches the hook. Clips marked
  "proven hook opener" have the best track record; prefer them when they fit.
- Never use a "real" clip on a "NO product" line. Lines that name the product or describe spraying should show a real person
  using the real gun on the matching surface.
- Clips marked STARRED are Benson's hand-picked favourites from his Clip Library: use them first wherever they fit the line.
- Never reuse a clip anywhere in the ad, and never put two clips with the same "src" number in the ad (they are pieces of the
  same video, so the cut would be invisible). Prefer variety of rooms, people and angles. Match the pet type of the angle.
- Give each line the number of clips asked for, plus 2 spare clips that would also fit that line.

Reply as JSON: {{"lines": [{{"i": 0, "clips": ["id6", ...], "spares": ["id6", "id6"]}}, ...]}}"""
    try:
        res = gemini(prompt)
        got = {int(x['i']): x for x in res.get('lines', [])}
    except Exception as e:
        print('picker: Gemini unavailable, using keyword fallback:', e, flush=True)
        got = {}
    used, out, used_src = set(avoid), [], set()
    for i, t in enumerate(lines):
        prod_ok = prod_lines[i]
        g = got.get(i, {})
        chosen, spares = [], []
        for cid in g.get('clips', []):
            c = cands.get(str(cid)[:6])
            if c and c['id'] not in used and c.get('source') not in used_src and allowed(c, prod_ok) and len(chosen) < want[i] + (0 if reel else 1):
                chosen.append(c); used.add(c['id']); used_src.add(c.get('source'))
        for cid in g.get('spares', []):
            c = cands.get(str(cid)[:6])
            if c and c['id'] not in used and c.get('source') not in used_src and allowed(c, prod_ok):
                spares.append(c); used.add(c['id']); used_src.add(c.get('source'))
        need = est_seconds(t) * 1.5
        fb = [c for c in fallback(t, cands, used, prod_ok, 120) if c.get('source') not in used_src]
        while (len(chosen) < want[i] or (not reel and sum(c['use'] for c in chosen) < need)) and fb:
            c = fb.pop(0)
            if c.get('source') in used_src: continue
            chosen.append(c); used.add(c['id']); used_src.add(c.get('source'))
        while len(spares) < 2 and fb:
            c = fb.pop(0)
            if c.get('source') in used_src: continue
            spares.append(c); used.add(c['id']); used_src.add(c.get('source'))
        out.append(dict(clips=[[c['id'], c['ss'], c['use']] for c in chosen], spares=[[c['id'], c['ss'], c['use']] for c in spares]))
    return out


def fallback(text, cands, used, prod_ok, n=12):
    words = set(re.findall(r'[a-z]+', text.lower()))
    def score(c):
        hay = ' '.join(str(c[k] or '') for k in ('shot', 'room', 'surface', 'pet', 'person', 'title', 'desc')).lower()
        s = sum(1 for w in words if len(w) > 3 and w in hay)
        if prod_ok and is_product_line(text) and c['cat'] == 'real':
            s += 3
        if c.get('star'):
            s += 2
        return s + random.random() * 0.5
    pool = [c for c in cands.values() if c['id'] not in used and allowed(c, prod_ok)]
    return sorted(pool, key=score, reverse=True)[:n]
