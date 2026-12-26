"""Assemble a Song tab v2 ad (pixsong).  python song_render.py <song_id>
every shot is a real animated clip (Kling motion or Kling Avatar lip-sync) or real Celani footage for product shots, cut to its exact
sung slot -> concat -> Resilia-style karaoke captions (bold white caps, the sung word in a red box) timed from Suno's word alignment
-> end card -> the song, full volume. No still frames: a shot without a clip stops the render."""
import os, sys, json, re, subprocess, time, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.environ.get('ADGEN_DATA', '/data')
os.environ.setdefault('ADGEN_TMP', DATA + '/tmp')
import nl2, captrack, picker          # noqa: E402
from PIL import Image, ImageDraw       # noqa: E402
nl2.CAP_Y = 0.64
import stylekit                        # noqa: E402
stylekit.apply(nl2)

SID = sys.argv[1]
SD = f'{DATA}/songads/{SID}'
W, H, FPS = 1080, 1920, 30
TMP = f'{SD}/work'; os.makedirs(TMP, exist_ok=True)
VF = f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p'


def load():
    return json.load(open(f'{SD}/song.json'))


def status(**kw):
    d = load()
    d.setdefault('render', {}).update(kw, updated=time.time())
    json.dump(d, open(f'{SD}/song.json.tmp', 'w'), indent=1); os.replace(f'{SD}/song.json.tmp', f'{SD}/song.json')


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(' '.join(cmd[:6]) + ' ... ' + r.stderr[-800:])
    return r


def dur(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout or 0)


def fit(src, du, out, ss=0.0):
    """make a silent segment of exactly du seconds: slow the clip up to 1.5x if short, then hold the last frame"""
    L = max(0.1, dur(src) - ss)
    slow = min(1.5, du / L) if du > L else 1.0
    pad = max(0.0, du - L * slow)
    vf = f'{VF},setpts={slow:.4f}*(PTS-STARTPTS)' + (f',tpad=stop_mode=clone:stop_duration={pad + 0.1:.3f}' if pad > 0.01 else '')
    sh(['ffmpeg', '-v', 'error', '-y', '-ss', f'{ss:.3f}', '-i', src, '-an', '-vf', vf, '-t', f'{du:.3f}', '-r', str(FPS),
        '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-bf', '0', out])


def pick_real(surface, used, lib):
    """real Celani footage only: no burned-in text (rip captions clash with the lyrics), no competitor ads, prefer our own b-roll"""
    good_src = {'product_broll': 3, 'phone_footage': 2, 'erin_ugc': 2, 'creator_ugc': 1}
    def ok(c):
        r = lib.get(c['key']) or {}
        txt = ' '.join(str(r.get(k) or '') for k in ('title', 'desc')).lower()
        return (c['cat'] == 'real' and c['id'] not in used and not (r.get('on_screen_text') or '').strip()
                and r.get('source_type') != 'external_ad' and 'entire house' not in txt and 'caption' not in txt)
    cands = [c for c in picker.candidates().values() if ok(c)]
    words = set(re.findall(r'[a-z]+', (surface or '').lower()))
    def score(c):
        r = lib.get(c['key']) or {}
        hay = ' '.join(str(c.get(k) or '') for k in ('surface', 'title', 'desc', 'shot')).lower()
        return (sum(2 for w in words if w in hay) + (1 if c.get('shot') == 'spray' else 0)
                + good_src.get(r.get('source_type') or r.get('pool'), 0))
    best = sorted(cands, key=score, reverse=True)
    return best[0] if best else None


