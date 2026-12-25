"""Verify all WeldPoint routes, links, navigation, unified interactive WeldBench/QVDBench UI, and feeds."""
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
    "index.html": None,
    "benchmarks/index.html": ["#weld-mapping", "#document-extraction", "#standards"],
    "benchmarks/weldbench/index.html": ["#compare", "#skills", "#methods"],
    "benchmarks/qvdbench/index.html": ["#compare", "#methods"],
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
    if jumps is None:
        assert "On this page" not in navs[p], (page, navs[p].get("On this page"))
    else:
        assert navs[p]["On this page"] == jumps, (page, navs[p].get("On this page"))

for rpage in redirect_pages:
    text = (DIST / rpage).read_text(encoding="utf-8")
    assert 'http-equiv="refresh"' in text, rpage
    assert navs[DIST / rpage] == {}, rpage

# Verify all unified & per-track results.json feeds
wb_res = json.loads((DIST / "benchmarks/weldbench/results.json").read_text(encoding="utf-8"))
assert wb_res["suite"] == "weldbench" and len(wb_res["rows"]) >= 37
assert any(r["filter_key"] == "mapflashcard" for r in wb_res["rows"])
assert any(r["filter_key"] == "maploupe" for r in wb_res["rows"])
assert any(r["filter_key"] == "oneshot" for r in wb_res["rows"])
assert any(r.get("archived") and r["name"] == "Claude Sonnet 4.6" for r in wb_res["rows"])

for t in CATALOG["tracks"]:
    res_path = DIST / "benchmarks" / t["slug"] / "results.json"
    assert res_path.is_file(), t["slug"]

# Exercise WeldBench + QVDBench interactive JS in Node.js
wb_html = (DIST / "benchmarks/weldbench/index.html").read_text(encoding="utf-8")
assert "coming soon" not in wb_html.lower()
assert 'id="local"' not in wb_html
wb_script = re.search(r"<script>(.*?)</script>", wb_html, re.S).group(1)

qvd_html = (DIST / "benchmarks/qvdbench/index.html").read_text(encoding="utf-8")
qvd_script = re.search(r"<script>(.*?)</script>", qvd_html, re.S).group(1)

mock_dom = """
function makeEl(id){
  const el = {
    id, value:'', checked:false, innerHTML:'', textContent:'', style:{}, dataset:{}, attrs:{}, listeners:{}, open:false,
    classList:{set:new Set(), toggle(c,v){if(v)this.set.add(c);else this.set.delete(c);}, contains(c){return this.set.has(c);}},
    addEventListener(ev,fn){this.listeners[ev]=fn;},
    setAttribute(k,v){this.attrs[k]=v;},
    getAttribute(k){return this.attrs[k];},
    querySelector(q){if(q==='.cnt'){if(!this._cnt)this._cnt=makeEl(id+'-cnt');return this._cnt;}return null;},
    showModal(){this.open=true;},
    close(){this.open=false;},
  };
  return el;
}
const els={};
for(const id of [
  '#plot','#chart-key','#list','#results-table','#table-empty','#runline',
  '#skill-plot','#skill-stats','#skill-key','#skill-note',
  '#show-archived','#arch-wrap','#sort','#reset-filters','#open-modal',
  '#model-modal','#close-modal','#modal-done','#modal-search','#modal-select-all',
  '#modal-clear-all','#modal-matrix-body','#modal-count','#clear-pins'
]){
  els[id]=makeEl(id);
}
els['#sort'].value='f';
const pills=['mapflashcard','maploupe','oneshot','grounding','all','mtr','wps','rt','pwht','cal'].map(k=>{
  const p=makeEl('pill-'+k); p.dataset={filter:k}; return p;
});
const axisBtns=['cost','time'].map(k=>{
  const b=makeEl('axis-'+k); b.dataset={axis:k}; return b;
});
const window={location:{search:'',pathname:'/benchmarks/weldbench/',hash:''},history:{replaceState(){}}};
const document={
  querySelector(q){return els[q]||makeEl(q);},
  querySelectorAll(q){
    if(q.includes('data-filter'))return pills;
    if(q.includes('data-axis'))return axisBtns;
    return [];
  },
};
"""

