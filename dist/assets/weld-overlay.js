(() => {
  'use strict';
  const figure = document.querySelector('[data-weld-overlay]');
  if (!figure) return;
  const canvas = figure.querySelector('canvas');
  const picture = figure.querySelector('.drawing-sheet');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const ctx = canvas.getContext('2d');
  let model, width = 0, height = 0, progress = 0, frame = 0, started = false, doneFired = false, observer, start = 0, docTimer = 0;
  const INTRO = 1000, STAGGER = 140, LEAD = 150, OPEN = 160, DELAY = 60, DOC_DELAY = 2000, GLIMMER_PERIOD = 3800;
  const clamp = (v,a=0,b=1) => Math.min(b,Math.max(a,v));
  const smooth = v => { v=clamp(v); return v*v*(3-2*v); };

  function geometry(mark) {
    const x = mark.x/model.width*width, y = mark.y/model.height*height;
    const scaled = width < 430 ? .82 : 1;
    const bw = 56*scaled, bh = 18.5*scaled;
    const [ox,oy] = mark.offset || [x < width/2 ? -.16 : .16, y < height/2 ? -.15 : .15];
    const tx = clamp(x+ox*width, bw/2+6, width-bw/2-6);
    const ty = clamp(y+oy*height, bh/2+6, height-bh/2-6);
    const attachLeft = tx >= x;
    const edge = tx + (attachLeft ? -bw/2 : bw/2);
    const bend = x+(edge-x)*.53;
    return {x,y,tx,ty,bw,bh,edge,bend,scaled,attachLeft};
  }
  function linePoint(points,amount) {
    const lengths = points.slice(1).map((p,i)=>Math.hypot(p[0]-points[i][0],p[1]-points[i][1]));
    let remain=lengths.reduce((a,b)=>a+b,0)*amount;
    for(let i=0;i<lengths.length;i++){
      if(lengths[i]<.001) continue;
      if(remain<=lengths[i]){
        const hit=remain/lengths[i];
        return [points[i][0]+(points[i+1][0]-points[i][0])*hit,points[i][1]+(points[i+1][1]-points[i][1])*hit];
      }
      remain-=lengths[i];
    }
    return points[points.length-1];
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
  function drawScanWave(t) {
    if(motion.matches||t<=0||t>=end())return;
    const beamW=width*.24;
    if(t<INTRO){
      // Gentle 1s loading scan sliding slowly in from the right while fading in
      const u=smooth(t/INTRO);
      const leadX=width+16-(width+16)*u;
      const alpha=smooth(clamp(t/(INTRO*.65)))*.62;
      ctx.save();
      ctx.globalAlpha=alpha;
      if(typeof ctx.createLinearGradient==='function'){
        const grad=ctx.createLinearGradient(leadX-10,0,leadX+beamW,0);
        if(grad&&typeof grad.addColorStop==='function'){
          grad.addColorStop(0,'rgba(37,92,208,0)');
          grad.addColorStop(.06,'rgba(37,92,208,.36)');
          grad.addColorStop(.24,'rgba(163,37,93,.15)');
          grad.addColorStop(.60,'rgba(37,92,208,.07)');
          grad.addColorStop(1,'rgba(37,92,208,0)');
          ctx.fillStyle=grad;
          ctx.fillRect(leadX-12,0,beamW+14,height);
        }
      }
      ctx.strokeStyle='rgba(37,99,235,.55)';
      ctx.lineWidth=1.8;
      ctx.shadowColor='rgba(37,99,235,.45)';
      ctx.shadowBlur=10;
      ctx.beginPath();ctx.moveTo(leadX,0);ctx.lineTo(leadX,height);ctx.stroke();
      ctx.restore();
      return;
    }
    const waveDur=end()-INTRO-60;
    const u=clamp((t-INTRO)/waveDur);
    if(u<=0||u>=1)return;
    const leadX=-beamW*.15+(width+beamW*1.05)*u;
    const fade=u>.78?clamp((1-u)/.22):1;
    ctx.save();
    ctx.globalAlpha=.88*fade;
    if(typeof ctx.createLinearGradient==='function'){
      const grad=ctx.createLinearGradient(leadX-beamW,0,leadX+12,0);
      if(grad&&typeof grad.addColorStop==='function'){
        grad.addColorStop(0,'rgba(37,92,208,0)');
        grad.addColorStop(.45,'rgba(37,92,208,.09)');
        grad.addColorStop(.78,'rgba(163,37,93,.18)');
        grad.addColorStop(.95,'rgba(37,92,208,.44)');
        grad.addColorStop(1,'rgba(37,92,208,0)');
        ctx.fillStyle=grad;
        ctx.fillRect(leadX-beamW,0,beamW+14,height);
      }
    }
    ctx.strokeStyle='rgba(37,99,235,.68)';
    ctx.lineWidth=2;
    ctx.shadowColor='rgba(214,65,119,.65)';
    ctx.shadowBlur=12;
    ctx.beginPath();ctx.moveTo(leadX,0);ctx.lineTo(leadX,height);ctx.stroke();
    ctx.restore();
  }
  function render(t) {
    progress=t;
    ctx.clearRect(0,0,width,height);
    if(!model||width<1)return;
    drawScanWave(t);
    model.welds.forEach((mark,i)=>{
      const elapsed=t-(INTRO+DELAY+i*STAGGER);
      if(elapsed<0)return;
      const leader=smooth(elapsed/LEAD), open=smooth((elapsed-LEAD)/OPEN);
      const {x,y,tx,ty,bw,bh,edge,bend,scaled}=geometry(mark);
      const bright='#a3255d';
      ctx.save();
      ctx.lineWidth=1.1;
      ctx.globalAlpha=clamp(elapsed/80);
      if(!motion.matches&&elapsed<420){
        const p=clamp(elapsed/420);
        const halo=1-p;
        ctx.fillStyle='rgba(37,99,235,'+(.22*halo).toFixed(2)+')';
        ctx.beginPath();ctx.arc(x,y,(10+18*p)*scaled,0,Math.PI*2);ctx.fill();
        ctx.strokeStyle='rgba(214,65,119,'+(.42*halo).toFixed(2)+')';
        ctx.lineWidth=1.4;ctx.beginPath();ctx.arc(x,y,(8+20*p)*scaled,0,Math.PI*2);ctx.stroke();
        ctx.strokeStyle='rgba(37,99,235,'+(.38*halo).toFixed(2)+')';
        ctx.lineWidth=1.1;ctx.beginPath();ctx.arc(x,y,(6+11*p)*scaled,0,Math.PI*2);ctx.stroke();
      }
      ctx.fillStyle='rgba(214,65,119,.14)';
      ctx.beginPath();ctx.arc(x,y,7.2*scaled,0,Math.PI*2);ctx.fill();
      ctx.strokeStyle=bright;ctx.lineWidth=1.55;ctx.beginPath();ctx.arc(x,y,6.3*scaled,0,Math.PI*2);ctx.stroke();
      const pts=[[x,y],[bend,ty],[edge,ty]];
      ctx.strokeStyle=bright;ctx.lineWidth=1.15;
      line(pts,leader);
      if(!motion.matches&&leader>0&&leader<1){
        const [sx,sy]=linePoint(pts,leader);
        ctx.save();
        ctx.fillStyle='#2563eb';
        ctx.shadowColor='rgba(37,99,235,.85)';
        ctx.shadowBlur=10;
        ctx.beginPath();ctx.arc(sx,sy,3.1*scaled,0,Math.PI*2);ctx.fill();
        ctx.restore();
      }
      if(open>0){
        const l=tx-bw/2, r=tx+bw/2, top=ty-bh/2, bottom=ty+bh/2, rad=bh/2;
        const flare=(!motion.matches&&t<end())?Math.max(0,1-clamp((elapsed-LEAD)/210)):0;
        const settled=!motion.matches&&t>=end();
        const phase=settled?((t-end()+i*160)%GLIMMER_PERIOD)/GLIMMER_PERIOD:0;
        const sweepActive=settled&&phase<.34;
        const sweepU=sweepActive?phase/.34:0;
        const breath=settled?(.5+.5*Math.sin((t-end())/GLIMMER_PERIOD*Math.PI*2-i*.45)):0;
        ctx.globalAlpha=open;
        if(flare>0){
          ctx.shadowColor='rgba(37,99,235,'+(.68*flare).toFixed(2)+')';
          ctx.shadowBlur=14*flare;
        } else if(settled){
          ctx.shadowColor='rgba(37,99,235,'+(.14+.16*breath).toFixed(2)+')';
          ctx.shadowBlur=3+4*breath;
        }
        ctx.fillStyle='#dbeafe';
        ctx.strokeStyle=flare>.25?'#1d4ed8':'#3b82f6';
        ctx.lineWidth=1.15;
        ctx.beginPath();
        ctx.moveTo(l+rad,top);
        ctx.lineTo(r-rad,top);
        ctx.arc(r-rad,ty,rad,-Math.PI/2,Math.PI/2);
        ctx.lineTo(l+rad,bottom);
        ctx.arc(l+rad,ty,rad,Math.PI/2,-Math.PI/2);
        ctx.closePath();ctx.fill();
        ctx.shadowBlur=0;ctx.shadowColor='transparent';
        if(sweepActive&&typeof ctx.createLinearGradient==='function'&&typeof ctx.clip==='function'){
          ctx.save();
          ctx.clip();
          const sx=l-bw*.55+(bw*2.1)*sweepU;
          const sw=bw*.55;
          const g=ctx.createLinearGradient(sx-sw*.5,top,sx+sw*.5,bottom);
          if(g&&typeof g.addColorStop==='function'){
            g.addColorStop(0,'rgba(255,255,255,0)');
            g.addColorStop(.5,'rgba(255,255,255,.78)');
            g.addColorStop(1,'rgba(255,255,255,0)');
            ctx.fillStyle=g;
            ctx.fillRect(l,top,bw,bh);
          }
          ctx.restore();
        }
        ctx.stroke();
        ctx.font='700 '+Math.round(9.5*scaled)+'px ui-monospace, Consolas, monospace';
        ctx.textBaseline='middle';ctx.textAlign='left';ctx.fillStyle='#211c27';ctx.fillText(mark.id,l+8.5*scaled,ty+.5);
        ctx.font='600 '+Math.round(7.5*scaled)+'px ui-monospace, Consolas, monospace';
        ctx.fillStyle='#625b67';ctx.textAlign='right';ctx.fillText(mark.joint,r-8.5*scaled,ty+.5);
      }
      ctx.restore();
    });
  }
  const end = () => INTRO+DELAY+(model.welds.length-1)*STAGGER+LEAD+OPEN+80;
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
    doneFired=false;
    if(observer)observer.disconnect();
    cancelAnimationFrame(frame);
    if(docTimer && typeof clearTimeout==='function'){clearTimeout(docTimer);docTimer=0;}
    if(motion.matches){render(end());setMode('static');setDocs('static');return;}
    setDocs('hidden');
    setMode('playing');
    start=performance.now();
    const tick = now => {
      const t=Math.max(0,now-start);
      render(t);
      if(t>=end()&&!doneFired){
        doneFired=true;
        setMode('done');
        scheduleDocs();
      }
      frame=requestAnimationFrame(tick);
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
