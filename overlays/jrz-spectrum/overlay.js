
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

const bars=[];for(let i=0;i<16;i++){const b=document.createElement('div');b.className='bar';for(let j=0;j<12;j++){const s=document.createElement('div');s.className='seg';b.appendChild(s)}$('viz').appendChild(b);bars.push(b)}
function render(vals){vals=(vals||[]);bars.forEach((b,i)=>{const v=Math.max(0,Math.min(1,Number(vals[i])||0)),n=Math.round(v*12);[...b.children].forEach((s,j)=>{s.className='seg'+(j<n?' on':'')+(j>=9&&j<n?' hot':'')})})}
async function spectrum(){try{const s=await (await fetch('/api/audio/spectrum?x='+Date.now(),{cache:'no-store'})).json();render(s.bands)}catch(e){render([])}}
async function meta(){await updateMeta()} meta();spectrum();setInterval(meta,500);setInterval(spectrum,80);
