"""Export a finished ad-generator render as a CapCut desktop project (Mac, CapCut 'capcut_legacy' project format).
python capcut_export.py <job_dir>  ->  /data/capcut_out/<id>.zip  (+ queued for the Mac helper)

Built with capcut-mcp-kit's project writer (app/capkit, MIT, see capkit/NOTICE), run as a short-lived local backend.
Media paths point at /Users/<capcut_user>/Movies/CapCut/User Data/Projects/com.lveditor.draft/<project>/assets/...,
so the zip must be unpacked into that folder on Benson's Mac (the Celani CapCut helper does it).
Tracks: main video = the shots, trimmed and conformed to 9:16 30 fps (one clip per shot, in order);
audio = voiceover stem + music stem (+ spray sounds in reels); text = hook / CTA titles and spoken captions, editable.
"""
import os, sys, json, re, subprocess, shutil, time, uuid, math, zipfile, socket, secrets
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('ADGEN_DATA', '/data')
os.environ.setdefault('ADGEN_TMP', DATA + '/tmp')
import stylekit                     # noqa: E402
import el                           # noqa: E402
from el import clip as libclip      # noqa: E402

JD = sys.argv[1]
J = json.load(open(JD + '/job.json')); P = json.load(open(JD + '/plan.json'))
KEYS = json.load(open(DATA + '/keys.json')) if os.path.exists(DATA + '/keys.json') else {}
USER = re.sub(r'[^A-Za-z0-9._-]', '', KEYS.get('capcut_user') or 'bensonnguyen')
HOME = f'/Users/{USER}'
DRAFTS = f'{HOME}/Movies/CapCut/User Data/Projects/com.lveditor.draft'
NAME = re.sub(r'[^A-Za-z0-9 ._-]', '', (J.get('title') or J['name']))[:60].strip() or J['name']
NAME = f'Celani - {NAME}'
CAPKIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'capkit')
WORK = f'{JD}/capcut'; shutil.rmtree(WORK, ignore_errors=True); os.makedirs(WORK)
W, H, FPS = 1080, 1920, 30
REEL = P.get('format') == 'reel'
kit, fmt = stylekit.load(preset='reel' if REEL else None)
T, C = fmt['titles'], fmt['captions']


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(' '.join(map(str, cmd[:5])) + ' ' + r.stderr[-400:])


def dur(p):
    return float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p],
                                capture_output=True, text=True).stdout or 0)


# ---------- the kit's backend needs flask/json5/psutil/imageio ----------
try:
    import flask, json5, psutil, imageio  # noqa: F401
except ImportError:
    sh([sys.executable, '-m', 'pip', 'install', '-q', 'flask==3.0.3', 'json5', 'psutil', 'imageio', 'requests'])
import requests  # noqa: E402

s = socket.socket(); s.bind(('127.0.0.1', 0)); PORT = s.getsockname()[1]; s.close()
TOK = secrets.token_urlsafe(24)
os.makedirs(DRAFTS, exist_ok=True)
shutil.rmtree(f'{DRAFTS}/{NAME}', ignore_errors=True)   # leftovers from an earlier failed export (server-side scratch only)
env = dict(os.environ, HOME=HOME, CAPCUT_MCP_TOKEN=TOK, CAPCUT_PORT=str(PORT), PYTHONPATH=CAPKIT)
srv = subprocess.Popen([sys.executable, 'capcut_server.py'], cwd=CAPKIT, env=env, stdout=open(WORK + '/kit.log', 'w'), stderr=subprocess.STDOUT)
API = f'http://127.0.0.1:{PORT}'; HD = {'Content-Type': 'application/json', 'X-CapCut-Kit-Token': TOK}
for _ in range(60):
    try:
        if requests.get(API + '/health', timeout=1).ok: break
    except Exception: time.sleep(0.5)


def call(ep, **d):
    r = requests.post(f'{API}/{ep}', headers=HD, data=json.dumps(d), timeout=600).json()
    if not r.get('success'): raise RuntimeError(f'{ep}: {r.get("error")}')
    return r['output']


