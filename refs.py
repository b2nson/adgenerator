"""11-14 Benson: "if i tell it to make a yapper ad it should watch the yapper video ads in the google drive folder as a reference before making it".
Reference library: winning ads per format from the Grokbot TrendTrack DR Swipes folders (Grokbot's breakdown doc per ad: hook, verbatim script,
beat map, how it's shot, why it works) plus a "watched" breakdown (Gemini watching the actual video: delivery, pacing, cuts, what makes it feel
organic). Every writer for that format gets the top references in its prompt, so a new ad is modelled on how the winners are built.
Filled by the daily 10 AM swipe task (POST /api/refs/ingest, x-fw-key) and readable by Grokbot (/api/grok/refs)."""
import os, re, json, time, hmac, threading, urllib.request
from fastapi import APIRouter, Request, HTTPException

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
F = DATA + '/refs.json'
_L = threading.Lock()
FORMATS = ('yapper', 'podcast', 'voiceover', 'drama', 'animation', 'song', 'whiteboard', 'minidoc', 'native', 'static', 'other')
# Grokbot TrendTrack DR Swipes folder number -> app format
FOLDERS = {'09': 'yapper', '04': 'podcast', '05': 'animation', '12': 'whiteboard', '13': 'minidoc'}
KEEP = {'5': 'format', '6': 'hook', '7': 'script', '8': 'beats', '9': 'shot', '10': 'offer', '12': 'why'}


def load():
    try:
        return json.load(open(F))
    except Exception:
        return dict(items=[], notes={})


def _save(d):
    json.dump(d, open(F + '.tmp', 'w'), indent=1)
    os.replace(F + '.tmp', F)


def _doc_id(u):
    m = re.search(r'/d/([A-Za-z0-9_-]{20,})', u or '')
    return m.group(1) if m else ''


def fetch_doc(url):
    """Grokbot's breakdown docs are link-shared Google Docs: plain-text export, no login"""
    did = _doc_id(url)
    if not did:
        return ''
    req = urllib.request.Request(f'https://docs.google.com/document/d/{did}/export?format=txt', headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=40).read().decode('utf-8', 'ignore').lstrip('﻿')


def parse_doc(t):
    """split the breakdown doc on its numbered sections ('6. Hook (first 3 seconds)')"""
    out, cur, buf = {}, None, []
    for line in (t or '').splitlines():
        m = re.match(r'^[^\w]*?(\d{1,2})\\?\.\s+[A-Z]', line)
        if m and len(line) < 80:
            if cur:
                out[cur] = '\n'.join(buf).strip()
            cur, buf = KEEP.get(m.group(1)), []
            continue
        if cur:
            buf.append(line)
    if cur:
        out[cur] = '\n'.join(buf).strip()
    for k in list(out):
        out[k] = re.sub(r'\n{3,}', '\n\n', re.sub(r'[ \t]+\n', '\n', out[k]))
    return out


def _days(title, d):
    m = re.search(r'(\d+)\s*d\b', title or '')
    return int(d.get('days') or (m.group(1) if m else 0) or 0)


