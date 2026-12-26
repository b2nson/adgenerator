"""Concept Roadmap: the creative testing tracker (modeled on Benson's Concept Roadmap sheet, Creatives tab).

Rows live in /data/roadmap.json. Review date is always launch date + 5 days, computed here, never typed.
Browser routes need the login cookie; scheduled tasks can use the same routes with header x-key (INGEST_KEY).
"""
import os, json, uuid, threading, datetime, hmac
from fastapi import APIRouter, Request, HTTPException

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
PATH = DATA + '/roadmap.json'
_lock = threading.Lock()
REVIEW_DAYS = 5

FIELDS = ['status', 'batch', 'week', 'launch', 'review', 'creator', 'product', 'concept', 'avatar', 'persona', 'angle',
          'awareness', 'brief', 'why', 'format', 'type', 'result', 'learnings',
          'angle_full', 'why_full', 'parent']   # parent: the C### an iteration batch iterates on (11-17)   # 11-17: angle shown as 1 sentence; the long version stays here for the copy tabs
REQUIRED = ('avatar', 'angle', 'awareness')   # every brief needs these three
TAB_FORMATS = {'/': 'Voiceover', '/drama': 'Drama', '/scenes': 'Drama', '/native': 'Native', '/song': 'Song',
               '/ugc': 'Yapper', '/yapper': 'Yapper', '/podcast': 'Podcast', '/multiplier': 'Multiplier'}


def init(need, authed):
    _ctx['need'] = need
    _ctx['authed'] = authed


def _need(req: Request):
    k = os.environ.get('INGEST_KEY', '')
    if k and hmac.compare_digest(req.headers.get('x-key', ''), k):
        return
    _ctx['need'](req)


def _load():
    try:
        return json.load(open(PATH))
    except Exception:
        return {'rows': []}


def _save(d):
    _sort(d['rows'])
    tmp = PATH + '.tmp'
    json.dump(d, open(tmp, 'w'), indent=1)
    os.replace(tmp, PATH)


FIRST_WEEK = datetime.date(2026, 11, 16)   # 11-17 Benson: "fix week #" -> Week 1 = the first roadmap test week (Mon 11/16)


def week_no(day):
    mon = day - datetime.timedelta(days=day.weekday())
    return (mon - FIRST_WEEK).days // 7 + 1


def _derive(r, relaunch=False):
    """Review date = launch + 5 days. Week # = test week of the launch date (Week 1 = week of Mon 2026-11-16), always derived."""
    try:
        d = datetime.date.fromisoformat((r.get('launch') or '')[:10])
        r['review'] = (d + datetime.timedelta(days=REVIEW_DAYS)).isoformat()
        r['week'] = str(week_no(d))
    except Exception:
        r['review'] = ''
        r['week'] = ''
    return r


def _code_key(r):
    b = str(r.get('batch') or '')
    return (0, int(b[1:])) if b[:1] == 'C' and b[1:].isdigit() else (1, 0)


def _sort(rows):
    """11-17 Benson: numbered from the first batch down (C001 at the top)."""
    rows.sort(key=_code_key)
    return rows


def _clean(src, old=None):
    r = dict(old or {})
    for f in FIELDS:
        if f in src and f != 'review':
            v = src[f]
            r[f] = '' if v is None else str(v)[:4000]
    for f in FIELDS:
        r.setdefault(f, '')
    if isinstance(src.get('context'), dict):
        r['context'] = src['context']
    r['id'] = (old or {}).get('id') or src.get('id') or uuid.uuid4().hex[:10]
    r['updated'] = datetime.datetime.utcnow().isoformat(timespec='seconds') + 'Z'
    relaunch = 'launch' in src and 'week' not in src and (old or {}).get('launch') != r.get('launch')
    return _derive(r, relaunch)


@router.get('/api/roadmap')
def r_list(req: Request):
    _need(req)
    d = _load()
    d['rows'] = _sort([_derive(r) for r in d['rows']])
    return {'rows': d['rows'], 'review_days': REVIEW_DAYS}


@router.put('/api/roadmap/row')
async def r_upsert(req: Request):
    _need(req)
    b = await req.json()
    with _lock:
        d = _load()
        rid = b.get('id')
        for i, r in enumerate(d['rows']):
            if rid and r.get('id') == rid:
                d['rows'][i] = _clean(b, r)
                _save(d)
                return d['rows'][i]
        if not str(b.get('batch') or '').strip():
            b['batch'] = _next_code(d['rows'])          # every new concept gets the next C### so the list stays in order
        r = _clean(b)
        if b.get('_top'):
            d['rows'].insert(0, r)
        else:
            d['rows'].append(r)
        _save(d)
        return r


