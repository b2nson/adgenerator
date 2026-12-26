"""Launch tab: drop finished videos or statics (or pull a Native draft's images + copy), name them to the house convention,
upload to Meta, build ad set -> creatives -> ads on the standing spec, activate, then read everything back before calling it live.
Spec: claude/AD-LAUNCHER-WORKFLOW.md and claude/AD-LAUNCHER-TAB-BRIEF-2026-11-04.md in the Celani project."""
import os, json, time, re, uuid, asyncio, hashlib, subprocess, threading, base64, shutil, urllib.request, urllib.parse, urllib.error
import datetime as _dt
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
LDIR = DATA + '/launch'
os.makedirs(LDIR, exist_ok=True)
GRAPH = 'https://graph.facebook.com/v23.0'
ACCT = '2857193217946754'
_LOCK = threading.Lock()


def init(need, keys, save_keys, gemini_video=None):
    _ctx['gemini_video'] = gemini_video
    _ctx['need'] = need
    _ctx['keys'] = keys
    _ctx['save_keys'] = save_keys
    resume()


def _need(req):
    _ctx['need'](req)


def _token():
    return (_ctx['keys']() or {}).get('meta_token')


# ---------------- presets ----------------
TARGETING = {"age_min": 18, "age_max": 65, "geo_locations": {"countries": ["US"], "location_types": ["home", "recent"]},
             "targeting_automation": {"advantage_audience": 1}}
# 11-15 spec: every enhancement OPT_OUT except inline_comment. image_background_gen (rejected, subcode 3858293) and standard_enhancements
# (retired) are left out; self_ai_disclosure is never sent.
DOF_KEYS = ('image_touchups', 'text_optimizations', 'inline_comment', 'image_templates', 'image_uncrop', 'product_extensions', 'site_extensions',
            'music_generation', 'description_automation', 'creative_stickers', 'video_auto_crop', 'add_text_overlay', 'text_translation',
            'media_type_automation', 'product_metadata_automation', 'profile_card', 'image_animation', 'translate_voiceover',
            'reveal_details_over_time', 'show_destination_blurbs', 'show_summary', 'pac_relaxation')
DOF = {"creative_features_spec": {k: {"enroll_status": "OPT_IN" if k == 'inline_comment' else "OPT_OUT"} for k in DOF_KEYS}}
ZOMBIE = '120249379214720625'
BRANDS = {
    'celani': dict(label='Celani Odor Gun', campaign='120248533279970625', campaign_name='Celani Odor Gun NA', zombie=ZOMBIE,
                   pixel='2224066238453910', domain='celani.us', headline='Get 3 FREE Gifts!', min_spend=300,
                   attribution=[{"event_type": "CLICK_THROUGH", "window_days": 7}, {"event_type": "VIEW_THROUGH", "window_days": 1}],
                   destinations={'PDP': dict(url='https://celani.us/products/celani-odor-gun', label='Product page'),
                                 'LP1': dict(url='https://celani.us/pages/lp1', label='Listicle 1'),
                                 'PeeLst': dict(url='https://celani.us/pages/lp1-pee', label='Cat pee listicle'),
                                 'DogLst': dict(url='https://celani.us/pages/lp1-dog', label='Dog smell listicle')}),
}
KINDS = {'B': 'creative team concept', 'U': 'creator UGC', 'R': 'rips', 'S': 'statics', 'N': 'natives', 'E': 'editor made'}
TYPES = {'IDEA': 'net new concept', 'ITER': 'variation of one of ours', 'IMIT': "seeded by someone else's ad"}
SOURCES = ['AI', 'TRYBE', 'SHAYAN', 'BRITTNEY', 'RIP', 'INHOUSE', 'ERIN']          # Erin's contract ended Nov 2026: last
VIDEO_EXT = ('.mp4', '.mov', '.m4v', '.webm')
IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp')

# identity: kept in /data so pages can change without a deploy (spec P0-1)
PAGES_F = DATA + '/launch_pages.json'
PAGES_DEFAULT = dict(
    brand=dict(id='1170805366109990', label='Celani', ig='17841427409811938', ig_label='@heycelani'),
    personas=[dict(id=i, label=l) for i, l in (
        ('1160208350511295', 'Anna Hawthorne'), ('1253629784496127', 'Pet Parent Hacks'), ('1208552009006583', 'Anna The Dog Mom'),
        ('1228933343637007', 'Darryl Jones'), ('1212967571902669', 'Darryl The Dog Dad'), ('1188896250964127', 'Adam Collins'),
        ('1104662859404205', 'James Stott'), ('1203842812803751', 'James The Dog Lover'), ('1034593609748706', 'Dr. Lauren Hayes'),
        ('1242469702275456', 'Sarah Cooper'))])


def pages():
    try:
        return json.load(open(PAGES_F))
    except Exception:
        return PAGES_DEFAULT


def identity(ad_type, page_id=None):
    """natives: a persona page and never Instagram; static/video: the Celani page with @heycelani"""
    P = pages()
    if ad_type == 'native':
        p = next((x for x in P['personas'] if x['id'] == page_id), P['personas'][0])
        return dict(id=p['id'], label=p['label'], ig=None, words=f"{p['label']} · no Instagram")
    b = P['brand']
    return dict(id=b['id'], label=b['label'], ig=b['ig'], words=f"{b['label']} · Instagram {b.get('ig_label') or ''}".strip())


# ---------------- small stores ----------------
ASSETS_F = DATA + '/launch_assets.json'          # every asset ever launched: md5 / audio hash -> ad
NAMES_F = DATA + '/launch_names.json'            # used ad set names + reservations
DIS_F = DATA + '/launch_disapprovals.json'
STATE_F = DATA + '/launch_state.json'            # last seen campaign budget etc.
_SL = threading.Lock()


def _jload(p, d):
    try:
        return json.load(open(p))
    except Exception:
        return d


def _jsave(p, d):
    json.dump(d, open(p + '.tmp', 'w'), indent=1)
    os.replace(p + '.tmp', p)


# ---------------- Graph ----------------
class MetaError(RuntimeError):
    def __init__(self, msg, code=None, transient=False):
        super().__init__(msg)
        self.code, self.transient = code, transient


def graph(method, path, params=None, timeout=120):
    tok = _token()
    if not tok:
        raise MetaError('No Meta token yet. Paste a System User token in the Meta box at the top of this page.')
    p = {k: (json.dumps(v) if isinstance(v, (dict, list)) else str(v)) for k, v in (params or {}).items() if v is not None}
    p['access_token'] = tok
    url = path if path.startswith('http') else f'{GRAPH}/{path.lstrip("/")}'
    if method == 'GET':
        req = urllib.request.Request(url + '?' + urllib.parse.urlencode(p))
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(p).encode(), method=method)
    try:
        for attempt in range(4):
            try:
                return json.load(urllib.request.urlopen(req, timeout=timeout))
            except urllib.error.HTTPError:
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as ne:
                # 11-16: a dropped connection stopped a 13-set launch. GETs always retry; POSTs only when the request never reached
                # Meta (handshake / connect / DNS), so a retry can never create an ad set or ad twice.
                txt = str(getattr(ne, 'reason', ne)).lower()
                never_sent = any(w in txt for w in ('handshake', 'connection refused', 'name or service', 'temporary failure',
                                                    'network is unreachable'))
                if attempt == 3 or not (method == 'GET' or never_sent):
                    raise
                time.sleep(3 * (attempt + 1))
    except urllib.error.HTTPError as e:
        try:
            err = json.load(e).get('error', {})
        except Exception:
            err = {}
        msg = err.get('error_user_msg') or err.get('message') or f'HTTP {e.code}'
        raise MetaError(f"Meta: {msg}" + (f" ({err.get('error_user_title')})" if err.get('error_user_title') else ''), err.get('code'),
                        bool(err.get('is_transient')) or err.get('code') in (1, 2, 4, 17, 341) or 'INTERNAL' in str(msg).upper())


def graph_all(path, params):
    out, r = [], graph('GET', path, params)
    while True:
        out += r.get('data', [])
        nxt = (r.get('paging') or {}).get('next')
        if not nxt or len(out) > 2000:
            return out
        r = json.load(urllib.request.urlopen(nxt, timeout=60))


# ---------------- jobs ----------------
def _jd(jid):
    return f'{LDIR}/{os.path.basename(jid)}'


def load(jid):
    try:
        return json.load(open(_jd(jid) + '/job.json'))
    except FileNotFoundError:
        raise HTTPException(404, 'no such launch')


def save(j):
    os.makedirs(_jd(j['id']), exist_ok=True)
    p = _jd(j['id']) + '/job.json'
    json.dump(j, open(p + '.tmp', 'w'), indent=1)
    os.replace(p + '.tmp', p)


def update(jid, fn):
    with _LOCK:
        j = load(jid)
        fn(j)
        save(j)
        return j


def log(jid, m):
    print(f'[launch {jid}] {m}', flush=True)
    update(jid, lambda j: j['log'].append(dict(t=time.strftime('%H:%M:%S'), m=m)))


def _clean(j):
    j = dict(j)
    j.pop('tok', None)
    return j


# ---------------- inspect ----------------
def _probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height:format=duration', '-of', 'json', path],
                       capture_output=True, text=True, timeout=120)
    try:
        d = json.loads(r.stdout or '{}')
    except Exception:
        d = {}
    v = next((s for s in d.get('streams', []) if s.get('codec_type') == 'video'), {})
    has_a = any(s.get('codec_type') == 'audio' for s in d.get('streams', []))
    return v.get('width'), v.get('height'), float((d.get('format') or {}).get('duration') or 0), has_a


def _md5(path):
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _audio_hash(path):
    """decoded audio survives re-encoding: two exports of one edit share it even when their bytes differ"""
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True, timeout=300)
    return hashlib.md5(p.stdout).hexdigest() if p.stdout else None


def inspect_file(jid, name):
    path = _jd(jid) + '/files/' + name
    kind = 'video' if name.lower().endswith(VIDEO_EXT) else 'image'
    w, h, du, has_a = _probe(path)
    f = dict(name=name, kind=kind, bytes=os.path.getsize(path), w=w, h=h, dur=round(du, 2) if kind == 'video' else None,
             md5=_md5(path), audio=_audio_hash(path) if kind == 'video' and has_a else None, include=True, notes=[], dupe=False)
    return f


def live_hits(f):
    """the same file (bytes) or the same film (decoded audio) already launched before"""
    A = _jload(ASSETS_F, {})
    for key in (f.get('md5'), f.get('audio')):
        if key and key in A:
            return A[key]
    return None


