"""Export a finished ad-generator render as a DaVinci Resolve rough draft.   python resolve_export.py <job_dir>

Writes <job_dir>/RESOLVE-<name>.zip with:
  <name>.fcpxml   timeline for File > Import > Timeline (works in the free version and Studio)
  media/          every source clip used (full length, so trims can be extended), the voiceover stem, the music stem,
                  the whoosh sound effect, title-bar images, and the finished render for reference
  fonts/          TikTok Sans (the style-kit font; install it so the titles look right)
  captions.srt    the spoken captions as a subtitle file (backup / quick text edits)
  README.txt      how to open it
Tracks: V1 shots (hard cuts, scale-to-fill), V2 title bars, V3 hook/CTA text, V4 captions, V5 finished render (off),
A1 voiceover, A2 music (about 10 dB under the voice, not ducked), A3 sound effects. A marker sits on the whip cut.
Text styling (font, size, colours, outline, position) comes from the style kit, /data/style-kit/kit.json.
"""
import os, sys, json, re, shutil, subprocess, zipfile, html
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('ADGEN_DATA', '/data')
os.environ.setdefault('ADGEN_TMP', DATA + '/tmp')
import nl2, stylekit          # noqa: E402
from el import clip as libclip  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

JD = sys.argv[1]
J = json.load(open(JD + '/job.json'))
ST = json.load(open(JD + '/status.json'))
P = json.load(open(JD + '/plan.json'))
NAME = J['name']
FPS = 30
W, H = nl2.W, nl2.H
OUT = f'{JD}/resolve'
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT + '/media', exist_ok=True); os.makedirs(OUT + '/fonts', exist_ok=True)
REEL = P.get('format') == 'reel'
kit, fmt = stylekit.load(preset='reel' if REEL else None)
T, C = fmt['titles'], fmt['captions']
ED = fmt.get('editing', {})


def fr(sec):                     # seconds -> rational FCPXML time on the 30 fps grid
    return f'{int(round(sec * FPS))}/{FPS}s'


def probe(p):
    j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', p], capture_output=True, text=True).stdout or '{}')
    v = next((s for s in j.get('streams', []) if s['codec_type'] == 'video'), None)
    return float(j.get('format', {}).get('duration') or 0), bool(v), any(s['codec_type'] == 'audio' for s in j.get('streams', []))


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(' '.join(cmd[:5]) + ' ' + r.stderr[-400:])


# ---------- media ----------
assets, res_xml = {}, []


def asset(path, name, kind='video', start=0.0):
    if path in assets:
        return assets[path]
    aid = f'a{len(assets) + 2}'
    dst = OUT + '/media/' + name
    if not os.path.exists(dst):
        shutil.copy(path, dst)
    du, hv, ha = probe(dst)
    if kind == 'image':
        du, hv, ha = 3600.0, True, False
    v = 'hasVideo="1" videoSources="1"' if hv and kind != 'audio' else 'hasVideo="0"'
    a = 'hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000"' if ha and kind in ('audio',) else 'hasAudio="0"'
    res_xml.append(f'<asset id="{aid}" name="{html.escape(name)}" start="0s" duration="{fr(du)}" {v} {a} format="r1">'
                   f'<media-rep kind="original-media" src="media/{html.escape(name)}"/></asset>')
    assets[path] = (aid, du)
    return assets[path]


# voiceover stem (VO + any creator audio, already levelled), music stem, whoosh
total = float(P['total'])
vo = JD + '/stem_vo.wav'
if not os.path.exists(vo):
    raise SystemExit('This render was made before Resolve export existed. Re-render it once, then export.')
mus = None
if P.get('bed') and P.get('music_key') != 'none' and os.path.exists(P['bed']):
    m = ED.get('music', {})
    mus = f'{OUT}/media/music.wav'
    fade = m.get('fadeOutSec', 0.4)
    sh(['ffmpeg', '-v', 'error', '-y', '-stream_loop', '-1', '-ss', str(P.get('bed_ss') or 0), '-i', P['bed'], '-t', f'{total:.3f}',
        '-af', f'afade=t=in:d=0.3,afade=t=out:st={max(0, total - fade):.3f}:d={fade},loudnorm=I={-16 + m.get("levelUnderVoiceDb", -10)}:TP=-6',
        '-ar', '48000', '-ac', '2', mus])