@router.post('/api/roadmap/rows')
async def r_bulk(req: Request):
    """Add several rows at once (used by the Sunday picks task). Rows whose batch matches an existing row update it."""
    _need(req)
    b = await req.json()
    rows = b.get('rows') or []
    out = {'added': 0, 'updated': 0}
    with _lock:
        d = _load()
        by_batch = {r.get('batch'): i for i, r in enumerate(d['rows']) if r.get('batch')}
        for src in rows:
            k = src.get('batch')
            if k and k in by_batch:
                i = by_batch[k]
                d['rows'][i] = _clean(src, d['rows'][i]); out['updated'] += 1
            else:
                d['rows'].append(_clean(src)); out['added'] += 1
                if k:
                    by_batch[k] = len(d['rows']) - 1
        _save(d)
    return out


@router.delete('/api/roadmap/row/{rid}')
def r_delete(rid: str, req: Request):
    _need(req)
    with _lock:
        d = _load()
        n = len(d['rows'])
        d['rows'] = [r for r in d['rows'] if r.get('id') != rid]
        if len(d['rows']) == n:
            raise HTTPException(404, 'no such row')
        _save(d)
    return {'ok': True}


def _missing(r):
    return [f for f in REQUIRED if not str(r.get(f) or '').strip()]


@router.get('/api/roadmap/concepts')
def r_concepts(req: Request):
    """One entry per concept (batch code) for the pickers on every tab. Rows sharing a batch are creatives of one concept."""
    _need(req)
    d = _load()
    by = {}
    for r in d['rows']:
        key = r.get('batch') or r.get('id')
        cur = by.get(key)
        if cur is None or (not cur.get('context') and r.get('context')):
            by[key] = r
    out = []
    for key, r in by.items():
        out.append(dict(id=r.get('id', ''), batch=r.get('batch', ''), concept=r.get('concept', ''), avatar=r.get('avatar', ''),
                        angle=r.get('angle_full') or r.get('angle', ''), awareness=r.get('awareness', ''), persona=r.get('persona', ''),
                        status=r.get('status', ''), has_context=bool(r.get('context')), missing=_missing(r),
                        creatives=sum(1 for x in d['rows'] if (x.get('batch') or x.get('id')) == key and x.get('format'))))
    out.sort(key=lambda x: x['batch'] or 'zzz', reverse=True)
    return {'concepts': out}


@router.get('/api/roadmap/row/{rid}')
def r_get(rid: str, req: Request):
    _need(req)
    for r in _load()['rows']:
        if r.get('id') == rid:
            r = _derive(r)
            if r.get('angle_full'):                  # tabs write copy from the full angle, not the 1-line summary
                r = dict(r, angle=r['angle_full'], angle_short=r.get('angle'))
            return r
    raise HTTPException(404, 'no such row')


@router.post('/api/roadmap/use')
async def r_use(req: Request):
    """Write-back when a creative is rendered or launched from a concept: one row per creative.
    The concept's blank-format row is claimed first; a row with the same format is updated; otherwise the concept row is copied."""
    _need(req)
    b = await req.json()
    fmt = (b.get('format') or '').strip()
    with _lock:
        d = _load()
        base = next((r for r in d['rows'] if r.get('id') == b.get('id')), None)
        if not base:
            raise HTTPException(404, 'no such concept')
        key = base.get('batch') or base.get('id')
        sib = [r for r in d['rows'] if (r.get('batch') or r.get('id')) == key]
        tgt = None
        if fmt:
            tgt = next((r for r in sib if r.get('format') == fmt), None) or next((r for r in sib if not r.get('format')), None)
        else:
            tgt = base
        if tgt is None:
            src = {k: v for k, v in base.items() if k not in ('id', 'result', 'learnings', 'launch', 'review', 'week', 'format')}
            src['context'] = base.get('context')
            tgt = _clean(src)
            d['rows'].insert(d['rows'].index(sib[-1]) + 1, tgt)
        upd = {}
        if fmt:
            upd['format'] = fmt
        if b.get('creator'):
            upd['creator'] = b['creator']
        if b.get('launched') and not tgt.get('launch'):
            upd['launch'] = b['launched'][:10]
        if tgt.get('status') in ('', None, 'Learning'):
            upd['status'] = 'Working'
        i = d['rows'].index(tgt)
        d['rows'][i] = _clean(upd, tgt)
        _save(d)
        return d['rows'][i]


def _next_code(rows):
    n = 0
    for r in rows:
        b = str(r.get('batch') or '')
        if b[:1] == 'C' and b[1:].isdigit():
            n = max(n, int(b[1:]))
    return 'C%03d' % (n + 1)


TYPE_LABEL = {'IDEA': '💡 Ideation', 'ITER': '🔄 Iteration', 'IMIT': '🎭 Imitation'}