def flag(files):
    """duplicates inside the batch and against everything launched before arrive unticked; small or odd files are noted"""
    seen_md5, seen_audio = {}, {}
    for f in files:
        f['notes'], f['dupe'], f['live'] = [], False, None
        hit = live_hits(f)
        if hit:
            f['live'] = hit
            f['dupe'] = True
            f['notes'].append(f"identical to {hit.get('ad_name')}, launched {hit.get('date')} in {hit.get('adset')}")
        if f['md5'] in seen_md5:
            f['notes'].append('identical file to ' + seen_md5[f['md5']]); f['dupe'] = True
        elif f.get('audio') and f['audio'] in seen_audio:
            f['notes'].append('same audio as ' + seen_audio[f['audio']] + ', likely a re-export'); f['dupe'] = True
        seen_md5.setdefault(f['md5'], f['name'])
        if f.get('audio'):
            seen_audio.setdefault(f['audio'], f['name'])
        w, h = f.get('w') or 0, f.get('h') or 0
        if f['kind'] == 'video':
            if w and h and min(w, h) < 720:
                f['notes'].append(f'low resolution {w}x{h}')
            if w and h and abs(w / h - 9 / 16) > .02:
                f['notes'].append(f'not 9:16 ({w}x{h})')
        elif w and min(w, h) < 600:
            f['notes'].append(f'small image {w}x{h}')
        if f['dupe'] and not f.get('user_set'):
            f['include'] = False
    return files


# ---------------- lint (P1-3: amber, never blocking; exact strings only) ----------------
EMOJI = re.compile('[\U0001F300-\U0001FAFF☀-➿⬀-⯿\U0001F000-\U0001F2FF]')
GUARANTEE = '30 Day Money Back Guarantee (full terms in our return policy)'
BANNED = [('pet-safe', '"pet-safe" is banned. Use "safe to use around pets and kids".'),
          ('pet safe', '"pet safe" is banned. Use "safe to use around pets and kids".'),
          ('non-toxic', '"non-toxic" is banned.'), ('nontoxic', '"nontoxic" is banned.'),
          ('100% safe', '"100% safe" is banned.'), ('fragrance-free', '"fragrance-free" is banned.')]
URGENCY = re.compile(r'\b(only \d+ left|selling out|almost gone|ends tonight|last chance|hurry|limited time|today only|while supplies last)\b', re.I)


def lint(body, headline='', native=False):
    t = body or ''
    out = []
    both = t + '\n' + (headline or '')
    low = both.lower()
    if not t.strip():
        return [dict(level='bad', msg='No primary text.')]
    if re.search('[—–]', both):
        out.append(dict(level='warn', msg='Contains an em or en dash. House rule is none.'))
    for w, m in BANNED:
        if w in low:
            out.append(dict(level='warn', msg=m))
    if re.search(r'\bnatural\b', low):
        out.append(dict(level='warn', msg='"natural" is banned.'))
    for w, lab in (('uv', 'UV'), ('ultraviolet', 'ultraviolet'), ('disinfect', 'disinfect'), ('sanitiz', 'sanitize'), ('steriliz', 'sterilize'),
                   ('kills bacteria', 'kills bacteria'), ('kills germs', 'kills germs'), ('antibacterial', 'antibacterial')):
        if re.search(r'\b' + w, low):
            out.append(dict(level='warn', msg=f'"{lab}" reads as a UV or disinfection claim. Not allowed.'))
    if re.search(r'(blue light|light)[^.\n]{0,60}(break|destroy|eliminat|kill|clean|neutrali)', low):
        out.append(dict(level='warn', msg='The blue light is a spot finder only. This reads as if the light does the odor work.'))
    if 'guarantee' in low and GUARANTEE.lower() not in low:
        out.append(dict(level='warn', msg=f'Guarantee should read exactly: {GUARANTEE}'))
    if URGENCY.search(both):
        out.append(dict(level='warn', msg=f'Possible fake urgency: "{URGENCY.search(both).group(0)}".'))
    if re.search(r'\b\d{1,3}(,\d{3})+\+? (happy )?(customers|reviews|pet owners)\b|\b\d+ ?stars?\b', low):
        out.append(dict(level='warn', msg='Customer or review count: only use one you can prove.'))
    words = len(t.split())
    if words <= 250 and not native:
        emo = [l for l in t.split('\n') if l.strip() and EMOJI.match(l.strip())]
        if len(emo) != 4:
            out.append(dict(level='warn', msg=f'{len(emo)} emoji benefit lines, the formula wants exactly 4.'))
        blocks = [b for b in re.split(r'\n\s*\n', t.strip()) if b.strip()]
        if blocks and len(blocks[0].split()) > 12:
            out.append(dict(level='warn', msg=f'Hook is {len(blocks[0].split())} words, the formula caps it at 12.'))
    if re.search(r'f\*+ck|\bfuck|\bshit\b|\bdamn\b', low):
        out.append(dict(level='warn', msg='Profanity (even starred) can draw a Meta review flag.'))
    if not out:
        out.append(dict(level='ok', msg='Clean against the house rules.'))
    return out


# ---------------- names + batch numbers ----------------
def pascal(t):
    return ''.join(w[:1].upper() + w[1:] for w in re.findall(r'[A-Za-z0-9]+', t or ''))[:40] or 'Concept'


DEST_WORD = {'PRE': 'Presell'}


def _new_batch_needed(g):
    """11-17: an ITER/IMIT launched off a concept that is not itself that type becomes its own batch (next C###)."""
    if g.get('type') not in ('ITER', 'IMIT') or not g.get('concept_id'):
        return False
    try:
        import roadmap
        r = next((x for x in roadmap._load()['rows'] if x.get('id') == g['concept_id']), None)
        return bool(r) and roadmap.TYPE_LABEL[g['type']] != (r.get('type') or '')
    except Exception:
        return False


def concept_code(cid):
    """roadmap concept id -> its C### code (11-17 concept-first names)"""
    if not cid:
        return ''
    try:
        import roadmap
        for r in roadmap._load()['rows']:
            if r.get('id') == cid and re.match(r'^C\d{3}$', r.get('batch') or ''):
                return r['batch']
    except Exception:
        pass
    return ''


def _fmt(g, f):
    return 'NATIVE' if g['ad_type'] == 'native' else 'VID' if f['kind'] == 'video' else 'IMG'


def concept_adset_name(g, files):
    """C002 | Your Air Purifier Can't Reach The Couch | NATIVE | IDEA | AI | 1117"""
    fmts = '+'.join(sorted({_fmt(g, f) for f in files}))
    day = (_dt.datetime.utcnow() - _dt.timedelta(hours=8)).strftime('%m%d')
    concept = ' '.join(g['concept'].replace('|', '/').split())
    return ' | '.join([g['code'], concept, fmts, g['type'], g['source'], day])


def ad_names(g, files, dests, adset):
    out = []
    m = re.match(r'^(C\d{3}) \|', adset or '')
    code = g.get('code') or (m.group(1) if m else '')
    for i, f in enumerate(files, 1):
        fmt = _fmt(g, f)
        for d in dests:
            if code:
                out.append((f, d, ' | '.join([code, fmt, g['type'], g['source'], DEST_WORD.get(d['code'], d['code']), f'V{i}'])))
            else:
                out.append((f, d, f"{adset}_{d['code']}_{fmt}_{g['type']}_{g['source']}_V{i}"))
    return out


def _taken(br, kind):
    """every number already used for this kind: main campaign + Zombie + the local record of names (+ live reservations)"""
    nums = set()
    for camp in (br['campaign'], br.get('zombie')):
        if not camp:
            continue
        for a in graph_all(f'{camp}/adsets', dict(fields='name', limit=200)):
            m = re.match(rf'^{re.escape(kind)}(\d+)_', a['name'])
            if m:
                nums.add(int(m.group(1)))
            if kind == 'R':
                m = re.search(r'Rips\s*#\s*(\d+)', a['name'], re.I)
                if m:
                    nums.add(int(m.group(1)))
    N = _jload(NAMES_F, dict(used=[], reserved={}))
    for n in N['used']:
        m = re.match(rf'^{re.escape(kind)}(\d+)_', n)
        if m:
            nums.add(int(m.group(1)))
    now = time.time()
    for n, r in N['reserved'].items():
        m = re.match(rf'^{re.escape(kind)}(\d+)$', n)
        if m and now - r['t'] < 7200:
            nums.add(int(m.group(1)))
    return nums


def reserve(jid, br, groups):
    """reserve batch numbers when the preview is made, so two launches started minutes apart cannot collide"""
    with _SL:
        N = _jload(NAMES_F, dict(used=[], reserved={}))
        mine = {n: r for n, r in N['reserved'].items() if r['jid'] == jid}
        for n in mine:
            N['reserved'].pop(n, None)
        _jsave(NAMES_F, N)
        out = {}
        for g in groups:
            kind = g['batch_kind']
            prev = next((n for n, r in mine.items() if r.get('gid') == g['gid'] and n.startswith(kind)), None)
            live = {n for n, r in N['reserved'].items() if time.time() - r['t'] < 7200}
            taken = _taken(br, kind) | {int(re.sub(r'\D', '', n)) for n in live if n.startswith(kind) and re.sub(r'\D', '', n)}
            if prev and int(re.sub(r'\D', '', prev)) not in taken:
                no = int(re.sub(r'\D', '', prev))
            else:
                no = max(taken | {0}) + 1
            N['reserved'][f'{kind}{no:02d}'] = dict(jid=jid, gid=g['gid'], t=time.time())
            out[g['gid']] = no
        _jsave(NAMES_F, N)
        return out


def _mark_used(name, jid):
    with _SL:
        N = _jload(NAMES_F, dict(used=[], reserved={}))
        if name not in N['used']:
            N['used'].append(name)
        N['reserved'] = {n: r for n, r in N['reserved'].items() if not (r['jid'] == jid and name.startswith(n))}
        _jsave(NAMES_F, N)


def _record_assets(jid, s, files):
    with _SL:
        A = _jload(ASSETS_F, {})
        for p in s['plan']:
            f = next((x for x in files if x['name'] == p['file']), None)
            if not f or not p.get('ad_id'):
                continue
            rec = dict(ad_name=p['ad_name'], ad_id=p['ad_id'], adset=s['adset_name'], date=time.strftime('%Y-%m-%d'), jid=jid)
            for key in (f.get('md5'), f.get('audio')):
                if key and key not in A:
                    A[key] = rec
        _jsave(ASSETS_F, A)