def block(fmt, n=3, chars=9500):
    """prompt section: the top winning references for this format"""
    d = load()
    its = [x for x in d['items'] if x.get('format') == fmt and not x.get('off')]
    if not its:
        return ''
    its.sort(key=lambda x: (-(x.get('weight') or 1), -(x.get('days') or 0), -(x.get('reuse') or 0)))
    per = max(1500, (chars - 1200) // min(n, len(its)))
    parts = []
    for i, x in enumerate(its[:n], 1):
        s = x.get('sections') or {}
        p = [f"REFERENCE {i}: {x['title']} (still running after {x.get('days') or '?'} days" + (f", {x['reuse']} copies" if x.get('reuse') else '') + ')']
        if s.get('hook'):
            p.append('Hook:\n' + s['hook'][:500])
        if s.get('beats'):
            p.append('Beat map:\n' + s['beats'][:900])
        if x.get('watch'):
            p.append('How it is delivered and shot (watched):\n' + x['watch'][:1400])
        if s.get('why'):
            p.append('Why it works:\n' + s['why'][:450])
        if s.get('script'):
            p.append('Opening of the spoken script (for rhythm only, never reuse a line):\n' + s['script'][:550])
        parts.append('\n'.join(p)[:per])
    notes = (d.get('notes') or {}).get(fmt, '')
    return ("\n\nREFERENCE ADS (the winning " + fmt + " ads from Benson's swipe folder, still running, so proven). Before you write, study how "
            "they are built and model the new Celani ad on their STRUCTURE, beat order and timing, hook mechanics, pacing, delivery and what makes "
            "them feel organic. Adapt it to the concept card and the real research. Never copy their lines, products, numbers, reviews, experts or "
            "scarcity; their claims are theirs, and the Celani claim rules always win.\n"
            + (('PATTERNS ACROSS THE FOLDER:\n' + notes[:1100] + '\n\n') if notes else '') + '\n\n'.join(parts) + '\n')


def summary(fmt=None):
    d = load()
    return [dict(id=x['id'], format=x['format'], title=x['title'], days=x.get('days'), reuse=x.get('reuse'), video_url=x.get('video_url'),
                 doc_url=x.get('doc_url'), watched=bool(x.get('watch')), off=bool(x.get('off')))
            for x in d['items'] if not fmt or x['format'] == fmt]


def _key_ok(req):
    import natfw
    return hmac.compare_digest(req.headers.get('x-fw-key', ''), natfw.key())


@router.post('/api/refs/ingest')
async def r_ingest(req: Request):
    """{format, notes?, notes_doc_url?, items: [{title, doc_url, video_url, days?, reuse?, watch (what you saw watching the video), doc_text?}]}
    the app reads each breakdown doc itself; re-sending an ad updates it"""
    if not (_key_ok(req) or _ctx['authed'](req)):
        raise HTTPException(401, 'x-fw-key')
    b = await req.json()
    fmt = str(b.get('format') or '').lower()
    if fmt in FOLDERS:
        fmt = FOLDERS[fmt]
    if fmt not in FORMATS:
        raise HTTPException(400, f'format must be one of {FORMATS} (or a folder number {list(FOLDERS)})')
    new, errs = [], []
    for x in b.get('items') or []:
        title = str(x.get('title') or '').strip()
        if not title:
            continue
        txt = str(x.get('doc_text') or '')
        if not txt and x.get('doc_url'):
            try:
                txt = fetch_doc(x['doc_url'])
            except Exception as e:
                errs.append(f'{title}: could not read the doc ({e})')
        reuse = x.get('reuse')
        if not reuse:
            m = re.search(r'Creative reuse[^:]*:\**\s*(\d+)', txt)
            reuse = int(m.group(1)) if m else 0
        new.append(dict(id=_doc_id(x.get('doc_url')) or re.sub(r'\W+', '-', title.lower())[:60], format=fmt, title=title[:160],
                        days=_days(title, x), reuse=int(reuse or 0), video_url=str(x.get('video_url') or '')[:300], doc_url=str(x.get('doc_url') or '')[:300],
                        sections=parse_doc(txt), watch=str(x.get('watch') or '')[:4000], weight=max(1, min(3, int(x.get('weight') or 1))),
                        added=time.strftime('%Y-%m-%d')))
    notes = str(b.get('notes') or '')
    if not notes and b.get('notes_doc_url'):
        try:
            notes = fetch_doc(b['notes_doc_url'])
        except Exception as e:
            errs.append(f'notes: {e}')
    with _L:
        d = load()
        old = {x['id']: x for x in d['items']}
        for x in new:
            if x['id'] in old and not x['watch']:
                x['watch'] = old[x['id']].get('watch', '')
            old[x['id']] = x
        d['items'] = list(old.values())[-400:]
        if notes:
            d.setdefault('notes', {})[fmt] = notes[:4000]
        _save(d)
    return dict(added_or_updated=len(new), errors=errs, total_for_format=len([x for x in d['items'] if x['format'] == fmt]))


@router.get('/api/refs')
def r_list(req: Request, format: str = ''):
    if not (_key_ok(req) or _ctx['authed'](req)):
        raise HTTPException(401)
    return summary(format or None)


@router.post('/api/refs/off')
async def r_off(req: Request):
    _ctx['need'](req)
    b = await req.json()
    with _L:
        d = load()
        for x in d['items']:
            if x['id'] == b.get('id'):
                x['off'] = not b.get('on', False)
        _save(d)
    return dict(ok=True)
