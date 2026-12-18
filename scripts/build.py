"""Build the private preview from reviewed aggregate-only illustrative JSON."""
from html import escape
from pathlib import Path
import json
import math
import re

ROOT=Path(__file__).resolve().parents[1]
data=json.loads((ROOT/"data/illustrative-results.json").read_text())
assert data["status"]=="illustrative" and data["schema_version"]==1
rows=[]
for record in data["charts"]:
    allowed={"name","full_record_f1","billed_usd","attempted_drawings","color"}
    assert set(record)==allowed
    name,f1,cost,attempts,color=(record[k] for k in ("name","full_record_f1","billed_usd","attempted_drawings","color"))
    assert 0<=f1<=1 and math.isfinite(cost) and cost>=0 and type(attempts) is int and attempts>0
    assert re.fullmatch(r"#[a-fA-F0-9]{6}",color)
    rows.append((name,f1*100,cost/attempts*1000,color))
assert len(rows)==len({r[0] for r in rows})
L,T,W,H=51,21,585,250
cmax=max(20,20*math.ceil(max(r[2] for r in rows)/20))
fmin=max(0, min(95,5*math.floor(min(r[1] for r in rows)/5)))
px=lambda c:L+W*c/cmax
py=lambda f:T+H*(100-f)/(100-fmin)
s=[]
ytick=5 if 100-fmin<=40 else 10
for f in range(fmin,101,ytick):
    y=py(f)
    s.append(f'<path d="M{L} {y}h{W}" stroke="#e2e5eb" stroke-dasharray="2 4"/><text x="39" y="{y+4}" text-anchor="end">{f}%</text>')
for c in range(0,cmax+1,max(1,cmax//5)):
    x=px(c)
    s.append(f'<path d="M{x} {T}v{H}" stroke="#eceef2"/><text x="{x}" y="{T+H+23}" text-anchor="middle">${c}</text>')
s.append(f'<path d="M{L} {T}v{H}h{W}" fill="none" stroke="#bdc4cf"/>')
front=[]
for row in sorted(rows,key=lambda r:(r[2],-r[1])):
    if not front or row[1]>front[-1][1]:
        front.append(row)
s.append(f'<polyline points="{" ".join(f"{px(c):.1f},{py(f):.1f}" for _,f,c,_ in front)}" fill="none" stroke="#536174" stroke-width="1.35" stroke-dasharray="4 5"/>')
for i,(name,f,c,color) in enumerate(rows):
    n=escape(name)
    x,y=px(c),py(f)
    anchor="end" if c>.78*cmax else "start"
    tx=x+(-12 if anchor=="end" else 12)
    ty=y+(-12 if i in (0,1,2) else 20)
    s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="{color}" fill-opacity=".12"/><circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{color}" stroke="white" stroke-width="2"><title>{n}: {f:.1f}% full-record F1, ${c:.2f} per 1,000 attempted drawings</title></circle><text class="point" x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}">{n}</text>')
s.append('<text x="343" y="322" text-anchor="middle" class="axis">HOSTED API SPEND · USD / 1,000 DRAWINGS</text>')
svg=f'<svg viewBox="0 0 665 334" role="img" aria-labelledby="plot-title plot-desc"><title id="plot-title">Illustrative weld quality versus hosted spend</title><desc id="plot-desc">Five fictional models. Higher full-record F1 and lower spending is better. The dotted line connects the illustrative best trade-offs. Exact values follow in the comparison table.</desc>{"".join(s)}</svg>'
template=(ROOT/"src/weldbench.html").read_text()
# Embed aggregated data for an offline and buildless-at-runtime static page.
template,n=re.subn(r'<div class="plot"><svg.*?</svg></div>',lambda _:f'<div class="plot">{svg}</div>',template,count=1,flags=re.S)
assert n==1
template,n=re.subn(r"const rows=.*?;",lambda _:"const rows="+json.dumps(rows).replace("<",r"\u003c")+";",template,count=1)
assert n==1
template=template.replace("width:${c}%",r"width:${c/"+str(cmax)+r"*100}%")
template=template.replace("Hosted B costs $10.70 for 250 drawings, or $42.80 per 1,000.",f'{escape(data["charts"][1]["name"])} costs ${data["charts"][1]["billed_usd"]:.2f} for {data["charts"][1]["attempted_drawings"]:,} drawings, or ${rows[1][2]:.2f} per 1,000.')
template=template.replace("<title>",'<link rel="icon" type="image/svg+xml" href="/assets/weldpoint.svg"><title>',1)
assert data.get("track") == "agents"
track = ROOT/"dist/weldbench/agents"
track.mkdir(parents=True, exist_ok=True)
(track/"index.html").write_text(template)
(track/"results.json").write_text(json.dumps(data,indent=2)+"\n")
