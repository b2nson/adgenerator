"""11-16 Benson: track every API cost the app pays for, who spent it and on which ad.

- One ledger: /data/costs.jsonl, one line per paid call {t, service, usd, units, note, user, tab, ref, est}.
  The old /data/spend.csv rows are read too (user unknown: "before tracking").
- Who: the signed-in person is put in a context variable by the server middleware. Background threads inherit it
  (threading.Thread is patched to carry the context), so a render started by Milo is billed to Milo even minutes later.
- Which ad: the middleware also reads /api/<tab>/<id>/... off the request path, so every cost (images, video, voice and the
  AI that wrote the script) lands on the project it was made for.
- Kie and fal costs come from what the provider reports. Gemini and Claude are worked out from the tokens each answer
  reports times the list price; ElevenLabs from characters. Those are marked est."""
import os, re, io, csv, json, time, glob, threading, contextvars, datetime, urllib.request
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
APP = os.path.dirname(os.path.abspath(__file__))
LEDGER = DATA + '/costs.jsonl'
LEGACY = DATA + '/spend.csv'
_lock = threading.Lock()

USER = contextvars.ContextVar('cost_user', default=None)
REF = contextvars.ContextVar('cost_ref', default=None)          # (tab, id)

# ---------------- carry the context into background threads ----------------
if not getattr(threading.Thread, '_cost_ctx', False):
    _orig_start = threading.Thread.start

    def _start(self, *a, **k):
        ctx = contextvars.copy_context()
        run = self.run
        self.run = lambda: ctx.run(run)
        return _orig_start(self, *a, **k)
    threading.Thread.start = _start
    threading.Thread._cost_ctx = True

# /api/<prefix>/<id>/... -> tab label
TABS = {'talk': 'Yapper / Podcast / Drama', 'sc': 'Drama', 'drama': 'Animation', 'native': 'Native', 'pre': 'Advertorial / Listicle',
        'ps': 'Advertorial / Listicle', 'songad': 'Song', 'sg': 'Song', 'iter': 'Iterations', 'mult': 'Multiplier', 'launch': 'Launch',
        'jobs': 'Voiceover', 'montage': 'Montage', 'convert': 'Convert', 'roadmap': 'Concept Roadmap', 'agent': 'Assistant',
        'grok': 'Grokbot', 'research': 'Research', 'cast': 'Avatars', 'avf': 'Avatars', 'learn': 'Learned rules'}


def ref_from_path(path):
    m = re.match(r'^/api/([a-z_]+)(?:/([A-Za-z0-9_-]{6,}))?', path or '')
    if not m:
        return None
    tab, i = m.group(1), m.group(2)
    if tab == 'grok' and i in ('iterations',):
        m2 = re.match(r'^/api/grok/iterations/([0-9]{4}-[0-9]{4}-[0-9a-f]{4})', path)
        return ('iter', m2.group(1)) if m2 else ('grok', None)
    if i and not re.search(r'\d', i):
        i = None                                             # /api/talk/voices etc: a word, not a project id
    return (tab, i)


def record(service, usd, units=0, note='', est=False):
    try:
        r = REF.get() or (None, None)
        row = dict(t=round(time.time(), 1), service=service, usd=round(float(usd or 0), 5), units=units, note=str(note or '')[:160],
                   user=USER.get(), tab=r[0], ref=r[1], est=bool(est))
        if service == 'elevenlabs' and not usd and units:
            row['usd'], row['est'] = round(float(units) / 1000 * EL_USD_PER_1K, 5), True
        with _lock, open(LEDGER, 'a') as f:
            f.write(json.dumps(row) + '\n')
    except Exception:
        pass                                                 # cost tracking never breaks a render


# ---------------- prices (list prices, USD) ----------------
EL_USD_PER_1K = 0.30                                         # ElevenLabs: about $0.30 per 1k characters on the current plan
GEMINI = [  # (match, $ per 1M input tokens, $ per 1M output tokens incl. thinking)
    ('image', 0.30, 30.0), ('3-pro', 2.00, 12.0), ('3.1-pro', 2.00, 12.0), ('2.5-pro', 1.25, 10.0), ('3-flash', 0.50, 3.0),
    ('flash-lite', 0.10, 0.40), ('2.0-flash', 0.10, 0.40), ('flash', 0.30, 2.50), ('pro', 1.25, 10.0)]
CLAUDE = [('opus', 5.0, 25.0), ('sonnet', 3.0, 15.0), ('haiku', 1.0, 5.0)]


def _gem_price(model):
    m = (model or '').lower()
    return next(((a, b) for k, a, b in GEMINI if k in m), (0.30, 2.50))


