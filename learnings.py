"""11-13 Benson: a daily 10 AM task reads everything new in the Grokbot Drive folders (native swipes, TrendTrack DR video swipes,
market research, product research), runs it through Zakaria's system and "applies everything to the ad generator".
This is where it lands: dated, typed learnings (hooks, angles, VOC language, objections, formats...) that every writer in the app
reads when it writes (Native, Listicle/Advertorial, Voiceover hooks, Yapper/Podcast scripts, Drama outlines, Animation, Song).
Same scoped key as the native framework ingest (x-fw-key)."""
import os, json, time, hmac, threading
from fastapi import APIRouter, Request, HTTPException

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
F = DATA + '/learnings.json'
_L = threading.Lock()
KINDS = ('hook', 'angle', 'language', 'objection', 'desire', 'mechanism', 'proof', 'offer', 'format', 'structure', 'visual', 'avoid')
FOR = ('all', 'native', 'page', 'video', 'song')
MAX = 300


def load():
    try:
        return json.load(open(F))
    except Exception:
        return dict(items=[], runs=[])


def block(fmt='all', n=26, chars=3800):
    """the prompt section every writer appends: newest learnings that apply to this format, grouped by kind"""
    d = load()
    its = [x for x in d.get('items', []) if x.get('for', 'all') in ('all', fmt) and not x.get('off')]
    if not its:
        return ''
    its.sort(key=lambda x: (-(x.get('weight') or 1), -(x.get('t') or 0)))
    out, size = {}, 0
    for x in its[:n]:
        line = '- ' + x['text'].strip() + (f" (seen in: {x['source']})" if x.get('source') else '')
        if size + len(line) > chars:
            break
        out.setdefault(x.get('kind', 'angle'), []).append(line)
        size += len(line)
    names = dict(hook='Hooks that are working now', angle='Angles', language='Customer and winner language to borrow',
                 objection='Objections to answer', desire='Desires and fears', mechanism='Mechanism framing', proof='Proof that lands',
                 offer='Offer and close patterns', format='Formats winning right now', structure='Structures and pacing',
                 visual='Visual patterns', avoid='Avoid (seen failing or overused)')
    body = '\n'.join(f"{names.get(k, k)}:\n" + '\n'.join(v) for k, v in out.items())
    return ("\n\nFRESH LEARNINGS (from the daily swipe and research review through Zakaria's system; use what fits THIS ad, "
            "never copy competitor lines verbatim, never break the Celani claim rules):\n" + body + '\n')


def _key_ok(req):
    import natfw
    return hmac.compare_digest(req.headers.get('x-fw-key', ''), natfw.key())


@router.post('/api/learnings/ingest')
async def r_ingest(req: Request):
    if not _key_ok(req):
        raise HTTPException(401, 'x-fw-key')
    b = await req.json()
    src = str(b.get('source') or '')[:200]
    new = []
    for x in b.get('items') or []:
        if not isinstance(x, dict) or not str(x.get('text') or '').strip():
            continue
        k = str(x.get('kind') or 'angle').lower()
        fr = str(x.get('for') or 'all').lower()
        new.append(dict(text=str(x['text']).strip()[:400], kind=k if k in KINDS else 'angle', **{'for': fr if fr in FOR else 'all'},
                        source=str(x.get('source') or src)[:160], weight=max(1, min(3, int(x.get('weight') or 1))),
                        date=str(b.get('date') or time.strftime('%Y-%m-%d')), t=time.time()))
    if not new:
        raise HTTPException(400, 'items: [{text, kind, for, source, weight}]')
    with _L:
        d = load()
        seen = {x['text'].lower() for x in d['items']}
        add = [x for x in new if x['text'].lower() not in seen]
        d['items'] = (d['items'] + add)[-MAX:]
        d.setdefault('runs', []).append(dict(date=str(b.get('date') or ''), source=src, added=len(add), summary=str(b.get('summary') or '')[:600]))
        d['runs'] = d['runs'][-60:]
        json.dump(d, open(F + '.tmp', 'w'), indent=1)
        os.replace(F + '.tmp', F)
    return dict(added=len(add), skipped_duplicates=len(new) - len(add), total=len(d['items']))


@router.get('/api/learnings')
def r_list(req: Request):
    if not (_key_ok(req) or _ctx['authed'](req)):
        raise HTTPException(401)
    d = load()
    return dict(total=len(d['items']), runs=d.get('runs', [])[-10:], items=d['items'][-120:])


@router.post('/api/learnings/off')
async def r_off(req: Request):
    """switch a learning off (it stays stored) - for the app"""
    _ctx['need'](req)
    b = await req.json()
    with _L:
        d = load()
        for x in d['items']:
            if x['text'] == b.get('text'):
                x['off'] = not b.get('on', False)
        json.dump(d, open(F, 'w'), indent=1)
    return dict(ok=True)
