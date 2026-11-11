
const $=id=>document.getElementById(id); let localAudio=null;
function fmt(s){s=Math.max(0,Math.floor(Number(s)||0));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")}
async function getState(){
  let local={}; try{local=await (await fetch('/api/local/status?x='+Date.now(),{cache:'no-store'})).json()}catch(e){}
  if(local && local.track && (local.playing||local.paused)){
    let pos=Number(local.position||0),dur=Number(local.duration||0);
    try{const pa=window.parent&&window.parent.document&&window.parent.document.getElementById('localAudio');if(pa){if(Number.isFinite(pa.currentTime))pos=pa.currentTime;if(Number.isFinite(pa.duration))dur=pa.duration;}}catch(e){}
    return {source:'LOCAL MUSIC',title:local.track.title||local.track.file||'Local Music',artist:local.track.artist||'',album:local.track.album||'',artwork:local.track.artwork||'',requester:'',position:pos,duration:dur,local:true};
  }
  let d={}; try{d=await (await fetch('/api/status?x='+Date.now(),{cache:'no-store'})).json()}catch(e){}
  return {source:d.requester?'VIEWER REQUEST':'APPLE MUSIC',title:d.title||'Nothing playing',artist:d.artist||'',album:d.album||'',artwork:d.artwork||'',requester:d.requester||'',position:d.position||0,duration:d.duration||0,local:false,connected:d.connected};
}
async function updateMeta(){const d=await getState(); $('source').textContent=d.source;$('title').textContent=d.title;$('meta').textContent=[d.artist,d.album].filter(Boolean).join(' / ');$('extra').textContent=d.requester?'Requested by @'+d.requester:''; if(d.artwork){$('art').src=d.artwork;$('art').classList.remove('hidden')}else{$('art').removeAttribute('src');$('art').classList.add('hidden')} $('time').textContent=(d.duration?fmt(d.position)+' / '+fmt(d.duration):''); return d;}

const canvas=document.createElement('canvas'); canvas.width=520; canvas.height=70; $('viz').appendChild(canvas); const c=canvas.getContext('2d');
function drawWave(d){const w=canvas.width,h=canvas.height,p=Math.max(0,Math.min(1,(Number(d.position)||0)/(Number(d.duration)||1))),x=w*p,mid=h/2;c.clearRect(0,0,w,h);c.lineWidth=3;c.strokeStyle='#565d68';c.beginPath();c.moveTo(x,mid);c.lineTo(w,mid);c.stroke();c.strokeStyle='#ef3340';c.lineWidth=4;c.beginPath();for(let px=0;px<=x;px++){let py=mid+Math.sin(px/12)*13+(Math.sin(px/27)*5);if(px===0)c.moveTo(px,py);else c.lineTo(px,py)}c.stroke();c.fillStyle='#fff';c.beginPath();c.arc(x,mid,5,0,Math.PI*2);c.fill();}
async function tick(){const d=await updateMeta();drawWave(d)}tick();setInterval(tick,300);