def new_batch_from(base, rows, typ):
    """11-17 Benson: "a iteration should get their own row" / "iterations are a separate batch".
    A new row with the next C### code that copies everything from the concept except results."""
    keep = {k: v for k, v in base.items() if k not in ('id', 'batch', 'result', 'learnings', 'launch', 'review', 'week', 'meta',
                                                         'format', 'status', 'updated', 'creator', 'parent', 'type')}
    keep.update(batch=_next_code(rows), parent=base.get('batch', ''), type=TYPE_LABEL.get(typ, typ), status='Working')
    return _clean(keep)


def build_context(avatar, angle, awareness, name=''):
    """Manual Brief: build the same context a scheduled brief carries, straight from the Research Map."""
    import re
    import scriptgen
    st = scriptgen.research_store()
    names = {a['id']: a['name'] for a in st.get('avatars', [])}
    if avatar not in names:
        raise HTTPException(400, 'pick a research avatar')
    words = set(re.findall(r'[a-z]{4,}', (angle or '').lower())) - {'that', 'this', 'with', 'they', 'their', 'from', 'have', 'what', 'when', 'your'}
    items = [it for it in st['items'] if it.get('avatar') == avatar]

    def rel(it):
        hay = (it.get('theme', '') + ' ' + ' '.join(q.get('t', '') for q in it.get('quotes', [])[:20])).lower()
        return sum(1 for w in words if w in hay)

    def top(lens, k):
        xs = [it for it in items if it.get('lens') == lens]
        xs.sort(key=lambda it: (-rel(it), -(it.get('n') or 0)))
        return xs[:k]

    def q1(it, used):
        for q in sorted(it.get('quotes', []), key=lambda q: -(q.get('up') or 0)):
            t = ' '.join((q.get('t') or '').split())
            if 20 < len(t) < 170 and t not in used:
                used.add(t)
                return dict(t=t, src=q.get('src') or 'thread', theme=it.get('theme'), n=it.get('n'))
        return None

    used = set()
    quotes = []
    for lens in ('desires', 'fears', 'triggers', 'failed', 'emotions', 'language'):
        for it in top(lens, 1):
            q = q1(it, used)
            if q:
                quotes.append(q)
    tables = {}
    for title, lens, k in (('Failed solutions', 'failed', 6), ('Objections', 'objections', 5), ('Beliefs', 'beliefs', 5),
                           ('Fears', 'fears', 5), ('Behaviors', 'behaviors', 5), ('Triggers', 'triggers', 4)):
        rows = []
        for it in top(lens, k):
            q = q1(it, used)
            rows.append(dict(theme=it.get('theme'), n=it.get('n') or 0, q=q['t'] if q else ''))
        tables[title] = rows
    des = top('desires', 1)
    fea = top('fears', 1)
    emo = top('emotions', 1)
    bel = top('beliefs', 1)
    return dict(code='', name=name or angle[:60], avatar=avatar, avatar_name=names[avatar], persona='', awareness=awareness,
                core=(des[0]['theme'] + ' (n=%s)' % des[0].get('n')) if des else '',
                belief=(bel[0]['theme'] + ' (n=%s)' % bel[0].get('n')) if bel else '',
                big_idea=angle, emotion=emo[0]['theme'] if emo else '',
                sheet=[['Avatar', names[avatar]], ['Angle', angle], ['Awareness', awareness],
                       ['Core desire', (des[0]['theme'] + ' (n=%s)' % des[0].get('n')) if des else ''],
                       ['Core fear', (fea[0]['theme'] + ' (n=%s)' % fea[0].get('n')) if fea else '']],
                lead=angle, quotes=quotes, tables=tables, hooks=[], angles=[], watchouts=[], manual=True)


@router.post('/api/roadmap/manual')
async def r_manual(req: Request):
    """Manual Brief: avatar + angle + awareness are required; the research context is built from the map and saved as a roadmap row."""
    _need(req)
    b = await req.json()
    miss = [f for f in REQUIRED if not str(b.get(f) or '').strip()]
    if miss:
        raise HTTPException(400, 'every brief needs ' + ', '.join(miss))
    import asyncio
    ctx = await asyncio.to_thread(build_context, b['avatar'], b['angle'], b['awareness'], b.get('concept', ''))
    with _lock:
        d = _load()
        code = _next_code(d['rows'])
        ctx['code'] = code
        r = _clean(dict(status='Working', batch=code, concept=b.get('concept') or b['angle'][:60], avatar=b['avatar'],
                        persona=b.get('persona', ''), angle=b['angle'], awareness=b['awareness'], type='💡 Ideation',
                        why='Manual brief built from the Research Map.', context=ctx))
        d['rows'].insert(0, r)
        _save(d)
        return r
