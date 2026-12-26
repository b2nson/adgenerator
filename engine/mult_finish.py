"""Finish one Ad Multiplier output:  python mult_finish.py <mid> <aid> <res>
For each part: take the silent Seedance render, hold it to the exact source-part length, restore that part's original audio.
Rejoin the parts, add the optional static caption, QC duration + aspect against the source.  Prints one JSON line."""
import os, sys, json, re, subprocess, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('ADGEN_DATA', '/data')
os.environ.setdefault('ADGEN_TMP', DATA + '/tmp')

MID, AID, RES = sys.argv[1:4]
MD = f'{DATA}/mult/{os.path.basename(MID)}'
M = json.load(open(MD + '/mult.json'))
KEY = f'{AID}_{RES}'
SRC = M['src']


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(' '.join(cmd[:6]) + ' ... ' + r.stderr[-700:])
    return r


def info(p):
    j = json.loads(sh(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', p]).stdout)
    v = next(s for s in j['streams'] if s['codec_type'] == 'video')
    return float(j['format']['duration']), int(v['width']), int(v['height'])


raws = [f'{MD}/raw_{KEY}_{k}.mp4' for k in range(len(SRC['parts']))]
_, W, H = info(raws[0])
W, H = W - W % 2, H - H % 2
fps = 30
segs, notes = [], []
for k, (a, b, du) in enumerate(SRC['parts']):
    rd, _, _ = info(raws[k])
    short = du - rd
    if short > 0.7:
        raise RuntimeError(f'part {k + 1}: model returned {rd:.2f}s for a {du:.2f}s source; regenerate it')
    if short > 0.05:
        notes.append(f'part {k + 1} held last frame {short:.2f}s')
    vf = f'scale={W}:{H}:flags=lanczos,setsar=1,fps={fps},tpad=stop_mode=clone:stop_duration=1,format=yuv420p'
    out = f'{MD}/fin_{KEY}_{k}.mp4'
    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', raws[k]]
    if SRC.get('audio'):
        cmd += ['-i', f'{MD}/part_{k}.mp4', '-filter_complex',
                f'[0:v]{vf}[v];[1:a:0]aresample=44100,asetpts=PTS-STARTPTS,apad=whole_dur={du:.3f},atrim=duration={du:.3f}[a]',
                '-map', '[v]', '-map', '[a]', '-c:a', 'aac', '-b:a', '192k']
    else:
        cmd += ['-vf', vf, '-an']
    cmd += ['-t', f'{du:.3f}', '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-bf', '0', out]
    sh(cmd)
    segs.append(out)

alias = M['avatars'][AID].get('alias', AID)
name = 'CELANI-MULT-' + re.sub(r'[^A-Z0-9]+', '-', alias.upper()).strip('-')[:40] + f'-{RES}.mp4'
final = f'{MD}/{name}'
lst = f'{MD}/cat_{KEY}.txt'
open(lst, 'w').write(''.join(f"file '{p}'\n" for p in segs))
cat = f'{MD}/cat_{KEY}.mp4'
sh(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', cat])

overlay = (M.get('overlay') or '').strip()
if overlay:
    import nl2
    png = f'{MD}/cap_{KEY}.png'
    nl2.caption_png(overlay, 0.16, png)
    sh(['ffmpeg', '-v', 'error', '-y', '-i', cat, '-loop', '1', '-i', png, '-filter_complex',
        f'[1:v]scale={W}:{H}[c];[0:v][c]overlay=0:0:shortest=1,format=yuv420p[v]', '-map', '[v]'] +
       (['-map', '0:a', '-c:a', 'copy'] if SRC.get('audio') else ['-an']) +
       ['-c:v', 'libx264', '-crf', '18', '-preset', 'fast', '-movflags', '+faststart', final])
else:
    sh(['ffmpeg', '-v', 'error', '-y', '-i', cat, '-c', 'copy', '-movflags', '+faststart', final])

fd, fw, fh = info(final)
tol = max(1 / 30, 0.10) + 0.05 * (len(segs) - 1)
qc = []
if abs(fd - SRC['dur']) > tol:
    qc.append(f'duration {fd:.2f}s vs source {SRC["dur"]:.2f}s')
if abs((fw / fh) / (SRC['w'] / SRC['h']) - 1) > 0.015:
    qc.append(f'aspect {fw}x{fh} vs source {SRC["w"]}x{SRC["h"]}')
print(json.dumps(dict(video=name, seconds=round(fd, 2), w=fw, h=fh, qc=qc + notes, error=None)))
