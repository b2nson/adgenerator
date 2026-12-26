"""11-09 Benson: download one storyboard line's voiceover. Uses the same per-sentence cache as the render,
so a line that was already voiced is free, and a line voiced here is free in the render later."""
import sys, os, json, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nl2
voice, text, out = sys.argv[1], sys.argv[2], sys.argv[3]
r = nl2.tts(voice, [text])
shutil.copyfile(r[0], out)
print(json.dumps(dict(spent=nl2._SPENT[0])))
