"""Verify all WeldPoint routes, links, navigation, track specs, mock data parity, and UI scripts."""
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
    "benchmarks/weldbench-maploupe/index.html": ["#compare", "#local", "#methods"],
    "benchmarks/weldbench-agents/runs/example/index.html": ["#summary", "#breakdown", "#methods"],
    "benchmarks/weldbench-oneshot/index.html": ["#spec", "#local", "#methods"],
    "benchmarks/weldbench-grounding/index.html": ["#spec", "#local", "#methods"],
    "benchmarks/qvdbench-mtr/index.html": ["#spec", "#local", "#methods"],
    "benchmarks/qvdbench-wps/index.html": ["#spec", "#local", "#methods"],
    "benchmarks/qvdbench-rt/index.html": ["#spec", "#local", "#methods"],
    "benchmarks/qvdbench-pwht/index.html": ["#spec", "#local", "#methods"],
    "benchmarks/qvdbench-cal/index.html": ["#spec", "#local", "#methods"],
    "generators/index.html": ["#isometrics", "#documents", "#seed-hygiene"],
    "generators/spoollab/index.html": ["#purpose", "#workflow", "#tiers", "#comparison"],
    "generators/pcf2iso/index.html": ["#python-rendering", "#condensate-header"],
    "generators/documents/index.html": ["#pipeline", "#calibration", "#mtr", "#wps", "#rt", "#pwht"],
}
redirect_pages = {
    "weldbench/index.html",
    "weldbench/agents/index.html",
    "benchmarks/weldbench-agents/index.html",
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
    if page.startswith("benchmarks/") and page.count("/") == 2:
        # Top benchmark switcher removed; breadcrumb links back to /benchmarks/
        assert "Benchmark tracks" not in navs[p], (page, navs[p])
        assert "/benchmarks/" in links[p], page

for rpage in redirect_pages:
    text = (DIST / rpage).read_text(encoding="utf-8")
    assert 'http-equiv="refresh"' in text, rpage
    assert navs[DIST / rpage] == {}, rpage

# Verify all 8 benchmark results.json files exist and match catalog
for t in CATALOG["tracks"]:
    slug = t["slug"]
    res_path = DIST / "benchmarks" / slug / "results.json"
    assert res_path.is_file(), slug
    res = json.loads(res_path.read_text(encoding="utf-8"))
    if slug == "weldbench-maploupe":
        assert res["status"] == "reviewed" and res["track"] == "weldbench-maploupe"
    else:
        assert res["status"] == "planned" and res["track"] == slug

# Verify WeldBench-MapLoupe chart parity and DOM sort
bench = (DIST / "benchmarks/weldbench-maploupe/index.html").read_text(encoding="utf-8")
data = json.loads((DIST / "benchmarks/weldbench-maploupe/results.json").read_text(encoding="utf-8"))
old = json.loads((DIST / "weldbench/results.json").read_text(encoding="utf-8"))
assert data["track"] == "weldbench-maploupe" and old["charts"] == data["charts"]
rows = json.loads(re.search(r"const rows=(.*?);", bench).group(1))
for m, (name, score, cost, color, med_s) in zip(data["charts"], rows, strict=True):
    assert name == m["name"] and abs(score - m["primary_score"] * 100) < 1e-6
    assert abs(cost - m["billed_usd"] / m["attempted_items"] * 1000) < 1e-4
    assert med_s == m.get("median_seconds")
    assert f"${cost:.2f}" in bench
assert "Mock data only" not in bench and "WeldBench-MapLoupe" in bench and data["status"] == "reviewed"
for txt in ("MapLoupe v1.0", "OpenCode", "OpenRouter", "Mistral 5 Flash"):
    assert txt in bench

script = re.search(r"<script>(.*?)</script>", bench, re.S).group(1)
with tempfile.TemporaryDirectory() as d:
    js = Path(d) / "ui.js"
    js.write_text(script, encoding="utf-8")
    subprocess.run(["node", "--check", str(js)], check=True)
    pre = (
        "const select={value:'f',addEventListener(){}}; "
        "const list={innerHTML:''}; "
        "const document={querySelector(q){return q==='#sort'?select:list;}};"
    )
    post = (
        "if((list.innerHTML.match(/<tr /g)||[]).length<6"
        "||list.innerHTML.indexOf('Claude Opus 5.6')>list.innerHTML.indexOf('Gemini 3.5 Flash Lite'))process.exit(1);"
        "select.value='c';update();"
        "if(list.innerHTML.indexOf('DeepSeek V4.1 Flash')>list.innerHTML.indexOf('Claude Opus 5.6'))process.exit(2);"
        "select.value='t';update();"
        "if(list.innerHTML.indexOf('Gemini 3.5 Flash Lite')>list.innerHTML.indexOf('Qwen4 35B A3B')||!list.innerHTML.includes('51s'))process.exit(3);"
    )
    js.write_text(pre + script + post, encoding="utf-8")
    subprocess.run(["node", str(js)], check=True)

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
assert "SpoolLab" in home and "QVDBench-MTR" in home and "Hugging Face" in home

# Verify Generators intro copy and ensure no Design preview badge remains anywhere
gen_hub = (DIST / "generators/index.html").read_text(encoding="utf-8")
assert "<p>Tools for creating synthetic project drawings and quality records.</p>" in gen_hub
for p in DIST.rglob("*.html"):
    text = p.read_text(encoding="utf-8")
    assert "Design preview" not in text and "site-preview" not in text, str(p)

print(
    f"Verified {len(expected_pages)} active routes, {len(redirect_pages)} legacy redirects, "
    f"consistent Home/Benchmarks/Generators nav, all {len(CATALOG['tracks'])} benchmark tracks, mock parity, and sort UI."
)