try:
    D = load()
    take = next(t for t in D['song']['takes'] if t['n'] == D['song'].get('pick', 1))
    song = f"{SD}/{take['file']}"
    T0 = float(D['song'].get('start') or 0)                 # the ad starts on the first sung word
    total = float(D['song'].get('end') or dur(song))
    live = [l for l in D['lines'] if l['text'].strip() and l.get('bs') is not None]
    status(step='fitting clips', done=0, of=len(live))
    segs, used, lib, plan = [], set(), None, []
    for i, l in enumerate(live):
        a = l['bs']
        b = live[i + 1]['bs'] if i + 1 < len(live) else total
        du = max(0.3, round((b - a) * FPS) / FPS)
        out = f'{TMP}/seg_{i:03d}.mp4'
        bt = (D.get('beats') or {}).get(l['id']) or {}
        vs = bt.get('versions') or []
        v = vs[bt.get('pick', len(vs) - 1)] if vs else None
        if bt.get('real'):
            lib = lib or picker.load_lib()
            c = pick_real(bt.get('real_surface') or l['text'], used, lib)
            if not c:
                raise RuntimeError(f'beat {i + 1}: no real product footage available')
            used.add(c['id'])
            rp = lib[c['key']]['path']
            src = rp if rp.startswith('/') else picker.LIBROOT + '/' + rp
            fit(src, du, out, ss=c['ss'])
            plan.append(dict(src=src, ss=c['ss'], du=du, real=True))
        elif v:
            fit(f"{SD}/{v['file']}", du, out)
            plan.append(dict(src=f"{SD}/{v['file']}", ss=0.0, du=du))
        else:                                              # allowed gap: black, so the timing still holds
            sh(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=black:s={W}x{H}:r={FPS}', '-t', f'{du:.3f}',
                '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-bf', '0', '-pix_fmt', 'yuv420p', out])
            plan.append(dict(src=None, ss=0.0, du=du))
        segs.append(out)
        if i % 4 == 0:
            status(done=i + 1)
    status(step='joining clips')
    lst = f'{TMP}/segs.txt'
    open(lst, 'w').write(''.join(f"file '{p}'\n" for p in segs))
    cat = f'{TMP}/cat.mp4'
    sh(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', cat])
    vt = dur(cat)
    status(step='lyric captions')
    WANT_CAPS = D.get('captions', True)
    caps = []
    words = [dict(w, s=w['s'] - T0, e=w['e'] - T0) for w in take.get('words') or []
             if re.search(r'\w', w['w']) and not re.match(r'^\s*\[', w['w']) and w['s'] >= T0 - 0.05]
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if w.get('eol') or len(cur) >= 3 or re.search(r'[.?!,]$', w['w'].strip()) and len(cur) >= 2:
            chunks.append(cur); cur = []
    if cur:
        chunks.append(cur)
    # one caption image per sung word: the whole chunk, with that word boxed (Resilia karaoke)
    for ci, ch in enumerate(chunks):
        nxt = chunks[ci + 1][0]['s'] if ci + 1 < len(chunks) else ch[-1]['e'] + 0.4
        for k, w in enumerate(ch):
            a0 = w['s'] if k else ch[0]['s']
            b0 = ch[k + 1]['s'] if k + 1 < len(ch) else min(nxt, max(w['e'], w['s'] + 0.3) + 0.35)
            txt = ' '.join(('\u0001' + x['w'].strip() if j == k else x['w'].strip()) for j, x in enumerate(ch))
            caps.append((a0, max(a0 + 0.08, b0), txt, 0.56))
    caps = [c for c in caps if c[0] < vt - 3.6] if WANT_CAPS else []

    KF = nl2.font(78)
    RED = (232, 38, 64, 255)
    def karaoke(text, top, path):
        toks = [(t.startswith('\u0001'), re.sub(r'[^\w\'?!.,-]', '', t.lstrip('\u0001')).upper()) for t in text.split(' ')]
        img = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
        sp = 22; maxw = W - 120
        lines, line, lw = [], [], 0                      # wrap to at most 2 lines
        for hl, t in toks:
            tw = d.textlength(t, font=KF)
            if line and lw + sp + tw > maxw:
                lines.append(line); line, lw = [], 0
            line.append((hl, t, tw)); lw += (sp if lw else 0) + tw
        if line:
            lines.append(line)
        lh = 104; y = H * top - len(lines) * lh / 2
        for ln in lines:
            tot = sum(t[2] for t in ln) + sp * (len(ln) - 1); x = (W - tot) / 2
            for hl, t, tw in ln:
                if hl:
                    d.rounded_rectangle([x - 14, y - 6, x + tw + 14, y + 92], 14, fill=RED)
                d.text((x, y + 4), t, font=KF, fill='white', stroke_width=0 if hl else 7, stroke_fill=(0, 0, 0, 255))
                x += tw + sp
            y += lh
        img.save(path); return path

    def card(text, top, path):
        if not text.startswith('[end]'):
            return karaoke(text, top, path)
        img = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
        f1, f2, f3 = nl2.font(84), nl2.font(46), nl2.font(54)
        bw, bh = 880, 520; x0, y0 = (W - bw) / 2, H * 0.56
        d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], 40, fill=(255, 255, 255, 245))
        d.text((W / 2, y0 + 130), '3 FREE GIFTS', font=f1, fill=(44, 85, 123), anchor='ms')
        d.text((W / 2, y0 + 210), 'with every order', font=f2, fill=(60, 60, 60), anchor='ms')
        d.text((W / 2, y0 + 290), '30 day money back guarantee', font=f2, fill=(60, 60, 60), anchor='ms')
        d.rounded_rectangle([W / 2 - 230, y0 + 340, W / 2 + 230, y0 + 450], 60, fill=(44, 85, 123))
        d.text((W / 2, y0 + 415), 'Tap Shop Now', font=f3, fill='white', anchor='ms')
        img.save(path); return path
    caps.append((max(0, vt - 3.5), vt, '[end]', 0.7))
    capmov = captrack.build(caps, vt, 'song_' + SID, TMP, W, H, card)

    status(step='song + loudness')
    out = f'{SD}/final.mp4'
    sh(['ffmpeg', '-v', 'error', '-y', '-i', cat, '-i', capmov, '-i', song, '-filter_complex',
        f'[0:v][1:v]overlay=0:0:eof_action=pass,format=yuv420p[v];[2:a]atrim={T0:.3f}:{T0 + vt:.3f},asetpts=PTS-STARTPTS,'
        f'afade=t=out:st={max(0, vt - 1.5):.2f}:d=1.5,loudnorm=I=-14:TP=-1.5:LRA=11[a]',
        '-map', '[v]', '-map', '[a]', '-t', f'{vt:.3f}', '-c:v', 'libx264', '-crf', '18', '-preset', 'medium',
        '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out])
    json.dump(dict(start=T0, plan=plan, caps=[list(c) for c in caps if c[2] != '[end]'], song=song, total=vt, captions=WANT_CAPS),
              open(f'{SD}/render_plan.json', 'w'))
    status(step='clip zip')
    z = f'{SD}/clips.zip'
    with zipfile.ZipFile(z, 'w') as zf:
        for i, p in enumerate(plan):
            if p.get('src') and not p.get('real'):
                zf.write(p['src'], f'beat {i + 1}.mp4')
        zf.write(song, 'song.mp3')
    status(state='done', step='done', file='final.mp4', zip='clips.zip', seconds=round(vt, 2), t=time.time())
    print('done', out, flush=True)
except Exception as e:
    import traceback; traceback.print_exc()
    status(state='failed', error=str(e)[:500])