def _claude_price(model):
    m = (model or '').lower()
    return next(((a, b) for k, a, b in CLAUDE if k in m), (5.0, 25.0))


# ---------------- watch Gemini and Claude answers (they report their own token use) ----------------
class _Resp(io.BytesIO):
    def __init__(self, raw, body):
        super().__init__(body)
        self.status, self.code, self.headers, self.reason, self._url = raw.status, raw.status, raw.headers, raw.reason, raw.geturl()

    def getcode(self):
        return self.status

    def info(self):
        return self.headers

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _price_answer(url, body):
    try:
        d = json.loads(body)
    except Exception:
        return
    if 'generativelanguage.googleapis.com' in url:
        u = d.get('usageMetadata') or {}
        if not u:
            return
        model = d.get('modelVersion') or (re.search(r'models/([^:]+):', url) or [None, ''])[1]
        pin, pout = _gem_price(model)
        tin, tout = u.get('promptTokenCount') or 0, (u.get('candidatesTokenCount') or 0) + (u.get('thoughtsTokenCount') or 0)
        record('gemini', tin / 1e6 * pin + tout / 1e6 * pout, tin + tout, f'{model}: {tin} in, {tout} out', est=True)
    elif 'api.anthropic.com' in url:
        u = d.get('usage') or {}
        if not u:
            return
        pin, pout = _claude_price(d.get('model'))
        cin, cread = u.get('cache_creation_input_tokens') or 0, u.get('cache_read_input_tokens') or 0
        tin, tout = u.get('input_tokens') or 0, u.get('output_tokens') or 0
        usd = (tin + cin * 1.25 + cread * 0.1) / 1e6 * pin + tout / 1e6 * pout
        record('claude', usd, tin + cin + cread + tout, f"{d.get('model')}: {tin + cin + cread} in, {tout} out", est=True)


if not getattr(urllib.request, '_cost_hooked', False):
    _orig_urlopen = urllib.request.urlopen

    def _urlopen(url, *a, **k):
        raw = _orig_urlopen(url, *a, **k)
        u = url.full_url if isinstance(url, urllib.request.Request) else str(url)
        if not (('generativelanguage.googleapis.com' in u and ':generateContent' in u) or 'api.anthropic.com/v1/messages' in u):
            return raw
        try:
            body = raw.read()
        finally:
            raw.close()
        _price_answer(u, body)
        return _Resp(raw, body)
    urllib.request.urlopen = _urlopen
    urllib.request._cost_hooked = True


# ---------------- read ----------------
def rows():
    out = []
    if os.path.exists(LEGACY):
        try:
            for r in csv.DictReader(open(LEGACY)):
                try:
                    t = datetime.datetime.fromisoformat(r['time']).timestamp()
                except Exception:
                    continue
                usd, svc = float(r.get('usd') or 0), r.get('service')
                if svc == 'elevenlabs' and not usd and r.get('credits'):
                    usd = float(r['credits'] or 0) / 1000 * EL_USD_PER_1K
                out.append(dict(t=t, service=svc, usd=usd, units=r.get('credits'), note=r.get('note') or '', user=None, tab=None, ref=None,
                                est=svc == 'elevenlabs', legacy=True))
        except Exception:
            pass
    if os.path.exists(LEDGER):
        for line in open(LEDGER):
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def today_usd(service=None):
    d0 = datetime.datetime.combine(datetime.date.today(), datetime.time()).timestamp()
    return round(sum(r['usd'] for r in rows() if r['t'] >= d0 and (service is None or r['service'] == service)), 2)


# legacy notes name the project too: "talk 1115-0834-4d47 take 3", "iteration image 1116-0347-249d", "native image ..."
NOTE_REF = [(r'^talk (\S+)', 'talk'), (r'^scenes (\S+)', 'sc'), (r'^iteration image (\S+)', 'iter'), (r'^native image (\S+)', 'native'),
            (r'^presell image (\S+)', 'pre'), (r'^mult (\S+)', 'mult'), (r'^render (\S+)', 'jobs'), (r'^montage \S+ (\S+)', 'montage')]


def _ref_of(r):
    if r.get('ref'):
        return r.get('tab'), r['ref']
    for pat, tab in NOTE_REF:
        m = re.match(pat, r.get('note') or '')
        if m:
            return tab, m.group(1)
    return r.get('tab'), None


_TCACHE = {}


_CODES = {'t': 0, 'm': {}}