# ---------- tighten VO gaps (vo-gap-remover defaults, Benson 10-25: gaps >= 0.12 s under -38 dB shrink to 0.08 s) ----------
# The cut is rippled through the whole timeline: shots lose the same frames (from their tail), captions/titles and the
# sound-effects stem shift with the voice, so nothing drifts out of sync.
GAP_MIN, GAP_KEEP, GAP_DB = 0.12, 0.08, -38
VO = JD + '/stem_vo.wav'
CUTS = []                                            # [(start, end)] in render seconds, frame-aligned, removed everywhere
if os.path.exists(VO) and J.get('capcut_tighten', True):
    vd = dur(VO)
    log = subprocess.run(['ffmpeg', '-hide_banner', '-i', VO, '-af', f'silencedetect=noise={GAP_DB}dB:d={GAP_MIN}', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r'silence_start: (-?[\d.]+)', log)]; en = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', log)]
    for a, b in zip(st, en):
        if a <= 0.05 or b >= vd - 0.05: continue     # keep the lead-in and the tail (end card plays over it)
        ra, rb = math.ceil((a + GAP_KEEP / 2) * FPS) / FPS, math.floor((b - GAP_KEEP / 2) * FPS) / FPS
        if rb - ra >= 1 / FPS - 1e-6: CUTS.append((ra, rb))


def removed_before(t):
    return sum(max(0.0, min(b, t) - a) for a, b in CUTS)


def remap(t):
    return t - removed_before(t)


def cut_audio(src, out):
    """write src with every CUTS range removed (4 ms fades so the joins don't click)"""
    d = dur(src); keep, cur = [], 0.0
    for a, b in CUTS:
        if a > cur: keep.append((cur, a))
        cur = b
    if cur < d: keep.append((cur, d))
    f = [f'[0:a]atrim={x:.4f}:{y:.4f},asetpts=PTS-STARTPTS,afade=t=in:d=0.004,afade=t=out:st={max(y - x - 0.005, 0):.4f}:d=0.005[s{i}]'
         for i, (x, y) in enumerate(keep)]
    open(WORK + '/fc.txt', 'w').write(';'.join(f) + ';' + ''.join(f'[s{i}]' for i in range(len(keep))) + f'concat=n={len(keep)}:v=0:a=1[o]')
    sh(['ffmpeg', '-v', 'error', '-y', '-i', src, '-filter_complex_script', WORK + '/fc.txt', '-map', '[o]', '-ar', '48000', out])
    return out


FULL = {}


def _title(pre):
    r = next((v for k, v in el.LIB.items() if k.startswith(pre)), {}) or {}
    t = re.sub(r'[^A-Za-z0-9 ,.-]+', '', str(r.get('title') or r.get('desc') or ''))[:50].strip()
    return f'{pre} {t}'.strip()


def full_clip(pre, src):
    """the full source clip under a readable name. 9:16 H.264 clips are used as they are (hard link/copy); anything
    else is conformed once, full length, to 1080x1920 30 fps so CapCut frames it the same way the render did."""
    if pre in FULL: return FULL[pre]
    pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,codec_name',
                                    '-of', 'json', src], capture_output=True, text=True).stdout or '{}').get('streams', [{}])[0]
    out = f'{WORK}/{_title(pre)}.mp4'
    w, h = pr.get('width', 0), pr.get('height', 1)
    if pr.get('codec_name') == 'h264' and abs(w / h - 9 / 16) < 0.01 and src.lower().endswith('.mp4'):
        try: os.link(src, out)
        except OSError: shutil.copy(src, out)
    else:
        sh(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vf', f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p',
            '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-c:a', 'aac', '-b:a', '160k', out])
    FULL[pre] = (out, 0.0)
    return FULL[pre]


