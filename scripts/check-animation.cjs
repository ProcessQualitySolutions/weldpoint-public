const fs=require('fs'), assert=require('assert/strict'), vm=require('vm');
const source=fs.readFileSync('dist/assets/weld-overlay.js','utf8');
const html=fs.readFileSync('dist/index.html','utf8');
const figureHtml=html.match(/<figure class="drawing".*?<\/figure>/s)[0];
assert(!/<figcaption|<button|weld-meter|weld-overlay-footer/i.test(figureHtml));
const data=JSON.parse(figureHtml.match(/<script type="application\/json" id="weld-hero-data">(.*?)<\/script>/s)[1]);
assert.equal(new Set(data.welds.map(w=>w.id)).size,6);
function simulate({reduced,width,height}){
 const tags=[], dots=[]; let frame=null, callback=null, clock=0,path=[],clip=null;
 const ctx=new Proxy({
  clearRect(){tags.length=0;dots.length=0;}, beginPath(){path=[];},
  moveTo(x,y){path.push([x,y]);}, lineTo(x,y){path.push([x,y]);},
  rect(...v){clip=v;}, fill(){if(this.fillStyle==='#fff') tags.push({path:[...path],clip:[...clip],colors:[]});},
  fillText(v){tags.at(-1).colors.push([v,this.fillStyle]);},arc(x,y){dots.push([x,y]);}
 },{get:(target,key)=>target[key]||(()=>{})});
 const img={getBoundingClientRect:()=>({width,height}),addEventListener(){}};
 const canvas={getContext:()=>ctx};
 const figure={querySelector:(sel)=>({canvas,'.drawing-sheet':img,'#weld-hero-data':{textContent:JSON.stringify(data)}}[sel]),dataset:{}};
 vm.runInNewContext(source,{
  document:{querySelector:()=>figure}, window:{devicePixelRatio:2},matchMedia:()=>({matches:reduced,addEventListener(){}}),
  requestAnimationFrame:f=>(frame=f,1),cancelAnimationFrame:()=>{frame=null;},
  performance:{now:()=>clock},
  IntersectionObserver:class{constructor(cb){callback=cb;} observe(){} disconnect(){}},
  ResizeObserver:class{observe(){}}
 });
 const tick=t=>{clock=t;const current=frame;frame=null;current(t);};
 function checkTag(t, partial){
  const w=data.welds.find(w=>w.id===t.colors[0][0]);
  assert.deepEqual(t.colors,[[w.id,'#211c27'],[w.joint,'#625b67']]);
  const [l,r]=[Math.min(...t.path.map(a=>a[0])),Math.max(...t.path.map(a=>a[0]))];
  const [top,bottom]=[Math.min(...t.path.map(a=>a[1])),Math.max(...t.path.map(a=>a[1]))];
  const attachLeft=w.offset[0]>0;
  const short=attachLeft?l:r, square=attachLeft?r:l;
  assert.equal(t.path.length,6);
  assert(t.path.filter(p=>p[0]===short).every(p=>p[1]>top&&p[1]<bottom));
  assert(t.path.some(p=>p[0]===square&&p[1]===top));
  assert(t.path.some(p=>p[0]===square&&p[1]===bottom));
  if(partial){
   if(attachLeft){assert(Math.abs(t.clip[0]-(l-1))<.01);assert(t.clip[0]+t.clip[2]<r);}
   else {assert(Math.abs(t.clip[0]+t.clip[2]-(r+1))<.01);assert(t.clip[0]>l);}
  }
 }
 if(reduced){
  assert.equal(figure.dataset.animation,'static');assert.equal(frame,null);
 }else{
  assert.equal(frame,null);callback([{isIntersecting:false}]);assert.equal(frame,null);
  callback([{isIntersecting:true}]);assert.equal(figure.dataset.animation,'playing');
  tick(547);assert.equal(tags.length,1);checkTag(tags[0],true); // W01: reveal grows left
  tick(842);assert.equal(tags.length,2);checkTag(tags[1],true); // W02: reveal grows right
  tick(5000);assert.equal(figure.dataset.animation,'done');assert.equal(frame,null);
 }
 assert.equal(tags.length,6);tags.forEach(t=>checkTag(t,false));
 for(const w of data.welds){
  const a=w.x/data.width*width,b=w.y/data.height*height;
  assert(dots.some(([x,y])=>Math.hypot(x-a,y-b)<.01));
 }
}
simulate({reduced:false,width:588,height:356});
simulate({reduced:true,width:364,height:220.38});
console.log('Verified six unchanged weld anchors, two bevels and reveal from either leader edge, white/ink colors, one play, and reduced-motion mode.');