def _codes():
    if time.time() - _CODES['t'] > 300:
        try:
            _CODES['m'] = {r['id']: r.get('batch') or '' for r in json.load(open(DATA + '/roadmap.json'))['rows']}
            _CODES['m'].update({'_names': {r.get('batch'): r.get('concept') for r in json.load(open(DATA + '/roadmap.json'))['rows']}})
        except Exception:
            _CODES['m'] = {}
        _CODES['t'] = time.time()
    return _CODES['m']


def title_of(tab, i):
    """(title, link, concept code) for a project id; looked up once and cached"""
    k = (tab, i)
    if k in _TCACHE and time.time() - _TCACHE[k][1] < 600:
        return _TCACHE[k][0]
    out = (i, '', '')
    try:
        b = os.path.basename(i)
        cand = {'talk': [('talk', 'talk.json')], 'sc': [('talk', 'talk.json')], 'drama': [('dramas', 'drama.json')],
                'native': [('native', 'native.json')], 'pre': [('presell', '*.json')], 'ps': [('presell', '*.json')],
                'songad': [('songads', 'song.json')], 'sg': [('songads', 'song.json')], 'iter': [('iter', 'it.json')],
                'jobs': [('jobs', 'job.json')], 'launch': [('launch', 'job.json')], 'mult': [('mult', '*.json')]}.get(tab, [])
        for d, f in cand:
            ps = glob.glob(f'{DATA}/{d}/{b}/{f}')
            if not ps:
                continue
            j = json.load(open(ps[0]))
            if tab == 'launch':
                title = ', '.join(x.get('name', '') for x in j.get('prefill') or []) or ', '.join(x.get('adset_name', '') for x in j.get('sets') or [])
            else:
                hl = j.get('headline')
                title = (j.get('title') or (j.get('ad') or {}).get('title') or (j.get('script') or {}).get('title')
                         or (hl.get('headline') if isinstance(hl, dict) else None) or str(j.get('concept') or j.get('focus') or '')[:70])
            title = title or b
            mode = j.get('mode')
            link = {'talk': {'ugc': '/yapper?p=', 'podcast': '/podcast?p=', 'scenes': '/drama?p='}.get(mode, '/yapper?p=') + b,
                    'sc': '/drama?p=' + b, 'drama': '/animation#' + b, 'native': '/native#' + b,
                    'pre': f"/{j.get('kind') or 'advertorial'}#{b}", 'ps': f"/{j.get('kind') or 'advertorial'}#{b}",
                    'songad': '/song#' + b, 'sg': '/song#' + b, 'iter': '/iterations#' + b, 'jobs': '/#edit=' + b,
                    'launch': '/launch?job=' + b}.get(tab, '')
            cid = j.get('concept_id') or ((j.get('brief') or {}).get('concept_id') if isinstance(j.get('brief'), dict) else '') or ''
            cid = _codes().get(cid, cid)                       # roadmap row id -> its code (C001)
            m = re.match(r'^\s*([CBNSUER]\d{2,3})\s*[·:\-]\s*', str(title))
            if m:                                              # "C001 · It Was Never..." -> code chip + clean title
                cid, title = cid if re.match(r'^[A-Z]\d{2,3}$', cid or '') else m.group(1), str(title)[m.end():]
            if not re.match(r'^[A-Z]\d{2,3}$', cid or ''):
                m = re.search(r'\b([C]\d{3})\b', str(title))
                cid = m.group(1) if m else ''
            out = (str(title).strip()[:90] or b, link, cid)
            break
    except Exception:
        pass
    _TCACHE[k] = (out, time.time())
    return out


def _launched_ads(since):
    n = 0
    for p in glob.glob(DATA + '/launch/*/job.json'):
        try:
            if os.path.getmtime(p) < since:
                continue
            j = json.load(open(p))
            for s in j.get('sets') or []:
                for a in s.get('plan') or []:
                    if a.get('ad_id') and (j.get('created') or 0) >= since - 86400 * 2:
                        n += 1
        except Exception:
            pass
    return n


SHORT = {'kie': 'Kie', 'gemini': 'Gemini', 'claude': 'Claude', 'elevenlabs': 'ElevenLabs', 'fal': 'fal', 'higgsfield': 'Higgsfield'}
SERVICE_NAME = {'kie': 'Kie (images, video, talking takes, songs)', 'gemini': 'Gemini (reading ads, writing, images)',
                'claude': 'Claude (copywriting)', 'elevenlabs': 'ElevenLabs (voiceovers)', 'fal': 'fal (video tools)',
                'higgsfield': 'Higgsfield'}


def _who(r):
    """person key for a ledger row"""
    return r.get('user') or ('_before' if r.get('legacy') else '_system')