def campaign_budget(br):
    c = graph('GET', br['campaign'], dict(fields='daily_budget,name,effective_status'))
    return (int(c['daily_budget']) / 100 if c.get('daily_budget') else None), c.get('name'), c.get('effective_status')


def _retry(fn, what, jid, tries=3):
    for a in range(tries):
        try:
            return fn()
        except MetaError as e:
            if not e.transient or a == tries - 1:
                raise
            log(jid, f'{what}: Meta said "{e}", retrying')
            time.sleep(4 * (a + 1))


def _upload_video(jid, f, title, base):
    j = load(jid)
    url = f"{base}/pub/l/{j['tok']}/{jid}/{urllib.parse.quote(f['name'])}"
    r = _retry(lambda: graph('POST', f'act_{ACCT}/advideos', dict(file_url=url, name=title, title=title), timeout=300), 'video upload', jid)
    vid = r['id']
    t0 = time.time()
    while time.time() - t0 < 1200:                      # wait for encode AND a real thumbnail, not the grey placeholder
        time.sleep(8)
        v = graph('GET', vid, dict(fields='status,picture,length'))
        st = (v.get('status') or {}).get('video_status')
        pic = v.get('picture') or ''
        if st == 'error':
            raise MetaError(f'Meta could not process {f["name"]}: {v.get("status")}')
        if st == 'ready' and pic and 'rsrc.php' not in pic and 'static.xx.fbcdn' not in pic:
            # ask for the full-size thumbnail list and take the preferred one
            try:
                th = graph('GET', f'{vid}/thumbnails', dict(fields='uri,is_preferred')).get('data', [])
                pref = next((x['uri'] for x in th if x.get('is_preferred')), None) or (th[0]['uri'] if th else pic)
            except MetaError:
                pref = pic
            return vid, pref, v.get('length')
    raise MetaError(f'{f["name"]}: Meta did not finish encoding in 20 minutes')


def _upload_image(jid, f):
    p = _jd(jid) + '/files/' + f['name']
    r = _retry(lambda: graph('POST', f'act_{ACCT}/adimages', dict(bytes=base64.b64encode(open(p, 'rb').read()).decode(), name=f['name']),
                             timeout=300), 'image upload', jid)
    img = next(iter((r.get('images') or {}).values()))
    return img['hash']


@router.post('/api/launch/token')
async def r_token(req: Request):
    """store the Meta System User token with the other keys; it is never sent back"""
    _need(req)
    b = await req.json()
    t = (b.get('token') or '').strip()
    if not t:
        raise HTTPException(400, 'paste the token')
    try:
        me = json.load(urllib.request.urlopen(f'{GRAPH}/me?fields=id,name&access_token={urllib.parse.quote(t)}', timeout=30))
        acct = json.load(urllib.request.urlopen(f'{GRAPH}/act_{ACCT}?fields=name,account_status&access_token={urllib.parse.quote(t)}', timeout=30))
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get('error', {}).get('message')
        except Exception:
            msg = f'HTTP {e.code}'
        raise HTTPException(400, f'Meta rejected that token: {msg}')
    k = _ctx['keys'](); k['meta_token'] = t; _ctx['save_keys'](k)
    return dict(ok=True, user=me.get('name'), account=acct.get('name'))


@router.get('/api/launch/copy-from')
def r_copy_from(req: Request, adset_id: str):
    """body, headline, CTA and link off the first ad in a live ad set, verbatim"""
    _need(req)
    ads = graph('GET', f'{adset_id}/ads', dict(fields='name,creative{body,title,call_to_action_type,object_story_spec,asset_feed_spec,link_url}',
                                               limit=5)).get('data', [])
    for a in ads:
        c = a.get('creative') or {}
        oss = c.get('object_story_spec') or {}
        vd, ld = oss.get('video_data') or {}, oss.get('link_data') or {}
        afs = c.get('asset_feed_spec') or {}
        body = vd.get('message') or ld.get('message') or c.get('body') or ((afs.get('bodies') or [{}])[0].get('text'))
        title = vd.get('title') or ld.get('name') or c.get('title') or ((afs.get('titles') or [{}])[0].get('text'))
        cta = ((vd.get('call_to_action') or ld.get('call_to_action') or {}).get('type')) or c.get('call_to_action_type')
        link = ((vd.get('call_to_action') or {}).get('value') or {}).get('link') or ld.get('link') or c.get('link_url')
        desc = vd.get('link_description') or ld.get('description')
        if body:
            return dict(body=body, title=title, cta=cta, link=link, description=desc, from_ad=a.get('name'))
    raise HTTPException(404, 'no ad with readable copy in that ad set')


@router.get('/api/launch/natives')
def r_natives(req: Request):
    """Native tab drafts that have finished images, for the 'pull from a Native draft' picker"""
    _need(req)
    import native
    out = []
    for sid in sorted(os.listdir(native.NDIR), reverse=True)[:40]:
        try:
            d = native.load(sid)
        except Exception:
            continue
        imgs = [dict(k=k, file=v['file'], archetype=v.get('archetype'), aspect=v.get('aspect')) for k, v in (d.get('images') or {}).items()
                if v.get('state') == 'done' and v.get('file')]
        if d.get('ad') and imgs:
            out.append(dict(id=sid, title=d['ad'].get('title') or sid, words=d['ad'].get('words'), images=imgs,
                            headlines=d['ad'].get('headlines') or [], descriptions=d['ad'].get('descriptions') or []))
    return out


@router.get('/api/launch/{jid}/file/{name}')
def r_file(req: Request, jid: str, name: str):
    _need(req)
    p = _jd(jid) + '/files/' + os.path.basename(name)
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


@router.get('/pub/l/{tok}/{jid}/{name}')
def r_pub(tok: str, jid: str, name: str):
    """Meta fetches videos from here; open only while that launch is uploading"""
    j = load(jid)
    if tok != j.get('tok') or not j.get('pub_open'):
        raise HTTPException(404)
    p = _jd(jid) + '/files/' + os.path.basename(name)
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p)


# ---------------- routes: setup ----------------
@router.get('/api/launch/config')
def r_config(req: Request):
    _need(req)
    br = BRANDS['celani']
    return dict(brands={'celani': {k: v for k, v in br.items() if k != 'attribution'}}, pages=pages(),
                batch_kinds=KINDS, types=TYPES, sources=SOURCES, has_token=bool(_token()), account=ACCT)


@router.post('/api/launch/pages')
async def r_pages(req: Request):
    """edit the persona page list without a deploy: {personas: [{id, label}], brand?: {...}}"""
    _need(req)
    b = await req.json()
    P = pages()
    if isinstance(b.get('personas'), list):
        P['personas'] = [dict(id=str(x['id']), label=str(x['label'])) for x in b['personas'] if x.get('id') and x.get('label')]
    _jsave(PAGES_F, P)
    return P


@router.get('/api/launch/budget')
def r_budget(req: Request):
    """the campaign budget, read live from Meta every time (never a stored copy)"""
    _need(req)
    br = BRANDS['celani']
    if not _token():
        return dict(budget=None, error='Meta not connected')
    try:
        b, name, st = campaign_budget(br)
        return dict(budget=b, name=name, status=st)
    except MetaError as e:
        return dict(budget=None, error=str(e))


@router.post('/api/launch/lint')
async def r_lint(req: Request):
    _need(req)
    b = await req.json()
    return dict(issues=lint(b.get('body'), b.get('headline')))


# ---------------- routes: files ----------------
@router.post('/api/launch/new')
def r_new(req: Request):
    _need(req)
    jid = time.strftime('%m%d-%H%M-') + uuid.uuid4().hex[:4]
    os.makedirs(_jd(jid) + '/files', exist_ok=True)
    j = dict(id=jid, created=time.time(), tok=uuid.uuid4().hex, state='new', files=[], log=[], sets=[])
    save(j)
    return _clean(j)


@router.put('/api/launch/{jid}/file')
async def r_put_file(req: Request, jid: str, name: str, group: str = ''):
    """one raw file per request (no multipart), so big exports stream to the volume. group = the subfolder it came from"""
    _need(req)
    load(jid)
    base = re.sub(r'[^A-Za-z0-9._() -]', '_', os.path.basename(name))[:120]
    if not base.lower().endswith(VIDEO_EXT + IMAGE_EXT):
        raise HTTPException(400, f'{name}: only videos (mp4, mov, m4v, webm) and images (jpg, png, webp)')
    gkey = re.sub(r'[^A-Za-z0-9]', '', group)[:24]
    safe = (gkey + '__' if gkey else '') + base
    p = _jd(jid) + '/files/' + safe
    with open(p, 'wb') as f:
        async for chunk in req.stream():
            f.write(chunk)
    rec = inspect_file(jid, safe)
    rec.update(display=base, group=group[:80])
    def fn(j):
        j['files'] = [x for x in j['files'] if x['name'] != safe] + [rec]
        flag(j['files'])
        j['state'] = 'inspected'
    return _clean(update(jid, fn))


@router.post('/api/launch/{jid}/include')
async def r_include(req: Request, jid: str):
    """tick or untick a file; ticking a duplicate of a live ad is the 'Launch anyway' override and is recorded"""
    _need(req)
    b = await req.json()
    def fn(j):
        for f in j['files']:
            if f['name'] == b.get('name'):
                f['include'] = bool(b.get('include')); f['user_set'] = True
                if f['include'] and f.get('dupe'):
                    j.setdefault('overrides', []).append(dict(t=time.time(), what='duplicate launched anyway', file=f['name'],
                                                              note='; '.join(f.get('notes') or [])))
    return _clean(update(jid, fn))


@router.post('/api/launch/{jid}/remove')
async def r_remove(req: Request, jid: str):
    _need(req)
    b = await req.json()
    def fn(j):
        j['files'] = [f for f in j['files'] if f['name'] != b.get('name')]
        try:
            os.remove(_jd(jid) + '/files/' + os.path.basename(b.get('name') or ''))
        except OSError:
            pass
        flag(j['files'])
    return _clean(update(jid, fn))


