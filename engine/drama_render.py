"""Assemble a drama ad from its generated shots.  python drama_render.py <drama_id>
trim each shot to its speech -> real-product cutaways -> uniform 1080x1920/30fps segments -> concat ->
word-chunk subtitles (one caption track) + end-card banner -> quiet music bed under dialogue -> loudness."""
import os, sys, json, re, subprocess, time, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.environ.get('ADGEN_DATA', '/data')
os.environ.setdefault('ADGEN_TMP', DATA + '/tmp')
import nl2, captrack, picker          # noqa: E402
from PIL import Image, ImageDraw       # noqa: E402
nl2.CAP_Y = 0.68                       # dialogue subtitles sit low, like the Misu dramas
import stylekit                        # noqa: E402
stylekit.apply(nl2)                    # Benson's video style guide for subtitles

DID = sys.argv[1]
DD = f'{DATA}/dramas/{DID}'
D = json.load(open(f'{DD}/drama.json'))
S = D['script']
NARR = (D.get('brief') or {}).get('format') == 'narrator'
PIX = (D.get('brief') or {}).get('style') == 'pixar'
VOICE = nl2.ERIN if (D.get('render') or {}).get('narr_voice') == 'erin' else nl2.NARR
W, H = 1080, 1920
TMP = f'{DD}/work'; os.makedirs(TMP, exist_ok=True)


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(' '.join(cmd[:6]) + ' ... ' + r.stderr[-800:])
    return r


def dur(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout or 0)


def speech_span(p):
    """first/last moment of speech using silencedetect"""
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', p, '-af', 'silencedetect=n=-32dB:d=0.25', '-f', 'null', '-'],
                       capture_output=True, text=True).stderr
    D_ = dur(p)
    starts = [float(x) for x in re.findall(r'silence_start: ([0-9.]+)', r)]
    ends = [float(x) for x in re.findall(r'silence_end: ([0-9.]+)', r)]
    s0 = ends[0] if starts and starts[0] < 0.05 and ends else 0.0          # leading silence
    e0 = starts[-1] if starts and (not ends or starts[-1] > ends[-1]) else D_  # trailing silence
    if e0 - s0 < 0.6:
        return 0.0, D_
    return s0, e0


def status(**kw):
    d = json.load(open(f'{DD}/drama.json'))
    d['render'].update(kw, updated=time.time())
    json.dump(d, open(f'{DD}/drama.json.tmp', 'w'), indent=1); os.replace(f'{DD}/drama.json.tmp', f'{DD}/drama.json')


def pick_cutaway(surface, used):
    cands = [c for c in picker.candidates().values() if c['cat'] == 'real' and c['id'] not in used]
    words = set(re.findall(r'[a-z]+', (surface or '').lower()))
    def score(c):
        hay = ' '.join(str(c.get(k) or '') for k in ('surface', 'title', 'desc', 'shot')).lower()
        return sum(2 for w in words if w in hay) + (1 if c.get('shot') == 'spray' else 0) + random.random() * 0.3
    best = sorted(cands, key=score, reverse=True)
    return best[0] if best else None


