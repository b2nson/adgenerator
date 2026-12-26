"""11-18 Benson: "add a download assets column on the right. i want to be able to download ads and plop it into the advertorial/listicle maker"

GET /api/roadmap/assets/{rid}          zip of every ad in the row's ad sets: the image/video files plus one .txt of the copy per ad set
GET /api/roadmap/assets/{rid}?only=txt  just the copy .txt (what the Advertorial / Listicle "ad that sends traffic here" box reads best)

The .txt files are shaped for that box: headline on line 1, then the primary text, so read_ad pulls the headline and angle straight out.
Media is fetched from Meta (full-size image by hash, video source); if Meta will not give a video source the thumbnail goes in instead
and README.txt says so. Nothing is cached; every click reads the live ads.
"""
import os, re, json, zipfile, tempfile, urllib.request, urllib.parse
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from starlette.background import BackgroundTask

router = APIRouter()
_ctx = {}


def _slug(s, n=60):
    return (re.sub(r'[^A-Za-z0-9]+', '-', str(s or '')).strip('-') or 'ad')[:n]


def _row(rid):
    import roadmap as R
    for r in R._load()['rows']:
        if r.get('id') == rid or r.get('batch') == rid:
            return r
    raise HTTPException(404, 'no roadmap row with that id')


def _copy_of(c):
    oss = c.get('object_story_spec') or {}
    vd, ld = oss.get('video_data') or {}, oss.get('link_data') or {}
    afs = c.get('asset_feed_spec') or {}
    body = vd.get('message') or ld.get('message') or c.get('body') or ((afs.get('bodies') or [{}])[0].get('text')) or ''
    title = vd.get('title') or ld.get('name') or c.get('title') or ((afs.get('titles') or [{}])[0].get('text')) or ''
    link = ((vd.get('call_to_action') or {}).get('value') or {}).get('link') or ld.get('link') or c.get('link_url') or ''
    vid = vd.get('video_id') or c.get('video_id') or ((afs.get('videos') or [{}])[0].get('video_id'))
    h = ld.get('image_hash') or c.get('image_hash') or vd.get('image_hash') or ((afs.get('images') or [{}])[0].get('hash'))
    return dict(body=body.strip(), title=title.strip(), link=link, video_id=vid, image_hash=h,
                image_url=c.get('image_url') or ld.get('picture') or '', thumb=c.get('thumbnail_url') or vd.get('image_url') or '')


def _collect(r):
    import launch as L
    sets = (r.get('meta') or {}).get('adsets') or []
    if not sets:
        raise HTTPException(404, 'this concept has no ad sets in Ads Manager yet (Sync with Ads Manager first)')
    out = []
    for s in sets:
        ads = L.graph_all(f"{s['id']}/ads", dict(limit=200, fields='name,effective_status,creative{id,body,title,image_hash,image_url,'
                                                                    'video_id,thumbnail_url,link_url,object_story_spec,asset_feed_spec}'))
        out.append(dict(adset=s, ads=[dict(name=a.get('name'), status=a.get('effective_status'), **_copy_of(a.get('creative') or {})) for a in ads]))
    return out


def _txt(r, block):
    """one copy file per ad set: headline first, then primary text, as the maker's 'ad that sends traffic here' upload expects"""
    seen, parts = set(), []
    for a in block['ads']:
        key = (a['title'], a['body'])
        if not a['body'] or key in seen:
            continue
        seen.add(key)
        parts.append(a)
    if not parts:
        return ''
    top = parts[0]
    lines = [top['title'], '', top['body']]
    if len(parts) > 1:                                  # an ad set with more than one copy (rare): list the others under it
        for i, a in enumerate(parts[1:], 2):
            lines += ['', '', f'---------- COPY {i} ({a["name"]}) ----------', a['title'], '', a['body']]
    return '\n'.join(lines).strip() + '\n'


def _get(url, path):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=120) as resp, open(path, 'wb') as f:
        while True:
            b = resp.read(1 << 20)
            if not b:
                break
            f.write(b)