@router.post('/api/launch/{jid}/from_native')
async def r_from_native(req: Request, jid: str):
    """copy the chosen Native images into this launch and hand back the draft's copy"""
    _need(req)
    import native
    b = await req.json()
    d = native.load(b['sid'])
    picked = [k for k in b.get('images') or [] if (d['images'].get(k) or {}).get('file')]
    if not picked:
        raise HTTPException(400, 'pick at least one image')
    group = str(b.get('group') or '')[:80]
    gkey = re.sub(r'[^A-Za-z0-9]', '', group)[:24]
    recs = []
    for k in picked:
        src = f"{native.NDIR}/{os.path.basename(b['sid'])}/{d['images'][k]['file']}"
        ext = os.path.splitext(src)[1] or '.png'
        name = (gkey + '__' if gkey else '') + f"native_{b['sid']}_{k}{ext}"
        shutil.copy(src, _jd(jid) + '/files/' + name)
        r = inspect_file(jid, name)
        r.update(archetype=d['images'][k].get('archetype'), display=f"native_{k}{ext}", group=group)
        recs.append(r)
    def fn(j):
        have = {x['name'] for x in recs}
        j['files'] = [x for x in j['files'] if x['name'] not in have] + recs
        flag(j['files'])
        j['state'] = 'inspected'
    j = update(jid, fn)
    ad = d.get('ad') or {}
    return dict(job=_clean(j), body=ad.get('copy') or '', headlines=ad.get('headlines') or [], descriptions=ad.get('descriptions') or [])


@router.get('/api/launch/last')
def r_last(req: Request, concept: str = '', concept_id: str = ''):
    """what this concept used on its last launch (source, destination, CTAs, page): the folder drop pre-fills from it"""
    _need(req)
    key = pascal(concept).lower()
    for jid in sorted(os.listdir(LDIR), reverse=True):
        try:
            j = load(jid)
        except Exception:
            continue
        for g in (j.get('request') or {}).get('groups') or []:
            if (concept_id and g.get('concept_id') == concept_id) or (key and pascal(g.get('concept')).lower() == key):
                r = j['request']
                return dict(found=True, source=g.get('source'), type=g.get('type'), dest_mode=g.get('dest_mode') or r.get('dest_mode'),
                            pre_url=g.get('pre_url') or r.get('pre_url'), pdp_cta=r.get('pdp_cta'), pre_cta=r.get('pre_cta'), page_id=g.get('page_id'))
    return dict(found=False)


# ---------------- build the request: shared settings + one entry per ad set ----------------
def _groups(b, j, br):
    """normalize the request: b.groups = [{gid, name, ad_type, concept, concept_id, batch_kind, type, source, files, body?, headline?, page_id?, dest_mode?, pre_url?}]"""
    have = {f['name']: f for f in j['files']}
    out = []
    for i, g in enumerate(b.get('groups') or []):
        at = g.get('ad_type') or b.get('ad_type')
        if at not in ('native', 'static', 'video'):
            raise HTTPException(400, f'ad set {i + 1}: pick what kind of ad it is')
        files = [n for n in g.get('files') or [] if n in have and have[n].get('include')]
        if not files:
            continue
        gg = dict(gid=str(g.get('gid') or i), name=str(g.get('name') or ''), ad_type=at, concept=str(g.get('concept') or '').strip(),
                  concept_id=g.get('concept_id') or '', batch_kind=g.get('batch_kind') or {'native': 'N', 'static': 'S', 'video': 'B'}[at],
                  type=g.get('type') or 'IDEA', type_assumed=bool(g.get('type_assumed')), source=g.get('source') or 'AI', files=files,
                  body=g.get('body') if g.get('body') is not None and g.get('body') != '' else b.get('body') or '',
                  headline=g.get('headline') or b.get('headline') or '', description=g.get('description') or b.get('description') or '',
                  page_id=g.get('page_id') or b.get('page_id'), dest_mode=g.get('dest_mode') or b.get('dest_mode') or 'pdp',
                  pre_url=(g.get('pre_url') or b.get('pre_url') or '').strip(), pre_code=g.get('pre_code') or b.get('pre_code') or 'PRE')
        if gg['batch_kind'] not in KINDS or gg['type'] not in TYPES or gg['source'] not in SOURCES:
            raise HTTPException(400, f'ad set {i + 1}: fill in the batch fields')
        if not re.sub(r'[^A-Za-z0-9]', '', gg['concept']):
            raise HTTPException(400, f'ad set {i + 1}: pick or name the concept')
        pdp = dict(code='PDP', url=b.get('pdp_url') or br['destinations']['PDP']['url'], cta=b.get('pdp_cta') or 'SHOP_NOW')
        pre = dict(code=gg['pre_code'], url=gg['pre_url'], cta=b.get('pre_cta') or 'LEARN_MORE')
        if gg['dest_mode'] in ('pre', 'both') and not re.match(r'^https://', gg['pre_url']):
            raise HTTPException(400, f'ad set {i + 1}: paste the prelander link (https://...)')
        gg['dests'] = [pdp] if gg['dest_mode'] == 'pdp' else [pre] if gg['dest_mode'] == 'pre' else [pre, pdp]
        gg['identity'] = identity(at, gg['page_id'])
        out.append(gg)
    if not out:
        raise HTTPException(400, 'tick at least one file')
    return out


