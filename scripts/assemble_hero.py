import json,re,sys,shutil
from pathlib import Path
root=Path.cwd()
source=Path(sys.argv[1])
data=json.loads((source/'hero-welds.json').read_text())
data={"width":data["width"],"height":data["height"],"welds":[
 {"id":w["id"],"x":w["x"],"y":w["y"],"joint":w.get("joint",w.get("joint_type",""))} for w in data["welds"]]}
settings=json.loads(Path(sys.argv[2]).read_text())
assert all(len(offset)==2 for offset in settings.values())
for w in data["welds"]:
 w["offset"]=settings[w["id"]]
 assert w["joint"] in {"BW","SW","FW"}
assert len(data['welds'])==len(settings)
img=root/'dist/assets/splash-spool.png'
shutil.copyfile(source/'hero.png',img)
p=root/'dist/index.html'
doc=p.read_text()
embed=json.dumps(data,separators=(',',':')).replace("<",r"\u003c")
figure=f'''<figure class="drawing" data-weld-overlay data-animation="ready">
<div class="weld-stage">
<img class="drawing-sheet" src="assets/splash-spool.png" width="{data['width']}" height="{data['height']}" alt="A rendered synthetic piping isometric. The overlay labels {len(data['welds'])} verified weld joints, not elbow centerpoints.">
<canvas class="weld-canvas" aria-hidden="true"></canvas>
</div>
<script type="application/json" id="weld-hero-data">{embed}</script>
</figure>'''
doc,n=re.subn(r'<figure class="drawing"(?:[^>]*?)>.*?</figure>',lambda _:figure,doc,count=1,flags=re.S)
assert n==1
if 'assets/weld-overlay.js' not in doc:
 doc=doc.replace('</body>','<script defer src="assets/weld-overlay.js"></script></body>')
p.write_text(doc)