def _ext(url, default):
    m = re.search(r'\.(jpe?g|png|gif|webp|mp4|mov)(?:\?|$)', urllib.parse.urlparse(url).path + '?', re.I)
    return '.' + m.group(1).lower() if m else default


def _media(block, folder, z, notes, tmpd):
    import launch as L
    done = set()
    hashes = sorted({a['image_hash'] for a in block['ads'] if a['image_hash'] and not a['video_id']})
    urls = {}
    if hashes:
        try:
            for im in L.graph('GET', f'act_{L.ACCT}/adimages', dict(hashes=hashes, fields='hash,url,permalink_url')).get('data', []):
                urls[im['hash']] = im.get('url') or im.get('permalink_url')
        except Exception as e:
            notes.append(f'{folder}: could not look up full-size images ({str(e)[:80]}), used the preview size')
    n = 0
    for a in block['ads']:
        key = a['video_id'] or a['image_hash'] or a['image_url']
        if not key or key in done:
            continue
        done.add(key)
        n += 1
        tail = ' '.join(x.strip() for x in (a['name'] or '').split('|')[-2:])     # "PDP V1"
        base = f'{folder}/ad{n:02d}_{_slug(tail, 30)}'
        try:
            if a['video_id']:
                src = None
                try:
                    src = L.graph('GET', str(a['video_id']), dict(fields='source')).get('source')
                except Exception:
                    pass
                if src:
                    p = os.path.join(tmpd, f'v{n}')
                    _get(src, p)
                    z.write(p, base + '.mp4')
                    os.remove(p)
                    continue
                notes.append(f'{base}: Meta would not hand over the video file (the Page that owns it is not shared with the app), so this is the thumbnail')
                url = a['thumb']
            else:
                url = urls.get(a['image_hash']) or a['image_url'] or a['thumb']
            if not url:
                notes.append(f'{base}: no image or video on this ad')
                continue
            p = os.path.join(tmpd, f'i{n}')
            _get(url, p)
            z.write(p, base + _ext(url, '.jpg'))
            os.remove(p)
        except Exception as e:
            notes.append(f'{base}: download failed ({str(e)[:80]})')
    return n


@router.get('/api/roadmap/assets/{rid}')
def r_assets(rid: str, req: Request, only: str = ''):
    _ctx['need'](req)
    r = _row(rid)
    blocks = _collect(r)
    name = f"{r.get('batch') or 'C'}-{_slug(r.get('concept'), 50)}"
    if only == 'txt':
        txt = '\n\n\n'.join(t for t in (_txt(r, b) for b in blocks) if t)
        if not txt:
            raise HTTPException(404, 'no ad copy found in these ad sets')
        return PlainTextResponse(txt, headers={'Content-Disposition': f'attachment; filename="{name}.txt"'})
    tmpd = tempfile.mkdtemp(prefix='assets_')
    zp = os.path.join(tmpd, name + '.zip')
    notes = []
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        for b in blocks:
            s = b['adset']
            parts = [x.strip() for x in s['name'].split('|')]
            folder = _slug(' '.join([parts[2], parts[3], parts[5]]) if len(parts) >= 6 else s['name'], 40)   # NATIVE-IDEA-1115
            k, base_f = 2, folder
            while any(x.startswith(folder + '/') for x in z.namelist()):
                folder = f'{base_f}-{k}'; k += 1
            t = _txt(r, b)
            if t:
                z.writestr(f'{folder}/copy.txt', t)
            n = _media(b, folder, z, notes, tmpd)
            notes.insert(0, f"{folder}: {s['name']} - {len(b['ads'])} ads, {n} unique image/video files")
        z.writestr('README.txt', '\n'.join([
            f"{r.get('batch')} | {r.get('concept')}", '',
            'For the Advertorial / Listicle maker: upload copy.txt (headline + primary text) in the "ad that sends traffic here" box,',
            'or the image/video file if you want it read from the creative.', ''] + notes) + '\n')
    def cleanup():
        try:
            for f in os.listdir(tmpd):
                os.remove(os.path.join(tmpd, f))
            os.rmdir(tmpd)
        except OSError:
            pass
    return FileResponse(zp, media_type='application/zip', filename=name + '.zip', background=BackgroundTask(cleanup))