try:
    # ---------- shots: cut and conform each one (exactly what the render showed) ----------
    out = call('create_draft', width=W, height=H, fps=FPS); did = out['draft_id'] if isinstance(out, dict) else out
    t_fr = 0; t_old = 0.0
    for i, v in enumerate(P['vsegs']):
        pre, ss, du = v[0], float(v[1]), float(v[2])
        src = libclip(pre[:6])[0]
        fr = int(round((remap(t_old + du) - remap(t_old)) * FPS))   # this shot loses the gap time that falls inside it
        t_old += du
        if fr < 3: continue                                          # (a shot swallowed by a gap)
        p, off = full_clip(pre[:6], src)                             # the whole library clip, trimmed in CapCut
        a0 = ss + off; L = dur(p)
        a1 = min(a0 + fr / FPS, L - 0.01)
        if a1 - a0 < 2 / FPS: continue
        call('add_video', draft_id=did, video_url=p, start=round(a0, 6), end=math.floor(a1 * 1e6 - 2) / 1e6,
             target_start=math.ceil(t_fr / FPS * 1e6 + 1) / 1e6, track_name='video_main', volume=0.0, width=W, height=H)
        fr = int(round((a1 - a0) * FPS))
        t_fr += fr
    total = t_fr / FPS
    # ---------- audio ----------
    vo = cut_audio(VO, WORK + '/voiceover.wav') if (CUTS and os.path.exists(VO)) else VO
    if os.path.exists(vo):
        call('add_audio', draft_id=did, audio_url=vo, start=0, end=min(total, dur(vo)), target_start=0, volume=1.0, track_name='voiceover')
    if P.get('bed') and P.get('music_key') != 'none' and os.path.exists(P['bed']):
        m = (fmt.get('editing') or {}).get('music', {})
        mus = f'{WORK}/music.wav'
        sh(['ffmpeg', '-v', 'error', '-y', '-stream_loop', '-1', '-ss', str(P.get('bed_ss') or 0), '-i', P['bed'], '-t', f'{total:.3f}',
            '-af', f'afade=t=in:d=0.3,afade=t=out:st={max(0, total - 0.4):.3f}:d=0.4,loudnorm=I={-16 + m.get("levelUnderVoiceDb", -10)}:TP=-6',
            '-ar', '48000', '-ac', '2', mus])
        call('add_audio', draft_id=did, audio_url=mus, start=0, end=dur(mus), target_start=0, volume=1.0, track_name='music')
    sfx = JD + '/stem_whoosh.wav'
    if os.path.exists(sfx) and CUTS: sfx = cut_audio(sfx, WORK + '/sound_effects.wav')
    if os.path.exists(sfx):
        call('add_audio', draft_id=did, audio_url=sfx, start=0, end=min(total, dur(sfx)), target_start=0, volume=1.0, track_name='sound_effects')
    # ---------- text (editable in CapCut) ----------
    def y_of(spec):             # kit top-anchored box -> CapCut transform_y (centre, +1 top / -1 bottom)
        top = spec['placement']['y'] / fmt['canvas'][1]
        return round(1 - 2 * (top + 0.04), 3)
    cy, ty = y_of(C), y_of(T)
    # Benson's CapCut text style (10-31): Poppins Bold 15, bold, black text, letter 0, line 5,
    # white background box (2nd background style), 100% opacity, 40% rounded corners, height 0%
    CC_TEXT = dict(font='Poppins_Bold', font_size=15, bold=True, font_color='#000000', letter_spacing=0, line_spacing=5,
                   background_color='#FFFFFF', background_alpha=1.0, background_style=2, background_round_radius=0.4,
                   background_height=0.0)
    for a, b, text, _top in P['caps']:
        a, b = remap(float(a)), min(remap(float(b)), total)
        if b - a < 0.05: continue
        text = re.sub(r'^\[p[0-9.]+\]', '', text)
        titled = text.startswith('[]') or text.startswith('[c]')
        for pfx in ('[c]', '[s]', '[]'):
            if text.startswith(pfx): text = text[len(pfx):]
        text = re.sub(r'["“”]', '', text).strip()
        if not text: continue
        if titled:
            call('add_text', draft_id=did, text=text, start=round(a, 3), end=round(b, 3), transform_y=ty, track_name='titles', **CC_TEXT)
        else:
            if C.get('uppercase'): text = text.upper()
            if (C.get('wordsPerChunk') or [0, 0])[1] == 1: text = re.sub(r'[.,!?;:]+', '', text)
            call('add_text', draft_id=did, text=text, start=round(a, 3), end=round(b, 3), transform_y=cy, track_name='captions', **CC_TEXT)
    call('save_draft', draft_id=did, project_name=NAME, overwrite=True)
