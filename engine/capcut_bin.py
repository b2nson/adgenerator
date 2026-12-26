"""Fill CapCut's Media panel: list every video/audio file of the project in draft_meta_info.json (type 0 = imported media)."""
import json, sys, os, uuid, subprocess, time
P = sys.argv[1]                                  # project folder (local copy)
REAL = sys.argv[2]                               # same folder's path on the Mac
info = json.load(open(f'{P}/draft_info.json'))
meta = json.load(open(f'{P}/draft_meta_info.json'))
now = int(time.time()); items, seen = [], set()
for kind, mt in (('videos', 'video'), ('audios', 'music')):
    for m in info['materials'].get(kind, []):
        path = m.get('path') or ''
        if not path or path in seen: continue
        seen.add(path)
        local = path.replace(REAL, P)
        pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=width,height', '-of', 'json', local],
                                       capture_output=True, text=True).stdout or '{}')
        st = next((s for s in pr.get('streams', []) if s.get('width')), {})
        items.append(dict(create_time=now, duration=int(float(pr.get('format', {}).get('duration', 0)) * 1e6), extra_info=os.path.basename(path),
                          file_Path=path, height=st.get('height', 0), id=str(uuid.uuid4()).upper(), import_time=now,
                          import_time_ms=now * 1000000, item_source=1, md5='', metetype=mt,
                          roughcut_time_range=dict(duration=-1, start=-1), sub_time_range=dict(duration=-1, start=-1), type=0,
                          width=st.get('width', 0)))
for g in meta['draft_materials']:
    if g['type'] == 0: g['value'] = items
json.dump(meta, open(f'{P}/draft_meta_info.json', 'w'), ensure_ascii=False)
print(len(items), 'media items listed')
