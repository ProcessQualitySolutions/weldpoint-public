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
function simulate({reduced,width,height}){
 const tags=[], dots=[], timers=[]; let frame=null, callback=null, clock=0, path=[], arcs=[];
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
 const figure={querySelector:(sel)=>({canvas,'.drawing-sheet':img,'#weld-hero-data':{textContent:JSON.stringify(data)}}[sel]),dataset:{}};
 vm.runInNewContext(source,{
  document:{querySelector:()=>figure}, window:{devicePixelRatio:2},matchMedia:()=>({matches:reduced,addEventListener(){}}),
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
 if(reduced){
  assert.equal(figure.dataset.animation,'static');assert.equal(figure.dataset.docs,'static');assert.equal(frame,null);
 }else{
  assert.equal(frame,null);callback([{isIntersecting:false}]);assert.equal(frame,null);
  callback([{isIntersecting:true}]);assert.equal(figure.dataset.animation,'playing');assert.equal(figure.dataset.docs,'hidden');
  tick(500);assert.equal(tags.length,0);  // 1s right-to-left loading scan intro
  tick(1280);assert.equal(tags.length,1);checkTag(tags[0],true);  // W01 rapid fade-in
  tick(1420);assert.equal(tags.length,2);checkTag(tags[1],true);  // W02 rapid fade-in
  tick(2500);assert.equal(figure.dataset.animation,'done');assert(frame !== null);
  assert.equal(figure.dataset.docs,'queued');
  assert.equal(timers.length,1);assert.equal(timers[0].ms,2000);
  timers[0].fn();
  assert.equal(figure.dataset.docs,'active');
  tick(3200);assert.equal(timers.length,1);  // Persistent glimmer keeps ticking without re-queuing docs
 }
 assert.equal(tags.length,6);tags.forEach(t=>checkTag(t,false));
 for(const w of data.welds){
  const a=w.x/data.width*width,b=w.y/data.height*height;
  assert(dots.some(([x,y])=>Math.hypot(x-a,y-b)<.01));
 }
}
simulate({reduced:false,width:588,height:356});
simulate({reduced:true,width:364,height:220.38});
console.log('Verified six blue pill-shaped weld tags (50% height border radius), 1s intro scan, +2s 3-document AI extraction wave, persistent glimmer, and reduced-motion mode.');
