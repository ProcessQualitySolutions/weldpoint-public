const fs=require('fs'), assert=require('assert/strict'), vm=require('vm');
const source=fs.readFileSync('dist/assets/weld-overlay.js','utf8');
const html=fs.readFileSync('dist/index.html','utf8');
const figureHtml=html.match(/<figure class="drawing".*?<\/figure>/s)[0];
assert(!/<figcaption|<button|weld-meter|weld-overlay-footer/i.test(figureHtml));
const data=JSON.parse(figureHtml.match(/<script type="application\/json" id="weld-hero-data">(.*?)<\/script>/s)[1]);
assert.equal(new Set(data.welds.map(w=>w.id)).size,6);
assert.equal((figureHtml.match(/class="doc-sheet /g)||[]).length,3);
assert.equal((figureHtml.match(/class="doc-img"/g)||[]).length,3);
assert.equal((figureHtml.match(/class="doc-wave"/g)||[]).length,3);
assert((figureHtml.match(/class="doc-hl"/g)||[]).length >= 20);
assert.equal((figureHtml.match(/class="term-line /g)||[]).length,7);
assert(figureHtml.includes('href="https://qcdatabase.ai/" class="term-brand">qcdatabase.ai</a>'));
assert(html.includes('data-hero-stage="ready"'));
assert(html.includes('assets/weldpoint-4b-mascot.png'));
assert(html.includes('assets/weldpoint-9b-mascot.png'));
assert(html.includes('class="hero-row row-model-9b"'));
assert(html.includes('assets/weldpoint-27b-mascot.png'));
assert(html.includes('class="hero-row row-model-27b"'));
assert(html.includes('class="laptop-glimmer"'));
assert(html.includes('class="monitor-glimmer"'));
assert(html.includes('class="server-glimmer"'));
assert(html.includes('class="mini-bench-svg"'));
assert.equal((html.match(/class="social-tile/g)||[]).length,4);

function simulate({reduced,width,height}){
 const tags=[], dots=[], timers=[], cssVars={}; let frame=null, callback=null, clock=0, path=[], arcs=[];
 const ctx=new Proxy({
  globalAlpha: 1,
  clearRect(){tags.length=0;dots.length=0;}, beginPath(){path=[];arcs=[];},
  moveTo(x,y){path.push([x,y]);}, lineTo(x,y){path.push([x,y]);},
  arc(x,y,r,a0,a1){
   arcs.push({x,y,r,a0,a1});
   if(Math.abs(a1-a0-Math.PI*2)<.01) dots.push([x,y]);
  },
  fill(){if(this.fillStyle==='#dbeafe') tags.push({path:[...path],arcs:[...arcs],alpha:this.globalAlpha,colors:[]});},
  fillText(v){tags.at(-1).colors.push([v,this.fillStyle]);}
 },{get:(target,key)=>target[key]!==undefined?target[key]:(()=>{})});
 const img={getBoundingClientRect:()=>({width,height}),addEventListener(){}};
 const canvas={getContext:()=>ctx};
 const rail={
  getBoundingClientRect:()=>({left:40,top:110,width:380,height:340}),
  style:{setProperty:(k,v)=>{cssVars[k]=v;}}
 };
 const screen={getBoundingClientRect:()=>({left:46,top:120,width:100,height:66})};
 const hero={
  dataset:{heroStage:'ready'},
  querySelector:(sel)=>({'.hero-rail':rail,'.laptop-screen':screen}[sel]||null)
 };
 const figure={
  querySelector:(sel)=>({canvas,'.drawing-sheet':img,'#weld-hero-data':{textContent:JSON.stringify(data)}}[sel]),
  closest:(sel)=>sel==='[data-hero-stage]'?hero:null,
  dataset:{}
 };
 vm.runInNewContext(source,{
  document:{querySelector:(sel)=>sel==='[data-weld-overlay]'?figure:sel==='[data-hero-stage]'?hero:null},
  window:{devicePixelRatio:2},matchMedia:()=>({matches:reduced,addEventListener(){}}),
  requestAnimationFrame:f=>(frame=f,1),cancelAnimationFrame:()=>{frame=null;},
  setTimeout:(fn,ms)=>{timers.push({fn,ms});return timers.length;},clearTimeout:()=>{},
  performance:{now:()=>clock},
  IntersectionObserver:class{constructor(cb){callback=cb;} observe(){} disconnect(){}},
  ResizeObserver:class{observe(){}}
 });
 const tick=t=>{clock=t;const current=frame;frame=null;current(t);};
 function checkTag(t, partial){
  const w=data.welds.find(w=>w.id===t.colors[0][0]);
  assert.deepEqual(t.colors,[[w.id,'#211c27'],[w.joint,'#625b67']]);
  // Verify pill shape: two semicircle end-caps with radius == 50% of tag height.
  assert.equal(t.arcs.length,2);
  const top=Math.min(...t.path.map(p=>p[1])), bottom=Math.max(...t.path.map(p=>p[1]));
  const bh=bottom-top;
  for(const a of t.arcs) assert(Math.abs(a.r - bh/2) < 0.01);
  if(partial){
   assert(t.alpha > 0 && t.alpha < 1);
  }else{
   assert(Math.abs(t.alpha - 1) < 0.01);
  }
 }
 assert(cssVars['--mx'] && cssVars['--my'] && cssVars['--ms']);
 if(reduced){
  assert.equal(figure.dataset.animation,'static');
  assert.equal(figure.dataset.docs,'static');
  assert.equal(hero.dataset.heroStage,'static');
  assert.equal(frame,null);
 }else{
  assert.equal(frame,null);callback([{isIntersecting:false}]);assert.equal(frame,null);
  callback([{isIntersecting:true}]);
  // Stage 1: Mascot fades in BEFORE weld animation starts
  assert.equal(hero.dataset.heroStage,'intro');
  assert.equal(figure.dataset.animation,'ready');
  assert.equal(figure.dataset.docs,'hidden');
  assert.equal(timers.length,1);assert.equal(timers[0].ms,750);
  // Stage 2: Weld mapping starts
  timers[0].fn();
  assert.equal(hero.dataset.heroStage,'mapping');
  assert.equal(figure.dataset.animation,'playing');
  tick(500);assert.equal(tags.length,0);  // 1s right-to-left loading scan intro
  tick(1280);assert.equal(tags.length,1);checkTag(tags[0],true);  // W01 rapid fade-in
  tick(1420);assert.equal(tags.length,2);checkTag(tags[1],true);  // W02 rapid fade-in
  // Stage 3: Weld mapping finishes -> mascot docks into laptop frame, +1s doc timer queued
  tick(2500);assert.equal(figure.dataset.animation,'done');assert(frame !== null);
  assert.equal(hero.dataset.heroStage,'docked');
  assert.equal(figure.dataset.docs,'queued');
  assert.equal(timers.length,2);assert.equal(timers[1].ms,1000);
  // Stage 4: Docs slide up + Benchmarks row fades in, links timer queued
  timers[1].fn();
  assert.equal(figure.dataset.docs,'active');
  assert.equal(hero.dataset.heroStage,'docs');
  assert.equal(timers.length,3);assert.equal(timers[2].ms,2450);
  // Stage 5: Links row cascades in after doc-scan wave
  timers[2].fn();
  assert.equal(hero.dataset.heroStage,'complete');
  tick(3200);assert.equal(timers.length,3);  // Persistent glimmer keeps ticking without re-queuing
 }
 assert.equal(tags.length,6);tags.forEach(t=>checkTag(t,false));
 for(const w of data.welds){
  const a=w.x/data.width*width,b=w.y/data.height*height;
  assert(dots.some(([x,y])=>Math.hypot(x-a,y-b)<.01));
 }
}
simulate({reduced:false,width:588,height:356});
simulate({reduced:true,width:364,height:220.38});
console.log('Verified mascot intro -> weld mapping -> laptop dock -> +1s doc scan + Benchmarks row -> social links row, persistent glimmer, and reduced-motion mode.');