finally:
    srv.terminate()

# ---------- list the media in CapCut's Media panel ----------
PROJ = f'{DRAFTS}/{NAME}'
ren = {}                                                                     # assets/video/video_<hash> -> readable name
try:
    di = json.load(open(f'{PROJ}/draft_info.json'))
    for m in di['materials'].get('videos', []):
        old, srcp = m.get('path') or '', m.get('remote_url') or ''
        if old.startswith(PROJ) and srcp.startswith(WORK) and old not in ren:
            new = os.path.join(os.path.dirname(old), os.path.basename(srcp))
            if not os.path.exists(new) and os.path.exists(old): os.rename(old, new); ren[old] = new
except Exception as e:
    print('rename skipped', e, file=sys.stderr)
for f in ('draft_info.json', 'template-2.tmp', 'draft_info.json.bak', 'draft_meta_info.json'):
    fp = f'{PROJ}/{f}'
    if ren and os.path.exists(fp):
        txt = open(fp).read()
        for o, n in ren.items(): txt = txt.replace(json.dumps(o)[1:-1], json.dumps(n)[1:-1])
        open(fp, 'w').write(txt)
for f in ('draft_info.json', 'template-2.tmp', 'draft_info.json.bak'):     # drop server-side source paths
    fp = f'{PROJ}/{f}'
    try: d = json.load(open(fp))
    except Exception: continue
    for k in ('audios', 'videos'):
        for m in d.get('materials', {}).get(k, []):
            if (m.get('remote_url') or '').startswith('/'): m['remote_url'] = ''
    json.dump(d, open(fp, 'w'), ensure_ascii=False)

subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'capcut_bin.py'), PROJ, PROJ], check=True)
os.makedirs(DATA + '/capcut_out', exist_ok=True)
qid = uuid.uuid4().hex[:12]
zp = f'{DATA}/capcut_out/{qid}.zip'
with zipfile.ZipFile(zp, 'w', zipfile.ZIP_STORED, strict_timestamps=False) as z:   # library clips can carry 1970 mtimes
    for root, _, files in os.walk(PROJ):
        for fn in files:
            full = os.path.join(root, fn); z.write(full, os.path.relpath(full, DRAFTS))
    # 11-08: Hook B / Hook C finished pieces ride along; the Mac helper copies them to ~/Movies/Celani Hook Variants/<ad>
    try:
        _st = json.load(open(JD + '/status.json'))
    except (OSError, ValueError):
        _st = {}
    for _L, _f in sorted((_st.get('pieces') or {}).items()):
        _src = os.path.join(JD, _f)
        if os.path.exists(_src):
            z.write(_src, f'{NAME}/Hook variants/Hook {_L} + Bridge {_L}.mp4')
shutil.rmtree(PROJ, ignore_errors=True); shutil.rmtree(WORK, ignore_errors=True)
qp = DATA + '/capcut_queue.json'
q = json.load(open(qp)) if os.path.exists(qp) else []
q.append(dict(id=qid, name=NAME, job=os.path.basename(JD), created=time.time(), done=False))
json.dump(q, open(qp, 'w'))
json.dump(dict(id=qid, name=NAME, zip=os.path.basename(zp)), open(JD + '/capcut.json', 'w'))
print(json.dumps(dict(ok=True, id=qid, name=NAME, gaps_cut=len(CUTS), seconds_saved=round(sum(b - a for a, b in CUTS), 2))))