with tempfile.TemporaryDirectory() as d:
    js = Path(d) / "wb_ui.js"
    js.write_text(wb_script, encoding="utf-8")
    subprocess.run(["node", "--check", str(js)], check=True)
    wb_test = mock_dom + wb_script + """
// 1. Default view is MapFlashCard (all non-archived models), Sonnet 4.6 hidden!
const fcActive = DATA.rows.filter(r=>r.filter_key==='mapflashcard' && !r.archived).length;
const fcAll = DATA.rows.filter(r=>r.filter_key==='mapflashcard').length;
if(fcActive < 12 || fcAll <= fcActive) process.exit(9);
if(state.activePill !== 'mapflashcard') process.exit(10);
if((els['#list'].innerHTML.match(/<tr class="data-row/g)||[]).length !== fcActive) process.exit(11);
if(els['#list'].innerHTML.includes('Claude Sonnet 4.6')) process.exit(12);
if(els['#plot'].innerHTML.includes('Claude Sonnet 4.6')) process.exit(13);
// Subtitle convention + non-bold thinking + time/1k format + per-task tooltip + colspan=3 mobile
if(!els['#list'].innerHTML.includes('mapflashcard/openrouter')) process.exit(14);
if(!els['#list'].innerHTML.includes('class="thinking"')) process.exit(15);
if(!els['#list'].innerHTML.includes('hr ')) process.exit(16);
if(!els['#list'].innerHTML.includes('per drawing')) process.exit(17);
if(!els['#list'].innerHTML.includes('colspan="3"')) process.exit(18);
// Low-opacity unselected benchmarks are rendered on the SAME chart!
if(!els['#plot'].innerHTML.includes('fill-opacity="0.15"')) process.exit(19);
// Filter button shows counts
if(pills.find(p=>p.dataset.filter==='mapflashcard')._cnt.textContent !== '('+fcActive+')') process.exit(20);
if(pills.find(p=>p.dataset.filter==='grounding')._cnt.textContent !== '(0)') process.exit(21);
// 2. Toggle Show Archived -> Claude Sonnet 4.6 appears
els['#show-archived'].checked=true;
els['#show-archived'].listeners.change({target:els['#show-archived']});
if((els['#list'].innerHTML.match(/<tr class="data-row/g)||[]).length !== fcAll) process.exit(22);
if(!els['#list'].innerHTML.includes('Claude Sonnet 4.6')) process.exit(23);
// 3. Toggle X-axis to Time / 1K -> axis label updates & dot size legend switches to spend
axisBtns.find(b=>b.dataset.axis==='time').listeners.click();
if(!els['#plot'].innerHTML.includes('HOURS / 1,000 DRAWINGS')) process.exit(24);
if(!els['#chart-key'].innerHTML.includes('spend (USD / 1K')) process.exit(25);
// 4. Open modal & verify checkbox matrix columns
els['#open-modal'].listeners.click();
if(!els['#modal-matrix-body'].innerHTML.includes('MapFlashCard')) process.exit(26);
if(!els['#modal-matrix-body'].innerHTML.includes('OneShot')) process.exit(27);
// 5. Clicking a table row pins it without removing other rows
const rid = DATA.rows.find(r=>r.name==='Claude Opus 5.6' && r.filter_key==='mapflashcard').run_id;
els['#list'].listeners.click({target:{closest(){return {dataset:{runid:rid}};}}});
if(!state.pinnedIds.has(rid)) process.exit(28);
if((els['#list'].innerHTML.match(/<tr class="data-row/g)||[]).length !== fcAll) process.exit(29);
if(!els['#list'].innerHTML.includes('is-pinned')) process.exit(30);
// 6. Local run with cost_1k === null renders '—' in table and plots on Est. Time / 1K
if(!els['#skill-plot'].innerHTML.includes('<svg') || !els['#skill-plot'].innerHTML.includes('SKILL LIFT')) process.exit(34);
if(!els['#skill-stats'].innerHTML.includes('MapFlashCard avg')) process.exit(35);
state.pinnedIds.clear();
DATA.rows.push({run_id:'local-test',name:'WeldPoint-9B',thinking:'off',runtime:'local',archived:false,score:91.5,cost_1k:null,billed_usd:null,attempts:60,color:'#0f766e',median_s:2.1,track:'weldbench-mapflashcard',filter_key:'mapflashcard',filter_label:'MapFlashCard'});
state.xAxis='cost'; update();
if(!els['#list'].innerHTML.includes('mapflashcard/local') || !els['#list'].innerHTML.includes('cost-na')) process.exit(31);
if(!els['#chart-key'].innerHTML.includes('view on Est. Time / 1K')) process.exit(32);
state.xAxis='time'; update();
if(!els['#plot'].innerHTML.includes('WeldPoint-9B')) process.exit(33);
"""
    js.write_text(wb_test, encoding="utf-8")
    subprocess.run(["node", str(js)], check=True)

    qjs = Path(d) / "qvd_ui.js"
    qjs.write_text(qvd_script, encoding="utf-8")
    subprocess.run(["node", "--check", str(qjs)], check=True)
    qvd_test = mock_dom + qvd_script + """
if(!els['#plot'].innerHTML.includes('<svg')) process.exit(40);
if(pills.find(p=>p.dataset.filter==='mtr')._cnt.textContent !== '(0)') process.exit(41);
"""
    qjs.write_text(qvd_test, encoding="utf-8")
    subprocess.run(["node", str(qjs)], check=True)

renderer = (DIST / "generators/pcf2iso/index.html").read_text(encoding="utf-8")
assert {"python-rendering", "condensate-header"} <= ids[DIST / "generators/pcf2iso/index.html"]
home = (DIST / "index.html").read_text(encoding="utf-8")
assert {"demo", "benchmarks", "generators", "model"} <= ids[DIST / "index.html"]
assert "<h1>AI for real QC bottlenecks</h1>" in home
assert 'class="kicker"' not in home
assert 'class="actions"' not in home
assert home.count('class="pillar-card"') == 3
assert home.count('class="doc-sheet ') == 3
for p in DIST.rglob("*.html"):
    text = p.read_text(encoding="utf-8")
    assert "Design preview" not in text and "site-preview" not in text, str(p)

print(
    f"Verified {len(expected_pages)} active routes, {len(redirect_pages)} redirects, "
    f"reconciled WeldBench ({len(wb_res['rows'])} runs across 3 methods), modal matrix, x-axis toggle, archived filter, and compact table."
)