def summary(days, people, who=None):
    names = dict(people, _before='Before tracking', _system='Background jobs')
    now = time.time()
    if days == 'today':
        since = datetime.datetime.combine(datetime.date.today(), datetime.time()).timestamp()
        nd = 1
    elif days == 'all':
        since, nd = 0, None
    else:
        nd = int(days)
        since = datetime.datetime.combine(datetime.date.today() - datetime.timedelta(days=nd - 1), datetime.time()).timestamp()
    ALL = [r for r in rows() if r['t'] >= since and r.get('usd')]
    if nd is None:
        first = min((r['t'] for r in ALL), default=now)
        nd = max(1, (datetime.date.today() - datetime.date.fromtimestamp(first)).days + 1)
        since = datetime.datetime.combine(datetime.date.fromtimestamp(first), datetime.time()).timestamp()
    # people first (always over everyone, sorted by usage), then everything else for the chosen person
    ppl = {}
    for r in ALL:
        k = _who(r)
        x = ppl.setdefault(k, dict(key=k, name=names.get(k, k), usd=0.0, svc={}, refs=set()))
        x['usd'] += r['usd']
        x['svc'][r['service']] = x['svc'].get(r['service'], 0) + r['usd']
        tab, ref = _ref_of(r)
        if ref:
            x['refs'].add((tab, ref))
    total_all = sum(x['usd'] for x in ppl.values()) or 1
    people_out = sorted([dict(key=x['key'], name=x['name'], usd=round(x['usd'], 2), share=round(x['usd'] / total_all, 3), ads=len(x['refs']),
                              main=SHORT.get(max(x['svc'], key=x['svc'].get), '')) for x in ppl.values()], key=lambda x: -x['usd'])
    R = [r for r in ALL if not who or _who(r) == who]
    total = sum(r['usd'] for r in R)
    day0 = datetime.date.fromtimestamp(since)
    daily = {(day0 + datetime.timedelta(days=k)).isoformat(): 0.0 for k in range(nd)}
    by_svc, by_proj = {}, {}
    for r in R:
        d = datetime.date.fromtimestamp(r['t']).isoformat()
        if d in daily:
            daily[d] += r['usd']
        by_svc[r['service']] = by_svc.get(r['service'], 0) + r['usd']
        u = names.get(_who(r), _who(r))
        tab, ref = _ref_of(r)
        p = by_proj.setdefault((tab or '', ref or ''), dict(usd=0.0, users={}, svc={}))
        p['usd'] += r['usd']
        p['users'][u] = p['users'].get(u, 0) + r['usd']
        p['svc'][r['service']] = p['svc'].get(r['service'], 0) + r['usd']
    projects = []
    cn = _codes().get('_names', {})
    for (tab, ref), p in by_proj.items():
        if ref:
            title, link, cid = title_of(tab, ref)
        else:
            title, link, cid = ('Not tied to one ad' if not tab else f'{TABS.get(tab, tab)}: general'), '', ''
        projects.append(dict(tab=TABS.get(tab, tab or 'Other'), title=title, link=link, concept=cid, concept_name=cn.get(cid, ''),
                             usd=round(p['usd'], 2), who=max(p['users'], key=p['users'].get),
                             main=SHORT.get(max(p['svc'], key=p['svc'].get), max(p['svc'], key=p['svc'].get))))
    projects.sort(key=lambda x: -x['usd'])
    ads = _launched_ads(since) if not who else None
    est = sum(r['usd'] for r in R if r.get('est'))
    return dict(total=round(total, 2), total_all=round(sum(x['usd'] for x in ppl.values()), 2), per_day=round(total / nd, 2), days=nd, launched_ads=ads, who=who,
                per_ad=round(total / ads, 2) if ads else None, est_share=round(est / total, 3) if total else 0,
                daily=[dict(d=k, usd=round(v, 2)) for k, v in daily.items()],
                services=sorted([dict(k=k, name=SERVICE_NAME.get(k, k), usd=round(v, 2)) for k, v in by_svc.items()], key=lambda x: -x['usd']),
                people=people_out, projects=projects[:200], tracked_since=_tracked_since())


def _tracked_since():
    try:
        with open(LEDGER) as f:
            return json.loads(f.readline())['t']
    except Exception:
        return None


@router.get('/api/costs')
def r_costs(req: Request, days: str = '7', who: str = ''):
    _ctx['need_owner'](req)
    if days not in ('today', 'all') and not days.isdigit():
        raise HTTPException(400, 'days: today, 7, 30 or all')
    return summary(days, _ctx['people'](), who or None)


@router.get('/costs', response_class=HTMLResponse)
def r_page(req: Request):
    if not _ctx['authed'](req):
        return RedirectResponse('/login')
    _ctx['need_owner'](req)
    return open(os.path.join(APP, 'costs.html')).read()