def _url_ok(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0 (CelaniStudio link check)'}), timeout=20)
        return r.status, r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, u
    except Exception as e:
        return 0, str(e)[:120]


def preflight(jid, b):
    """every check the spec asks for, red blocks until overridden, amber is read and passed. Reserves batch numbers."""
    br = BRANDS['celani']
    j = load(jid)
    checks = []
    def add(level, key, msg):
        checks.append(dict(level=level, key=key, msg=msg))
    meta = bool(_token())
    if not meta:
        add('red', 'token', 'Meta is not connected. Paste the System User token at the top of the page. (Batch numbers, budget and pixel are checked once it is.)')
    else:
        try:
            graph('GET', f'act_{ACCT}', dict(fields='name,account_status'))
        except MetaError as e:
            meta = False
            add('red', 'token', f'The Meta token does not work: {e}')
    groups = _groups(b, j, br)
    nos = reserve(jid, br, groups) if meta else {g['gid']: 0 for g in groups}
    budget = None
    if meta:
        try:
            budget, cname, cst = campaign_budget(br)
        except MetaError as e:
            add('amber', 'budget', f'Could not read the campaign budget: {e}')
    sets, total = [], 0
    files = {f['name']: f for f in j['files']}
    for g in groups:
        fl = [files[n] for n in g['files']]
        g['code'] = concept_code(g.get('concept_id'))
        if g['code'] and _new_batch_needed(g):
            g['code'] = 'C###'                          # gets the next C### at launch (its own iteration batch)
        if g['code']:
            adset = concept_adset_name(g, fl)
        else:
            adset = f"{g['batch_kind']}{nos[g['gid']]:02d}_{pascal(g['concept'])}" if nos[g['gid']] else f"{g['batch_kind']}##_{pascal(g['concept'])}"
        trip = ad_names(g, fl, g['dests'], adset)
        total += len(trip)
        sets.append(dict(gid=g['gid'], adset=adset, identity=g['identity']['words'], ad_type=g['ad_type'], dest_mode=g['dest_mode'],
                         type=g['type'], type_assumed=g['type_assumed'], source=g['source'],
                         ads=[dict(name=n, file=f.get('display') or f['name'], dest=d['code'], url=d['url'], cta=d['cta']) for f, d, n in trip]))
        lbl = f"{adset}: "
        for f in fl:
            if f.get('live'):
                add('red', 'dupe:' + f['name'], f"{lbl}{f.get('display') or f['name']} is identical to {f['live'].get('ad_name')}, launched "
                                                 f"{f['live'].get('date')} in {f['live'].get('adset')}. Launching it again puts two identical ads in the same campaign.")
            elif f.get('dupe'):
                add('red', 'dupe:' + f['name'], f"{lbl}{f.get('display') or f['name']}: {'; '.join(f['notes'])}.")
        if g['ad_type'] == 'native':
            if g['page_id'] == pages()['brand']['id']:
                add('red', 'nativepage:' + g['gid'], f'{lbl}Natives cannot run on the Celani page.')
        if g['identity'].get('ig') and g['ad_type'] == 'native':
            add('red', 'nativeig:' + g['gid'], f'{lbl}Remove Instagram. @heycelani belongs to Celani.')
        if g['dest_mode'] == 'both':
            add('amber', 'both:' + g['gid'], f'{lbl}"Both" doubles the ad count to {len(trip)}.')
        if len(trip) > 10:
            per = f' sharing a ${budget:,.0f}/day campaign' if budget else ''
            add('amber', 'many:' + g['gid'], f'{lbl}{len(trip)} ads on one ad set{per}. Most will get little delivery.')
        if g['type_assumed']:
            add('amber', 'type:' + g['gid'], f'{lbl}Type code assumed {g["type"]} (the folder name did not say). Change it if this is an ITER or IMIT.')
        for i in lint(g['body'], g['headline'], g['ad_type'] == 'native'):
            if i['level'] in ('bad', 'warn'):
                add('red' if i['level'] == 'bad' else 'amber', 'lint:' + g['gid'] + i['msg'][:20], lbl + i['msg'])
    for u in sorted({d['url'] for g in groups for d in g['dests']}):
        code, final = _url_ok(u)
        if code != 200:
            add('red', 'url:' + u, f"{u} returns {code or 'no answer'}" + (f' ({final})' if final and final != u else '') + '.')
    try:
        if not meta:
            raise RuntimeError('Meta not connected')
        px = graph('GET', br['pixel'], dict(fields='last_fired_time,name'))
        lf = px.get('last_fired_time')
        if lf:
            import datetime as _dt
            ago = time.time() - _dt.datetime.fromisoformat(lf.replace('Z', '+00:00').replace('+0000', '+00:00')).timestamp()
            if ago > 86400:
                add('red', 'pixel', f"Pixel {br['pixel']} last fired {ago / 86400:.1f} days ago.")
        else:
            add('red', 'pixel', f"Pixel {br['pixel']} has never fired.")
    except Exception as e:
        add('amber', 'pixel', f'Could not check the pixel: {str(e)[:120]}')
    when = b.get('when') or 'paused'
    if when == 'schedule' and b.get('start_time'):
        try:
            import datetime as _dt
            st = _dt.datetime.fromisoformat(b['start_time']).timestamp()
            runway = (st - time.time()) / 60
            if runway < 0:
                add('red', 'runway', 'The start time is in the past.')
            elif runway < 120:
                add('amber', 'runway', f'Only {runway:.0f} minutes of review runway. Ads will likely still be in review when spending starts.')
        except Exception:
            add('red', 'runway', 'Pick a valid start date and time.')
    S = _jload(STATE_F, {})
    if budget and S.get('last_budget') and abs(S['last_budget'] - budget) > 0.5:
        add('amber', 'budgetchg', f"CBO is ${budget:,.0f}/day, was ${S['last_budget']:,.0f} at your last launch.")
    res = dict(checks=checks, sets=sets, budget=budget, total_ads=total, campaign=br['campaign_name'], when=when, start_time=b.get('start_time'),
               t=time.time())
    update(jid, lambda x: x.update(preflight=res))
    return res


@router.post('/api/launch/{jid}/preflight')
async def r_preflight(req: Request, jid: str):
    _need(req)
    b = await req.json()
    return await asyncio.to_thread(preflight, jid, b)


# ---------------- the launch ----------------
def _creative(g, p, page):
    cta, link = p['cta'], p['link']
    if p['kind'] == 'video':
        vd = dict(video_id=p['video_id'], image_url=p['thumb'], message=g['body'], call_to_action={"type": cta, "value": {"link": link}})
        if g.get('headline'):
            vd['title'] = g['headline']
        if g.get('description'):
            vd['link_description'] = g['description']
        oss = dict(page_id=page['id'], video_data=vd)
    else:
        ld = dict(image_hash=p['image_hash'], link=link, message=g['body'], call_to_action={"type": cta, "value": {"link": link}})
        if g.get('headline'):
            ld['name'] = g['headline']
        if g.get('description'):
            ld['description'] = g['description']
        oss = dict(page_id=page['id'], link_data=ld)
    if page.get('ig'):                                       # built explicitly every time; never Meta's duplicate/clone (it injects @heycelani)
        oss['instagram_user_id'] = page['ig']
    return oss


def _adset_spec(br, name, b):
    aset = dict(name=name, campaign_id=br['campaign'], billing_event='IMPRESSIONS', optimization_goal='OFFSITE_CONVERSIONS',
                destination_type='WEBSITE', promoted_object={"pixel_id": br['pixel'], "custom_event_type": "PURCHASE"},
                targeting=TARGETING, attribution_spec=br['attribution'], status='PAUSED')
    if br.get('min_spend'):
        aset['daily_min_spend_target'] = br['min_spend']
    if b.get('when') == 'schedule' and b.get('start_time'):
        aset['start_time'] = b['start_time']             # Meta's own start_time: ad set ACTIVE, nothing spends before it
    return aset


def run(jid, b, base):
    br = BRANDS['celani']
    when = b.get('when') or 'paused'
    sets = []
    try:
        j = load(jid)
        groups = b['groups_n']
        files = {f['name']: f for f in j['files']}
        sets = j.get('sets') or []
        update(jid, lambda x: x.update(state='running', request=b, error=None, pub_open=True))
        for g in groups:
            s = next((x for x in sets if x['gid'] == g['gid']), None)
            if not s:                                    # first run: plan it
                adset_name = g['adset']
                fl = [files[n] for n in g['files']]
                plan = [dict(file=f['name'], display=f.get('display') or f['name'], kind=f['kind'], ad_name=n, link=d['url'], cta=d['cta'],
                             dest=d['code'], md5=f.get('md5'), audio=f.get('audio')) for f, d, n in ad_names(g, fl, g['dests'], adset_name)]
                s = dict(gid=g['gid'], adset_name=adset_name, plan=plan, identity=g['identity']['words'], state='building', problems=[])
                sets.append(s)
                update(jid, lambda x: x.update(sets=sets))
            page = g['identity']
            log(jid, f"{s['adset_name']}: {len(s['plan'])} ads on {page['words']}")
            # 1 media (skips what is already uploaded on a resume)
            media = {p['file']: {k: p[k] for k in ('video_id', 'thumb', 'image_hash') if k in p} for p in s['plan'] if p.get('video_id') or p.get('image_hash')}
            for p in s['plan']:
                if p.get('ad_id') or p.get('video_id') or p.get('image_hash'):
                    continue
                if p['file'] in media:
                    p.update(media[p['file']]); continue
                f = files[p['file']]
                if f['kind'] == 'video':
                    log(jid, f'Uploading {p["display"]} as {p["ad_name"]}')
                    vid, thumb, length = _upload_video(jid, f, p['ad_name'], base)
                    p.update(video_id=vid, thumb=thumb)
                else:
                    log(jid, f'Uploading image {p["display"]}')
                    p['image_hash'] = _upload_image(jid, f)
                media[p['file']] = {k: p[k] for k in ('video_id', 'thumb', 'image_hash') if k in p}
                update(jid, lambda x: x.update(sets=sets))
            # 2 ad set
            if s.get('adset_id') and b.get('start_now'):          # switched to ASAP after this ad set was built with a future start
                log(jid, f"Moving {s['adset_name']} to start now")
                graph('POST', s['adset_id'], dict(start_time=_dt.datetime.now(_dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+0000')))
            if not s.get('adset_id'):
                log(jid, f"Creating ad set {s['adset_name']}")
                s['adset_id'] = _retry(lambda: graph('POST', f'act_{ACCT}/adsets', _adset_spec(br, s['adset_name'], b)), 'ad set', jid)['id']
                _mark_used(s['adset_name'], jid)
                update(jid, lambda x: x.update(sets=sets))
            # 3 creatives + ads, paused, one at a time; resume skips the ones that exist
            for p in s['plan']:
                if p.get('ad_id'):
                    continue
                if p.get('creative_id') and p.get('creative_failed'):     # a creative that never became an ad is rebuilt on Resume
                    p.pop('creative_id', None)
                p['creative_failed'] = True
                if not p.get('creative_id'):
                    cr = _retry(lambda: graph('POST', f'act_{ACCT}/adcreatives', dict(name=p['ad_name'], object_story_spec=_creative(g, p, page),
                                                                                       degrees_of_freedom_spec=DOF)), 'creative', jid)
                    p['creative_id'] = cr['id']
                ad = _retry(lambda: graph('POST', f'act_{ACCT}/ads', dict(name=p['ad_name'], adset_id=s['adset_id'], creative={"creative_id": p['creative_id']},
                                                                          status='PAUSED', conversion_domain=br['domain'])), 'ad', jid)
                p['ad_id'] = ad['id']
                p.pop('creative_failed', None)
                update(jid, lambda x: x.update(sets=sets))
                log(jid, f'Ad {p["ad_name"]}: {ad["id"]}')
            # 4 activate per "when"
            if when in ('now', 'schedule'):
                todo = [s['adset_id']] + [p['ad_id'] for p in s['plan']]
                for eid in todo:
                    try:
                        graph('POST', eid, dict(status='ACTIVE'))
                    except MetaError:
                        time.sleep(5)
                        graph('POST', eid, dict(status='ACTIVE'))
            # 5 read back, never trust the activate response
            time.sleep(4)
            problems = []
            a = graph('GET', s['adset_id'], dict(fields='name,status,effective_status,daily_budget,lifetime_budget,daily_min_spend_target,start_time'))
            want = 'ACTIVE' if when in ('now', 'schedule') else 'PAUSED'
            if a.get('status') != want:
                problems.append(f'Ad set is {a.get("status")}, expected {want}.')
            if a.get('daily_budget') or a.get('lifetime_budget'):
                problems.append('Ad set carries its own budget under the CBO. It overrides the campaign budget: remove it in Ads Manager.')
            if br.get('min_spend') and str(a.get('daily_min_spend_target')) != str(br['min_spend']):
                problems.append(f'Ad set min spend is {a.get("daily_min_spend_target")}, expected {br["min_spend"]}.')
            for p in s['plan']:
                r = graph('GET', p['ad_id'], dict(fields='status,effective_status,creative{id}'))
                p['status'], p['effective'] = r.get('status'), r.get('effective_status')
                if r.get('status') != want:
                    problems.append(f'{p["ad_name"]} is {r.get("status")}, expected {want}.')
                if (r.get('creative') or {}).get('id') != p['creative_id']:
                    problems.append(f'{p["ad_name"]} has the wrong creative.')
            s['problems'] = problems
            s['state'] = 'needs_attention' if problems else {'now': 'live', 'schedule': 'scheduled'}.get(when, 'built')
            s['done'] = time.time()
            update(jid, lambda x: x.update(sets=sets))
            _record_assets(jid, s, list(files.values()))
            log(jid, f"{s['adset_name']}: " + ('read-back disagrees, see below' if problems else s['state']))
        st = 'needs_attention' if any(x['state'] == 'needs_attention' for x in sets) else (sets[0]['state'] if sets else 'built')
        try:
            bud, _, _ = campaign_budget(br)
            S = _jload(STATE_F, {}); S['last_budget'] = bud; _jsave(STATE_F, S)
        except Exception:
            pass
        update(jid, lambda x: x.update(state=st, sets=sets, done=time.time(), pub_open=False, polls=[], next_poll=time.time() + 900))
    except Exception as e:
        import traceback; traceback.print_exc()
        msg = str(e)[:600]
        if 'development mode' in msg.lower():
            msg = ('Meta refused: the Meta app behind your token is in Development mode. Switch it to Live at developers.facebook.com '
                   '(My Apps > your app > App Mode: Live), then press Resume. ' + msg)
        update(jid, lambda x: x.update(state='failed', error=msg, pub_open=False, sets=sets or x.get('sets')))
        try:
            log(jid, f'Stopped: {msg}. Nothing was deleted; press Resume to build only what is missing.')
        except Exception:
            pass


def _base_url(req):
    base = f'{req.url.scheme}://{req.url.netloc}'
    if req.headers.get('x-forwarded-proto') == 'https':
        base = 'https://' + req.url.netloc
    return base


@router.post('/api/launch/go')
async def r_go(req: Request):
    """launch from the latest preflight. Red checks must be overridden by key in b.override."""
    _need(req)
    b = await req.json()
    jid = b.get('job_id')
    j = load(jid)
    if j.get('state') == 'running':
        raise HTTPException(400, 'this launch is already running')
    if j.get('sets') and j.get('state') in ('live', 'built', 'scheduled', 'needs_attention'):
        raise HTTPException(400, 'this batch was already launched; start a new one or use Duplicate')
    if not _token():
        raise HTTPException(400, 'Connect Meta first.')
    pf = j.get('preflight')
    if not pf or time.time() - pf['t'] > 1800:
        raise HTTPException(400, 'Run Preview first (or again, it is older than 30 minutes).')
    reds = [c for c in pf['checks'] if c['level'] == 'red' and c['key'] not in set(b.get('override') or [])]
    if reds:
        raise HTTPException(400, 'Blocked: ' + ' '.join(c['msg'] for c in reds))
    if b.get('when') == 'now' and not b.get('confirm_live'):
        raise HTTPException(400, 'Live now needs the second confirmation.')
    br = BRANDS['celani']
    groups = _groups(b, j, br)
    adsets = {s['gid']: s['adset'] for s in pf['sets']}
    for g in groups:
        if g['gid'] not in adsets:
            raise HTTPException(400, 'The ad sets changed since the preview. Run Preview again.')
        g['adset'] = adsets[g['gid']]
    try:
        made = _roadmap_rows_for_new(groups, jid)
        files_by = {f['name']: f for f in j['files']}
        import roadmap as _R
        for g in groups:                                  # 11-17: iterations / imitations become their own batch row
            if _new_batch_needed(g):
                with _R._lock:
                    d = _R._load()
                    base = next(x for x in d['rows'] if x.get('id') == g['concept_id'])
                    nr = _R.new_batch_from(base, d['rows'], g['type'])
                    nr['launch'] = _dt.date.today().isoformat()
                    nr['creator'] = g.get('source', '')
                    d['rows'].append(nr)
                    _R._save(d)
                g['concept_id'], g['code'] = nr['id'], nr['batch']
                g['adset'] = concept_adset_name(g, [files_by[n] for n in g['files']])
        for g in groups:                                  # 11-17: a concept the launcher just added gets its C### name too
            if g['gid'] in made and not re.match(r'^C\d{3} \|', g['adset']):
                g['code'] = made[g['gid']]
                g['adset'] = concept_adset_name(g, [files_by[n] for n in g['files']])
        for g in b.get('groups') or []:
            gg = next((x for x in groups if x['gid'] == str(g.get('gid'))), None)
            if gg:
                g['concept_id'] = gg.get('concept_id')
    except Exception as e:
        print('[launch] roadmap rows', e, flush=True)
    b['groups_n'] = groups
    b['overrides'] = [c for c in pf['checks'] if c['key'] in set(b.get('override') or [])]
    update(jid, lambda x: x.update(state='running', log=[], error=None, guardrails=pf['checks'], overrides=(x.get('overrides') or []) + b['overrides']))
    threading.Thread(target=run, args=(jid, b, _base_url(req)), daemon=True).start()
    return dict(job_id=jid)


@router.post('/api/launch/{jid}/release')
def r_release(req: Request, jid: str):
    """give back the batch numbers a preview reserved (Start over, or a test)"""
    _need(req)
    with _SL:
        N = _jload(NAMES_F, dict(used=[], reserved={}))
        def unlaunched(j):
            try:
                return not load(j).get('sets')
            except Exception:
                return True
        gone = [n for n, r in N['reserved'].items() if r['jid'] == jid or (jid == '_unlaunched' and unlaunched(r['jid']))]
        for n in gone:
            N['reserved'].pop(n)
        _jsave(NAMES_F, N)
    return dict(released=gone)


@router.post('/api/launch/{jid}/resume')
async def r_resume(req: Request, jid: str):
    """partial failure: build only what is missing (uploads, ad set and ads that already exist are skipped).
    Body {when:"now"} switches a scheduled launch to start right away (built ad sets get their start moved to now)."""
    _need(req)
    try:
        body = await req.json()
    except Exception:
        body = {}
    j = load(jid)
    if (body or {}).get('when') == 'now' and j.get('request'):
        update(jid, lambda x: x['request'].update(when='now', start_time=None, start_now=True))
        j = load(jid)
    if j.get('state') == 'running':
        raise HTTPException(400, 'already running')
    if not j.get('request'):
        raise HTTPException(400, 'nothing to resume')
    def fn(x):
        x.update(state='running', error=None)
        for s in x.get('sets') or []:
            for p in s['plan']:
                if not p.get('ad_id'):
                    p.pop('creative_id', None)          # never reuse a creative that failed to become an ad
    update(jid, fn)
    threading.Thread(target=run, args=(jid, load(jid)['request'], _base_url(req)), daemon=True).start()
    return dict(job_id=jid)


@router.post('/api/launch/{jid}/validate')
async def r_validate(req: Request, jid: str):
    """dry run: Meta's validate_only on the ad set and, for image ads, a full ad with its creative. Creates nothing."""
    _need(req)
    b = await req.json()
    j = load(jid)
    br = BRANDS['celani']
    groups = _groups(b, j, br)
    files = {f['name']: f for f in j['files']}
    def work():
        out = []
        for g in groups:
            name = f"{g['batch_kind']}00_{pascal(g['concept'])}_VALIDATE"
            try:
                graph('POST', f'act_{ACCT}/adsets', dict(_adset_spec(br, name, b), execution_options=['validate_only']))
                out.append(dict(ok=True, msg=f'{g["concept"]}: ad set spec OK'))
            except MetaError as e:
                out.append(dict(ok=False, msg=f'{g["concept"]}: ad set: {e}'))
                continue
            img = next((files[n] for n in g['files'] if files[n]['kind'] == 'image'), None)
            if img:
                try:
                    h = _upload_image(jid, img)
                    p = dict(kind='image', image_hash=h, link=g['dests'][0]['url'], cta=g['dests'][0]['cta'])
                    graph('POST', f'act_{ACCT}/adcreatives', dict(name=name, object_story_spec=_creative(g, p, g['identity']), degrees_of_freedom_spec=DOF,
                                                                  execution_options=['validate_only']))
                    out.append(dict(ok=True, msg=f'{g["concept"]}: creative spec OK (page {g["identity"]["words"]})'))
                except MetaError as e:
                    out.append(dict(ok=False, msg=f'{g["concept"]}: creative: {e}'))
            else:
                out.append(dict(ok=True, msg=f'{g["concept"]}: video creatives are checked at build (they need the uploaded video first)'))
        return out
    return dict(results=await asyncio.to_thread(work))


@router.get('/api/launch')
def r_list(req: Request):
    _need(req)
    out = []
    for jid in sorted(os.listdir(LDIR), reverse=True)[:40]:
        try:
            j = load(jid)
        except Exception:
            continue
        sets = j.get('sets') or []
        if sets or j.get('adset_name'):
            out.append(dict(id=jid, adsets=[dict(name=s['adset_name'], id=s.get('adset_id'), state=s.get('state'), ads=len(s['plan'])) for s in sets]
                            or [dict(name=j.get('adset_name'), id=j.get('adset_id'), state=j.get('state'), ads=len(j.get('plan') or []))],
                            state=j['state'], done=j.get('done'), error=j.get('error'), checkin=bool(j.get('done') and time.time() - j['done'] > 172800)))
    return out


def resume():
    """a deploy restart kills running launches: mark them so the page offers Resume instead of spinning"""
    for jid in os.listdir(LDIR):
        try:
            j = load(jid)
            if j.get('state') == 'running':
                j.update(state='failed', pub_open=False, error='Interrupted by an app restart. Press Resume to build only what is missing.')
                save(j)
        except Exception:
            pass
    threading.Thread(target=_poller, daemon=True).start()


# ---------------- P1-4: the record ----------------
@router.get('/api/launch/{jid}/export')
def r_export(req: Request, jid: str):
    _need(req)
    j = load(jid)
    r = j.get('request') or {}
    L = [f"# Launch {jid}", '', f"- When: {time.strftime('%Y-%m-%d %H:%M', time.localtime(j.get('done') or j['created']))}",
         f"- Campaign: {BRANDS['celani']['campaign_name']} ({BRANDS['celani']['campaign']})", f"- Mode: {r.get('when')} {r.get('start_time') or ''}",
         f"- State: {j.get('state')}", '']
    for s in j.get('sets') or []:
        g = next((x for x in r.get('groups_n') or [] if x['gid'] == s['gid']), {})
        L += [f"## {s['adset_name']} ({s.get('adset_id') or 'not created'})", f"- Identity: {s.get('identity')}", f"- State: {s.get('state')}",
              f"- Destination: {g.get('dest_mode')}" + (f" {g.get('pre_url')}" if g.get('pre_url') else ''), '', '### Primary text', '', '```',
              g.get('body') or '', '```', '', f"Headline: {g.get('headline') or ''}", '', '| Ad | Ad id | Creative | Media | File | md5 | audio | Status |',
              '|---|---|---|---|---|---|---|---|']
        for p in s['plan']:
            L.append(f"| {p['ad_name']} | {p.get('ad_id', '')} | {p.get('creative_id', '')} | {p.get('video_id') or p.get('image_hash', '')} | "
                     f"{p.get('display')} | {p.get('md5', '')} | {p.get('audio') or ''} | {p.get('effective') or p.get('status') or ''} |")
        if s.get('problems'):
            L += ['', 'Read-back problems: ' + ' '.join(s['problems'])]
        L.append('')
    if j.get('guardrails'):
        L += ['## Guardrails at launch', ''] + [f"- {c['level']}: {c['msg']}" for c in j['guardrails']]
    if j.get('overrides'):
        L += ['', '## Overridden', ''] + [f"- {o.get('msg') or o.get('what')} {o.get('file') or ''}" for o in j['overrides']]
    if j.get('polls'):
        L += ['', '## Status polls', ''] + [f"- {time.strftime('%m-%d %H:%M', time.localtime(p['t']))}: {p['summary']}" for p in j['polls']]
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse('\n'.join(L), headers={'Content-Disposition': f'attachment; filename="launch-{jid}.md"'})


@router.get('/api/launch/{jid}/duplicate')
def r_duplicate(req: Request, jid: str):
    """the settings to pre-fill a new launch with (same copy, destination, page, CTAs and schedule offset); files must be fresh"""
    _need(req)
    r = load(jid).get('request') or {}
    g = (r.get('groups_n') or r.get('groups') or [{}])[0]
    off = None
    if r.get('when') == 'schedule' and r.get('start_time'):
        try:
            import datetime as _dt
            off = _dt.datetime.fromisoformat(r['start_time']).strftime('%H:%M')
        except Exception:
            pass
    return dict(ad_type=g.get('ad_type'), body=g.get('body') or r.get('body'), headline=g.get('headline') or r.get('headline'),
                page_id=g.get('page_id'), dest_mode=g.get('dest_mode'), pre_url=g.get('pre_url'), pdp_cta=r.get('pdp_cta'), pre_cta=r.get('pre_cta'),
                when=r.get('when'), start_hhmm=off, source=g.get('source'), batch_kind=g.get('batch_kind'), concept=g.get('concept'),
                concept_id=g.get('concept_id'))


# ---------------- P1-2: disapprovals ----------------
CHECKS = (900, 3600, 21600, 86400)


def _poll_ads(ids):
    out = {}
    for i in range(0, len(ids), 40):
        r = graph('GET', '', dict(ids=','.join(ids[i:i + 40]), fields='name,effective_status,issues_info,adset{name}'))
        out.update(r)
    return out


def _note_dis(ad_id, a, jid=''):
    with _SL:
        D = _jload(DIS_F, {})
        if ad_id not in D:
            reasons = '; '.join((x.get('error_message') or x.get('error_summary') or '') for x in (a.get('issues_info') or [])) or 'Meta gave no reason text'
            D[ad_id] = dict(ad_id=ad_id, name=a.get('name'), adset=(a.get('adset') or {}).get('name'), status=a.get('effective_status'), reason=reasons,
                            jid=jid, t=time.time(), seen=False, alerted=False)
            _jsave(DIS_F, D)


def _poller():
    """+15 min, +1 h, +6 h, +24 h after each launch, then daily for every ad the app made; once a day the whole main campaign too"""
    time.sleep(60)
    while True:
        try:
            if _token():
                now = time.time()
                for jid in os.listdir(LDIR):
                    try:
                        j = load(jid)
                    except Exception:
                        continue
                    if not j.get('done') or not j.get('sets') or now < (j.get('next_poll') or 0):
                        continue
                    ids = [p['ad_id'] for s in j['sets'] for p in s['plan'] if p.get('ad_id')]
                    r = _poll_ads(ids) if ids else {}
                    bad = []
                    for aid, a in r.items():
                        if a.get('effective_status') in ('DISAPPROVED', 'WITH_ISSUES'):
                            _note_dis(aid, a, jid); bad.append(a.get('name'))
                    cnt = {}
                    for a in r.values():
                        cnt[a.get('effective_status')] = cnt.get(a.get('effective_status'), 0) + 1
                    nxt = next((j['done'] + c for c in CHECKS if j['done'] + c > now + 60), now + 86400)
                    def fn(x, cnt=cnt, nxt=nxt, r=r):
                        x.setdefault('polls', []).append(dict(t=now, summary=', '.join(f'{v} {k}' for k, v in cnt.items())))
                        x['polls'] = x['polls'][-30:]
                        x['next_poll'] = nxt
                        for s in x['sets']:
                            for p in s['plan']:
                                if p.get('ad_id') in r:
                                    p['effective'] = r[p['ad_id']].get('effective_status')
                    update(jid, fn)
                S = _jload(STATE_F, {})
                if now - S.get('campaign_scan', 0) > 86400:
                    br = BRANDS['celani']
                    rows = graph_all(f"{br['campaign']}/ads", dict(fields='name,effective_status,issues_info,adset{name}', limit=200,
                                                                   filtering=[{"field": "effective_status", "operator": "IN", "value": ["DISAPPROVED", "WITH_ISSUES"]}]))
                    for a in rows:
                        _note_dis(a['id'], a)
                    S['campaign_scan'] = now; _jsave(STATE_F, S)
        except Exception as e:
            print('[launch poller]', e, flush=True)
        time.sleep(600)


@router.get('/api/launch/disapprovals')
def r_dis(req: Request):
    _need(req)
    D = _jload(DIS_F, {})
    return dict(unread=sum(1 for d in D.values() if not d.get('seen')), items=sorted(D.values(), key=lambda d: -d['t']), account=ACCT)


@router.post('/api/launch/disapprovals/seen')
def r_dis_seen(req: Request):
    _need(req)
    with _SL:
        D = _jload(DIS_F, {})
        for d in D.values():
            d['seen'] = True
        _jsave(DIS_F, D)
    return dict(ok=True)


@router.post('/api/launch/disapprovals/scan')
def r_dis_scan(req: Request):
    """scan the whole main campaign now instead of waiting for the daily pass"""
    _need(req)
    S = _jload(STATE_F, {}); S['campaign_scan'] = 0; _jsave(STATE_F, S)
    br = BRANDS['celani']
    rows = graph_all(f"{br['campaign']}/ads", dict(fields='name,effective_status,issues_info,adset{name}', limit=200,
                                                   filtering=[{"field": "effective_status", "operator": "IN", "value": ["DISAPPROVED", "WITH_ISSUES"]}]))
    for a in rows:
        _note_dis(a['id'], a)
    return r_dis(req)


@router.get('/api/launch/alerts')
def r_alerts(req: Request):
    """for the scheduled iMessage alert task (x-fw-key): new disapprovals not yet alerted, marked alerted when read"""
    import natfw, hmac as _h
    if not _h.compare_digest(req.headers.get('x-fw-key', ''), natfw.key()):
        raise HTTPException(401)
    with _SL:
        D = _jload(DIS_F, {})
        new = [d for d in D.values() if not d.get('alerted')]
        for d in new:
            d['alerted'] = True
        _jsave(DIS_F, D)
    return dict(new=[dict(name=d['name'], adset=d['adset'], status=d['status'], reason=d['reason'][:200]) for d in new])


# ---------------- P2: 48-hour check-in ----------------
@router.get('/api/launch/{jid}/checkin')
def r_checkin(req: Request, jid: str):
    _need(req)
    j = load(jid)
    ids = [p['ad_id'] for s in j.get('sets') or [] for p in s['plan'] if p.get('ad_id')]
    if not ids:
        raise HTTPException(400, 'nothing launched')
    floor = BRANDS['celani']['min_spend'] / 100
    rows = []
    for aid in ids:
        r = graph('GET', f'{aid}/insights', dict(fields='ad_name,spend,inline_link_clicks,inline_link_click_ctr,cost_per_inline_link_click,purchase_roas',
                                                 date_preset='maximum')).get('data') or [{}]
        d = r[0] if r else {}
        spend = float(d.get('spend') or 0)
        clicks = int(d.get('inline_link_clicks') or 0)
        roas = next((float(v.get('value') or 0) for v in (d.get('purchase_roas') or []) if v.get('action_type') in ('omni_purchase', 'offsite_conversion.fb_pixel_purchase')), None)
        rows.append(dict(ad_id=aid, name=d.get('ad_name') or aid, ctr=float(d['inline_link_click_ctr']) if d.get('inline_link_click_ctr') else None,
                         cpc=float(d['cost_per_inline_link_click']) if d.get('cost_per_inline_link_click') else None, roas=roas, spend=spend,
                         flag=(spend > 2 * floor and clicks == 0)))
    return dict(rows=rows, hours=round((time.time() - (j.get('done') or time.time())) / 3600, 1))


# ---------------- 11-13: primary text + headline for video and static ads ----------------
COPY_PROMPT = """You write Meta primary text and headlines for the Celani Odor Gun (a cordless odor sprayer for pet owners: a super fine
mist carries an enzyme formula down into fabric, and the enzymes break down the odor on a molecular level so nothing is left; the blue light shows where you're spraying). Buyers are mostly women 55+. Offer: 3 free gifts with every order
($100 comes with 2 bottles of the enzyme formula, plus a free pet hair brush glove and a pack of activated charcoal bags), 30-day money-back guarantee from delivery. After using it the room smells like nothing.

AD: a {kind} ad. {extra}
CONCEPT (write to THIS, one core idea, congruent with the creative):
{concept}

HOUSE FORMULA (exact shape, nothing else):
Line 1 HOOK: max 12 words, specific and emotional, about HER and the smell, in her words. No product name.
(blank line)
Line 2 BRIDGE: max 12 words, turns the hook toward the fix without selling.
(blank line)
4 benefit lines, each starting with ONE fitting emoji, each one short concrete benefit about the ODOR (never about furniture):
  line 1 the unique mechanism (the mist carries enzymes that break down the odor on a molecular level, in plain words),
  line 2 easy (cordless, a quick spray, no scrubbing or shampooing),
  line 3 "safe to use around pets and kids" (exact approved wording),
  line 4 exactly: 🛡️ 30 Day Money Back Guarantee (full terms in our return policy)
(blank line)
CTA line: max 12 words, a natural nudge that mentions the 3 free gifts.

HEADLINE: 3-6 words, punchy, Title Case. Default style "Get 3 FREE Gifts!" unless a concept-specific one is clearly stronger.
Give 3 headline options, best first.
Rules: no em dashes or en dashes, no "pet-safe", "100% safe", "non-toxic", "fragrance-free", "natural", no UV/disinfect/sanitize, no
invented numbers or reviews, no fake urgency, no competitor brand names.
Reply JSON only: {{"body": "the full primary text with \\n line breaks", "headlines": ["...", "...", "..."]}}"""


@router.post('/api/launch/copy')
async def r_copy(req: Request):
    _need(req)
    b = await req.json()
    import llm, asyncio
    concept = str(b.get('concept_text') or '').strip()
    if b.get('concept_id'):
        try:
            import roadmap
            row = next((r for r in roadmap._load()['rows'] if r.get('id') == b['concept_id']), None)
            if row:
                c = row.get('context') or {}
                q = ' | '.join('"' + x['t'] + '"' for x in (c.get('quotes') or [])[:5])
                concept = (f"{row.get('batch','')} {row.get('concept','')}\nAvatar: {row.get('persona') or c.get('avatar_name') or row.get('avatar')}\n"
                           f"Angle: {row.get('angle') or c.get('big_idea','')}\nAwareness: {row.get('awareness','')}\n"
                           f"Core desire/fear: {c.get('core','')}\nHer words: {q}")
        except Exception as e:
            print('[launch copy] concept', e, flush=True)
    if not concept:
        raise HTTPException(400, 'pick a concept first')
    kind = 'video' if b.get('ad_type') == 'video' else 'static image'
    extra = ('Notes from Benson: ' + str(b['notes'])[:800]) if b.get('notes') else ''
    prompt = COPY_PROMPT.format(kind=kind, extra=extra, concept=concept[:3000])
    try:
        prompt += __import__('learnings').block('video' if kind == 'video' else 'all', n=12, chars=1500)
    except Exception:
        pass
    r = await asyncio.to_thread(llm.copy, prompt, 0.8, 'scripts')
    body = re.sub('[—–]', ',', str(r.get('body') or '')).strip()
    hls = [re.sub('[—–]', ',', str(h)).strip() for h in r.get('headlines') or [] if str(h).strip()][:3]
    if not body:
        raise HTTPException(502, 'no copy came back, try again')
    return dict(body=body, headlines=hls or ['Get 3 FREE Gifts!'], issues=lint(body, hls[0] if hls else ''))


@router.get('/api/launch/prelanders')
def r_prelanders(req: Request):
    """prelander links to pick from: the store's listicles plus pages published from the Advertorial/Listicle tabs"""
    _need(req)
    out = [dict(code=k, url=v['url'], label=v['label']) for k, v in BRANDS['celani']['destinations'].items() if k != 'PDP']
    try:
        import presell
        for sid in sorted(os.listdir(presell.PDIR), reverse=True)[:40]:
            try:
                d = json.load(open(f'{presell.PDIR}/{sid}/doc.json'))
            except Exception:
                continue
            p = d.get('published') or {}
            if p.get('live'):
                out.append(dict(code='LST' if d.get('kind') == 'listicle' else 'ADV', url=p['live'],
                                label=((d.get('headline') or {}).get('headline') or sid)[:70]))
    except Exception as e:
        print('[launch] prelanders', e, flush=True)
    return out


@router.get('/api/launch/{jid}')
def r_get(req: Request, jid: str):
    _need(req)
    return _clean(load(jid))


@router.get('/api/launch/job/{jid}')
def r_job(req: Request, jid: str):
    _need(req)
    return _clean(load(jid))




# ---------------- 11-15 Benson: "drag and drop and launch". Every dropped ad set is watched/read, matched to a concept and given its own copy ----------------
WATCH = """You are a direct-response ad strategist looking at {what} for the Celani Odor Gun (a cordless odor sprayer: a fine mist of an
enzyme formula breaks the odor down on a molecular level; buyers are mostly women 45-65+ with pets).
Folder name: "{folder}". File names: {files}.
Return JSON only:
{{"summary": "2-3 plain sentences: what happens in the ad and what it argues",
  "hook": "the first 3 seconds or the headline idea, verbatim where spoken or written",
  "spoken": "the full spoken words or on-image text, verbatim (empty if none)",
  "avatar": "who it is for in a few words", "pain": "the smell and the moment it is about", "angle": "the one idea it sells in one sentence",
  "format": "e.g. UGC talking head, voiceover b-roll, skit, static photo, native story image"}}"""

PICK = """These are Benson's ad concepts (code | name | avatar | angle):
{rows}

This ad set was just dropped into the launcher:
Folder: "{folder}"
What the ads show and say: {watch}

Pick the ONE concept above this ad set clearly belongs to (same core idea and avatar). If none fits, invent a new concept name:
2 to 6 words, Title Case, specific and emotional like the names above, about the moment/idea, never about the product.
Reply JSON only: {{"code": "the matching code or empty", "new_name": "only if no match", "why": "one short line"}}"""


def _gemini_images(paths, prompt):
    import base64 as _b
    k = (_ctx['keys']() or {}).get('gemini')
    if not k:
        raise RuntimeError('no Gemini key')
    parts = [dict(text=prompt)]
    for p in paths[:4]:
        tmp = p + '.an.jpg'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', p, '-vf', 'scale=min(1080\\,iw):-2', '-frames:v', '1', tmp], timeout=60)
        parts.append(dict(inline_data=dict(mime_type='image/jpeg', data=_b.b64encode(open(tmp, 'rb').read()).decode())))
        os.remove(tmp)
    body = dict(contents=[dict(parts=parts)], generationConfig=dict(responseMimeType='application/json', temperature=0.2))
    last = None
    for attempt in range(4):
        m = 'gemini-3.5-flash' if attempt % 2 == 0 else 'gemini-flash-latest'
        try:
            req = urllib.request.Request(f'https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={k}',
                                         data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
            r = json.load(urllib.request.urlopen(req, timeout=180))
            return r['candidates'][0]['content']['parts'][0]['text']
        except Exception as e:
            last = e; time.sleep(6 * (attempt + 1))
    raise RuntimeError(f'Gemini: {last}')


def _json(t):
    t = (t or '').strip()
    t = re.sub(r'^```(json)?|```$', '', t, flags=re.M).strip()
    try:
        v = json.loads(t)
    except Exception:
        m = re.search(r'\{.*\}', t, re.S)
        v = json.loads(m.group(0)) if m else {}
    if isinstance(v, list):                         # Gemini sometimes answers one object per image
        d = next((x for x in v if isinstance(x, dict)), {})
        for k in ('summary', 'spoken'):
            more = ' '.join(str(x.get(k) or '') for x in v[1:] if isinstance(x, dict))
            if more:
                d[k] = (str(d.get(k) or '') + ' ' + more).strip()
        v = d
    return v if isinstance(v, dict) else {}


def analyze(jid, b):
    import llm, roadmap
    j = load(jid)
    files = [f for f in j['files'] if f['name'] in set(b.get('files') or [])]
    if not files:
        raise HTTPException(400, 'no files in that ad set')
    folder = str(b.get('folder') or '')
    names = ', '.join(f.get('display') or f['name'] for f in files)[:600]
    vids = [f for f in files if f['kind'] == 'video']
    if vids:
        v = max(vids, key=lambda f: f.get('dur') or 0) if len(vids) == 1 else vids[0]
        raw = _ctx['gemini_video'](_jd(jid) + '/files/' + v['name'], WATCH.format(what='a video ad (watch it and listen)', folder=folder, files=names))
    else:
        raw = _gemini_images([_jd(jid) + '/files/' + f['name'] for f in files], WATCH.format(what=f'{len(files)} image ads from one ad set', folder=folder, files=names))
    w = _json(raw)
    if b.get('copy_text'):
        w['copy_file'] = str(b['copy_text'])[:3000]
    watch = json.dumps(w, ensure_ascii=False)[:5000]
    rows = roadmap._load()['rows']
    lst = '\n'.join(f"{r.get('batch','')} | {r.get('concept','')} | {r.get('persona') or r.get('avatar','')} | {(r.get('angle') or '')[:140]}" for r in rows[:80])
    row = None
    if b.get('concept_id'):                                     # the folder name already named the concept (C011 / Concept 11)
        row = next((r for r in rows if r.get('id') == b['concept_id']), None)
    pick = {}
    if not row:
        pick = llm.copy(PICK.format(rows=lst, folder=folder, watch=watch), 0.3, 'scripts')
        row = next((r for r in rows if pick.get('code') and r.get('batch') == pick['code']), None)
    concept = row.get('concept') if row else (str(pick.get('new_name') or '').strip() or pascal(folder))
    out = dict(concept=concept, concept_id=row.get('id') if row else '', matched=bool(row), new=not row, why=pick.get('why') or '',
               summary=w.get('summary', ''), angle=w.get('angle', ''), avatar=w.get('avatar', ''), format=w.get('format', ''))
    if b.get('ad_type') in ('static', 'video') and not b.get('copy_text'):
        ctx = ''
        if row:
            c = row.get('context') or {}
            q = ' | '.join('"' + x['t'] + '"' for x in (c.get('quotes') or [])[:5])
            ctx = (f"{row.get('batch','')} {row.get('concept','')}\nAvatar: {row.get('persona') or c.get('avatar_name') or row.get('avatar')}\n"
                   f"Angle: {row.get('angle') or c.get('big_idea','')}\nAwareness: {row.get('awareness','')}\nCore desire/fear: {c.get('core','')}\nHer words: {q}\n")
        concept_txt = ctx + f"\nWHAT THIS AD ACTUALLY SHOWS AND SAYS (the copy must match the creative, same hook idea, same moment):\n{watch}"
        prompt = COPY_PROMPT.format(kind='video' if b['ad_type'] == 'video' else 'static image', extra='', concept=concept_txt[:6000])
        try:
            prompt += __import__('learnings').block('video' if b['ad_type'] == 'video' else 'all', n=12, chars=1500)
        except Exception:
            pass
        r = llm.copy(prompt, 0.8, 'scripts')
        out['body'] = re.sub('[—–]', ',', str(r.get('body') or '')).strip()
        out['headlines'] = [re.sub('[—–]', ',', str(h)).strip() for h in r.get('headlines') or [] if str(h).strip()][:3] or ['Get 3 FREE Gifts!']
    if not out.get('headlines'):                       # natives and copy-file ad sets: keep their copy, still write the headline
        copy = str(b.get('copy_text') or '')[:4000]
        r = llm.copy(f"""Write 3 Meta ad headlines for this Celani Odor Gun ad (a cordless odor sprayer; buyers are mostly women 45-65+ with pets).
WHAT THE AD SHOWS AND SAYS: {watch}
{('ITS PRIMARY TEXT:' + chr(10) + copy) if copy else ''}
Rules: 3-6 words, Title Case, punchy, continues the ad's own hook idea (for a native story: a curiosity line that reads like the next line of
the story, not an ad). No em dashes, no "pet-safe", "non-toxic", "natural", UV or disinfect claims, no fake urgency, no invented numbers.
Option 3 can be the house default "Get 3 FREE Gifts!" if nothing stronger fits.
Reply JSON only: {{"headlines": ["...", "...", "..."]}}""", 0.8, 'scripts')
        out['headlines'] = [re.sub('[—–]', ',', str(h)).strip() for h in r.get('headlines') or [] if str(h).strip()][:3] or ['Get 3 FREE Gifts!']
    hl = out.get('headlines') or []                     # the ad's own headline first, the house default last
    out['headlines'] = [h for h in hl if 'free gift' not in h.lower()] + [h for h in hl if 'free gift' in h.lower()]
    update(jid, lambda x: x.setdefault('analysis', {}).__setitem__(str(b.get('gid') or folder), out))
    return out


@router.post('/api/launch/{jid}/analyze')
async def r_analyze(req: Request, jid: str):
    _need(req)
    b = await req.json()
    try:
        return await asyncio.to_thread(analyze, jid, b)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f'Could not read the ads: {str(e)[:300]}')


def _roadmap_rows_for_new(groups, jid):
    """concepts the launcher named itself become Concept Roadmap rows (next C### code), so every launch is tracked"""
    import roadmap, datetime
    an = load(jid).get('analysis') or {}
    made = {}
    with roadmap._lock:
        d = roadmap._load()
        for g in groups:
            if g.get('concept_id'):
                continue
            a = an.get(g['gid']) or {}
            code = roadmap._next_code(d['rows'])
            r = roadmap._clean(dict(status='Testing', batch=code, concept=g['concept'][:80], avatar='', persona=a.get('avatar', '')[:300],
                                    angle=a.get('angle', '')[:400], awareness='', type='💡 Ideation', creator=g.get('source', ''),
                                    launch=datetime.date.today().isoformat(), why='Named by the launcher from the ad itself: ' + (a.get('summary') or '')[:300]))
            d['rows'].insert(0, r)
            g['concept_id'] = r['id']
            made[g['gid']] = code
        if made:
            roadmap._save(d)
    return made