wh = None
sfx = ED.get('soundEffects', {'whooshOnHookOut': True, 'whooshLengthSec': 0.32, 'whooshGainDb': -9})
spray = None
if P.get('sfx'):                         # reel: the same soft spray sound the render used, one clip per spray shot
    import numpy as np, wave
    sr = 48000; L = int(0.42 * sr); rng = np.random.default_rng(11); n = rng.standard_normal(L).astype(np.float32)
    hi = n - np.convolve(n, np.ones(12) / 12, 'same'); x = np.linspace(0, 1, L)
    g = 10 ** (((fmt.get('editing') or {}).get('soundEffects') or {}).get('sprayGainDb', -14) / 20)
    pcm = (np.clip(g * 1.6 * hi * np.minimum(1, x / 0.06) * (1 - x) ** 1.8, -1, 1) * 32767).astype(np.int16)
    spray = f'{OUT}/media/spray.wav'
    with wave.open(spray, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes(np.repeat(pcm[:, None], 2, axis=1).tobytes())
if sfx.get('whooshOnHookOut') and P.get('whip') is not None and not REEL:
    tmpw = f'{OUT}/media/_w.wav'
    nl2.whoosh_track([sfx.get('whooshLengthSec', 0.32) / 2], sfx.get('whooshLengthSec', 0.32), tmpw)
    wh = f'{OUT}/media/whoosh.wav'
    sh(['ffmpeg', '-v', 'error', '-y', '-i', tmpw, '-af', f'volume={sfx.get("whooshGainDb", -9)}dB', '-ar', '48000', wh]); os.remove(tmpw)

# ---------- text: measure with the real font so positions and bar sizes match the style kit ----------
probe_img = ImageDraw.Draw(Image.new('RGBA', (10, 10)))


PFONT = (fmt.get('font') or {}).get('file')


def cap_font(spec, size):
    from PIL import ImageFont
    if PFONT and spec is C and os.path.exists(nl2.S + '/fonts/' + PFONT):
        return ImageFont.truetype(nl2.S + '/fonts/' + PFONT, size)
    return nl2.font(size)


def layout(text, spec):
    box = spec['placement']; pad = spec.get('padding', 0)
    size = spec['fontSize']
    while True:
        f = cap_font(spec, size); lines = nl2.wrap(probe_img, text, f, box['width'] - 2 * pad)
        if len(lines) <= spec['maxLines'] or size <= spec['fontSize'] * 0.6:
            break
        size -= 4
    lh = round(size * spec['lineHeight']); block = lh * len(lines)
    y0 = box['y'] + pad
    crop = fmt.get('cropSafeArea')
    if crop:
        y0 = min(y0, crop['y'] + crop['height'] - pad - spec.get('outlineWidth', 0) - block)
    tw = max(probe_img.textlength(l, font=f) for l in lines)
    cx = box['x'] + box['width'] / 2
    return dict(lines=lines, size=size, cx=cx, cy=y0 + block / 2, tw=tw, block=block, y0=y0, pad=pad)


def clean(text, spec):
    for p in ('[c]', '[s]', '[]'):
        if text.startswith(p):
            text = text[len(p):]
    if spec.get('quotationMarks') is False:
        text = re.sub(r'["“”]', '', text)
    if spec.get('uppercase'):
        text = text.upper()
        if (spec.get('wordsPerChunk') or [0, 0])[1] == 1:
            text = re.sub(r'[.,!?;:]+', '', text)
    return text.strip()


def rgba(hexc):
    h = hexc.lstrip('#'); return ' '.join(f'{int(h[i:i + 2], 16) / 255:.3f}' for i in (0, 2, 4)) + ' 1'


bar_n = [0]


def bar_png(L, spec):
    bar_n[0] += 1
    p = f'{OUT}/media/title_bar_{bar_n[0]:02d}.png'
    img = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    h = spec['background'].lstrip('#'); col = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    d.rounded_rectangle([L['cx'] - L['tw'] / 2 - L['pad'], L['y0'] - L['pad'], L['cx'] + L['tw'] / 2 + L['pad'], L['y0'] + L['block'] + L['pad']],
                        radius=spec.get('radius', 0), fill=col)
    img.save(p); return p


# ---------- timeline ----------
spine, t = [], 0.0
for c, ss, du, *_ in P['vsegs']:
    path, L = libclip(c)
    aid, adu = asset(path, f'{c}{os.path.splitext(path)[1].lower() or ".mp4"}')
    spine.append(dict(ref=aid, offset=t, start=float(ss), dur=float(du), name=c, kids=[]))
    t += float(du)


def attach(at, xml):
    """connected items hang off the spine clip under their start time (offset is in that clip's source time)"""
    for s in spine:
        if s['offset'] <= at + 1e-6 < s['offset'] + s['dur'] or s is spine[-1]:
            s['kids'].append((s['start'] + (at - s['offset']), xml)); return


TITLE_UID = '.../Titles.localized/Bumper:Opener.localized/Basic Title.localized/Basic Title.moti'
ts_n = [0]


def title_xml(lane, start, dur, text, spec, L, outline):
    ts_n[0] += 1; tid = f'ts{ts_n[0]}'
    x, y = L['cx'] - W / 2, H / 2 - L['cy']                 # FCPXML title position: pixels from centre, y up
    stroke = f' strokeColor="{rgba(spec["outlineColor"])}" strokeWidth="{spec["outlineWidth"]}"' if outline else ''
    body = html.escape('\n'.join(L['lines']))
    return (lambda off: f'<title ref="r2" lane="{lane}" offset="{fr(off)}" name="{html.escape(text[:40])}" start="0s" duration="{fr(dur)}">'
            f'<param name="Position" key="9999/999166631/999166633/1/100/101" value="{x:.1f} {y:.1f}"/>'
            f'<param name="Alignment" key="9999/999166631/999166633/2/354/999169573/401" value="1 (Center)"/>'
            f'<text><text-style ref="{tid}">{body}</text-style></text>'
            f'<text-style-def id="{tid}"><text-style font="{html.escape((fmt.get("font") or {}).get("family") if (spec is C and fmt.get("font")) else kit["font"]["family"])}" fontSize="{L["size"]}" fontFace="Bold" '
            f'fontColor="{rgba(spec["color"])}" bold="1" alignment="center" lineSpacing="{(spec["lineHeight"] - 1) * L["size"]:.0f}"{stroke}/></text-style-def></title>')


srt, n_srt = [], 0
for a, b, text, _top in P['caps']:
    a, b = float(a), float(b)
    if b - a < 0.05:
        continue
    titled = text.startswith('[]') or text.startswith('[c]')
    spec = T if titled else C
    words = clean(text, spec)
    if not words:
        continue
    L = layout(words, spec)
    if titled:
        bp = bar_png(L, spec)
        bid, _ = asset(bp, os.path.basename(bp), kind='image')
        attach(a, lambda off, bid=bid, du=b - a: f'<video ref="{bid}" lane="2" offset="{fr(off)}" start="0s" duration="{fr(du)}" name="title bar"/>')
        attach(a, title_xml(3, a, b - a, words, spec, L, outline=False))
    else:
        attach(a, title_xml(4, a, b - a, words, spec, L, outline=True))
        n_srt += 1
        hm = lambda s: f'{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{int(s % 60):02d},{int(round((s % 1) * 1000)) % 1000:03d}'
        srt.append(f'{n_srt}\n{hm(a)} --> {hm(b)}\n{words}\n')

vid, _ = asset(vo, 'voiceover.wav', kind='audio')
attach(0.0, lambda off: f'<asset-clip ref="{vid}" lane="-1" offset="{fr(off)}" start="0s" duration="{fr(total)}" name="Voiceover" audioRole="dialogue"/>')
if mus:
    mid, _ = asset(mus, 'music.wav', kind='audio')
    attach(0.0, lambda off: f'<asset-clip ref="{mid}" lane="-2" offset="{fr(off)}" start="0s" duration="{fr(total)}" name="Music" audioRole="music"/>')
if wh:
    wid, wdu = asset(wh, 'whoosh.wav', kind='audio')
    at = max(0.0, float(P['whip']) - sfx.get('whooshLengthSec', 0.32) / 2)
    attach(at, lambda off: f'<asset-clip ref="{wid}" lane="-3" offset="{fr(off)}" start="0s" duration="{fr(wdu)}" name="Whoosh" audioRole="effects"/>')
if spray:
    sid, sdu = asset(spray, 'spray.wav', kind='audio')
    for k, at in enumerate(P['sfx']):
        attach(float(at), lambda off, sid=sid, sdu=sdu: f'<asset-clip ref="{sid}" lane="-3" offset="{fr(off)}" start="0s" duration="{fr(sdu)}" name="Spray" audioRole="effects"/>')
final = f'{JD}/{ST["video"]}'
if os.path.exists(final):
    rid, _ = asset(final, 'finished-render.mp4', kind='video')
    attach(0.0, lambda off: f'<asset-clip ref="{rid}" lane="5" offset="{fr(off)}" start="0s" duration="{fr(total)}" name="Finished render (reference)" enabled="0"/>')

clips_xml = []
for s in spine:
    kids = ''.join(x(off) for off, x in s['kids'])
    marker = ''
    if P.get('whip') is not None and s['offset'] <= float(P['whip']) < s['offset'] + s['dur'] + 1e-6:
        marker = f'<marker start="{fr(s["start"] + float(P["whip"]) - s["offset"])}" duration="1/30s" value="Whip blur + whoosh (style kit: hook-out)"/>'
    clips_xml.append(f'<asset-clip ref="{s["ref"]}" offset="{fr(s["offset"])}" name="{s["name"]}" start="{fr(s["start"])}" duration="{fr(s["dur"])}" tcFormat="NDF">'
                     f'<adjust-conform type="fill"/>{marker}{kids}</asset-clip>')

xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.10">
<resources>
<format id="r1" name="FFVideoFormatRateUndefined" frameDuration="1/{FPS}s" width="{W}" height="{H}" colorSpace="1-1-1 (Rec. 709)"/>
<effect id="r2" name="Basic Title" uid="{TITLE_UID}"/>
{chr(10).join(res_xml)}
</resources>
<library><event name="Celani ad generator"><project name="{html.escape(NAME)}">
<sequence format="r1" duration="{fr(total)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">
<spine>
{chr(10).join(clips_xml)}
</spine>
</sequence></project></event></library>
</fcpxml>
'''
open(f'{OUT}/{NAME}.fcpxml', 'w').write(xml)
open(f'{OUT}/captions.srt', 'w').write('\n'.join(srt))
for fn in ['TikTokSans-VF.ttf'] + ([PFONT] if PFONT else []):
    if os.path.exists(nl2.S + '/fonts/' + fn):
        shutil.copy(nl2.S + '/fonts/' + fn, OUT + '/fonts/' + fn)
open(f'{OUT}/README.txt', 'w').write(f'''{NAME}: rough draft for DaVinci Resolve (made by the Celani ad generator)

1. Unzip this folder somewhere it will stay (the timeline points at the media/ folder next to it).
2. Install the fonts once: double-click each file in fonts/ and click Install. Restart Resolve if it was open.
3. In Resolve: File > Import > Timeline..., pick {NAME}.fcpxml. Leave "Automatically import source clips into media pool" ticked.
   If Resolve says clips are offline, right-click them in the Media Pool > Relink, and point it at the media/ folder.
4. Timeline settings are 1080 x 1920 at 30 fps.

Tracks
  V1  the shots, hard cuts, each one a full-length source clip trimmed in place (drag an edge to extend)
  V2  white title bars behind the hook and the end offer
  V3  hook and end-offer text          V4  spoken captions (2-3 words, timed to the voice)
  V5  the finished render, switched off, for comparison
  A1  voiceover      A2  music (about 10 dB under the voice, not ducked: duck it or adjust to taste)      A3  whoosh
A marker on V1 shows where the whip blur goes out of the hook (style kit: hook-out whip, 8 frames).
captions.srt has the same captions as a subtitle file if you prefer Resolve's subtitle track.

Not carried over (Resolve re-does these): the whip blur itself, the phone look on AI shots, film grain, the final loudness pass (-14 LUFS).
Text sizes, colours, outline and positions come from your style kit (kit {kit.get("kitVersion")}).
''')
zp = f'{JD}/RESOLVE-{NAME}.zip'
with zipfile.ZipFile(zp + '.part', 'w', zipfile.ZIP_DEFLATED) as z:
    for root, _, files in os.walk(OUT):
        for f in files:
            full = os.path.join(root, f)
            z.write(full, os.path.join(f'RESOLVE-{NAME}', os.path.relpath(full, OUT)),
                    compress_type=zipfile.ZIP_STORED if f.endswith(('.mp4', '.mov', '.png')) else zipfile.ZIP_DEFLATED)
os.replace(zp + '.part', zp)
shutil.rmtree(OUT, ignore_errors=True)
print(json.dumps(dict(zip=os.path.basename(zp), mb=round(os.path.getsize(zp) / 1e6, 1), shots=len(spine), captions=n_srt)))
