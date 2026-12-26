"""11-13 Benson: "when i click a tab in the header it opens a dropdown menu where it says history and when i click history it shows
a grid of past generations. Apply this to all ad formats."
One endpoint lists past generations for any tab (title, snippet, date, open link) and one serves a cached thumbnail frame."""
import os, json, glob, subprocess
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()
_ctx = {}
DATA = os.environ.get('ADGEN_DATA', '/data')
DIRS = dict(voiceover=DATA + '/jobs', drama=DATA + '/talk', yapper=DATA + '/talk', podcast=DATA + '/talk', animation=DATA + '/dramas',
            native=DATA + '/native', advertorial=DATA + '/presell', listicle=DATA + '/presell', song=DATA + '/songads')
MAIN = dict(voiceover='job.json', drama='talk.json', yapper='talk.json', podcast='talk.json', animation='drama.json', native='native.json',
            advertorial='doc.json', listicle='doc.json', song='song.json')
TALK_MODE = dict(drama='scenes', yapper='ugc', podcast='podcast')


def _clip(t, n=170):
    t = ' '.join(str(t or '').split())
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0] + '…'


def _main(fmt, iid):
    p = f'{DIRS[fmt]}/{os.path.basename(iid)}/{MAIN[fmt]}'
    if not os.path.exists(p) and fmt in ('advertorial', 'listicle'):
        c = glob.glob(f'{DIRS[fmt]}/{os.path.basename(iid)}/*.json')
        p = c[0] if c else p
    return p


def _item(fmt, iid):
    p = _main(fmt, iid)
    d = json.load(open(p))
    t = d.get('created') or d.get('t') or os.path.getmtime(p)
    if isinstance(t, str):
        t = os.path.getmtime(p)
    mt = os.path.getmtime(p)
    if fmt == 'voiceover':
        title = d.get('title') or d.get('name') or iid
        snip = ' '.join([(d.get('hook') or {}).get('text', '')] + [l.get('text', '') for l in d.get('lines') or []])
        url, stat = f'/#edit={iid}', f"{len(d.get('lines') or [])} lines"
    elif fmt in TALK_MODE:
        if d.get('mode') != TALK_MODE[fmt]:
            return None
        title = d.get('title') or (d.get('concept') or '')[:60]
        snip = d.get('concept') or ((d.get('sc') or {}).get('brief'))
        url, stat = f'/{fmt}?p={iid}', f"{len(d.get('clips') or (d.get('sc') or {}).get('scenes') or [])} parts"
    elif fmt == 'animation':
        st = (d.get('brief') or {}).get('style') or ''
        if st not in ('pixar', 'clay', 'animation'):
            return None
        sc = d.get('script') or {}
        title = sc.get('title') or iid
        snip = (d.get('brief') or {}).get('idea') or ' '.join(s.get('line', '') or s.get('text', '') for s in (sc.get('shots') or [])[:4])
        done = sum(1 for v in (d.get('shots') or {}).values() if v.get('state') == 'done')
        url, stat = f'/animation#{iid}', f"{done}/{len(sc.get('shots') or [])} shots"
    elif fmt == 'native':
        a = d.get('ad') or {}
        title = a.get('title') or (d.get('angle') or {}).get('name') or 'diagnosis only'
        snip = a.get('copy') or ' '.join(b.get('text', '') for b in a.get('beats') or [] if isinstance(b, dict)) or d.get('focus')
        url, stat = f'/native#{iid}', f"{a.get('words') or 0} words" + (f" · {a.get('framework')}" if isinstance(a.get('framework'), str) else '')
    elif fmt in ('advertorial', 'listicle'):
        if d.get('kind') != fmt:
            return None
        pg = d.get('page') or {}
        title = (d.get('headline') or {}).get('headline') or (d.get('focus') or '')[:60] or 'untitled'
        snip = ' '.join(s.get('text', '') for s in (pg.get('sections') or [])[:2]) or d.get('focus')
        url, stat = f'/{fmt}#{iid}', f"{pg.get('words') or 0} words" + (f" · {d.get('avatar_name')}" if d.get('avatar_name') else '')
    elif fmt == 'song':
        if d.get('v') != 2:
            return None
        title = d.get('title') or (d.get('concept') or '')[:60] or 'untitled'
        snip = d.get('concept') or ' '.join(l.get('text', '') for l in (d.get('lines') or [])[:4])
        url, stat = f'/song#{iid}', f"{len([l for l in d.get('lines') or [] if l.get('text', '').strip()])} lines"
    else:
        return None
    return dict(id=iid, title=_clip(title, 120), snippet=_clip(snip), t=t, updated=mt, url=url, stat=stat,
                thumb=f'/api/history/thumb/{fmt}/{iid}' if _media(fmt, iid) else '')


