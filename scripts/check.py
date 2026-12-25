"""Verify all WeldPoint routes, links, navigation, unified filterable benchmark pages, and UI scripts."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
import json
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
CATALOG = json.loads((ROOT / "data/benchmarks.json").read_text(encoding="utf-8"))

ids = {}
links = {}
navs = {}


class Page(HTMLParser):
    def __init__(self, p):
        super().__init__()
        self.p = p
        ids[p] = set()
        links[p] = []
        navs[p] = {}
        self.section = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav":
            self.section = attrs["aria-label"]
            navs[self.p][self.section] = []
        if tag == "a" and self.section:
            navs[self.p][self.section].append(attrs["href"])
        if ident := attrs.get("id"):
            assert ident not in ids[self.p], (self.p, ident)
            ids[self.p].add(ident)
        for k in ("href", "src", "srcset"):
            if href := attrs.get(k):
                links[self.p].append(href)

    def handle_endtag(self, tag):
        if tag == "nav":
            self.section = None


for p in DIST.rglob("*.html"):
    Page(p).feed(p.read_text(encoding="utf-8"))

# Verify every relative/root link and fragment target resolves cleanly
for p, references in links.items():
    for href in references:
        x = urlsplit(href)
        if x.scheme or x.netloc:
            continue
        dest = (
            (DIST / unquote(x.path[1:])).resolve()
            if x.path.startswith("/")
            else (p.parent / unquote(x.path)).resolve()
            if x.path
            else p
        )
        if dest.is_dir():
            dest = dest / "index.html"
        assert dest.is_file(), (str(p), href)
        if x.fragment:
            assert x.fragment in ids[dest], (str(p), href)

expected_site_nav = ["/", "/benchmarks/", "/generators/"]
expected_pages = {
    "index.html": ["#demo", "#benchmarks", "#generators", "#model"],
    "benchmarks/index.html": ["#weld-mapping", "#document-extraction", "#standards"],
    "benchmarks/weldbench/index.html": ["#compare", "#local", "#methods"],
    "benchmarks/qvdbench/index.html": ["#compare", "#local", "#methods"],
    "benchmarks/weldbench-agents/runs/example/index.html": ["#summary", "#breakdown", "#methods"],
    "generators/index.html": ["#isometrics", "#documents", "#seed-hygiene"],
    "generators/spoollab/index.html": ["#purpose", "#workflow", "#tiers", "#comparison"],
    "generators/pcf2iso/index.html": ["#python-rendering", "#condensate-header"],
    "generators/documents/index.html": ["#pipeline", "#calibration", "#mtr", "#wps", "#rt", "#pwht"],
}
redirect_pages = {
    "weldbench/index.html",
    "weldbench/agents/index.html",
    "benchmarks/weldbench-agents/index.html",
    "benchmarks/weldbench-mapflashcard/index.html",
    "benchmarks/weldbench-maploupe/index.html",
    "benchmarks/weldbench-oneshot/index.html",
    "benchmarks/weldbench-grounding/index.html",
    "benchmarks/qvdbench-mtr/index.html",
    "benchmarks/qvdbench-wps/index.html",
    "benchmarks/qvdbench-rt/index.html",
    "benchmarks/qvdbench-pwht/index.html",
    "benchmarks/qvdbench-cal/index.html",
    "benchmarks/mtr-extract/index.html",
    "benchmarks/wps-extract/index.html",
    "benchmarks/rt-extract/index.html",
    "benchmarks/pwht-extract/index.html",
    "benchmarks/cal-extract/index.html",
    "spoollab/index.html",
    "renderer/index.html",
}

actual_rel = {p.relative_to(DIST).as_posix() for p in navs}
assert actual_rel == set(expected_pages) | redirect_pages, (
    actual_rel - (set(expected_pages) | redirect_pages),
    (set(expected_pages) | redirect_pages) - actual_rel,
)

for page, jumps in expected_pages.items():
    p = DIST / page
    assert navs[p]["Site"] == expected_site_nav, (page, navs[p].get("Site"))
    assert navs[p]["On this page"] == jumps, (page, navs[p].get("On this page"))
    if page in ("benchmarks/weldbench/index.html", "benchmarks/qvdbench/index.html"):
        assert "/benchmarks/" in links[p], page

for rpage in redirect_pages:
    text = (DIST / rpage).read_text(encoding="utf-8")
    assert 'http-equiv="refresh"' in text, rpage
    assert navs[DIST / rpage] == {}, rpage

# Verify all unified and per-track results.json feeds
for suite_slug in ("weldbench", "qvdbench"):
    sp = DIST / "benchmarks" / suite_slug / "results.json"
    assert sp.is_file(), suite_slug
    sdata = json.loads(sp.read_text(encoding="utf-8"))
    assert sdata["suite"] == suite_slug

for t in CATALOG["tracks"]:
    slug = t["slug"]
    res_path = DIST / "benchmarks" / slug / "results.json"
    assert res_path.is_file(), slug
    res = json.loads(res_path.read_text(encoding="utf-8"))
    assert res["track"] == slug

# Verify unified WeldBench UI script (filters, chart SVG, sort, single-model mode) in Node.js
wb_html = (DIST / "benchmarks/weldbench/index.html").read_text(encoding="utf-8")
assert "MapFlashCard" in wb_html and "MapLoupe" in wb_html and "OneShot" in wb_html and "All benchmarks" in wb_html
wb_script = re.search(r"<script>(.*?)</script>", wb_html, re.S).group(1)

qvd_html = (DIST / "benchmarks/qvdbench/index.html").read_text(encoding="utf-8")
for lbl in ("All doc types", "MTR", "WPS", "RT", "PWHT", "Calibration"):
    assert lbl in qvd_html, lbl
qvd_script = re.search(r"<script>(.*?)</script>", qvd_html, re.S).group(1)

mock_dom = """
function makeEl(id){
  return {
    id, value:'all', innerHTML:'', textContent:'', style:{}, dataset:{}, attrs:{}, listeners:{},
    addEventListener(ev,fn){this.listeners[ev]=fn;},
    setAttribute(k,v){this.attrs[k]=v;},
    getAttribute(k){return this.attrs[k];},
  };
}
const els={};
for(const id of ['#plot','#chart-key','#list','#results-table','#table-empty','#runline','#model-filter','#sort','#reset-filters']){
  els[id]=makeEl(id);
}
els['#sort'].value='f';
const pills=['mapflashcard','maploupe','oneshot','grounding','all','mtr','wps','rt','pwht','cal'].map(k=>{
  const p=makeEl('pill-'+k); p.dataset={filter:k}; return p;
});
const window={location:{search:'',pathname:'/benchmarks/weldbench/',hash:''},history:{replaceState(){}}};
const document={
  querySelector(q){return els[q]||makeEl(q);},
  querySelectorAll(){return pills;},
};
"""

with tempfile.TemporaryDirectory() as d:
    js = Path(d) / "wb_ui.js"
    js.write_text(wb_script, encoding="utf-8")
    subprocess.run(["node", "--check", str(js)], check=True)
    wb_test = mock_dom + wb_script + """
