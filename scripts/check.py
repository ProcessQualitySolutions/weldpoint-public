from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote,urlsplit
import json,re,subprocess,tempfile
root=Path(__file__).resolve().parents[1]/"dist"
ids={}
links={}
navs={}
class Page(HTMLParser):
    def __init__(self,p):
        super().__init__(); self.p=p; ids[p]=set(); links[p]=[]; navs[p]={}; self.section=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="nav":
            self.section=attrs["aria-label"]; navs[self.p][self.section]=[]
        if tag=="a" and self.section: navs[self.p][self.section].append(attrs["href"])
        if ident:=attrs.get("id"):
            assert ident not in ids[self.p],(self.p,ident)
            ids[self.p].add(ident)
        for k in ("href","src","srcset"):
            if href:=attrs.get(k): links[self.p].append(href)
    def handle_endtag(self,tag):
        if tag=="nav": self.section=None
for p in root.rglob("*.html"):Page(p).feed(p.read_text())
for p,references in links.items():
    for href in references:
        x=urlsplit(href)
        if x.scheme or x.netloc:continue
        dest=(root/unquote(x.path[1:])).resolve() if x.path.startswith("/") else (p.parent/unquote(x.path)).resolve() if x.path else p
        if dest.is_dir():dest=dest/"index.html"
        assert dest.is_file(),(str(p),href)
        if x.fragment: assert x.fragment in ids[dest],(str(p),href)
expected={
    "index.html": ["#demo","#workflow","#model"],
    "renderer/index.html": ["#python-rendering","#condensate-header"],
    "weldbench/index.html": ["#tracks","#comparison"],
    "weldbench/agents/index.html": ["#compare","#local","#methods"],
    "weldbench/agents/runs/example/index.html": ["#summary","#breakdown","#methods"],
    "spoollab/index.html": ["#purpose","#workflow","#comparison"],
}
assert {str(p.relative_to(root)) for p in navs}==set(expected)
for page,jumps in expected.items():
    assert navs[root/page]=={"Site":["/","/weldbench/","/spoollab/","/renderer/"],"On this page":jumps}
assert "Possible future track" in (root/"weldbench/index.html").read_text()
bench=(root/"weldbench/agents/index.html").read_text()
data=json.loads((root/"weldbench/agents/results.json").read_text())
old=json.loads((root/"weldbench/results.json").read_text())
assert data["track"]=="agents" and old["charts"]==data["charts"]
rows=json.loads(re.search(r"const rows=(.*?);",bench).group(1))
for m,(name,score,cost,color) in zip(data["charts"],rows,strict=True):
    assert name==m["name"] and score==m["full_record_f1"]*100
    assert cost==m["billed_usd"]/m["attempted_drawings"]*1000
    assert f"${cost:.2f}" in bench
assert "Mock data only" in bench and "WeldBench-Agents" in bench and data["status"]=="illustrative"
for txt in ("WeldPoint mapping skill","OpenCode","OpenRouter","including retries"):assert txt in bench
script=re.search(r"<script>(.*?)</script>",bench,re.S).group(1)
with tempfile.TemporaryDirectory() as d:
    js=Path(d)/"ui.js";js.write_text(script)
    subprocess.run(["node","--check",str(js)],check=True)
    # Minimal DOM harness to assert both sort orders and five rows. Browser
    # QA additionally checks visual layout and actual navigation.
    pre="""const select={value:'f',addEventListener(){}}; const list={innerHTML:''}; const document={querySelector(q){return q==='#sort'?select:list;}};"""
    post="""if((list.innerHTML.match(/<tr /g)||[]).length!==5||list.innerHTML.indexOf('Hosted A')>list.innerHTML.indexOf('Hosted E'))process.exit(1);select.value='c';update();if(list.innerHTML.indexOf('Hosted E')>list.innerHTML.indexOf('Hosted A'))process.exit(2);"""
    js.write_text(pre+script+post)
    subprocess.run(["node",str(js)],check=True)
example_url="/weldbench/agents/runs/example/"
detail=(root/example_url.lstrip("/")/"index.html").read_text()
assert example_url in links[root/"weldbench/agents/index.html"]
assert "Illustrative run · Not benchmark results" in detail
def shown(key):
    return re.search(fr'id="{key}">(.*?)<',detail).group(1)
example=next(row for row in data["charts"] if row["name"]=="Hosted E")
matched,missed,extra,full,attr,wrong_type=(int(shown(k)) for k in (
    "matched","unmatched-expected","unmatched-predictions","full-match","attribute-error","type-error"))
assert matched==full+attr+wrong_type
denom=2*matched+missed+extra
assert shown("placement-f1")==f"{2*matched/denom:.1%}"
assert shown("full-record-f1")==f"{2*full/denom:.1%}"==f'{example["full_record_f1"]:.1%}'
assert f"{2*(full+attr)/denom:.1%} typed F1" in detail
assert int(shown("attempted-drawings"))==example["attempted_drawings"]
assert 0<int(shown("failed-drawings"))<int(shown("attempted-drawings"))
assert shown("total-spend")==f'${example["billed_usd"]:.2f}'
assert shown("normalized-spend")==f'${example["billed_usd"]/example["attempted_drawings"]*1000:.2f}'
renderer=(root/"renderer/index.html").read_text()
assert {"python-rendering","condensate-header"} <= ids[root/"renderer/index.html"]
assert renderer.index('id="python-rendering"') < renderer.index('id="condensate-header"')
assert "rendering itself uses no AI tokens" in renderer
assert "condensate-sheet.png" in renderer and "condensate-detail.png" in renderer
assert "clearer-callouts.png" not in renderer and "Before and after" not in renderer
home=(root/"index.html").read_text()
hero=home.split('class="hero-copy"',1)[1].split("<figure",1)[0]
assert re.search(r'class="button primary" href="/weldbench/">Explore WeldBench',hero)
assert 'href="#model"' in hero and "PCF render" not in hero
assert {"demo","workflow","model","renderer"} <= ids[root/"index.html"]
assert "SpoolLab" in home and "Model in development" in home
print("Six routes, page links, section jumps, example detail, mock values, and both sort orders verified.")