try:
    status(step='trimming shots')
    segs, caps, t, used = [], [], 0.0, set()
    shots = [x for x in S['shots'] if D['shots'].get(str(x['n']), {}).get('state') == 'done']
    base = [nl2.pron(x['line']) for x in shots]
    if NARR:
        status(step='voicing the narration')
    for i, x in enumerate(shots):
        src = D['shots'][str(x['n'])]['local']
        L = dur(src)
        vf = f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,setsar=1,format=yuv420p'
        out = f'{TMP}/seg_{x["n"]:02d}.mp4'
        if NARR:
            # narrator: ElevenLabs voice-over drives the length; the silent animated clip is slowed or held to fit
            mp3, _, _ = nl2.tts_sentence(VOICE, base[i], ' '.join(base[max(0, i - 2):i]), base[i + 1] if i + 1 < len(base) else '')
            vd = dur(mp3)
            du = round(max(1.5, vd + 0.22) * 30) / 30
            a = min(0.25, max(0.0, L - 1.0)); avail = max(0.5, L - a)
            slow = min(1.6, du / avail) if du > avail else 1.0
            s0, e0, a_ = 0.0, vd, a
            ins = ['-ss', f'{a:.3f}', '-i', src, '-i', mp3]
            vf = (f'setpts={slow:.4f}*(PTS-STARTPTS),' if slow > 1 else '') + vf + f',tpad=stop_mode=clone:stop_duration={du:.2f}'
            fc = (f'[0:v]{vf}[v0];[1:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={du:.3f},'
                  f'atrim=0:{du:.3f},asetpts=PTS-STARTPTS[a]')
            a = 0.0
        else:
            s0, e0 = speech_span(src)
            a = max(0.0, s0 - (0.10 if i else 0.0))
            b = min(L, e0 + 0.30)
            if b - a < 1.2:
                a, b = max(0.0, b - 1.2), min(L, max(b, 1.2))
            du = round((b - a) * 30) / 30
            ins = ['-ss', f'{a:.3f}', '-t', f'{du:.3f}', '-i', src]
            fc = f'[0:v]{vf}[v0];[0:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,highpass=f=70,loudnorm=I=-17:TP=-2:LRA=7,aresample=44100[a]'
        last = 'v0'
        nin = 2 if NARR else 1
        if x.get('product_cutaway'):
            c = pick_cutaway(x['product_cutaway'], used)
            if c:
                used.add(c['id'])
                cp, cL = picker.LIBROOT + '/' + picker.load_lib()[c['key']]['path'], c['use']
                ca = round(du * 0.40, 2); cdu = min(du - ca, cL)
                ins += ['-ss', str(c['ss']), '-t', f'{cdu:.3f}', '-i', cp]
                cvf = f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,setsar=1,format=yuv420p'
                fc += f';[{nin}:v]{cvf},setpts=PTS-STARTPTS+{ca}/TB[cw];[{last}][cw]overlay=0:0:eof_action=pass[v1]'
                last = 'v1'
                print(f'  shot {x["n"]}: real product cutaway {c["id"]} ({x["product_cutaway"]}) at {ca}s', flush=True)
        sh(['ffmpeg', '-v', 'error', '-y'] + ins + ['-filter_complex', fc, '-map', f'[{last}]', '-map', '[a]', '-t', f'{du:.3f}',
            '-c:v', 'libx264', '-crf', '16', '-preset', 'fast', '-bf', '0', '-c:a', 'aac', '-b:a', '192k', out])
        segs.append(out)
        # subtitles: line split into short chunks, spread across the speech inside this segment
        words = x['line'].split()
        chunks, cur = [], []
        for w in words:
            cur.append(w)
            if len(cur) >= 5 or re.search(r'[.?!,—]$', w) and len(cur) >= 2:
                chunks.append(' '.join(cur)); cur = []
        if cur:
            chunks.append(' '.join(cur))
        sp0, sp1 = max(0.0, s0 - a), min(du, e0 - a)
        tot = sum(len(c) for c in chunks) or 1
        c0 = t + sp0
        for k, ch in enumerate(chunks):
            c1 = (t + sp1) if k == len(chunks) - 1 else c0 + (sp1 - sp0) * len(ch) / tot
            caps.append((c0, c1, ch, 0.70))   # style kit renders the caption look
            c0 = c1
        t += du
    total = t
    status(step='joining shots')
    lst = f'{TMP}/segs.txt'
    open(lst, 'w').write(''.join(f"file '{p}'\n" for p in segs))
    cat = f'{TMP}/cat.mp4'
    sh(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', cat])

    # end card banner (like Misu's black lower-third)
    end_txt = (D.get('render', {}).get('end_card') or S.get('end_card') or '3 FREE gifts with every order').strip()
    def card(text, top, path):
        if not text.startswith('[end]'):
            return nl2.caption_png(text, top, path)
        img = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
        f1, f2 = nl2.font(56), nl2.font(40)
        l1, l2 = 'Celani — ' + text[5:], 'Tap below. Ships while available.'
        y = int(H * 0.79); bw = max(d.textlength(l1, font=f1), d.textlength(l2, font=f2)) + 90
        d.rounded_rectangle([W / 2 - bw / 2, y, W / 2 + bw / 2, y + 170], 26, fill=(0, 0, 0, 215))
        d.text((W / 2, y + 70), l1, font=f1, fill='white', anchor='ms'); d.text((W / 2, y + 135), l2, font=f2, fill=(230, 230, 230), anchor='ms')
        img.save(path); return path
    caps.append((max(0, total - 4.0), total, '[end]' + end_txt.replace('Celani — ', ''), 0.79))
    capmov = captrack.build(caps, total, 'drama_' + DID, TMP, W, H, card)

    if NARR:
        status(tts_spent=nl2._SPENT[0])
    status(step='music + loudness')
    mus = json.load(open(os.path.dirname(os.path.abspath(__file__)) + '/music.json'))
    m = mus.get(D['render'].get('music') or 'safe', mus['safe'])
    bed = picker.LIBROOT + '/' + m['path']
    title = re.sub(r'[^A-Z0-9]+', '-', (S.get('title') or 'DRAMA').upper()).strip('-')[:40]
    out = f'{DD}/CELANI-DRAMA-{title}.mp4'
    fc = (f'[0:a]asplit=2[vo][key];[1:a]atrim=0:{total},asetpts=PTS-STARTPTS,aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,'
          f'afade=t=in:d=1,loudnorm=I={-27 if NARR else -30}:TP=-9,aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[bd0];'
          f'[bd0][key]sidechaincompress=threshold=0.02:ratio=4:attack=15:release=400[bd];'
          f'[vo][bd]amix=inputs=2:duration=first:normalize=0,afade=t=out:st={total - 0.5}:d=0.5,loudnorm=I=-14:TP=-1.5:LRA=9,aresample=44100[a];'
          f'[0:v][2:v]overlay=0:0:eof_action=pass,noise=alls=3:allf=t,format=yuv420p[v]')
    sh(['ffmpeg', '-v', 'error', '-y', '-i', cat, '-stream_loop', '-1', '-ss', str(m.get('ss', 0)), '-i', bed, '-i', capmov,
        '-filter_complex', fc, '-map', '[v]', '-map', '[a]', '-t', f'{total:.3f}', '-c:v', 'libx264', '-b:v', '6000k', '-maxrate', '7500k',
        '-bufsize', '12000k', '-preset', 'faster', '-threads', '4', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out])
    status(state='done', step=None, video=os.path.basename(out), seconds=round(total, 2), shots=len(segs))
    print('DONE', out, round(total, 2), flush=True)
except Exception as e:
    import traceback; traceback.print_exc()
    status(state='failed', error=str(e)[:600])
    sys.exit(1)
