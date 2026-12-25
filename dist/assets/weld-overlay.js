(() => {
  'use strict';
  const figure = document.querySelector('[data-weld-overlay]');
  if (!figure) return;
  const canvas = figure.querySelector('canvas');
  const picture = figure.querySelector('.drawing-sheet');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const ctx = canvas.getContext('2d');
  let model, width = 0, height = 0, progress = 0, frame = 0, started = false, observer, start = 0, docTimer = 0;
  const STAGGER = 140, LEAD = 150, OPEN = 160, DELAY = 60, DOC_DELAY = 2000;
  const clamp = (v,a=0,b=1) => Math.min(b,Math.max(a,v));
  const smooth = v => { v=clamp(v); return v*v*(3-2*v); };

  function geometry(mark) {
    const x = mark.x/model.width*width, y = mark.y/model.height*height;
    const scaled = width < 430 ? .84 : 1;
    const bw = 68*scaled, bh = 22*scaled;
    const [ox,oy] = mark.offset || [x < width/2 ? -.16 : .16, y < height/2 ? -.15 : .15];
    const tx = clamp(x+ox*width, bw/2+6, width-bw/2-6);
    const ty = clamp(y+oy*height, bh/2+6, height-bh/2-6);
    const attachLeft = tx >= x;
    const edge = tx + (attachLeft ? -bw/2 : bw/2);
    const bend = x+(edge-x)*.53;
    return {x,y,tx,ty,bw,bh,edge,bend,scaled,attachLeft};
  }
  function line(points,amount) {
    const lengths = points.slice(1).map((p,i)=>Math.hypot(p[0]-points[i][0],p[1]-points[i][1]));
    let remain=lengths.reduce((a,b)=>a+b,0)*amount;
    ctx.beginPath();ctx.moveTo(...points[0]);
    for(let i=0;i<lengths.length;i++){
      if(lengths[i]<.001) continue;
      const hit= Math.min(1,remain/lengths[i]);
      ctx.lineTo(points[i][0]+(points[i+1][0]-points[i][0])*hit,points[i][1]+(points[i+1][1]-points[i][1])*hit);
      remain-=lengths[i]; if(remain<=0)break;
    }
    ctx.stroke();
  }
  function render(t) {
    progress=t;
    ctx.clearRect(0,0,width,height);
    if(!model||width<1)return;
    model.welds.forEach((mark,i)=>{
      const elapsed=t-(DELAY+i*STAGGER);
      if(elapsed<0)return;
      const leader=smooth(elapsed/LEAD), open=smooth((elapsed-LEAD)/OPEN);
      const {x,y,tx,ty,bw,bh,edge,bend,scaled}=geometry(mark);
      const bright='#a3255d';
      ctx.save();
      ctx.lineWidth=1.1;
      ctx.globalAlpha=clamp(elapsed/80);
      ctx.fillStyle='rgba(214,65,119,.12)';
      ctx.beginPath();ctx.arc(x,y,8.1*scaled,0,Math.PI*2);ctx.fill();
      ctx.strokeStyle=bright;ctx.lineWidth=1.65;ctx.beginPath();ctx.arc(x,y,7.1*scaled,0,Math.PI*2);ctx.stroke();
      if(!motion.matches&&elapsed<320){
        ctx.strokeStyle='rgba(214,65,119,'+(.30*(1-clamp(elapsed/320))).toFixed(2)+')';
        ctx.lineWidth=1.1;ctx.beginPath();ctx.arc(x,y,(8.2+elapsed/24)*scaled,0,Math.PI*2);ctx.stroke();
      }
      ctx.strokeStyle=bright;ctx.lineWidth=1.15;
      line([[x,y],[bend,ty],[edge,ty]],leader);
      if(open>0){
        const l=tx-bw/2, r=tx+bw/2, top=ty-bh/2, bottom=ty+bh/2, rad=bh/2;
        ctx.globalAlpha=open;
        ctx.fillStyle='#fff';
        ctx.strokeStyle='#9b2d60';
        ctx.lineWidth=1.15;
        ctx.beginPath();
        ctx.moveTo(l+rad,top);
        ctx.lineTo(r-rad,top);
        ctx.arc(r-rad,ty,rad,-Math.PI/2,Math.PI/2);
        ctx.lineTo(l+rad,bottom);
        ctx.arc(l+rad,ty,rad,Math.PI/2,-Math.PI/2);
        ctx.closePath();ctx.fill();ctx.stroke();
        ctx.font='700 '+Math.round(11*scaled)+'px ui-monospace, Consolas, monospace';
        ctx.textBaseline='middle';ctx.textAlign='left';ctx.fillStyle='#211c27';ctx.fillText(mark.id,l+10*scaled,ty+.5);
        ctx.font='600 '+Math.round(8*scaled)+'px ui-monospace, Consolas, monospace';
        ctx.fillStyle='#625b67';ctx.textAlign='right';ctx.fillText(mark.joint,r-10*scaled,ty+.5);
      }
      ctx.restore();
    });
  }
  const end = () => DELAY+(model.welds.length-1)*STAGGER+LEAD+OPEN+80;
  function setMode(mode) {figure.dataset.animation=mode;}
  function setDocs(mode) {if(figure.dataset)figure.dataset.docs=mode;}
  function scheduleDocs() {
    if(docTimer && typeof clearTimeout==='function') clearTimeout(docTimer);
    docTimer=0;
    if(motion.matches){setDocs('static');return;}
    setDocs('queued');
    if(typeof setTimeout==='function'){
      docTimer=setTimeout(()=>{docTimer=0;setDocs('active');},DOC_DELAY);
    }
  }
  function resize() {
    const box=picture.getBoundingClientRect();
    const dpr=Math.min(3,window.devicePixelRatio||1);
    width=box.width;height=box.height;
    const w=Math.max(1,Math.round(width*dpr)), h=Math.max(1,Math.round(height*dpr));
    if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
    ctx.setTransform(dpr,0,0,dpr,0,0);
    render(progress);
  }
  function begin(){
    if(!model)return;
    started=true;
    if(observer)observer.disconnect();
    cancelAnimationFrame(frame);
    if(docTimer && typeof clearTimeout==='function'){clearTimeout(docTimer);docTimer=0;}
    if(motion.matches){render(end());setMode('static');setDocs('static');return;}
    setDocs('hidden');
    setMode('playing');
    start=performance.now();
    const tick = now => {
      const t=Math.min(end(),Math.max(0,now-start));
      render(t);
      if(t<end())frame=requestAnimationFrame(tick);
      else {setMode('done');scheduleDocs();}
    };
    render(0);frame=requestAnimationFrame(tick);
  }
  function validate(data){
    return data&&Number.isFinite(data.width)&&Number.isFinite(data.height)&&data.width>0&&data.height>0&&
      Array.isArray(data.welds)&&data.welds.length>0&&data.welds.every(w=>
        Number.isFinite(w.x)&&Number.isFinite(w.y)&&w.x>=0&&w.x<data.width&&w.y>=0&&w.y<data.height&&
        typeof w.id==='string'&&typeof w.joint==='string');
  }
  if(!ctx)return;
  try {
    const embedded=figure.querySelector('#weld-hero-data');
    model=JSON.parse(embedded.textContent);
  } catch(_) {return;}
  if(!validate(model))return;
  if(motion.addEventListener)motion.addEventListener('change',()=>{
    if(motion.matches)begin();
  });
  if(typeof ResizeObserver!=='undefined')new ResizeObserver(resize).observe(picture);
  else window.addEventListener('resize',resize);
  picture.addEventListener('load',resize);
  resize();
  if(motion.matches){begin();return;}
  if(typeof IntersectionObserver==='undefined'){begin();return;}
  observer=new IntersectionObserver(entries=>{
    if(!started&&entries.some(x=>x.isIntersecting))begin();
  },{threshold:.18});
  observer.observe(picture);
})();