if(!els['#plot'].innerHTML.includes('<svg')) process.exit(10);
if((els['#list'].innerHTML.match(/<tr class="data-row"/g)||[]).length < 10) process.exit(11);
if(!els['#list'].innerHTML.includes('colspan="3"')) process.exit(111);
if(els['#list'].innerHTML.indexOf('Claude Opus 5.6') > els['#list'].innerHTML.indexOf('Gemini 3.5 Flash Lite')) process.exit(12);
// Sort by cost
els['#sort'].value='c'; els['#sort'].listeners.change({target:els['#sort']});
if(els['#list'].innerHTML.indexOf('DeepSeek V4.1 Flash') > els['#list'].innerHTML.indexOf('Claude Opus 5.6')) process.exit(13);
// Sort by speed
els['#sort'].value='t'; els['#sort'].listeners.change({target:els['#sort']});
if(els['#list'].innerHTML.indexOf('Gemini 3.5 Flash Lite') > els['#list'].innerHTML.indexOf('Qwen4 35B A3B')) process.exit(14);
// Filter to single model -> switches benchmark filter to 'all'
els['#model-filter'].value='Claude Opus 5.6';
els['#model-filter'].listeners.change({target:els['#model-filter']});
if(state.filter !== 'all') process.exit(15);
if((els['#list'].innerHTML.match(/<tr class="data-row"/g)||[]).length !== 1) process.exit(16);
if(!els['#list'].innerHTML.includes('Claude Opus 5.6')) process.exit(17);
// Switch to planned benchmark -> shows empty state cleanly
pills.find(p=>p.dataset.filter==='grounding').listeners.click();
if(!els['#plot'].innerHTML.includes('empty-box')) process.exit(18);
"""
    js.write_text(wb_test, encoding="utf-8")
    subprocess.run(["node", str(js)], check=True)

    qjs = Path(d) / "qvd_ui.js"
    qjs.write_text(qvd_script, encoding="utf-8")
    subprocess.run(["node", "--check", str(qjs)], check=True)
    qvd_test = mock_dom + qvd_script + """
if(!els['#plot'].innerHTML.includes('empty-box')) process.exit(20);
pills.find(p=>p.dataset.filter==='mtr').listeners.click();
if(!els['#plot'].innerHTML.includes('QVDBench-MTR')) process.exit(21);
"""
    qjs.write_text(qvd_test, encoding="utf-8")
    subprocess.run(["node", str(qjs)], check=True)

# Verify pcf2iso showcase
renderer = (DIST / "generators/pcf2iso/index.html").read_text(encoding="utf-8")
assert {"python-rendering", "condensate-header"} <= ids[DIST / "generators/pcf2iso/index.html"]
assert renderer.index('id="python-rendering"') < renderer.index('id="condensate-header"')
assert "rendering itself uses no AI tokens" in renderer
assert "condensate-sheet.png" in renderer and "condensate-detail.png" in renderer

# Verify Home page
home = (DIST / "index.html").read_text(encoding="utf-8")
hero = home.split('class="hero-copy"', 1)[1].split("<figure", 1)[0]
assert re.search(r'class="button primary" href="/benchmarks/">Explore Benchmarks', hero)
assert 'href="/generators/"' in hero
assert {"demo", "benchmarks", "generators", "model"} <= ids[DIST / "index.html"]
assert "SpoolLab" in home and "QVDBench" in home and "Hugging Face" in home

# Verify Generators intro copy and ensure no Design preview badge remains anywhere
gen_hub = (DIST / "generators/index.html").read_text(encoding="utf-8")
assert "<p>Tools for creating synthetic project drawings and quality records.</p>" in gen_hub
for p in DIST.rglob("*.html"):
    text = p.read_text(encoding="utf-8")
    assert "Design preview" not in text and "site-preview" not in text, str(p)

print(
    f"Verified {len(expected_pages)} active routes, {len(redirect_pages)} redirects, "
    f"unified filterable WeldBench & QVDBench pages, and all {len(CATALOG['tracks'])} benchmark feeds."
)