def _media(fmt, iid):
    """best picture for the card: the finished video, else a used/first image, else any clip"""
    dd = f'{DIRS[fmt]}/{os.path.basename(iid)}'
    if not os.path.isdir(dd):
        return None
    if fmt in ('advertorial', 'listicle', 'native'):
        try:
            d = json.load(open(_main(fmt, iid)))
            ims = [v for v in (d.get('images') or {}).values() if v.get('state') == 'done' and v.get('file')]
            ims.sort(key=lambda v: (not v.get('use', True), v.get('slot') != 'hero'))
            for v in ims:
                if os.path.exists(f"{dd}/{v['file']}"):
                    return f"{dd}/{v['file']}"
        except Exception:
            pass
    vids = [f for f in glob.glob(dd + '/**/*.mp4', recursive=True) if os.path.getsize(f) > 20000]
    fin = [f for f in vids if os.path.basename(os.path.dirname(f)) == os.path.basename(dd) and 'piece' not in f]
    if fin:
        return max(fin, key=os.path.getmtime)
    ims = [f for f in glob.glob(dd + '/**/*.png', recursive=True) + glob.glob(dd + '/**/*.jpg', recursive=True) if not f.endswith('.thumb.jpg')]
    if ims:
        return min(ims, key=os.path.getmtime)
    return max(vids, key=os.path.getmtime) if vids else None


@router.get('/api/history/{fmt}')
def r_hist(req: Request, fmt: str):
    _ctx['need'](req)
    if fmt not in DIRS or not os.path.isdir(DIRS[fmt]):
        raise HTTPException(404, 'unknown tab')
    out = []
    for iid in sorted(os.listdir(DIRS[fmt]), reverse=True):
        try:
            it = _item(fmt, iid)
        except Exception:
            it = None
        if it:
            out.append(it)
        if len(out) >= 120:
            break
    out.sort(key=lambda x: -(x['updated'] or 0))
    return out


@router.get('/api/history/thumb/{fmt}/{iid}')
def r_thumb(req: Request, fmt: str, iid: str):
    _ctx['need'](req)
    if fmt not in DIRS:
        raise HTTPException(404)
    src = _media(fmt, iid)
    if not src:
        raise HTTPException(404)
    out = f'{DIRS[fmt]}/{os.path.basename(iid)}/.thumb.jpg'
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
        cmd = ['ffmpeg', '-y', '-loglevel', 'error']
        cmd += (['-ss', '1', '-i', src, '-frames:v', '1'] if src.endswith('.mp4') else ['-i', src])
        cmd += ['-vf', 'scale=480:-2', '-q:v', '5', out]
        r = subprocess.run(cmd, capture_output=True, timeout=60)
        if r.returncode != 0 and src.endswith('.mp4'):
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', src, '-frames:v', '1', '-vf', 'scale=480:-2', '-q:v', '5', out], timeout=60)
        if not os.path.exists(out):
            raise HTTPException(404)
    return FileResponse(out, headers={'Cache-Control': 'private, max-age=3600'})
