#!/usr/bin/env python3
# StreamerBeats
# Copyright (C) 2026 JrzBot
# SPDX-License-Identifier: GPL-3.0-only
import shutil
import array, math, time
import json, os, re, sqlite3, subprocess, sys, threading, urllib.error, urllib.parse, urllib.request, mimetypes
import zipfile, mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QByteArray, QUrl
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import (QApplication,QAbstractItemView,QFormLayout,QGroupBox,QHBoxLayout,QInputDialog,
 QLabel,QLineEdit,QListWidget,QListWidgetItem,QMainWindow,QMessageBox,QProgressBar,QPushButton,QSplitter,
 QTabWidget,QTextEdit,QVBoxLayout,QWidget,QGridLayout,QScrollArea,QFrame,QCheckBox,QFileDialog,QSlider,QComboBox)
from PySide6.QtWebEngineWidgets import QWebEngineView

APP_DIR=Path.home()/'.local/share/streamerbeats'; APP_DIR.mkdir(parents=True,exist_ok=True)
DB=APP_DIR/'requests.db'; BASE='http://localhost:10767/api/v1'; SETTINGS_FILE=APP_DIR/'ui-settings.json'; OVERLAY_PORT=8765; THEME_FILE=APP_DIR/'overlay-theme.txt'; VALID_THEMES=('classic','compact','silver','minimal','halloween','spinningcd'); FIREBOT_API_DEFAULT='http://127.0.0.1:7472/api/v1'; SONG_LIKE_PLAYLIST=''; SONG_LIKE_PLAYLIST_ID=''

def load_ui_settings():
    defaults={'announce_now_playing':True,'compact_view':False,'songlike_playlist_name':'','songlike_playlist_id':''}
    try:
        data=json.loads(SETTINGS_FILE.read_text())
        if isinstance(data,dict): defaults.update(data)
    except Exception: pass
    return defaults
def save_ui_settings(settings):
    try: SETTINGS_FILE.write_text(json.dumps(settings,indent=2))
    except Exception: pass
# STREAMERBEATS_LOCAL_OVERLAY_ART_V2
LOCAL_META_CACHE={}
def local_track_metadata(path):
    cached=LOCAL_META_CACHE.get(path)
    if cached is not None: return cached
    result={'title':Path(path).stem,'artist':'','album':'','art':None,'duration':0.0}
    try:
        from mutagen import File as MutagenFile
        audio=MutagenFile(path)
        info=getattr(audio,'info',None)
        result['duration']=max(0.0,float(getattr(info,'length',0.0) or 0.0))
        tags=getattr(audio,'tags',None)
        def tag_text(*keys):
            if not tags: return ''
            for key in keys:
                try:
                    value=tags.get(key)
                    if value:
                        if isinstance(value,(list,tuple)): value=value[0]
                        if hasattr(value,'text'):
                            value=value.text[0] if value.text else ''
                        return str(value)
                except Exception: pass
            return ''
        result['title']=tag_text('TIT2','title','©nam') or result['title']
        result['artist']=tag_text('TPE1','artist','©ART')
        result['album']=tag_text('TALB','album','©alb')
        pictures=getattr(audio,'pictures',None) or []
        if pictures:
            pic=pictures[0]; result['art']=(getattr(pic,'mime','image/jpeg') or 'image/jpeg',bytes(pic.data))
        elif tags:
            for value in tags.values():
                if value.__class__.__name__=='APIC' and getattr(value,'data',None):
                    result['art']=(getattr(value,'mime','image/jpeg') or 'image/jpeg',bytes(value.data)); break
            if not result['art']:
                try:
                    covr=tags.get('covr')
                    if covr:
                        data=bytes(covr[0]); result['art']=('image/png' if data.startswith(b'\\x89PNG') else 'image/jpeg',data)
                except Exception: pass
    except Exception:
        pass
    if not result['art']:
        folder=Path(path).parent
        for name in ('cover.jpg','cover.jpeg','cover.png','folder.jpg','folder.jpeg','folder.png','front.jpg','front.png'):
            image=folder/name
            if image.is_file():
                data=image.read_bytes(); result['art']=('image/png' if image.suffix.lower()=='.png' else 'image/jpeg',data); break
    LOCAL_META_CACHE[path]=result
    return result

def local_track_info(index):
    with LOCAL_MUSIC_LOCK:
        if not (0 <= int(index) < len(LOCAL_MUSIC['tracks'])): return None
        path=LOCAL_MUSIC['tracks'][int(index)]
    return local_track_metadata(path)

def serve_local_art(handler):
    query=urllib.parse.parse_qs(urllib.parse.urlparse(handler.path).query)
    try: idx=int((query.get('i') or ['-1'])[0])
    except Exception: idx=-1
    info=local_track_info(idx); art=info.get('art') if info else None
    if not art:
        handler.send_response(204); handler.end_headers(); return
    mime,data=art
    handler.send_response(200); handler.send_header('Content-Type',mime); handler.send_header('Cache-Control','no-store'); handler.send_header('Content-Length',str(len(data))); handler.end_headers(); handler.wfile.write(data)

# STREAMERBEATS_LOCAL_MUSIC_V011
LOCAL_MUSIC_LOCK=threading.RLock()
LOCAL_MUSIC={
    'folder':'','tracks':[],'queue':[],'queue_index':-1,'track_index':-1,
    'playing':False,'paused':False,'volume':0.75,'revision':0,
    'dashboard_position':0.0,'dashboard_started_at':0.0,'dashboard_duration':0.0,
    'cider_was_playing':False,'pause_cider':True,'resume_cider':True,
}
LOCAL_EXTENSIONS={'.mp3','.wav','.ogg','.m4a','.aac','.flac'}
# STREAMERBEATS_DASHBOARD_SOURCE_CONTROLS_V1
LOCAL_SEEK_CONTROL={'revision':0,'delta':0.0}
LOCAL_SEEK_CONTROL_LOCK=threading.RLock()

def local_music_snapshot():
    with LOCAL_MUSIC_LOCK:
        idx=LOCAL_MUSIC['track_index']; track=LOCAL_MUSIC['tracks'][idx] if 0<=idx<len(LOCAL_MUSIC['tracks']) else None
        info=local_track_info(idx) if track else None
        return {'ok':True,'playing':LOCAL_MUSIC['playing'],'paused':LOCAL_MUSIC['paused'],'volume':LOCAL_MUSIC['volume'],'revision':LOCAL_MUSIC['revision'],'trackIndex':idx,'seekRevision':LOCAL_SEEK_CONTROL['revision'],'seekDelta':LOCAL_SEEK_CONTROL['delta'],'track':({'title':info.get('title') or Path(track).stem,'artist':info.get('artist',''),'album':info.get('album',''),'file':Path(track).name,'artwork':(f'/api/local/art?i={idx}&r={LOCAL_MUSIC["revision"]}' if info.get('art') else '')} if track else None)}
def local_music_scan(folder):
    root=Path(folder).expanduser()
    if not root.is_dir(): raise ValueError('Choose a valid music folder.')
    tracks=sorted((str(p.resolve()) for p in root.rglob('*') if p.is_file() and p.suffix.lower() in LOCAL_EXTENSIONS),key=lambda x:Path(x).name.casefold())
    with LOCAL_MUSIC_LOCK:
        LOCAL_MUSIC['folder']=str(root.resolve()); LOCAL_MUSIC['tracks']=tracks; LOCAL_MUSIC['queue']=list(range(len(tracks))); LOCAL_MUSIC['queue_index']=-1; LOCAL_MUSIC['track_index']=-1; LOCAL_MUSIC['playing']=False; LOCAL_MUSIC['paused']=False; LOCAL_MUSIC['revision']+=1
    return tracks
def local_music_play(index):
    with LOCAL_MUSIC_LOCK:
        if not (0<=int(index)<len(LOCAL_MUSIC['tracks'])): raise ValueError('Select a local song first.')
        was=cider_is_playing(); LOCAL_MUSIC['cider_was_playing']=bool(was)
        if was and LOCAL_MUSIC['pause_cider']:
            try: api('/playback/pause','POST',{})
            except Exception: pass
        info=local_track_info(int(index)) or {}
        LOCAL_MUSIC['track_index']=int(index); LOCAL_MUSIC['queue_index']=int(index); LOCAL_MUSIC['playing']=True; LOCAL_MUSIC['paused']=False
        LOCAL_MUSIC['dashboard_position']=0.0
        LOCAL_MUSIC['dashboard_started_at']=time.monotonic()
        LOCAL_MUSIC['dashboard_duration']=max(0.0,float(info.get('duration',0.0) or 0.0))
        LOCAL_MUSIC['revision']+=1
        return local_music_snapshot()
def local_music_toggle():
    with LOCAL_MUSIC_LOCK:
        if LOCAL_MUSIC['track_index']<0: return None
        if not LOCAL_MUSIC['paused']:
            started=float(LOCAL_MUSIC.get('dashboard_started_at',0.0) or 0.0)
            if started>0:
                LOCAL_MUSIC['dashboard_position']+=max(0.0,time.monotonic()-started)
            LOCAL_MUSIC['dashboard_started_at']=0.0
            LOCAL_MUSIC['paused']=True
            LOCAL_MUSIC['playing']=False
        else:
            LOCAL_MUSIC['dashboard_started_at']=time.monotonic()
            LOCAL_MUSIC['paused']=False
            LOCAL_MUSIC['playing']=True
        LOCAL_MUSIC['revision']+=1
        return local_music_snapshot()
def local_music_step(delta):
    with LOCAL_MUSIC_LOCK:
        total=len(LOCAL_MUSIC['tracks'])
        if not total: return None
        current=LOCAL_MUSIC['track_index']; target=(current+delta) if current>=0 else 0
        target=max(0,min(total-1,target))
    return local_music_play(target)
def local_music_stop(resume=True):
    with LOCAL_MUSIC_LOCK:
        should_resume=bool(resume and LOCAL_MUSIC['resume_cider'] and LOCAL_MUSIC['cider_was_playing'])
        LOCAL_MUSIC['playing']=False; LOCAL_MUSIC['paused']=False; LOCAL_MUSIC['track_index']=-1
        LOCAL_MUSIC['dashboard_position']=0.0; LOCAL_MUSIC['dashboard_started_at']=0.0; LOCAL_MUSIC['dashboard_duration']=0.0
        LOCAL_MUSIC['revision']+=1; LOCAL_MUSIC['cider_was_playing']=False
    if should_resume:
        try: api('/playback/play','POST',{})
        except Exception: pass
def local_music_finished():
    with LOCAL_MUSIC_LOCK:
        idx=LOCAL_MUSIC['track_index']; total=len(LOCAL_MUSIC['tracks'])
    if idx>=0 and idx+1<total: local_music_play(idx+1)
    else: local_music_stop(True)
# STREAMERBEATS_LOCAL_AUDIO_STREAMING_V2
def serve_local_audio(handler,head_only=False):
    """Serve Local Music with proper HEAD and single-range HTTP support."""
    try:
        parsed=urllib.parse.urlparse(handler.path); params=urllib.parse.parse_qs(parsed.query)
        index=int((params.get('i') or ['-1'])[0])
        with LOCAL_MUSIC_LOCK:
            tracks=list(LOCAL_MUSIC.get('tracks') or [])
        if index<0 or index>=len(tracks): handler.send_error(404,'Local track not found'); return
        track=tracks[index]
        path=Path(track.get('path') if isinstance(track,dict) else track)
        if not path.is_file(): handler.send_error(404,'Audio file not found'); return
        size=path.stat().st_size; mime=mimetypes.guess_type(str(path))[0] or 'application/octet-stream'
        start_byte=0; end_byte=max(0,size-1); status=200
        range_header=str(handler.headers.get('Range') or '').strip()
        if range_header:
            match=re.match(r'^bytes=(\d*)-(\d*)$',range_header)
            if not match: handler.send_error(416,'Invalid byte range'); return
            left,right=match.groups()
            if left:
                start_byte=int(left); end_byte=int(right) if right else end_byte
            elif right:
                length=min(size,int(right)); start_byte=max(0,size-length)
            if start_byte>=size or start_byte<0 or end_byte<start_byte:
                handler.send_response(416); handler.send_header('Content-Range',f'bytes */{size}'); handler.end_headers(); return
            end_byte=min(end_byte,size-1); status=206
        length=max(0,end_byte-start_byte+1)
        handler.send_response(status)
        handler.send_header('Content-Type',mime)
        handler.send_header('Accept-Ranges','bytes')
        handler.send_header('Content-Length',str(length))
        handler.send_header('Cache-Control','no-store')
        if status==206: handler.send_header('Content-Range',f'bytes {start_byte}-{end_byte}/{size}')
        handler.end_headers()
        if head_only: return
        try:
            with open(path,'rb') as source:
                source.seek(start_byte); remaining=length
                while remaining>0:
                    chunk=source.read(min(65536,remaining))
                    if not chunk: break
                    handler.wfile.write(chunk); remaining-=len(chunk)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            # Normal for browser media elements when they seek, reload, or replace a request.
            return
    except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): return
    except Exception as e:
        try: handler.send_error(500,str(e))
        except Exception: pass

def token():
    try:
        return subprocess.run(['secret-tool','lookup','application','streamerbeats','credential','cider-api'],capture_output=True,text=True,timeout=5).stdout.strip()
    except Exception: return ''

def save_cider_token(value):
    value=str(value or '').strip()
    if not value: raise ValueError('Enter a Cider API token first.')
    result=subprocess.run(
        ['secret-tool','store','--label=StreamerBeats Cider API Token','application','streamerbeats','credential','cider-api'],
        input=value,text=True,capture_output=True,timeout=10
    )
    if result.returncode!=0: raise RuntimeError(result.stderr.strip() or 'Could not save the Cider token.')
    return True

def clear_cider_token():
    result=subprocess.run(
        ['secret-tool','clear','application','streamerbeats','credential','cider-api'],
        capture_output=True,text=True,timeout=10
    )
    if result.returncode!=0: raise RuntimeError(result.stderr.strip() or 'Could not clear the Cider token.')
    return True

def api(path, method='GET', body=None):
    t=token()
    if not t: raise RuntimeError('Cider token not found in the keyring.')
    data=json.dumps(body).encode() if body is not None else None
    headers={'apptoken':t}
    if body is not None:
        headers['Content-Type']='application/json'
    req=urllib.request.Request(BASE+path,data=data,method=method,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=7) as r:
            raw=r.read().decode(); return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'Cider returned HTTP {e.code}: {e.read().decode(errors="replace")}')
    except urllib.error.URLError as e: raise RuntimeError(f'Cannot reach Cider: {e.reason}')

# STREAMERBEATS_STOCK_OVERLAY_LOCAL_PROGRESS_V1
OVERLAY_HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<style>
:root{--red:#ef3340;--silver:#d9dde5;--panel:rgba(10,13,18,.92)}
*{box-sizing:border-box}html,body{width:100%;height:100%;margin:0;background:transparent;overflow:hidden}
body{font-family:Inter,Segoe UI,Arial,sans-serif;color:white;display:flex;align-items:center;padding:10px}
.card{width:100%;height:130px;background:var(--panel);border:1px solid rgba(239,51,64,.7);border-radius:18px;display:grid;grid-template-columns:110px 1fr;padding:10px;gap:13px;box-shadow:0 12px 35px rgba(0,0,0,.45);position:relative;overflow:hidden}
.card:before{content:"";position:absolute;left:0;top:0;bottom:0;width:5px;background:var(--red)}
.art{width:110px;height:110px;border-radius:12px;object-fit:cover;background:#171c25}
.body{min-width:0;display:flex;flex-direction:column;justify-content:center}.eyebrow{font-size:12px;font-weight:900;letter-spacing:2px;color:var(--red)}
.title{font-size:25px;font-weight:900;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:3px}.artist{font-size:16px;color:var(--silver);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.requester{font-size:13px;color:#aeb5c2;margin-top:2px}.bar{height:7px;background:#2b313d;border-radius:5px;margin-top:8px;overflow:hidden}.fill{height:100%;background:linear-gradient(90deg,#d51f2f,#ff5763);width:0%}.time{font-size:11px;color:#9ba3b1;text-align:right;margin-top:3px}
.offline{display:none;position:absolute;inset:0;align-items:center;justify-content:center;background:rgba(10,13,18,.96);font-weight:800;color:#aaa}
</style></head><body><div class="card"><img id="art" class="art"><div class="body"><div class="eyebrow">NOW PLAYING</div><div id="title" class="title">Waiting for Cider…</div><div id="artist" class="artist"></div><div id="requester" class="requester"></div><div class="bar"><div id="fill" class="fill"></div></div><div id="time" class="time"></div></div><div id="offline" class="offline">CIDER OFFLINE</div></div>
<script>
const fmt=s=>{s=Math.max(0,Math.floor(s||0));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")};
async function update(){try{const r=await fetch('/api/status?x='+Date.now(),{cache:'no-store'});const d=await r.json();offline.style.display=d.connected?'none':'flex';if(!d.connected)return;title.textContent=d.title||'Nothing playing';artist.textContent=[d.artist,d.album].filter(Boolean).join(' • ');requester.textContent=d.requester?'Requested by '+d.requester:'';if(d.artwork){art.src=d.artwork;art.style.opacity='1'}else{art.removeAttribute('src');art.style.opacity='1';art.style.background='{missing_art_bg}'}let _pos=Number(d.position||0),_dur=Number(d.duration||0);try{const _pa=window.parent&&window.parent.document&&window.parent.document.getElementById('localAudio');if(_pa&&Number.isFinite(_pa.duration)&&_pa.duration>0){_pos=Number.isFinite(_pa.currentTime)?_pa.currentTime:_pos;_dur=_pa.duration}}catch(_e){}fill.style.width=((_pos/(_dur||1))*100)+'%';time.textContent=fmt(_pos)+' / '+fmt(_dur)}catch(e){offline.style.display='flex'}}
update();setInterval(update,1000);
</script></body></html>"""

def sanitized_status(_conn=None):
    read_conn=None
    try:
        code,payload=api('/playback/now-playing'); i=info_obj(payload); sid=str((i.get('playParams') or {}).get('catalogId') or (i.get('playParams') or {}).get('id') or '')
        sid=re.sub(r'\D','',sid); requester=''
        if sid:
            read_conn=sqlite3.connect(DB,timeout=2)
            row=read_conn.execute("SELECT requester FROM requests WHERE song_id=? ORDER BY id DESC LIMIT 1",(sid,)).fetchone(); requester=(row[0] if row else '') or ''
        art=((i.get('artwork') or {}).get('url') or '').replace('{w}','300').replace('{h}','300')
        play_code,play_payload=api('/playback/is-playing')
        playing=False
        if play_code==200:
            if isinstance(play_payload,bool): playing=play_payload
            elif isinstance(play_payload,dict): playing=bool(play_payload.get('is_playing',play_payload.get('isPlaying',play_payload.get('playing',False))))
        return {'connected':code==200,'playing':playing,'title':i.get('name',''),'artist':i.get('artistName',''),'album':i.get('albumName',''),'artwork':art,'position':float(i.get('currentPlaybackTime',0) or 0),'duration':float(i.get('durationInMillis',0) or 0)/1000,'requester':requester}
    except Exception as e:
        return {'connected':False,'playing':False,'error':str(e)}
    finally:
        if read_conn is not None: read_conn.close()

def amapi(path):
    code,payload=api('/amapi/run-v3','POST',{'path':path})
    if code != 200: raise RuntimeError('Apple Music search failed')
    return payload

def extract_data(payload):
    if not isinstance(payload,dict): return []
    for root in (payload, payload.get('data',{}), payload.get('response',{})):
        if isinstance(root,list): return root
        if isinstance(root,dict):
            data=root.get('data')
            if isinstance(data,list): return data
    return []

def resolve_song(query):
    query=(query or '').strip()
    if not query: raise ValueError('Please include a song name or Apple Music link after !sr.')
    if re.fullmatch(r'\d+',query): return {'id':query,'title':query,'artist':'','url':query}
    m=re.search(r'[?&]i=(\d+)',query) or re.search(r'/song/[^/?]+/(\d+)',query) or re.search(r'/(\d+)(?:\?|$)',query)
    if m: return {'id':m.group(1),'title':query,'artist':'','url':query}
    storefront_payload=amapi('/v1/me/storefront')
    storefront_items=extract_data(storefront_payload)
    storefront=(storefront_items[0].get('id') if storefront_items else 'us')
    path=f'/v1/catalog/{storefront}/search?term={urllib.parse.quote(query)}&types=songs&limit=1'
    result=amapi(path)
    source=result.get('data',result) if isinstance(result,dict) else {}
    results=source.get('results',{}) if isinstance(source,dict) else {}
    songs=results.get('songs',{}) if isinstance(results,dict) else {}
    items=songs.get('data',[]) if isinstance(songs,dict) else []
    if not items: raise ValueError(f'No Apple Music song found for: {query}')
    song=items[0]; attrs=song.get('attributes',{})
    return {'id':str(song.get('id','')),'title':attrs.get('name',query),'artist':attrs.get('artistName',''),'album':attrs.get('albumName',''),'url':attrs.get('url',''),'duration_ms':attrs.get('durationInMillis',0)}

def firebot_api_url():
    value=str(load_ui_settings().get('firebot_api_url') or FIREBOT_API_DEFAULT).strip()
    return value.rstrip('/')

def test_firebot_connection_url(value=None):
    base=str(value or firebot_api_url()).strip().rstrip('/')
    if not base.startswith(('http://','https://')):
        raise ValueError('Firebot API address must start with http:// or https://')
    req=urllib.request.Request(base+'/status',method='GET')
    try:
        with urllib.request.urlopen(req,timeout=5) as response:
            raw=response.read().decode()
            payload=json.loads(raw) if raw else {}
            return response.status,payload
    except urllib.error.HTTPError as error:
        raise RuntimeError(f'Firebot returned HTTP {error.code}: {error.read().decode(errors="replace")}')
    except urllib.error.URLError as error:
        raise RuntimeError(f'Cannot reach Firebot: {error.reason}')

def firebot_chat(message):
    body={
        'effects': {
            'queue': None,
            'list': [
                {'type':'firebot:chat','chatter':'Bot','message':str(message)}
            ]
        },
        'triggerData': {'username':'StreamerBeats'}
    }
    data=json.dumps(body).encode()
    req=urllib.request.Request(firebot_api_url()+'/effects',data=data,method='POST',headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=5) as r:
            raw=r.read().decode()
            return r.status, json.loads(raw) if raw else {}
    except Exception as e:
        return 0, {'error':str(e)}

def cider_is_playing():
    code,payload=api('/playback/is-playing')
    if code != 200:
        return False
    if isinstance(payload,bool):
        return payload
    if isinstance(payload,dict):
        return bool(payload.get('is_playing',payload.get('isPlaying',payload.get('playing',False))))
    return False

# STREAMERBEATS_REQUEST_CONTROLS_V012
# STREAMERBEATS_SETTINGS_CLEANUP_V012
# STREAMERBEATS_SETTINGS_LAYOUT_FIX_V2
def request_control_defaults():
    return {'requests_enabled':True,'max_duration_minutes':10,'viewer_cooldown_seconds':300,'max_requests_per_viewer':2,'max_queue_length':25,'prevent_duplicates':True,'blocked_artists':[],'blocked_songs':[]}
def request_control_settings():
    d=request_control_defaults()
    try:
        x=load_ui_settings()
        for k in d:
            if k in x: d[k]=x[k]
    except Exception: pass
    return d
def _norm(v): return str(v or '').strip().casefold()
def _active_request_rows(conn):
    return conn.execute("SELECT id,song_id,title,artist,requester,status,created_at FROM requests WHERE status IN ('queued','playing','sending') ORDER BY id").fetchall()
def validate_request_controls(song,username):
    cfg=request_control_settings(); conn=sqlite3.connect(DB,timeout=3)
    try:
        if not cfg.get('requests_enabled',True): raise ValueError('Song requests are currently closed.')
        artist=_norm(song.get('artist')); title=_norm(song.get('title')); sid=str(song.get('id') or '')
        for blocked in cfg.get('blocked_artists') or []:
            if _norm(blocked) and _norm(blocked) in artist: raise ValueError('That artist is blocked from requests.')
        for blocked in cfg.get('blocked_songs') or []:
            if _norm(blocked) and _norm(blocked) in title: raise ValueError('That song is blocked from requests.')
        rows=_active_request_rows(conn)
        maxq=max(0,int(cfg.get('max_queue_length') or 0))
        if maxq and len(rows)>=maxq: raise ValueError('The request queue is full.')
        user_rows=[r for r in rows if _norm(r[4])==_norm(username)]
        maxu=max(0,int(cfg.get('max_requests_per_viewer') or 0))
        if maxu and len(user_rows)>=maxu: raise ValueError(f'@{username}, you already have the maximum number of requests queued.')
        if cfg.get('prevent_duplicates',True) and any(str(r[1])==sid for r in rows): raise ValueError('That song is already in the request queue.')
        cooldown=max(0,int(cfg.get('viewer_cooldown_seconds') or 0))
        if cooldown:
            recent=conn.execute("SELECT CAST(strftime('%s','now') - strftime('%s',created_at) AS INTEGER) FROM requests WHERE lower(requester)=lower(?) ORDER BY id DESC LIMIT 1",(username,)).fetchone()
            if recent and recent[0] is not None and int(recent[0])<cooldown:
                remain=cooldown-int(recent[0]); raise ValueError(f'@{username}, please wait {remain} seconds before making another request.')
        maxmin=float(cfg.get('max_duration_minutes') or 0)
        if maxmin>0 and song.get('duration_ms') and float(song['duration_ms'])>maxmin*60*1000: raise ValueError(f'That song is longer than the {maxmin:g} minute request limit.')
    finally: conn.close()
# STREAMERBEATS_NEXTSONG_AFTER_CURRENT_V2
def firebot_nextsong(payload=None):
    # Cider /playback/queue includes history + the current item + future items.
    # Find the currently-playing track in that same list, then report the item immediately after it.
    code,queue_payload=api('/playback/queue')
    if code!=200: raise RuntimeError('Could not read Cider queue.')
    queue=flatten_queue(queue_payload)
    if not queue: return {'ok':True,'message':'There is no song queued next.'}

    now_code,now_payload=api('/playback/now-playing')
    now=info_obj(now_payload) if now_code==200 else {}
    now_params=_decode_json_value(now.get('playParams')) or {}
    if not isinstance(now_params,dict): now_params={}
    now_id=str(now_params.get('catalogId') or now_params.get('id') or now.get('songId') or now.get('id') or '')
    now_id=re.sub(r'[^0-9]','',now_id)
    now_title=str(now.get('name') or now.get('title') or '').strip().casefold()
    now_artist=str(now.get('artistName') or now.get('artist') or '').strip().casefold()

    def details(raw):
        if not isinstance(raw,dict): return ('','','')
        attrs=_decode_json_value(raw.get('attributes',raw.get('info',raw))) or {}
        if not isinstance(attrs,dict): attrs={}
        play=_decode_json_value(raw.get('playParams')) or _decode_json_value(attrs.get('playParams')) or {}
        if not isinstance(play,dict): play={}
        sid=str(raw.get('id') or play.get('catalogId') or play.get('id') or '')
        sid=re.sub(r'[^0-9]','',sid)
        title=str(attrs.get('name') or attrs.get('title') or '')
        artist=str(attrs.get('artistName') or attrs.get('artist') or '')
        return sid,title,artist

    current_index=-1
    for i,raw in enumerate(queue):
        sid,title,artist=details(raw)
        id_match=bool(now_id and sid and sid==now_id)
        text_match=bool(now_title and title.strip().casefold()==now_title and (not now_artist or artist.strip().casefold()==now_artist))
        if id_match or text_match:
            current_index=i

    next_index=current_index+1
    if current_index<0 or next_index>=len(queue):
        return {'ok':True,'message':'There is no song queued next.'}

    sid,title,artist=details(queue[next_index])
    title=title or 'Unknown song'
    requester=''
    conn=sqlite3.connect(DB,timeout=3)
    try:
        row=None
        if sid:
            row=conn.execute("SELECT requester FROM requests WHERE song_id=? AND status='queued' ORDER BY id LIMIT 1",(sid,)).fetchone()
        if not row and artist:
            row=conn.execute("SELECT requester FROM requests WHERE lower(title)=lower(?) AND lower(artist)=lower(?) AND status='queued' ORDER BY id LIMIT 1",(title,artist)).fetchone()
        requester=(row[0] if row else '') or ''
    finally: conn.close()

    message=f'Up Next: {title}' + (f' by {artist}' if artist else '')
    message += f', requested by @{requester}.' if requester else '.'
    return {'ok':True,'message':message,'song':{'id':sid,'title':title,'artist':artist},'requester':requester}

# STREAMERBEATS_UPNEXT_COMMAND_V1
def firebot_upnext(payload=None):
    payload=_decode_json_value(payload) or {}; payload=payload if isinstance(payload,dict) else {}
    try: limit=int(payload.get('limit',5) or 5)
    except Exception: limit=5
    limit=max(1,min(5,limit))
    code,queue_payload=api('/playback/queue')
    if code!=200: raise RuntimeError('Could not read Cider queue.')
    queue=flatten_queue(queue_payload)
    if not queue: return {'ok':True,'message':'There are no songs queued next.'}
    now_code,now_payload=api('/playback/now-playing'); now=info_obj(now_payload) if now_code==200 else {}; params=_decode_json_value(now.get('playParams')) or {}; params=params if isinstance(params,dict) else {}
    now_id=re.sub(r'[^0-9]','',str(params.get('catalogId') or params.get('id') or now.get('songId') or now.get('id') or ''))
    now_title=str(now.get('name') or now.get('title') or '').strip().casefold(); now_artist=str(now.get('artistName') or now.get('artist') or '').strip().casefold()
    def detail(raw):
        if not isinstance(raw,dict): return ('','','')
        attrs=_decode_json_value(raw.get('attributes',raw.get('info',raw))) or {}; attrs=attrs if isinstance(attrs,dict) else {}; play=_decode_json_value(raw.get('playParams')) or _decode_json_value(attrs.get('playParams')) or {}; play=play if isinstance(play,dict) else {}
        sid=re.sub(r'[^0-9]','',str(raw.get('id') or play.get('catalogId') or play.get('id') or '')); return sid,str(attrs.get('name') or attrs.get('title') or ''),str(attrs.get('artistName') or attrs.get('artist') or '')
    current=-1
    for i,raw in enumerate(queue):
        sid,title,artist=detail(raw)
        if (now_id and sid==now_id) or (now_title and title.strip().casefold()==now_title and (not now_artist or artist.strip().casefold()==now_artist)): current=i
    upcoming=queue[current+1:current+1+limit] if current>=0 else []
    if not upcoming: return {'ok':True,'message':'There are no songs queued next.'}
    parts=[]
    conn=sqlite3.connect(DB,timeout=3)
    try:
        for n,raw in enumerate(upcoming,1):
            sid,title,artist=detail(raw); title=title or 'Unknown song'; requester=''; row=None
            if sid: row=conn.execute("SELECT requester FROM requests WHERE song_id=? AND status='queued' ORDER BY id LIMIT 1",(sid,)).fetchone()
            if not row and artist: row=conn.execute("SELECT requester FROM requests WHERE lower(title)=lower(?) AND lower(artist)=lower(?) AND status='queued' ORDER BY id LIMIT 1",(title,artist)).fetchone()
            requester=(row[0] if row else '') or ''; item=f'{n}. {title}' + (f' by {artist}' if artist else '') + (f' (@{requester})' if requester else ''); parts.append(item)
    finally: conn.close()
    return {'ok':True,'message':'Up Next: ' + ' | '.join(parts)}

def firebot_wrongsong(payload=None):
    payload=_decode_json_value(payload) or {}
    payload=payload if isinstance(payload,dict) else {}
    username=str(payload.get('username') or payload.get('requester') or '').strip()[:80]
    if not username: raise ValueError('Viewer name is required.')
    conn=sqlite3.connect(DB,timeout=3)
    try:
        row=conn.execute(
            "SELECT id,song_id,title,artist FROM requests WHERE lower(requester)=lower(?) AND status='queued' ORDER BY id DESC LIMIT 1",
            (username,)
        ).fetchone()
        if not row: return {'ok':True,'message':f'@{username}, you do not have a queued request to remove.'}
        rid,song_id,title,artist=row
        wanted_id=re.sub(r'[^0-9]','',str(song_id or ''))
        wanted_title=str(title or '').strip().casefold()
        wanted_artist=str(artist or '').strip().casefold()
        queue_code,queue_payload=api('/playback/queue')
        if queue_code!=200: raise RuntimeError('Could not read the Cider queue.')
        queue=flatten_queue(queue_payload)
        now_code,now_payload=api('/playback/now-playing')
        now=info_obj(now_payload) if now_code==200 else {}
        now_params=_decode_json_value(now.get('playParams')) or {}
        if not isinstance(now_params,dict): now_params={}
        now_id=re.sub(r'[^0-9]','',str(now_params.get('catalogId') or now_params.get('id') or now.get('songId') or now.get('id') or ''))
        now_title=str(now.get('name') or now.get('title') or '').strip().casefold()
        now_artist=str(now.get('artistName') or now.get('artist') or '').strip().casefold()
        def queue_details(raw):
            if not isinstance(raw,dict): return ('','','')
            attrs=_decode_json_value(raw.get('attributes',raw.get('info',raw))) or {}
            if not isinstance(attrs,dict): attrs={}
            play=_decode_json_value(raw.get('playParams')) or _decode_json_value(attrs.get('playParams')) or {}
            if not isinstance(play,dict): play={}
            item_id=re.sub(r'[^0-9]','',str(raw.get('id') or play.get('catalogId') or play.get('id') or raw.get('songId') or ''))
            item_title=str(attrs.get('name') or attrs.get('title') or raw.get('name') or raw.get('title') or '').strip()
            item_artist=str(attrs.get('artistName') or attrs.get('artist') or raw.get('artistName') or raw.get('artist') or '').strip()
            return item_id,item_title,item_artist
        current_index=-1
        for index,raw in enumerate(queue):
            item_id,item_title,item_artist=queue_details(raw)
            if (now_id and item_id and item_id==now_id) or (now_title and item_title.casefold()==now_title and (not now_artist or item_artist.casefold()==now_artist)):
                current_index=index
        remove_index=None
        for index in range(current_index+1 if current_index>=0 else 0,len(queue)):
            item_id,item_title,item_artist=queue_details(queue[index])
            if (wanted_id and item_id and item_id==wanted_id) or (wanted_title and item_title.casefold()==wanted_title and (not wanted_artist or item_artist.casefold()==wanted_artist)):
                remove_index=index+1; break
        if remove_index is None:
            raise RuntimeError(f'Found the StreamerBeats request for {title or "Unknown song"}, but the matching song was not found in Cider Up Next.')
        remove_code,_=api('/playback/queue/remove-by-index','POST',{'index':remove_index})
        if remove_code not in (200,204): raise RuntimeError('Cider did not remove the requested song from Up Next.')
        conn.execute("UPDATE requests SET status='cancelled' WHERE id=?",(rid,)); conn.commit()
        return {'ok':True,'removedFromCider':True,'queueIndex':remove_index,'message':f'@{username}, removed your request from Up Next: {title or "Unknown song"}' + (f' by {artist}.' if artist else '.')}
    finally:
        conn.close()

# STREAMERBEATS_SRON_SROFF_V1
def set_song_requests_enabled(enabled):
    enabled=bool(enabled)
    settings=load_ui_settings(); settings['requests_enabled']=enabled; save_ui_settings(settings)
    return {'ok':True,'enabled':enabled,'message':('Song requests are now OPEN! Use !sr <song> to make a request.' if enabled else 'Song requests are now CLOSED. The current music and existing queue will continue playing.')}
def song_request_status():
    enabled=bool(request_control_settings().get('requests_enabled',True))
    return {'ok':True,'enabled':enabled,'message':('Song requests are OPEN.' if enabled else 'Song requests are CLOSED.')}

# STREAMERBEATS_REQUESTS_FIFO_QUEUE_FIX_V7
def firebot_request(payload):
    import time as _time

    username=str(payload.get('username') or payload.get('requester') or 'viewer').strip()[:80]
    query=str(payload.get('query') or payload.get('song') or '').strip()[:300]
    mode='next' if str(payload.get('mode','later')).lower()=='next' else 'later'

    song=resolve_song(query)
    validate_request_controls(song,username)
    was_playing=cider_is_playing()

    # Snapshot requests that were already waiting before this request.
    conn=sqlite3.connect(DB,timeout=3)
    try:
        existing_rows=conn.execute(
            "SELECT song_id FROM requests "
            "WHERE status='queued' ORDER BY id"
        ).fetchall()

        existing_request_ids=[
            re.sub(r'[^0-9]','',str(row[0] or ''))
            for row in existing_rows
            if row and row[0]
        ]
    finally:
        conn.close()

    if was_playing:
        # play-next puts the request ahead of Cider's normal upcoming music.
        # Afterward, move it behind requests already waiting.
        endpoint='/playback/play-next'
        action='queued'
    else:
        endpoint='/playback/play-item'
        action='playing'

    code,_=api(
        endpoint,
        'POST',
        {'type':'songs','id':str(song['id'])}
    )

    accepted=code in (200,204)
    status=action if accepted else 'failed'

    if not accepted:
        raise RuntimeError('Cider did not accept the request.')

    def queue_song_id(raw):
        if not isinstance(raw,dict):
            return ''

        attrs=raw.get('attributes')
        if not isinstance(attrs,dict):
            attrs={}

        play=attrs.get('playParams')
        if not isinstance(play,dict):
            play={}

        raw_play=raw.get('playParams')
        if not isinstance(raw_play,dict):
            raw_play={}

        value=(
            play.get('catalogId')
            or play.get('id')
            or raw_play.get('catalogId')
            or raw_play.get('id')
            or raw.get('songId')
            or raw.get('id')
            or ''
        )

        return re.sub(r'[^0-9]','',str(value))

    # When music is already playing, preserve FIFO request order.
    if was_playing and existing_request_ids:
        new_song_id=re.sub(r'[^0-9]','',str(song['id']))
        queue=[]
        new_zero_index=None

        def current_queue_index(queue):
            # /playback/now-playing is authoritative; queue entries can carry
            # stale currentPlaybackTime values from earlier playback.
            try:
                now_code,now_payload=api('/playback/now-playing')
                if now_code!=200: return None
                now_info=info_obj(_decode_json_value(now_payload))
                if not isinstance(now_info,dict): return None
                now_params=_decode_json_value(now_info.get('playParams')) or {}
                if not isinstance(now_params,dict): now_params={}
                now_id=re.sub(r'[^0-9]','',str(
                    now_params.get('catalogId')
                    or now_params.get('id')
                    or now_info.get('songId')
                    or ''
                ))
                if not now_id: return None
                try: now_time=float(now_info.get('currentPlaybackTime'))
                except (TypeError,ValueError): now_time=None
            except Exception:
                return None

            matches=[i for i,raw in enumerate(queue) if queue_song_id(raw)==now_id]
            if len(matches)==1: return matches[0]
            if len(matches)>1 and now_time is not None:
                timed=[]
                for i in matches:
                    attrs=queue[i].get('attributes') if isinstance(queue[i],dict) else None
                    try: timed.append((abs(float(attrs['currentPlaybackTime'])-now_time),i))
                    except (TypeError,ValueError,KeyError): pass
                if timed: return min(timed)[1]
            return None

        # Cider may need a moment before the new play-next item appears.
        _deadline=_time.monotonic()+4.0
        while _time.monotonic()<_deadline:
            queue_code,queue_payload=api('/playback/queue')

            if queue_code==200:
                queue=flatten_queue(queue_payload)
                new_zero_index=None

                # GET /queue includes the currently playing track.
                # play-next places the newly inserted request immediately
                # after that current item. Do not select an older duplicate
                # of the same song farther down the playlist.
                current_zero_index=current_queue_index(queue)

                # Fallback only when now-playing cannot be matched to the queue.
                if current_zero_index is None:
                    for index,raw in enumerate(queue):
                        attrs=raw.get('attributes',{}) if isinstance(raw,dict) else {}

                        if (
                            isinstance(attrs,dict)
                            and 'currentPlaybackTime' in attrs
                        ):
                            current_zero_index=index
                            break

                candidate_index=(
                    current_zero_index+1
                    if current_zero_index is not None
                    else 0
                )

                if (
                    candidate_index<len(queue)
                    and queue_song_id(queue[candidate_index])==new_song_id
                ):
                    # Accept only the newly inserted play-next copy.
                    # An older copy of this song may already exist farther
                    # down Cider's playlist.
                    new_zero_index=candidate_index
                    break

                # Cider has not exposed the newly inserted copy yet.
                # Keep polling instead of selecting an older duplicate.
                new_zero_index=None

            _time.sleep(0.15)

        if new_zero_index is None:
            raise RuntimeError(
                'Cider accepted the request, but the new song did not '
                'appear in the queue in time.'
            )

        remaining=list(existing_request_ids)
        existing_block_count=0

        # Count only existing StreamerBeats requests immediately following
        # the newly prepended request. Stop at normal Cider playlist music.
        for index in range(new_zero_index+1,len(queue)):
            item_id=queue_song_id(queue[index])

            try:
                match_index=remaining.index(item_id)
            except ValueError:
                break

            remaining.pop(match_index)
            existing_block_count+=1

        if existing_block_count:
            # Cider's move indexes are relative to visible Up Next,
            # even though GET /queue also includes the current track.
            # play-next always places the new request at Up Next position 1.
            start_index=1
            destination_index=existing_block_count+1

            move_code,_=api(
                '/playback/queue/move-to-position',
                'POST',
                {
                    'startIndex':start_index,
                    'destinationIndex':destination_index,
                    'returnQueue':False
                }
            )

            if move_code not in (200,204):
                raise RuntimeError(
                    'Cider accepted the request, but could not move it '
                    'behind the earlier viewer requests.'
                )

    # Record the request only after Cider queue placement succeeds.
    conn=sqlite3.connect(DB,timeout=3)
    try:
        conn.execute(
            'INSERT INTO requests'
            '(song_id,title,artist,requester,source_url,status) '
            'VALUES(?,?,?,?,?,?)',
            (
                song['id'],
                song.get('title',''),
                song.get('artist',''),
                username,
                song.get('url',query),
                status
            )
        )
        conn.commit()
    finally:
        conn.close()

    title=song.get('title') or song['id']
    artist=song.get('artist') or 'Unknown artist'
    suffix='Now playing.' if action=='playing' else 'Added to Up Next.'

    return {
        'ok':True,
        'song':song,
        'requester':username,
        'mode':mode,
        'action':action,
        'started':action=='playing',
        'message':f"Added {title} by {artist} for @{username}. {suffix}"
    }

# STREAMERBEATS_SRPAUSE_SRPLAY_V1
def firebot_srpause(payload=None):
    if not cider_is_playing(): return {'ok':True,'message':'Music is already paused.'}
    code,_=api('/playback/pause','POST',{})
    if code not in (200,204): raise RuntimeError('Cider did not accept the pause command.')
    return {'ok':True,'message':'Music paused. Use !srplay to resume.'}
def firebot_srplay(payload=None):
    if cider_is_playing(): return {'ok':True,'message':'Music is already playing.'}
    code,_=api('/playback/play','POST',{})
    if code not in (200,204): raise RuntimeError('Cider did not accept the play command.')
    return {'ok':True,'message':'Music resumed.'}

# STREAMERBEATS_VOL_COMMAND_V1
# STREAMERBEATS_MASTER_VOLUME_V5
def streamerbeats_master_volume_set(percent):
    percent=max(0,min(100,int(percent))); level=percent/100.0
    code,_=api('/playback/volume','POST',{'volume':level})
    if code not in (200,204):
        raise RuntimeError('Cider did not accept the volume command.')
    with LOCAL_MUSIC_LOCK:
        LOCAL_MUSIC['volume']=level; LOCAL_MUSIC['revision']+=1
    return percent

def firebot_volume(payload=None):
    payload=_decode_json_value(payload) or {}; payload=payload if isinstance(payload,dict) else {}
    raw=payload.get('volume',payload.get('value'))
    try: percent=int(float(raw))
    except Exception: return {'ok':False,'message':'Usage: !vol 0-100'}
    if not 0<=percent<=100: return {'ok':False,'message':'Usage: !vol 0-100'}
    try:
        # STREAMERBEATS_CHAT_VOLUME_CAP_50_V1
        requested_percent=percent
        percent=max(0,min(50,percent))
        percent=streamerbeats_master_volume_set(percent)
        return {'ok':True,'volume':percent,'requestedVolume':requested_percent,'capped':requested_percent>50,'message':(f'Music volume capped at 50%.' if requested_percent>50 else f'Music volume set to {percent}%.' )}
    except Exception as e: return {'ok':False,'message':f'Could not set music volume: {e}'}

def firebot_skip(payload=None):
    # Cider's POST /next expects JSON when Content-Type is application/json.
    code,_=api('/playback/next','POST',{})
    if code not in (200,204):
        raise RuntimeError('Cider did not accept the skip command.')
    return {'ok':True,'message':'Skipping to the next song!'}

def _amapi_get(path):
    code,payload=api('/amapi/run-v3','POST',{'path':path})
    if code!=200:
        raise RuntimeError('Cider Apple Music pass-through did not accept the read request.')
    return payload

def _decode_json_value(value):
    # Cider may wrap Apple Music responses in JSON-encoded strings.
    for _ in range(5):
        if not isinstance(value,str): break
        text=value.strip()
        if not text or text[0] not in '[{': break
        try: value=json.loads(text)
        except Exception: break
    return value

def _unwrap_amapi(payload):
    current=_decode_json_value(payload)
    for _ in range(8):
        current=_decode_json_value(current)
        if isinstance(current,list): return {'data':current}
        if not isinstance(current,dict): return {}
        data=_decode_json_value(current.get('data'))
        if isinstance(data,list):
            current=dict(current); current['data']=data; return current
        if isinstance(data,dict): current=data; continue
        moved=False
        for key in ('response','body','result','value'):
            candidate=_decode_json_value(current.get(key))
            if isinstance(candidate,(dict,list)):
                current=candidate; moved=True; break
        if not moved: return current
    return current if isinstance(current,dict) else {}

def _current_song_for_like():
    if not cider_is_playing():
        raise ValueError('There is no song playing right now.')
    code,payload=api('/playback/now-playing')
    if code!=200: raise RuntimeError('Could not read the current Cider song.')
    payload=_decode_json_value(payload)
    if not isinstance(payload,dict):
        raise RuntimeError(f'Unexpected now-playing response type: {type(payload).__name__}')
    info=_decode_json_value(payload.get('info',payload))
    if not isinstance(info,dict):
        raise RuntimeError(f'Unexpected now-playing info type: {type(info).__name__}')
    params=_decode_json_value(info.get('playParams')) or {}
    if not isinstance(params,dict): params={}
    song_id=str(params.get('catalogId') or params.get('id') or info.get('songId') or info.get('id') or '')
    song_id=re.sub(r'[^0-9]','',song_id)
    if not song_id: raise ValueError('The current item does not have a catalog song ID.')
    return {'id':song_id,'title':str(info.get('name') or 'Unknown song'),'artist':str(info.get('artistName') or 'Unknown artist')}

def _find_stream_playlist():
    payload=_unwrap_amapi(_amapi_get('/v1/me/library/playlists?limit=100'))
    for raw_item in payload.get('data',[]):
        item=_decode_json_value(raw_item)
        if not isinstance(item,dict): continue
        attrs=_decode_json_value(item.get('attributes')) or {}
        if not isinstance(attrs,dict): attrs={}
        if str(attrs.get('name') or '').strip().casefold()==SONG_LIKE_PLAYLIST.casefold():
            return {'id':str(item.get('id') or ''),'name':attrs.get('name') or SONG_LIKE_PLAYLIST}
    return None

def _playlist_contains_song(playlist_id,song_id):
    path=f'/v1/me/library/playlists/{urllib.parse.quote(playlist_id)}/tracks?limit=100'
    visited=set()
    while path and path not in visited:
        visited.add(path); payload=_unwrap_amapi(_amapi_get(path))
        for raw_item in payload.get('data',[]):
            item=_decode_json_value(raw_item)
            if not isinstance(item,dict): continue
            attrs=_decode_json_value(item.get('attributes')) or {}
            if not isinstance(attrs,dict): attrs={}
            play=_decode_json_value(item.get('playParams')) or _decode_json_value(attrs.get('playParams')) or {}
            if not isinstance(play,dict): play={}
            ids=[str(item.get('id') or ''),str(play.get('catalogId') or ''),str(play.get('id') or '')]
            if song_id in ids: return True
        path=payload.get('next') if isinstance(payload.get('next'),str) else None
    return False

# STREAMERBEATS_SILENT_HEART_LIKE_V1
def firebot_songlike(payload=None):
    configured=load_ui_settings(); configured_name=str(configured.get('songlike_playlist_name') or '').strip(); configured_id=str(configured.get('songlike_playlist_id') or '').strip()
    if not configured_name or not configured_id: raise ValueError('Configure the Songlike Playlist name and Playlist ID / Key in StreamerBeats Settings first.')
    payload=_decode_json_value(payload) or {}; payload=payload if isinstance(payload,dict) else {}; requester=str(payload.get('username') or payload.get('requester') or 'viewer')[:80]
    song=_current_song_for_like(); conn=sqlite3.connect(DB,timeout=3)
    settings=load_ui_settings(); playlist={'id':str(settings.get('songlike_playlist_id') or '').strip(),'name':str(settings.get('songlike_playlist_name') or '').strip()}; playlist_name=playlist['name']
    try:
        local=conn.execute('SELECT status FROM song_likes WHERE song_id=? AND playlist_name=?',(song['id'],playlist_name)).fetchone()
        if _playlist_contains_song(playlist['id'],song['id']):
            conn.execute('INSERT OR REPLACE INTO song_likes(song_id,title,artist,requester,playlist_name,playlist_id,status) VALUES(?,?,?,?,?,?,?)',(song['id'],song['title'],song['artist'],requester,playlist_name,playlist['id'],'already-present')); conn.commit()
            return {"ok":True,"action":"duplicate","verified":True,"message":"Song is already in playlist."}
        if local and local[0] in ('added','already-present'):
            return {'ok':True,'action':'duplicate','verified':False,'message':f"{song['title']} by {song['artist']} is already recorded for {playlist_name}."}

        t=token()
        if not t: raise RuntimeError('Cider token not found in the keyring.')
        body=json.dumps({'tracks':[{'id':str(song['id']),'type':'songs'}],'allowLibraryImport':True}).encode()
        req=urllib.request.Request(
            f'http://127.0.0.1:10767/api/v2/playlists/{urllib.parse.quote(playlist['id'])}/tracks',
            data=body,
            method='POST',
            headers={'apptoken':t,'Content-Type':'application/json'},
        )
        try:
            with urllib.request.urlopen(req,timeout=15) as response:
                raw=response.read().decode()
                result=json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            details=error.read().decode(errors='replace')
            raise RuntimeError(f'Cider returned HTTP {error.code}: {details}')
        except urllib.error.URLError as error:
            raise RuntimeError(f'Cannot reach Cider: {error.reason}')

        if isinstance(result,dict) and result.get('ok') is False:
            raise RuntimeError(str(result.get('message') or result.get('error') or 'Cider rejected the playlist update.'))
        conn.execute('INSERT OR REPLACE INTO song_likes(song_id,title,artist,requester,playlist_name,playlist_id,status) VALUES(?,?,?,?,?,?,?)',(song['id'],song['title'],song['artist'],requester,playlist_name,playlist['id'],'added')); conn.commit()
        return {'ok':True,'action':'added','verified':True,'song':song,'playlist':playlist,'message':f"Added {song['title']} by {song['artist']} to {playlist_name} for @{requester}!"}
    finally: conn.close()

# STREAMERBEATS_ARTWORK_CONTROLS_ONLY_V1
# STREAMERBEATS_ARTWORK_MOVED_TO_SETTINGS_V1
def overlay_art_settings():
    defaults={'overlay_art_enabled':True,'overlay_art_size':110,'overlay_art_missing':'Transparent'}
    try:
        st=load_ui_settings()
        for key in defaults:
            if key in st: defaults[key]=st[key]
    except Exception: pass
    return defaults

# STREAMERBEATS_OVERLAY_REMAINDER_V1
def overlay_extra_settings():
    d={'overlay_source_badge':True,'overlay_up_next':0,'overlay_title_size':25,'overlay_accent':'#ef3340','overlay_animation':'Scroll long titles'}
    try:
        st=load_ui_settings()
        for k in d:
            if k in st: d[k]=st[k]
    except Exception: pass
    return d
def overlay_next_items(limit):
    limit=max(0,min(5,int(limit or 0)))
    if not limit: return []
    conn=sqlite3.connect(DB,timeout=2)
    try:
        rows=conn.execute("SELECT title,artist,requester FROM requests WHERE status='queued' ORDER BY id LIMIT ?",(limit,)).fetchall()
        return [{'title':r[0] or 'Unknown song','artist':r[1] or '','requester':r[2] or ''} for r in rows]
    finally: conn.close()

# STREAMERBEATS_SBOVERLAY_SUPPORT_V1
OVERLAY_PACK_DIR=APP_DIR/'overlays'; OVERLAY_PACK_DIR.mkdir(parents=True,exist_ok=True)
SBOVERLAY_MAX_FILES=100; SBOVERLAY_MAX_TOTAL=25*1024*1024
SBOVERLAY_ALLOWED={'.html','.css','.js','.json','.png','.jpg','.jpeg','.webp','.gif','.svg','.woff','.woff2','.ttf','.otf'}
def _overlay_id(value):
    value=str(value or '').strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{1,63}',value): raise ValueError('Overlay id must use 2-64 lowercase letters, numbers, underscores, or hyphens.')
    return value
def installed_overlay_manifests():
    found={}
    for folder in OVERLAY_PACK_DIR.iterdir():
        mf=folder/'overlay.json'
        if not folder.is_dir() or not mf.is_file(): continue
        try:
            data=json.loads(mf.read_text(encoding='utf-8')); oid=_overlay_id(data.get('id')); entry=str(data.get('entry') or 'index.html')
            if oid!=folder.name or Path(entry).is_absolute() or '..' in Path(entry).parts or not (folder/entry).is_file(): continue
            data['_folder']=str(folder); data['entry']=entry; found[oid]=data
        except Exception: pass
    return found
def install_sboverlay(package_path):
    package=Path(package_path)
    if package.suffix.lower() not in ('.sboverlay','.jrzoverlay'): raise ValueError('Choose a .sboverlay package (legacy .jrzoverlay is also supported).')
    with zipfile.ZipFile(package,'r') as z:
        infos=[i for i in z.infolist() if not i.is_dir()]
        if len(infos)>SBOVERLAY_MAX_FILES: raise ValueError('Overlay package contains too many files.')
        if sum(i.file_size for i in infos)>SBOVERLAY_MAX_TOTAL: raise ValueError('Overlay package expands beyond the 25 MB limit.')
        names={Path(i.filename).as_posix().lstrip('./') for i in infos}; manifest_name='overlay.json'
        if manifest_name not in names:
            candidates=[n for n in names if n.endswith('/overlay.json') and n.count('/')==1]
            if len(candidates)!=1: raise ValueError('Package must contain overlay.json at its root.')
            manifest_name=candidates[0]
        prefix=manifest_name[:-len('overlay.json')]; manifest=json.loads(z.read(manifest_name).decode('utf-8')); oid=_overlay_id(manifest.get('id')); entry=str(manifest.get('entry') or 'index.html')
        if Path(entry).is_absolute() or '..' in Path(entry).parts: raise ValueError('Invalid overlay entry path.')
        target=OVERLAY_PACK_DIR/oid; stage=OVERLAY_PACK_DIR/(oid+'.installing')
        if stage.exists(): shutil.rmtree(stage)
        stage.mkdir(parents=True)
        try:
            for info in infos:
                raw=Path(info.filename).as_posix().lstrip('./')
                if not raw.startswith(prefix): continue
                rel=Path(raw[len(prefix):])
                if not str(rel) or rel.is_absolute() or '..' in rel.parts: raise ValueError('Unsafe path inside overlay package.')
                if rel.suffix.lower() not in SBOVERLAY_ALLOWED: raise ValueError(f'Unsupported overlay file: {rel}')
                dest=(stage/rel).resolve()
                if stage.resolve() not in dest.parents: raise ValueError('Unsafe overlay path.')
                dest.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src, open(dest,'wb') as dst: shutil.copyfileobj(src,dst)
            if not (stage/'overlay.json').is_file() or not (stage/entry).is_file(): raise ValueError('Package is missing overlay.json or its entry file.')
            if target.exists(): shutil.rmtree(target)
            stage.rename(target)
        except Exception:
            if stage.exists(): shutil.rmtree(stage)
            raise
    return {'id':oid,'name':str(manifest.get('name') or oid)}
# STREAMERBEATS_OVERLAY_ASSET_REDIRECT_V1
def custom_overlay_file(overlay_id,relative=''):
    manifest=installed_overlay_manifests().get(overlay_id)
    if not manifest: return None
    folder=Path(manifest['_folder']).resolve(); candidate=(folder/(relative or manifest['entry'])).resolve()
    if folder not in candidate.parents or not candidate.is_file(): return None
    return candidate

def get_active_theme():
    try:
        theme=THEME_FILE.read_text().strip().lower(); return theme if theme in set(VALID_THEMES)|set(installed_overlay_manifests()) else 'classic'
    except Exception: return 'classic'
def set_active_theme(theme):
    theme=(theme or '').strip().lower()
    if theme not in set(VALID_THEMES)|set(installed_overlay_manifests()): raise ValueError('Unknown overlay theme')
    THEME_FILE.write_text(theme); return theme
def overlay_html(style='classic'):
    themes = {
        'classic': ('#ef3340','rgba(10,13,18,.92)',130,110,18),
        'compact': ('#ef3340','rgba(8,10,14,.90)',86,66,12),
        'silver': ('#c9d0da','rgba(18,21,26,.94)',130,110,8),
        'minimal': ('#ef3340','rgba(0,0,0,.62)',72,0,10),
        'halloween': ('#ff5a00','rgba(18,5,0,.91)',130,110,18),
        'spinningcd': ('#ef3340','rgba(10,13,18,.90)',150,126,18),
    }
    accent,panel,height,art_size,radius = themes.get(style,themes['classic']); extra_settings=overlay_extra_settings(); accent=str(extra_settings.get('overlay_accent') or accent); art_settings=overlay_art_settings(); art_size=(max(48,min(180,int(float(art_settings.get('overlay_art_size',110) or 110)))) if art_size and art_settings.get('overlay_art_enabled',True) else 0); missing_art_bg='#000' if str(art_settings.get('overlay_art_missing','Transparent')).lower()=='black' else 'transparent'
    hide_art = art_size == 0
    columns = '1fr' if hide_art else f'{art_size}px 1fr'
    title_size=max(12,min(48,int(float(extra_settings.get('overlay_title_size',25) or 25))))
    art_css = 'display:none' if hide_art else f'width:{art_size}px;height:{art_size}px'
    spinning = style == 'spinningcd'
    if spinning:
        art_css += ';border-radius:50% !important;clip-path:circle(50% at 50% 50%);animation:spinDisc 8s linear infinite;border:3px solid #2d323c;box-shadow:0 0 0 5px #0a0d12,0 0 20px rgba(239,51,64,.38)'
    disc_class = ' disc' if spinning else ''
    spindle = "<span class='spindle'></span>" if spinning else ''
    return f"""<!doctype html><html><head><meta charset='utf-8'>
<style>
*{{box-sizing:border-box}}html,body{{width:100%;height:100%;margin:0;background:transparent;overflow:hidden}}
body{{font-family:Inter,'Segoe UI',Arial,sans-serif;color:#fff;display:flex;align-items:center;padding:10px;opacity:0;transition:opacity .3s ease}}
.card{{width:100%;height:{height}px;background:{panel};border:1px solid {accent};border-radius:{radius}px;display:grid;grid-template-columns:{columns};padding:10px 14px;gap:13px;position:relative;overflow:hidden;box-shadow:0 10px 30px rgba(0,0,0,.35)}}
.card:before{{content:'';position:absolute;left:0;top:0;bottom:0;width:5px;background:{accent}}}
.art{{{art_css};object-fit:cover;background:{missing_art_bg}}}.discWrap{{position:relative;display:flex;align-items:center;justify-content:center}}.spindle{{position:absolute;width:18px;height:18px;border-radius:50%;background:radial-gradient(circle,#0d1015 0 28%,#d7dbe2 30% 55%,#161a20 57%);border:1px solid rgba(255,255,255,.5);box-shadow:0 0 0 2px rgba(0,0,0,.55);pointer-events:none}}@keyframes spinDisc{{from{{transform:rotate(0deg)}}to{{transform:rotate(360deg)}}}}
.body{{min-width:0;display:flex;flex-direction:column;justify-content:center}}.eyebrow{{font-size:11px;font-weight:900;letter-spacing:2px;color:{accent}}}
.titleWrap{{width:100%;overflow:hidden;white-space:nowrap}}.title{{display:inline-block;font-size:{title_size}px;font-weight:900;white-space:nowrap;will-change:transform}}.title.scroll{{padding-left:100%;animation:scrollTitle 11s linear infinite}}@keyframes scrollTitle{{0%{{transform:translateX(0)}}18%{{transform:translateX(0)}}82%{{transform:translateX(-100%)}}100%{{transform:translateX(-100%)}}}}.artist{{font-size:14px;color:#d7dbe3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}.requester{{font-size:12px;color:#abb2bf}}
.bar{{height:6px;background:#2b313d;border-radius:5px;margin-top:6px;overflow:hidden}}.fill{{height:100%;background:{accent};width:0}}.time{{font-size:10px;color:#9ba3b1;text-align:right;margin-top:2px}}
.offline{{display:none;position:absolute;inset:0;align-items:center;justify-content:center;background:{panel};font-weight:800}}
</style></head><body><div class='card'><div class='discWrap'><img id='art' class='art{disc_class}'>{spindle}</div><div class='body'><div class='eyebrow'>NOW PLAYING</div><div class='titleWrap'><div id='title' class='title'>Waiting for Cider...</div></div><div id='artist' class='artist'></div><div id='requester' class='requester'></div><div class='bar'><div id='fill' class='fill'></div></div><div id='time' class='time'></div></div><div id='offline' class='offline'>CIDER OFFLINE</div></div>
<script>const fmt=s=>{{s=Math.max(0,Math.floor(s||0));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")}};async function update(){{try{{
const lr=await fetch('/api/local/status?x='+Date.now(),{{cache:'no-store'}});const local=await lr.json();let d;
if(local.track&&(local.playing||local.paused)){{d={{connected:true,playing:true,title:local.track.title||'Local Music',artist:local.track.artist||'',album:local.track.album||'',artwork:local.track.artwork||'',position:0,duration:0,requester:'',local:true}}}}
else{{const r=await fetch('/api/status?x='+Date.now(),{{cache:'no-store'}});d=await r.json()}}
if(!d.connected||!d.playing){{document.body.style.opacity='0';document.body.style.pointerEvents='none';return}}
document.body.style.opacity='1';document.body.style.pointerEvents='auto';offline.style.display='none';
const eyebrow=document.querySelector('.eyebrow');if(eyebrow)eyebrow.textContent=d.local?'LOCAL MUSIC':'NOW PLAYING';
const newTitle=d.title||'Nothing playing';if(title.textContent!==newTitle){{title.classList.remove('scroll');title.textContent=newTitle;requestAnimationFrame(()=>{{if('{extra_settings.get('overlay_animation','Scroll long titles')}'!='None'&&title.scrollWidth>title.parentElement.clientWidth)title.classList.add('scroll')}})}}
artist.textContent=[d.artist,d.album].filter(Boolean).join(' / ');requester.textContent=d.requester?'Requested by '+d.requester:'';
if(d.artwork){{art.src=d.artwork;art.style.opacity='1';art.style.background='#000'}}else{{art.removeAttribute('src');art.style.opacity='0';art.style.background='transparent'}}
if(d.local){{try{{const pa=window.parent&&window.parent.document&&window.parent.document.getElementById('localAudio');if(pa&&Number.isFinite(pa.duration)&&pa.duration>0){{d.position=Number.isFinite(pa.currentTime)?pa.currentTime:0;d.duration=pa.duration}}}}catch(_e){{}}}}
fill.style.width=((d.position/(d.duration||1))*100)+'%';time.textContent=fmt(d.position)+' / '+fmt(d.duration)
}}catch(e){{document.body.style.opacity='0'}}}}
update();setInterval(update,750);</script></body></html>"""

# STREAMERBEATS_SOURCE_BADGE_RIGHT_V1
def dynamic_overlay_html():
    return """<!doctype html><html><head><meta charset='utf-8'><style>html,body,iframe{width:100%;height:100%;margin:0;border:0;background:transparent;overflow:hidden}audio{display:none}</style></head><body><div id='sourceBadge' style="display:none;position:absolute;z-index:9;right:14px;top:4px;padding:3px 8px;border-radius:10px;background:#ef3340;color:white;font:900 10px Inter,Arial;letter-spacing:1px"></div><iframe id='view' allowtransparency='true'></iframe><div id='upNext' style="display:none;position:absolute;left:10px;top:151px;z-index:8;min-width:360px;max-width:500px;padding:8px 12px;border:1px solid #ef3340;border-radius:10px;background:rgba(10,13,18,.94);color:white;font:12px Inter,Arial"><div style="font-weight:900;letter-spacing:1px;margin-bottom:4px">UP NEXT</div><div id='upNextItems'></div></div><audio id='localAudio' preload='auto'></audio><script>
let active='', rev=-1, current=-1, localSeekRevision=-1; const a=document.getElementById('localAudio');
async function syncTheme(){try{const r=await fetch('/api/theme?x='+Date.now(),{cache:'no-store'}),d=await r.json();if(d.theme&&d.theme!==active){active=d.theme;view.src='/overlay/'+active+'/?x='+Date.now()}}catch(e){}}
async function syncAudio(){try{const r=await fetch('/api/local/status?x='+Date.now(),{cache:'no-store'}),d=await r.json();a.volume=Math.max(0,Math.min(1,Number(d.volume||0)));if(d.trackIndex!==current){current=d.trackIndex;if(current>=0){a.src='/api/local/audio?i='+current+'&r='+d.revision;a.load()}}if(Number(d.seekRevision)!==localSeekRevision){if(localSeekRevision>=0&&current>=0&&Number.isFinite(a.currentTime))a.currentTime=Math.max(0,a.currentTime+Number(d.seekDelta||0));localSeekRevision=Number(d.seekRevision)}if(d.playing&&!d.paused&&current>=0){const p=a.play();if(p&&p.catch)p.catch(()=>{})}else a.pause();if(current<0){a.pause();a.removeAttribute('src')}}catch(e){}}
async function syncOverlayOptions(){try{const or=await fetch('/api/overlay/options?x='+Date.now(),{cache:'no-store'}),od=await or.json(),cfg=od.settings||{};let source='APPLE MUSIC';const lr=await fetch('/api/local/status?x='+Date.now(),{cache:'no-store'}),ld=await lr.json();if(ld.track&&(ld.playing||ld.paused))source='LOCAL MUSIC';else{const sr=await fetch('/api/status?x='+Date.now(),{cache:'no-store'}),sd=await sr.json();if(sd.requester)source='VIEWER REQUEST'}const badge=document.getElementById('sourceBadge');badge.textContent=source;badge.style.background=cfg.overlay_accent||'#ef3340';badge.style.display=cfg.overlay_source_badge?'block':'none';const qr=await fetch('/api/overlay/up-next?x='+Date.now(),{cache:'no-store'}),qd=await qr.json(),list=qd.items||[],box=document.getElementById('upNext'),items=document.getElementById('upNextItems');items.innerHTML='';list.forEach(x=>{const row=document.createElement('div');row.textContent=(x.title||'Unknown')+(x.artist?' — '+x.artist:'')+(x.requester?' • @'+x.requester:'');row.style.padding='2px 0';items.appendChild(row)});box.style.borderColor=cfg.overlay_accent||'#ef3340';box.style.display=list.length?'block':'none'}catch(e){}}
a.addEventListener('ended',()=>fetch('/api/local/ended',{method:'POST'}));syncTheme();syncAudio();syncOverlayOptions();setInterval(syncTheme,750);setInterval(syncAudio,350);setInterval(syncOverlayOptions,750);
</script></body></html>"""
# STREAMERBEATS_AUDIO_SPECTRUM_V1
class CiderSpectrumAnalyzer:
    """Captures Cider's PipeWire playback node and exposes normalized frequency bands."""
    RATE=48000; CHANNELS=2; FRAMES=1024  # STREAMERBEATS_SPECTRUM_RESPONSIVENESS_V1
    FREQUENCIES=(55,80,115,165,235,335,475,675,950,1350,1900,2700,3800,5400,7600,10500)
    def __init__(self):
        self.lock=threading.Lock(); self.state={'active':False,'level':0.0,'bands':[0.0]*len(self.FREQUENCIES),'peaks':[0.0]*len(self.FREQUENCIES),'target':'','error':'Waiting for Cider audio'}; self.stop=False
        threading.Thread(target=self._worker,daemon=True,name='StreamerBeats-Cider-Spectrum').start()
    def snapshot(self):
        with self.lock: return dict(self.state,bands=list(self.state['bands']),peaks=list(self.state['peaks']))
    def _set(self,**values):
        with self.lock: self.state.update(values)
    # STREAMERBEATS_OBS_CIDER_MONITOR_V1
    def _find_target(self):
        try:
            raw=subprocess.run(['pw-dump'],capture_output=True,text=True,timeout=5).stdout
            fallback=[]
            for obj in json.loads(raw or '[]'):
                if not isinstance(obj,dict) or obj.get('type')!='PipeWire:Interface:Node': continue
                props=((obj.get('info') or {}).get('props') or {})
                node_name=str(props.get('node.name') or '')
                media_name=str(props.get('media.name') or '')
                media_class=str(props.get('media.class') or '')
                serial=str(props.get('object.serial') or '')
                virtual=bool(props.get('node.virtual'))
                factory=str(props.get('factory.name') or '')
                # OBS creates a virtual sink named "OBS: Cider". Capturing its monitor
                # is reliable because Cider is already linked to it by OBS.
                if node_name=='OBS: Cider' and media_class=='Stream/Input/Audio':
                    score=(100 if virtual else 0)+(50 if factory=='support.null-audio-sink' else 0)+(10 if media_name=='Cider' else 0)
                    fallback.append((score,serial or node_name))
            if fallback:
                fallback.sort(reverse=True); target=fallback[0][1]
                self._set(target='OBS: Cider ('+target+')',error='')
                return target
            self._set(error='OBS: Cider virtual sink not found. Keep OBS open with its Cider application-audio source active.')
        except Exception as e: self._set(error='PipeWire discovery: '+str(e))
        return ''
    def _goertzel(self,samples,freq):
        n=len(samples); k=max(1,int(.5+(n*freq/self.RATE))); w=2*math.pi*k/n; coeff=2*math.cos(w); q0=q1=q2=0.0
        for sample in samples:
            q0=coeff*q1-q2+sample; q2=q1; q1=q0
        return max(0.0,q1*q1+q2*q2-coeff*q1*q2)
    def _analyze(self,raw,target):
        vals=array.array('h'); vals.frombytes(raw)
        if sys.byteorder!='little': vals.byteswap()
        mono=[(vals[i]+vals[i+1])/65536.0 for i in range(0,min(len(vals)-1,self.FRAMES*self.CHANNELS),2)]
        if len(mono)<512: return
        window=[mono[i]*(0.5-0.5*math.cos(2*math.pi*i/(len(mono)-1))) for i in range(len(mono))]
        rms=math.sqrt(sum(x*x for x in window)/len(window)); powers=[math.sqrt(self._goertzel(window,f))/len(window) for f in self.FREQUENCIES]
        scale=max(.00005,max(powers)); fresh=[min(1.0,(x/scale)**.62) for x in powers]
        with self.lock:
            old=self.state['bands']; peaks=self.state['peaks']
            # Fast attack, quick-but-smooth release. Peaks fall more slowly than bars.
            smooth=[]
            for i,value in enumerate(fresh):
                alpha=.82 if value>=old[i] else .55
                smooth.append(old[i]*(1.0-alpha)+value*alpha)
            new_peaks=[max(smooth[i],peaks[i]-.025) for i in range(len(smooth))]
            self.state.update(active=rms>.00002,level=min(1.0,rms*45.0),bands=smooth,peaks=new_peaks,target=target,error='')
    # STREAMERBEATS_SPECTRUM_FILE_CAPTURE_V3
    # STREAMERBEATS_SPECTRUM_SOURCE_SWITCHING_V4
    # STREAMERBEATS_SPECTRUM_SOURCE_SWITCH_V5
    def _worker(self):
        capture_file=APP_DIR/'streamerbeats-spectrum-capture.raw'

        def wanted_source():
            # Read only the three primitive Local Music fields. Do not call
            # local_music_snapshot() from the analyzer thread.
            try:
                with LOCAL_MUSIC_LOCK:
                    active=bool(LOCAL_MUSIC.get('track_index',-1)>=0 and
                                (LOCAL_MUSIC.get('playing') or LOCAL_MUSIC.get('paused')))
                return ('StreamerBeats','LOCAL MUSIC') if active else ('Cider','APPLE MUSIC')
            except Exception:
                return 'Cider','APPLE MUSIC'

        def find_target(media_name):
            try:
                objects=json.loads(subprocess.check_output(['pw-dump'],text=True,timeout=4))
            except Exception:
                return None
            virtual=[]; stream=[]
            for obj in objects:
                props=((obj.get('info') or {}).get('props') or {})
                serial=props.get('object.serial')
                if serial is None: continue
                node=str(props.get('node.name') or '')
                name=str(props.get('media.name') or '')
                mclass=str(props.get('media.class') or '')
                if node.casefold()==f'obs: {media_name}'.casefold():
                    virtual.append(str(serial))
                elif name.casefold()==media_name.casefold() and node=='OBS-Monitor' and mclass=='Stream/Output/Audio':
                    stream.append(str(serial))
            return virtual[0] if virtual else (stream[0] if stream else None)

        while not self.stop:
            media_name,source_label=wanted_source()
            target=find_target(media_name)
            if not target:
                self._set(active=False,source=source_label,target='',error=f'OBS: {media_name} audio capture target not found')
                time.sleep(1); continue
            proc=None
            try:
                try: capture_file.unlink(missing_ok=True)
                except Exception: pass
                cmd=['pw-record','--record','--raw','--rate',str(self.RATE),'--channels',str(self.CHANNELS),
                     '--format','s16','--latency','50ms','--target',target,str(capture_file)]
                proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
                deadline=time.time()+3
                while not capture_file.exists() and proc.poll() is None and time.time()<deadline: time.sleep(.05)
                if not capture_file.exists():
                    self._set(active=False,source=source_label,target=f'OBS: {media_name}',error='Audio capture file was not created')
                    time.sleep(1); continue
                chunk=self.FRAMES*self.CHANNELS*2
                with open(capture_file,'rb',buffering=0) as stream_file:
                    while proc.poll() is None and not self.stop:
                        next_name,_=wanted_source()
                        if next_name!=media_name: break
                        raw=stream_file.read(chunk)
                        if len(raw)==chunk:
                            self._analyze(raw,f'OBS: {media_name}')
                            self._set(source=source_label,target=f'OBS: {media_name}',error='')
                        else: time.sleep(.02)
            except Exception as e:
                self._set(active=False,source=source_label,target=f'OBS: {media_name}',error='Audio capture: '+str(e)); time.sleep(1)
            finally:
                if proc is not None and proc.poll() is None:
                    try: proc.terminate(); proc.wait(timeout=1)
                    except Exception:
                        try: proc.kill()
                        except Exception: pass
                try: capture_file.unlink(missing_ok=True)
                except Exception: pass
            time.sleep(.15)

AUDIO_SPECTRUM=CiderSpectrumAnalyzer()

class OverlayHandler(BaseHTTPRequestHandler):
    database=None
    def do_HEAD(self):
        path=urllib.parse.urlparse(self.path).path
        if path=='/api/local/audio': serve_local_audio(self,True); return
        self.send_error(404)
    def do_GET(self):
        path=urllib.parse.urlparse(self.path).path
        if path in ('/','/overlay','/overlay/'):
            data=dynamic_overlay_html().encode(); mime='text/html; charset=utf-8'
        elif path.startswith('/overlay/'):
            parts=[urllib.parse.unquote(x) for x in path.split('/') if x]; style=parts[1] if len(parts)>1 else 'classic'
            if style in installed_overlay_manifests():
                if len(parts)==2 and not path.endswith('/'):
                    self.send_response(302); self.send_header('Location',path+'/'); self.end_headers(); return
                asset=custom_overlay_file(style,'/'.join(parts[2:]) if len(parts)>2 else '')
                if not asset: self.send_error(404); return
                data=asset.read_bytes(); mime=mimetypes.guess_type(str(asset))[0] or 'application/octet-stream'
                if asset.suffix.lower()=='.html': mime='text/html; charset=utf-8'
                elif asset.suffix.lower()=='.js': mime='text/javascript; charset=utf-8'
                elif asset.suffix.lower()=='.css': mime='text/css; charset=utf-8'
            else:
                data=overlay_html(style).encode(); mime='text/html; charset=utf-8'
        elif path=='/api/local/status':
            data=json.dumps(local_music_snapshot()).encode(); mime='application/json'
        elif path=='/api/local/audio':
            serve_local_audio(self); return
        elif path=='/api/local/art':
            serve_local_art(self); return
        elif path=='/api/overlay/options':
            cfg=overlay_extra_settings(); data=json.dumps({'ok':True,'settings':cfg}).encode(); mime='application/json'
        elif path=='/api/overlay/up-next':
            cfg=overlay_extra_settings(); data=json.dumps({'ok':True,'items':overlay_next_items(cfg.get('overlay_up_next',0))}).encode(); mime='application/json'
        elif path=='/api/theme':
            data=json.dumps({'ok':True,'theme':get_active_theme()}).encode(); mime='application/json'
        elif path=='/api/status':
            data=json.dumps(sanitized_status(self.database)).encode(); mime='application/json'
        elif path=='/api/firebot/queue':
            conn=sqlite3.connect(DB,timeout=2); rows=conn.execute("SELECT id,song_id,title,artist,requester,status,created_at FROM requests ORDER BY id").fetchall(); conn.close()
            data=json.dumps({'ok':True,'requests':[{'id':r[0],'song_id':r[1],'title':r[2],'artist':r[3],'requester':r[4],'status':r[5],'created_at':r[6]} for r in rows]}).encode(); mime='application/json'
        elif path=='/api/firebot/upnext':
            params=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query); data=json.dumps(firebot_upnext({'limit':(params.get('limit') or ['5'])[0]})).encode(); mime='application/json'
        elif path=='/api/firebot/request-status':
            data=json.dumps(song_request_status()).encode(); mime='application/json'
        elif path=='/api/firebot/nextsong':
            data=json.dumps(firebot_nextsong()).encode(); mime='application/json'
        elif path=='/api/firebot/now-playing':
            data=json.dumps(sanitized_status()).encode(); mime='application/json'
        elif path=='/api/firebot/song':
            st=sanitized_status()
            if not st.get('connected') or not st.get('playing') or not st.get('title'):
                result={'ok':True,'message':'Nothing is playing right now.'}
            else:
                result={'ok':True,'message':f"Now Playing: {st.get('title')}" + (f" by {st.get('artist')}" if st.get('artist') else '')}
            data=json.dumps(result).encode(); mime='application/json'
        elif path=='/api/audio/spectrum':
            data=json.dumps(AUDIO_SPECTRUM.snapshot()).encode(); mime='application/json'
        else:
            self.send_error(404); return
        self.send_response(200); self.send_header('Content-Type',mime); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        path=urllib.parse.urlparse(self.path).path
        try:
            length=min(int(self.headers.get('Content-Length','0') or 0),8192)
            payload=json.loads(self.rfile.read(length).decode() or '{}')
            if path=='/api/local/ended':
                local_music_finished(); result={'ok':True}
            elif path=='/api/firebot/wrongsong': result=firebot_wrongsong(payload)
            elif path=='/api/firebot/srpause': result=firebot_srpause(payload)
            elif path=='/api/firebot/srplay': result=firebot_srplay(payload)
            elif path=='/api/firebot/sron': result=set_song_requests_enabled(True)
            elif path=='/api/firebot/sroff': result=set_song_requests_enabled(False)
            elif path=='/api/firebot/volume': result=firebot_volume(payload)
            elif path=='/api/firebot/request': result=firebot_request(payload)
            elif path=='/api/firebot/skip': result=firebot_skip(payload)
            elif path=='/api/firebot/songlike': result=firebot_songlike(payload)
            elif path=='/api/theme': result={'ok':True,'theme':set_active_theme(payload.get('theme',''))}
            else: self.send_error(404); return
            data=json.dumps(result).encode(); status=200
        except ValueError as e: data=json.dumps({'ok':False,'error':str(e)}).encode(); status=400
        except Exception as e: data=json.dumps({'ok':False,'error':str(e)}).encode(); status=500
        self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
    def log_message(self,fmt,*args): pass

def start_overlay_server(database):
    OverlayHandler.database=database
    server=ThreadingHTTPServer(('127.0.0.1',OVERLAY_PORT),OverlayHandler)
    threading.Thread(target=server.serve_forever,daemon=True).start(); return server

def db():
    c=sqlite3.connect(DB); c.execute('''CREATE TABLE IF NOT EXISTS requests(
      id INTEGER PRIMARY KEY, song_id TEXT NOT NULL, title TEXT, artist TEXT, requester TEXT,
      source_url TEXT, status TEXT DEFAULT 'queued', created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
    c.execute('''CREATE TABLE IF NOT EXISTS song_likes(
      id INTEGER PRIMARY KEY, song_id TEXT NOT NULL, title TEXT, artist TEXT, requester TEXT,
      playlist_name TEXT NOT NULL, playlist_id TEXT, status TEXT NOT NULL,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(song_id, playlist_name))''')
    c.commit(); return c

def info_obj(payload): return payload.get('info',payload) if isinstance(payload,dict) else {}

def update_request_lifecycle():
    """queued -> playing when Cider reaches a request; playing -> completed when it moves on."""
    code,payload=api('/playback/now-playing')
    if code!=200: return
    i=info_obj(_decode_json_value(payload)); i=i if isinstance(i,dict) else {}
    params=_decode_json_value(i.get('playParams')) or {}; params=params if isinstance(params,dict) else {}
    sid=re.sub(r'\D','',str(params.get('catalogId') or params.get('id') or i.get('songId') or ''))
    if not cider_is_playing() or not sid: return
    conn=sqlite3.connect(DB,timeout=2)
    try:
        conn.execute("UPDATE requests SET status='completed' WHERE status='playing' AND song_id<>?",(sid,))
        if not conn.execute("SELECT 1 FROM requests WHERE status='playing' AND song_id=?",(sid,)).fetchone():
            row=conn.execute("SELECT id FROM requests WHERE status='queued' AND song_id=? ORDER BY id LIMIT 1",(sid,)).fetchone()
            if row: conn.execute("UPDATE requests SET status='playing' WHERE id=? AND status='queued'",(row[0],))
        conn.commit()
    finally: conn.close()
def duration(ms):
    try: s=int(float(ms)/1000)
    except: s=0
    return f'{s//60}:{s%60:02d}'

def flatten_queue(payload):
    if isinstance(payload,list): return payload
    if not isinstance(payload,dict): return []
    for key in ('queue','items','data'):
        value=payload.get(key)
        if isinstance(value,list): return value
        if isinstance(value,dict):
            for sub in ('items','data'):
                if isinstance(value.get(sub),list): return value[sub]
    return []

# STREAMERBEATS_DASHBOARD_ART_SPECTRUM_V1
class ArtworkSpectrum(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent); self.bands=[0.0]*16; self.peaks=[0.0]*16; self.setAttribute(Qt.WA_TransparentForMouseEvents,True); self.setAttribute(Qt.WA_TranslucentBackground,True)
    def set_data(self,bands,peaks):
        self.bands=list(bands or [0.0]*16)[:16]; self.peaks=list(peaks or [0.0]*16)[:16]; self.update()
    def paintEvent(self,event):
        painter=QPainter(self); painter.setRenderHint(QPainter.Antialiasing,False); w=max(1,self.width()); h=max(1,self.height()); n=max(1,len(self.bands)); gap=4; bw=max(3,(w-gap*(n-1))/n); base=h-8; usable=h*.42; segs=7; sh=max(3,usable/segs)
        for i,val in enumerate(self.bands):
            x=i*(bw+gap); lit=max(0,min(segs,int(round(float(val)*segs))))
            for j in range(segs):
                y=base-(j+1)*sh
                color=QColor(239,51,64,220) if j<lit else QColor(15,18,23,80)
                painter.fillRect(int(x),int(y),int(bw),max(2,int(sh-2)),color)
            peak=float(self.peaks[i]) if i<len(self.peaks) else 0.0; py=base-peak*usable
            painter.fillRect(int(x),int(py),int(bw),2,QColor(225,230,238,220))

class App(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('StreamerBeats v0.12'); self.resize(1180,760)
        self.ui_settings=load_ui_settings(); self.conn=db(); self.current={}; self.overlay_server=start_overlay_server(self.conn)
        root=QWidget(); self.root_widget=root; outer=QVBoxLayout(root); self.setCentralWidget(root)
        top=QHBoxLayout(); logo=QLabel('STREAMERBEATS'); logo.setObjectName('logo'); self.status=QLabel('● Checking Cider…'); self.requests_toggle=QCheckBox('Requests Open'); self.requests_toggle.setChecked(bool(request_control_settings().get('requests_enabled',True))); self.requests_toggle.toggled.connect(self.set_requests_from_main); self.compact_button=QPushButton('Compact View'); self.compact_button.clicked.connect(self.toggle_compact_view); top.addWidget(logo); top.addStretch(); top.addWidget(self.status); top.addWidget(self.requests_toggle); top.addWidget(self.compact_button); outer.addLayout(top)
        self.tabs=QTabWidget(); outer.addWidget(self.tabs)
        self.build_dashboard(); self.build_requests(); self.build_overlays(); self.build_local_music(); self.build_settings()
        transport=QFrame(); transport.setObjectName('transportBar'); tb=QHBoxLayout(transport); tb.setContentsMargins(18,8,18,8); tb.setSpacing(10); tb.addStretch(1)
        for label,callback in [('⏮',lambda:self.dashboard_step(-1)),('⏪ 10',lambda:self.dashboard_seek(-10)),('▶/⏸',self.dashboard_toggle),('10 ⏩',lambda:self.dashboard_seek(10)),('⏭',lambda:self.dashboard_step(1))]:
            btn=QPushButton(label); btn.setObjectName('transportButton'); btn.setMinimumWidth(82); btn.clicked.connect(callback); tb.addWidget(btn)
        tb.addStretch(1); self.transport_bar=transport; outer.addWidget(transport)  # # STREAMERBEATS_HIDE_GLOBAL_TRANSPORT_COMPACT_V1
        self.log=QTextEdit(); self.log.setReadOnly(True); self.log.setMaximumHeight(110); outer.addWidget(self.log)
        self.setStyleSheet(STYLE); self.apply_compact_view(bool(self.ui_settings.get('compact_view',False))); self.refresh(); self.timer=QTimer(self); self.timer.timeout.connect(self.refresh); self.timer.start(3000); self.spectrum_timer=QTimer(self); self.spectrum_timer.timeout.connect(self.refresh_art_spectrum); self.spectrum_timer.start(66); self.local_dashboard_timer=QTimer(self); self.local_dashboard_timer.timeout.connect(lambda: self.refresh_dashboard_source() if self.local_music_active() else None); self.local_dashboard_timer.start(100)
        self.nowplaying_monitor_initialized=False; self.last_announced_song_id=None
        self.chat_timer=QTimer(self); self.chat_timer.timeout.connect(self.monitor_now_playing_chat); self.chat_timer.start(2500)
        self.lifecycle_timer=QTimer(self); self.lifecycle_timer.timeout.connect(self.track_request_lifecycle); self.lifecycle_timer.start(2000)

    def call(self,path,method='GET',body=None,quiet=False):
        try: return api(path,method,body)
        except Exception as e:
            if not quiet: QMessageBox.warning(self,'Cider API',str(e))
            self.log.append(str(e)); return None,None

    # STREAMERBEATS_BROADCAST_CONSOLE_V1
    def local_music_active(self):
        with LOCAL_MUSIC_LOCK:
            return bool(LOCAL_MUSIC.get('track_index',-1)>=0 and (LOCAL_MUSIC.get('playing') or LOCAL_MUSIC.get('paused')))

    def dashboard_step(self,delta):
        if self.local_music_active():
            try: local_music_step(delta); self.refresh_local_music_ui(); self.refresh_dashboard_source()
            except Exception as e: QMessageBox.warning(self,'Local Music',str(e))
        else:
            self.call('/playback/previous' if delta<0 else '/playback/next','POST',{})

    def dashboard_toggle(self):
        if self.local_music_active():
            try: local_music_toggle(); self.refresh_local_music_ui(); self.refresh_dashboard_source()
            except Exception as e: QMessageBox.warning(self,'Local Music',str(e))
        else: self.call('/playback/playpause','POST',{})

    def dashboard_seek(self,seconds):
        if self.local_music_active():
            with LOCAL_SEEK_CONTROL_LOCK:
                LOCAL_SEEK_CONTROL['delta']=float(seconds); LOCAL_SEEK_CONTROL['revision']+=1
            with LOCAL_MUSIC_LOCK:
                pos=float(LOCAL_MUSIC.get('dashboard_position',0.0) or 0.0)
                started=float(LOCAL_MUSIC.get('dashboard_started_at',0.0) or 0.0)
                if LOCAL_MUSIC.get('playing') and started>0:
                    pos+=max(0.0,time.monotonic()-started)
                total=float(LOCAL_MUSIC.get('dashboard_duration',0.0) or 0.0)
                pos=max(0.0,pos+float(seconds))
                if total>0:
                    pos=min(pos,total)
                LOCAL_MUSIC['dashboard_position']=pos
                LOCAL_MUSIC['dashboard_started_at']=time.monotonic() if LOCAL_MUSIC.get('playing') else 0.0
        else: self.seek_relative(seconds)

    def refresh_dashboard_source(self):
        if not self.local_music_active(): return False
        snap=local_music_snapshot(); track=snap.get('track') or {}
        self.song.setText(str(track.get('title') or track.get('file') or 'Local Music'))
        self.artist.setText(str(track.get('artist') or ''))
        self.album.setText(str(track.get('album') or ''))
        self.requested_by.setText('LOCAL MUSIC')
        with LOCAL_MUSIC_LOCK:
            pos=float(LOCAL_MUSIC.get('dashboard_position',0.0) or 0.0)
            started=float(LOCAL_MUSIC.get('dashboard_started_at',0.0) or 0.0)
            total=float(LOCAL_MUSIC.get('dashboard_duration',0.0) or 0.0)
            if LOCAL_MUSIC.get('playing') and started>0:
                pos+=max(0.0,time.monotonic()-started)
            if total>0:
                pos=min(pos,total)

        value=int((pos/total)*1000) if total>0 else 0
        label=f'{duration(pos*1000)} / {duration(total*1000)}' if total>0 else 'Loading...'
        self.progress.setValue(value)
        self.progress.setFormat(label)
        if hasattr(self,'compact_progress'):
            self.compact_progress.setValue(value)
            self.compact_progress.setFormat(label)
        art=str(track.get('artwork') or '')
        if art:
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{OVERLAY_PORT}'+art,timeout=2) as response: data=response.read()
                pix=QPixmap(); pix.loadFromData(data)
                if not pix.isNull(): self.art.setPixmap(pix.scaled(self.art.size(),Qt.KeepAspectRatioByExpanding,Qt.SmoothTransformation))
            except Exception: pass
        return True

    def build_dashboard(self):
        page=QWidget(); page.setObjectName('broadcastPage'); outer=QVBoxLayout(page); outer.setContentsMargins(18,16,18,16); outer.setSpacing(12)
        split=QSplitter(Qt.Horizontal); split.setObjectName('broadcastSplit'); outer.addWidget(split,1)

        # Left: large, broadcast-style Now Playing presentation.
        now=QFrame(); now.setObjectName('nowPanel'); nv=QVBoxLayout(now); nv.setContentsMargins(24,20,24,20); nv.setSpacing(8)
        eyebrow=QLabel('NOW PLAYING'); eyebrow.setObjectName('eyebrow'); nv.addWidget(eyebrow,0,Qt.AlignHCenter)
        art_wrap=QWidget(); art_wrap.setFixedSize(360,360); self.art=QLabel('♫',art_wrap); self.art.setObjectName('heroArt'); self.art.setAlignment(Qt.AlignCenter); self.art.setGeometry(0,0,360,360); self.art_spectrum=ArtworkSpectrum(art_wrap); self.art_spectrum.setGeometry(12,180,336,168); self.art_spectrum.raise_(); nv.addWidget(art_wrap,0,Qt.AlignHCenter)
        self.song=QLabel('Nothing playing'); self.song.setObjectName('heroSong'); self.song.setAlignment(Qt.AlignCenter); self.song.setWordWrap(True); nv.addWidget(self.song)
        self.artist=QLabel(''); self.artist.setObjectName('heroArtist'); self.artist.setAlignment(Qt.AlignCenter); nv.addWidget(self.artist)
        self.album=QLabel(''); self.album.setObjectName('heroAlbum'); self.album.setAlignment(Qt.AlignCenter); nv.addWidget(self.album)
        self.requested_by=QLabel(''); self.requested_by.setObjectName('heroRequester'); self.requested_by.setAlignment(Qt.AlignCenter); nv.addWidget(self.requested_by)
        self.heart_like=QPushButton('♡'); self.heart_like.setObjectName('heartLike'); self.heart_like.setToolTip('Silently add the current song to the Songlike playlist'); self.heart_like.setCheckable(True); self.heart_like.setFixedSize(58,48); self.heart_like.clicked.connect(self.silent_like_current_song); nv.addWidget(self.heart_like,0,Qt.AlignHCenter)
        self.heart_song_key=''
        self.progress=QProgressBar(); self.progress.setRange(0,1000); self.progress.setObjectName('heroProgress'); nv.addWidget(self.progress)
        master_row=QHBoxLayout(); master_row.addWidget(QLabel('🔊')); self.master_volume=QSlider(Qt.Horizontal); self.master_volume.setRange(0,100); self.master_volume.setValue(int(float(LOCAL_MUSIC.get('volume',1.0))*100)); self.master_volume_value=QLabel(str(self.master_volume.value())+'%'); self.master_volume_value.setFixedWidth(42); self.master_volume.valueChanged.connect(self.set_master_volume); master_row.addWidget(self.master_volume,1); master_row.addWidget(self.master_volume_value); nv.addLayout(master_row)
        nv.addStretch(1)

        # Right: clean radio-style Up Next list.
        q=QFrame(); q.setObjectName('queuePanel'); qv=QVBoxLayout(q); qv.setContentsMargins(20,18,20,18); qv.setSpacing(8)
        queue_title=QLabel('CIDER UP NEXT'); queue_title.setObjectName('panelTitle'); qv.addWidget(queue_title)
        queue_note=QLabel('Upcoming playback queue'); queue_note.setObjectName('panelNote'); qv.addWidget(queue_note)
        self.cider_queue=QListWidget(); self.cider_queue.setObjectName('broadcastQueue'); self.cider_queue.setSpacing(2); qv.addWidget(self.cider_queue,1)
        qb=QHBoxLayout(); rem=QPushButton('Remove Selected'); rem.clicked.connect(self.remove_cider); clear=QPushButton('Clear Up Next'); clear.clicked.connect(self.clear_cider); qb.addWidget(rem); qb.addWidget(clear); qv.addLayout(qb)
        split.addWidget(now); split.addWidget(q); split.setSizes([650,530]); self.tabs.addTab(page,'Dashboard')
    def build_requests(self):
        w=QWidget(); v=QVBoxLayout(w); form=QGroupBox('Add Apple Music request'); f=QFormLayout(form)
        self.url=QLineEdit(); self.url.setPlaceholderText('Paste an Apple Music song URL or song ID')
        self.requester=QLineEdit(); self.requester.setPlaceholderText('Viewer name, e.g. @viewer')
        self.title=QLineEdit(); self.title.setPlaceholderText('Optional display title'); self.req_artist=QLineEdit(); self.req_artist.setPlaceholderText('Optional artist')
        f.addRow('Song URL or ID',self.url); f.addRow('Requested by',self.requester); f.addRow('Title',self.title); f.addRow('Artist',self.req_artist)
        row=QHBoxLayout(); later=QPushButton('Add to Play Later'); later.clicked.connect(lambda:self.add_request(False)); nxt=QPushButton('Add to Play Next'); nxt.clicked.connect(lambda:self.add_request(True)); row.addWidget(later); row.addWidget(nxt); f.addRow(row); v.addWidget(form)
        v.addWidget(QLabel('STREAMERBEATS QUEUE')); self.local=QListWidget(); self.local.setSelectionMode(QAbstractItemView.SingleSelection); v.addWidget(self.local)
        row2=QHBoxLayout(); delete=QPushButton('Remove selected'); delete.clicked.connect(self.delete_local); retry=QPushButton('Send selected to Cider'); retry.clicked.connect(self.retry_local); clear_all=QPushButton('Clear All'); clear_all.clicked.connect(self.clear_local); row2.addWidget(delete); row2.addWidget(retry); row2.addWidget(clear_all); v.addLayout(row2); self.tabs.addTab(w,'Requests')

    def apply_overlay_theme(self,theme):
        try:
            set_active_theme(theme)
            self.active_theme=theme
            for key,button in self.theme_buttons.items():
                active=(key==theme); button.setText('ACTIVE IN OBS' if active else 'Use This Theme'); button.setEnabled(not active)
                button.setProperty('activeTheme',active); button.style().unpolish(button); button.style().polish(button)
            self.overlay_status.setText(f'Active theme: {theme.title()}  •  OBS URL stays http://127.0.0.1:{OVERLAY_PORT}/overlay')
        except Exception as e:
            QMessageBox.warning(self,'Overlay Theme',str(e))

    def build_overlays(self):
        self.active_theme=get_active_theme()
        self.theme_buttons={}
        self.overlay_previews=[]

        page=QWidget()
        outer=QVBoxLayout(page)
        outer.setContentsMargins(18,18,18,18)
        outer.setSpacing(10)

        title=QLabel('LIVE OBS THEME SWITCHER')
        title.setObjectName('galleryTitle')
        outer.addWidget(title)

        note=QLabel('Keep one permanent URL in OBS. Click Use This Theme and the existing Browser Source changes automatically.')
        note.setObjectName('galleryNote')
        note.setWordWrap(True)
        outer.addWidget(note)

        permanent=QFrame()
        permanent.setObjectName('permanentUrl')
        pb=QHBoxLayout(permanent)
        pb.setContentsMargins(12,10,12,10)
        url=f'http://127.0.0.1:{OVERLAY_PORT}/overlay'
        permanent_label=QLabel(f'Permanent OBS URL:  {url}')
        permanent_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        pb.addWidget(permanent_label,1)
        copy_main=QPushButton('Copy Permanent URL')
        copy_main.clicked.connect(lambda: QApplication.clipboard().setText(url))
        pb.addWidget(copy_main)
        outer.addWidget(permanent)

        self.overlay_status=QLabel()
        self.overlay_status.setObjectName('activeThemeLabel')
        outer.addWidget(self.overlay_status)

        import_row=QHBoxLayout()
        import_overlay=QPushButton('Import .sboverlay')
        import_overlay.clicked.connect(self.import_sboverlay)
        refresh_overlays=QPushButton('Refresh Overlays')
        refresh_overlays.clicked.connect(self.refresh_overlays_tab)
        open_folder=QPushButton('Open Overlay Folder')
        open_folder.clicked.connect(lambda: subprocess.Popen(['xdg-open',str(OVERLAY_PACK_DIR)]))
        import_row.addWidget(import_overlay)
        import_row.addWidget(refresh_overlays)
        import_row.addWidget(open_folder)
        import_row.addStretch()
        outer.addLayout(import_row)

        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content=QWidget()
        grid=QGridLayout(content)
        grid.setContentsMargins(0,8,0,8)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)

        manifests=sorted(installed_overlay_manifests().items())
        if not manifests:
            empty=QLabel('No StreamerBeats overlays are installed.\nUse Import .sboverlay to add an overlay.')
            empty.setAlignment(Qt.AlignCenter)
            empty.setWordWrap(True)
            empty.setMinimumHeight(180)
            grid.addWidget(empty,0,0,1,2)

        for index,(key,manifest) in enumerate(manifests):
            card=QFrame()
            card.setObjectName('overlayCard')
            card.setMinimumHeight(300)
            box=QVBoxLayout(card)
            box.setContentsMargins(16,14,16,14)
            box.setSpacing(8)

            heading=QLabel(str(manifest.get('name') or key))
            heading.setObjectName('overlayCardTitle')
            box.addWidget(heading)
            description=QLabel(str(manifest.get('description') or 'Imported .sboverlay theme'))
            description.setObjectName('overlayCardDescription')
            description.setWordWrap(True)
            box.addWidget(description)

            native_w=max(1,int(manifest.get('width',520) or 520))
            native_h=max(1,int(manifest.get('height',150) or 150))
            preview_h=max(110,min(220,round(460*native_h/native_w)))
            live_url=f'http://127.0.0.1:{OVERLAY_PORT}/overlay/{key}/'

            preview_frame=QFrame()
            preview_frame.setObjectName('overlayThumbnail')
            preview_frame.setFixedHeight(preview_h)
            preview_frame.setStyleSheet('background:#11151c;border:1px solid #ef3340;border-radius:10px;')
            preview_layout=QVBoxLayout(preview_frame)
            preview_layout.setContentsMargins(1,1,1,1)
            preview_layout.setSpacing(0)

            preview=QWebEngineView(preview_frame)
            preview.setContextMenuPolicy(Qt.NoContextMenu)
            preview.page().setBackgroundColor(QColor(0,0,0,0))
            preview.page().setAudioMuted(True)
            preview.setUrl(QUrl(live_url))
            preview_layout.addWidget(preview)
            box.addWidget(preview_frame)
            self.overlay_previews.append(preview)

            meta=QLabel(f'Live preview • Recommended OBS size: {native_w} x {native_h}')
            meta.setObjectName('overlayMeta')
            box.addWidget(meta)

            row=QHBoxLayout()
            reload_preview=QPushButton('Reload')
            reload_preview.clicked.connect(lambda _,view=preview: view.reload())
            row.addWidget(reload_preview)
            use=QPushButton()
            use.clicked.connect(lambda _,k=key: self.apply_overlay_theme(k))
            row.addWidget(use)
            self.theme_buttons[key]=use
            box.addLayout(row)
            grid.addWidget(card,index//2,index%2)

        grid.setColumnStretch(0,1)
        grid.setColumnStretch(1,1)
        scroll.setWidget(content)
        outer.addWidget(scroll,1)
        self.tabs.addTab(page,'Overlays')
        self.apply_overlay_theme(self.active_theme)

        def reload_previews():
            for view in self.overlay_previews:
                view.reload()
        QTimer.singleShot(1500,reload_previews)
    def save_overlay_art_settings(self):
        try:
            size=max(48,min(180,int(float(self.overlay_art_size.text().strip() or 110))))
            st=load_ui_settings(); st['overlay_art_enabled']=self.overlay_art_enabled.isChecked(); st['overlay_art_size']=size; st['overlay_art_missing']=self.overlay_art_missing.currentText(); save_ui_settings(st)
            QMessageBox.information(self,'Artwork Controls','Artwork settings saved. The OBS overlay will use them on its next refresh.')
        except Exception as e: QMessageBox.warning(self,'Artwork Controls',str(e))

    def save_overlay_display_settings(self):
        try:
            queue_map={'Off':0,'1 item':1,'3 items':3,'5 items':5}; size=max(12,min(48,int(float(self.overlay_title_size.text().strip() or 25)))); accent=self.overlay_accent.text().strip()
            if not re.fullmatch(r'#[0-9A-Fa-f]{6}',accent): raise ValueError('Accent color must use a hex value such as #ef3340.')
            st=load_ui_settings(); st['overlay_source_badge']=self.overlay_source_badge.isChecked(); st['overlay_up_next']=queue_map[self.overlay_up_next.currentText()]; st['overlay_title_size']=size; st['overlay_accent']=accent; st['overlay_animation']=self.overlay_animation.currentText(); save_ui_settings(st)
            QMessageBox.information(self,'Overlay Settings','Display settings saved. The permanent OBS overlay will update automatically.')
        except Exception as e: QMessageBox.warning(self,'Overlay Settings',str(e))

    def silent_like_current_song(self):
        if not hasattr(self,'heart_like'): return
        if not self.heart_like.isChecked():
            # A playlist add is intentionally one-way here. Unchecking does not remove from Apple Music.
            self.heart_like.blockSignals(True); self.heart_like.setChecked(True); self.heart_like.setText('♥'); self.heart_like.blockSignals(False); return
        self.heart_like.setEnabled(False)
        try:
            result=firebot_songlike({'username':'StreamerBeats'})
            action=str(result.get('action') or '') if isinstance(result,dict) else ''
            if action in ('added','duplicate') or (isinstance(result,dict) and result.get('ok')):
                self.heart_like.setText('♥'); self.heart_like.setChecked(True); self.heart_like.setToolTip(str(result.get('message') or 'Saved to playlist'))
                if hasattr(self,'log'): self.log.append('Silent like: '+str(result.get('message') or 'Song saved.'))
            else: raise RuntimeError(str(result))
        except Exception as e:
            self.heart_like.blockSignals(True); self.heart_like.setChecked(False); self.heart_like.setText('♡'); self.heart_like.blockSignals(False); QMessageBox.warning(self,'Silent Song Like',str(e))
        finally: self.heart_like.setEnabled(True)

    # STREAMERBEATS_OVERLAY_REFRESH_V2
    def refresh_overlays_tab(self):
        try:
            old_index=-1
            for i in range(self.tabs.count()):
                if self.tabs.tabText(i)=='Overlays': old_index=i; break
            if old_index<0: raise RuntimeError('Overlays tab was not found.')
            old_widget=self.tabs.widget(old_index); self.tabs.removeTab(old_index)
            self.build_overlays()
            new_index=self.tabs.count()-1
            if new_index!=old_index:
                widget=self.tabs.widget(new_index); label=self.tabs.tabText(new_index); self.tabs.removeTab(new_index); self.tabs.insertTab(old_index,widget,label)
            self.tabs.setCurrentIndex(old_index); old_widget.deleteLater()
            if hasattr(self,'log'): self.log.append('Overlay gallery refreshed.')
        except Exception as e: QMessageBox.warning(self,'Refresh Overlays',str(e))
    def import_sboverlay(self):
        filename,_=QFileDialog.getOpenFileName(self,'Import StreamerBeats Overlay',str(Path.home()/'Downloads'),'StreamerBeats Overlay (*.sboverlay *.jrzoverlay)')
        if not filename: return
        try:
            result=install_sboverlay(filename); self.refresh_overlays_tab(); QMessageBox.information(self,'Overlay Installed',f"Installed {result['name']}. The overlay gallery has been refreshed.")
        except Exception as e: QMessageBox.warning(self,'Overlay Import Failed',str(e))
    # STREAMERBEATS_CHAT_TO_GUI_VOLUME_SYNC_V1
    def sync_master_volume_ui(self):
        with LOCAL_MUSIC_LOCK:
            value=max(0,min(100,int(round(float(LOCAL_MUSIC.get('volume',1.0))*100))))
        for slider_name in ('master_volume','compact_volume','local_volume'):
            slider=getattr(self,slider_name,None)
            if slider is not None and slider.value()!=value:
                prior=slider.blockSignals(True); slider.setValue(value); slider.blockSignals(prior)
        for label_name in ('master_volume_value','compact_volume_value','local_volume_value'):
            label=getattr(self,label_name,None)
            if label is not None: label.setText(f'{value}%')

    def set_master_volume(self,value):
        value=max(0,min(100,int(value)))
        if hasattr(self,'master_volume_value'): self.master_volume_value.setText(f'{value}%')
        if hasattr(self,'master_volume') and self.master_volume.value()!=value:
            prior=self.master_volume.blockSignals(True); self.master_volume.setValue(value); self.master_volume.blockSignals(prior)
        if hasattr(self,'compact_volume') and self.compact_volume.value()!=value:
            prior=self.compact_volume.blockSignals(True); self.compact_volume.setValue(value); self.compact_volume.blockSignals(prior)
        if hasattr(self,'compact_volume_value'): self.compact_volume_value.setText(f'{value}%')
        if hasattr(self,'local_volume') and self.local_volume.value()!=value:
            prior=self.local_volume.blockSignals(True); self.local_volume.setValue(value); self.local_volume.blockSignals(prior)
        try: streamerbeats_master_volume_set(value)
        except Exception as e:
            if hasattr(self,'log'): self.log.append('Master volume: '+str(e))

    def build_local_music(self):
        page=QWidget(); outer=QVBoxLayout(page)
        try: LOCAL_MUSIC['folder']=str(load_ui_settings().get('local_music_folder') or '')
        except Exception: pass
        folder_row=QHBoxLayout(); self.local_music_folder=QLineEdit(LOCAL_MUSIC.get('folder','')); self.local_music_folder.setPlaceholderText('~/Music'); choose=QPushButton('Choose Folder'); choose.clicked.connect(self.choose_local_music_folder); rescan=QPushButton('Rescan'); rescan.clicked.connect(self.scan_local_music); clear_folder=QPushButton('Clear'); clear_folder.setToolTip('Clear the selected music folder and remove its tracks from the local library.'); clear_folder.clicked.connect(self.clear_local_music_folder); folder_row.addWidget(QLabel('Music Folder')); folder_row.addWidget(self.local_music_folder,1); folder_row.addWidget(choose); folder_row.addWidget(rescan); folder_row.addWidget(clear_folder); outer.addLayout(folder_row)
        split=QSplitter(); outer.addWidget(split,1)
        library=QWidget(); lv=QVBoxLayout(library); lv.addWidget(QLabel('MUSIC LIBRARY')); self.local_music_list=QListWidget(); self.local_music_list.itemDoubleClicked.connect(lambda _:self.play_selected_local_music()); lv.addWidget(self.local_music_list); actions=QHBoxLayout(); play=QPushButton('Start Selected Local Music'); play.clicked.connect(self.play_selected_local_music); stop=QPushButton('Stop Local Music / Resume Cider'); stop.clicked.connect(self.stop_local_music); actions.addWidget(play); actions.addWidget(stop); lv.addLayout(actions); split.addWidget(library)
        player=QWidget(); pv=QVBoxLayout(player); pv.addWidget(QLabel('LOCAL PLAYER')); self.local_now=QLabel('Nothing playing'); self.local_now.setObjectName('song'); self.local_now.setWordWrap(True); pv.addWidget(self.local_now)
        self.pause_cider_check=QCheckBox('Pause Cider when local music starts'); self.pause_cider_check.setChecked(True); self.pause_cider_check.toggled.connect(lambda v:LOCAL_MUSIC.update(pause_cider=bool(v))); pv.addWidget(self.pause_cider_check)
        self.resume_cider_check=QCheckBox('Resume Cider when local music ends'); self.resume_cider_check.setChecked(True); self.resume_cider_check.toggled.connect(lambda v:LOCAL_MUSIC.update(resume_cider=bool(v))); pv.addWidget(self.resume_cider_check)
        note=QLabel(f'Audio plays through the StreamerBeats OBS Browser Source: http://127.0.0.1:{OVERLAY_PORT}/overlay'); note.setWordWrap(True); note.setTextInteractionFlags(Qt.TextSelectableByMouse); pv.addWidget(note); pv.addStretch(); split.addWidget(player); split.setSizes([700,380]); self.tabs.addTab(page,'Local Music')
        self.local_music_timer=QTimer(self); self.local_music_timer.timeout.connect(self.refresh_local_music_ui); self.local_music_timer.start(500)
        if self.local_music_folder.text().strip(): self.scan_local_music()
    def choose_local_music_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Choose Local Music Folder',self.local_music_folder.text() or str(Path.home()/'Music'))
        if folder: self.local_music_folder.setText(folder); self.scan_local_music()
    def clear_local_music_folder(self):
        if QMessageBox.question(self,'Clear Music Folder','Clear the selected music folder and remove all tracks from the local library?')!=QMessageBox.Yes:
            return
        try:
            local_music_stop(True)
            with LOCAL_MUSIC_LOCK:
                LOCAL_MUSIC['folder']=''
                LOCAL_MUSIC['tracks']=[]
                LOCAL_MUSIC['index']=-1
                LOCAL_MUSIC['revision']+=1
            settings=load_ui_settings()
            settings['local_music_folder']=''
            save_ui_settings(settings)
            self.local_music_folder.clear()
            self.local_music_list.clear()
            self.refresh_local_music_ui()
            if hasattr(self,'log'): self.log.append('Local Music: folder and library cleared.')
        except Exception as e:
            QMessageBox.warning(self,'Local Music',str(e))

    def scan_local_music(self):
        try:
            tracks=local_music_scan(self.local_music_folder.text().strip());
            try:
                settings=load_ui_settings(); settings['local_music_folder']=LOCAL_MUSIC['folder']; save_ui_settings(settings)
            except Exception: pass
            self.local_music_list.clear()
            for idx,path in enumerate(tracks):
                item=QListWidgetItem(Path(path).stem); item.setData(Qt.UserRole,idx); item.setToolTip(path); self.local_music_list.addItem(item)
            if hasattr(self,'log'): self.log.append(f'Local Music: found {len(tracks)} audio files.')
        except Exception as e: QMessageBox.warning(self,'Local Music',str(e))
    def play_selected_local_music(self):
        item=self.local_music_list.currentItem()
        if not item: return QMessageBox.information(self,'Local Music','Select a song first.')
        try: local_music_play(int(item.data(Qt.UserRole))); self.refresh_local_music_ui()
        except Exception as e: QMessageBox.warning(self,'Local Music',str(e))
    def toggle_local_music(self):
        if local_music_toggle() is None: self.play_selected_local_music()
    def step_local_music(self,delta):
        try: local_music_step(delta); self.refresh_local_music_ui()
        except Exception as e: QMessageBox.warning(self,'Local Music',str(e))
    def stop_local_music(self):
        local_music_stop(True); self.refresh_local_music_ui()
    def set_local_music_volume(self,value):
        with LOCAL_MUSIC_LOCK: LOCAL_MUSIC['volume']=max(0,min(1,float(value)/100)); LOCAL_MUSIC['revision']+=1
    def refresh_local_music_ui(self):
        self.sync_master_volume_ui()
        snap=local_music_snapshot(); track=snap.get('track'); self.local_now.setText((track.get('title') if track else 'Nothing playing') + ('  •  Paused' if snap.get('paused') else ''))
    def save_cider_token_from_ui(self):
        try:
            save_cider_token(self.cider_token_input.text())
            self.cider_token_input.clear()
            self.cider_token_status.setText('✓ Token stored securely')
            QMessageBox.information(self,'Cider Token','StreamerBeats Cider token saved securely.')
        except Exception as e:
            QMessageBox.warning(self,'Cider Token',str(e))

    def clear_cider_token_from_ui(self):
        if QMessageBox.question(self,'Clear Cider Token','Remove the stored StreamerBeats Cider API token?')!=QMessageBox.Yes:
            return
        try:
            clear_cider_token()
            self.cider_token_input.clear()
            self.cider_token_status.setText('No token stored')
        except Exception as e:
            QMessageBox.warning(self,'Cider Token',str(e))

    def toggle_cider_token_visibility(self,shown):
        self.cider_token_input.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)
        self.cider_token_show.setText('Hide' if shown else 'Show')

    def save_firebot_settings(self):
        try:
            value=self.firebot_api_input.text().strip().rstrip('/')
            if not value.startswith(('http://','https://')):
                raise ValueError('Firebot API address must start with http:// or https://')
            settings=load_ui_settings()
            settings['firebot_api_url']=value
            save_ui_settings(settings)
            self.ui_settings=settings
            self.firebot_status.setText('Saved. Test the connection to verify Firebot.')
            QMessageBox.information(self,'Firebot Connection','Firebot API address saved.')
        except Exception as e:
            QMessageBox.warning(self,'Firebot Connection',str(e))

    def test_firebot_connection(self):
        try:
            value=self.firebot_api_input.text().strip().rstrip('/')
            code,payload=test_firebot_connection_url(value)
            connections=payload.get('connections',{}) if isinstance(payload,dict) else {}
            chat=connections.get('chat') if isinstance(connections,dict) else None
            detail=' • Twitch chat connected' if chat is True else (' • Twitch chat disconnected' if chat is False else '')
            self.firebot_status.setText(f'✓ Firebot connected{detail}')
            QMessageBox.information(self,'Firebot Connection',f'Firebot API connection looks good.{detail}')
        except Exception as e:
            self.firebot_status.setText('✗ Firebot unavailable')
            QMessageBox.warning(self,'Firebot Connection',str(e))

    def build_settings(self):
        page=QWidget(); page_layout=QVBoxLayout(page); page_layout.setContentsMargins(12,12,12,12); page_layout.setSpacing(14)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame); page_layout.addWidget(scroll)
        content=QWidget(); v=QVBoxLayout(content); v.setContentsMargins(8,8,8,18); v.setSpacing(16); v.setAlignment(Qt.AlignTop); scroll.setWidget(content)

        connection_box=QGroupBox('Cider Connection'); connection_box.setMinimumWidth(720); connection_box.setMaximumWidth(820); cv=QVBoxLayout(connection_box); cv.setContentsMargins(18,24,18,16); cv.setSpacing(10)
        token_label=QLabel('Cider API token is stored securely in the system Secret Service.\nKey: application=streamerbeats, credential=cider-api\nCider API: localhost:10767'); token_label.setWordWrap(True); cv.addWidget(token_label)
        token_row=QHBoxLayout(); self.cider_token_input=QLineEdit(); self.cider_token_input.setPlaceholderText('Paste Cider API token'); self.cider_token_input.setEchoMode(QLineEdit.Password); token_row.addWidget(self.cider_token_input,1)
        self.cider_token_show=QPushButton('Show'); self.cider_token_show.setCheckable(True); self.cider_token_show.toggled.connect(self.toggle_cider_token_visibility); token_row.addWidget(self.cider_token_show); cv.addLayout(token_row)
        self.cider_token_status=QLabel('✓ Token stored securely' if token() else 'No token stored'); cv.addWidget(self.cider_token_status)
        token_buttons=QHBoxLayout(); save_token=QPushButton('Save Token'); save_token.clicked.connect(self.save_cider_token_from_ui); clear_token=QPushButton('Clear Token'); clear_token.clicked.connect(self.clear_cider_token_from_ui); test=QPushButton('Test Cider Connection'); test.clicked.connect(self.test); token_buttons.addWidget(save_token); token_buttons.addWidget(clear_token); token_buttons.addWidget(test); cv.addLayout(token_buttons); v.addWidget(connection_box,0,Qt.AlignHCenter)

        request_box=QGroupBox('Request Controls'); request_box.setMinimumWidth(720); request_box.setMaximumWidth(820); rv=QVBoxLayout(request_box); rv.setContentsMargins(18,26,18,18); rv.setSpacing(12); rc=request_control_settings()
        self.requests_enabled=QCheckBox('Accept viewer song requests'); self.requests_enabled.setChecked(bool(rc['requests_enabled'])); rv.addWidget(self.requests_enabled)
        self.prevent_request_duplicates=QCheckBox('Prevent duplicate queued songs'); self.prevent_request_duplicates.setChecked(bool(rc['prevent_duplicates'])); rv.addWidget(self.prevent_request_duplicates)
        limits_title=QLabel('LIMITS'); limits_title.setStyleSheet('color:#ef3340;font-weight:900;letter-spacing:1px;margin-top:4px;'); rv.addWidget(limits_title)
        limits=QGridLayout(); limits.setHorizontalSpacing(16); limits.setVerticalSpacing(10); limits.setColumnStretch(1,1)
        self.max_duration=QLineEdit(str(rc['max_duration_minutes'])); self.max_duration.setFixedWidth(140)
        self.request_cooldown=QLineEdit(str(rc['viewer_cooldown_seconds'])); self.request_cooldown.setFixedWidth(140)
        self.max_user_requests=QLineEdit(str(rc['max_requests_per_viewer'])); self.max_user_requests.setFixedWidth(140)
        self.max_queue_length=QLineEdit(str(rc['max_queue_length'])); self.max_queue_length.setFixedWidth(140)
        rows=[('Max song duration (minutes)',self.max_duration),('Viewer cooldown (seconds)',self.request_cooldown),('Max queued per viewer',self.max_user_requests),('Maximum request queue',self.max_queue_length)]
        for row,(label,field) in enumerate(rows): limits.addWidget(QLabel(label),row,0,Qt.AlignRight); limits.addWidget(field,row,1,Qt.AlignLeft)
        rv.addLayout(limits)
        note=QLabel('0 = Unlimited for song duration, per-viewer requests, and maximum queue.  0 = No cooldown.'); note.setWordWrap(True); note.setStyleSheet('color:#9ba3b1;'); rv.addWidget(note)
        filters_title=QLabel('FILTERS'); filters_title.setStyleSheet('color:#ef3340;font-weight:900;letter-spacing:1px;margin-top:4px;'); rv.addWidget(filters_title)
        filters=QFormLayout(); filters.setLabelAlignment(Qt.AlignRight); filters.setHorizontalSpacing(16); filters.setVerticalSpacing(10)
        self.blocked_artists=QLineEdit(', '.join(rc.get('blocked_artists') or [])); self.blocked_artists.setPlaceholderText('Artist One, Artist Two')
        self.blocked_songs=QLineEdit(', '.join(rc.get('blocked_songs') or [])); self.blocked_songs.setPlaceholderText('Song One, Song Two')
        filters.addRow('Blocked artists',self.blocked_artists); filters.addRow('Blocked songs',self.blocked_songs); rv.addLayout(filters)
        save_requests=QPushButton('Save Request Controls'); save_requests.clicked.connect(self.save_request_controls); save_requests.setMinimumHeight(40); save_requests.setMaximumWidth(280); rv.addWidget(save_requests,0,Qt.AlignRight); v.addWidget(request_box,0,Qt.AlignHCenter)

        twitch_box=QGroupBox('Twitch Chat'); twitch_box.setMinimumWidth(720); twitch_box.setMaximumWidth(820); tv=QVBoxLayout(twitch_box); tv.setContentsMargins(18,26,18,16)
        self.announce_checkbox=QCheckBox('Announce song changes in Twitch chat'); self.announce_checkbox.setChecked(bool(self.ui_settings.get('announce_now_playing',True))); self.announce_checkbox.toggled.connect(self.set_announce_now_playing); tv.addWidget(self.announce_checkbox); v.addWidget(twitch_box,0,Qt.AlignHCenter)

        playlist_box=QGroupBox('Songlike Playlist'); playlist_box.setMinimumWidth(720); playlist_box.setMaximumWidth(820); pv=QVBoxLayout(playlist_box); pv.setContentsMargins(18,26,18,18); pv.setSpacing(10)
        pf=QFormLayout(); pf.setLabelAlignment(Qt.AlignRight); pf.setHorizontalSpacing(16); pf.setVerticalSpacing(10)
        self.playlist_name_input=QLineEdit(str(self.ui_settings.get('songlike_playlist_name',''))); self.playlist_id_input=QLineEdit(str(self.ui_settings.get('songlike_playlist_id',''))); self.playlist_id_input.setPlaceholderText('p.xxxxxxxxxxxxx'); pf.addRow('Playlist Name',self.playlist_name_input); pf.addRow('Playlist ID / Key',self.playlist_id_input); pv.addLayout(pf)
        prow=QHBoxLayout(); testp=QPushButton('Test Playlist'); testp.clicked.connect(self.test_songlike_playlist); savep=QPushButton('Save Playlist'); savep.clicked.connect(self.save_songlike_playlist); prow.addWidget(testp); prow.addWidget(savep); pv.addLayout(prow)
        warning=QLabel('Tip: use a standard Apple Music playlist. Collaborative playlists may reject automated adds.'); warning.setWordWrap(True); warning.setStyleSheet('color:#9ba3b1;'); pv.addWidget(warning); v.addWidget(playlist_box,0,Qt.AlignHCenter)

        overlay_settings_box=QGroupBox('Overlay Settings'); overlay_settings_box.setMinimumWidth(720); overlay_settings_box.setMaximumWidth(820); osv=QVBoxLayout(overlay_settings_box); osv.setContentsMargins(18,26,18,18); osv.setSpacing(12)
        art_title=QLabel('ARTWORK'); art_title.setStyleSheet('color:#ef3340;font-weight:900;letter-spacing:1px;'); osv.addWidget(art_title)
        art_cfg=overlay_art_settings(); art_form=QFormLayout(); art_form.setLabelAlignment(Qt.AlignRight); art_form.setHorizontalSpacing(16); art_form.setVerticalSpacing(10)
        self.overlay_art_enabled=QCheckBox('Show artwork when available'); self.overlay_art_enabled.setChecked(bool(art_cfg.get('overlay_art_enabled',True))); art_form.addRow('',self.overlay_art_enabled)
        self.overlay_art_size=QLineEdit(str(art_cfg.get('overlay_art_size',110))); self.overlay_art_size.setFixedWidth(110); art_form.addRow('Artwork size (px)',self.overlay_art_size)
        self.overlay_art_missing=QComboBox(); self.overlay_art_missing.addItems(['Transparent','Black']); self.overlay_art_missing.setCurrentText(str(art_cfg.get('overlay_art_missing','Transparent'))); self.overlay_art_missing.setFixedWidth(150); art_form.addRow('Missing artwork',self.overlay_art_missing)
        osv.addLayout(art_form); save_art=QPushButton('Save Artwork Settings'); save_art.setMaximumWidth(260); save_art.clicked.connect(self.save_overlay_art_settings); osv.addWidget(save_art,0,Qt.AlignRight)
        extra=overlay_extra_settings(); general_title=QLabel('DISPLAY'); general_title.setStyleSheet('color:#ef3340;font-weight:900;letter-spacing:1px;margin-top:8px;'); osv.addWidget(general_title)
        display_form=QFormLayout(); display_form.setLabelAlignment(Qt.AlignRight); display_form.setHorizontalSpacing(16); display_form.setVerticalSpacing(10)
        self.overlay_source_badge=QCheckBox('Show source badge'); self.overlay_source_badge.setChecked(bool(extra.get('overlay_source_badge',True))); display_form.addRow('',self.overlay_source_badge)
        self.overlay_up_next=QComboBox(); self.overlay_up_next.addItems(['Off','1 item','3 items','5 items']); self.overlay_up_next.setCurrentText({0:'Off',1:'1 item',3:'3 items',5:'5 items'}.get(int(extra.get('overlay_up_next',0) or 0),'Off')); self.overlay_up_next.setFixedWidth(150); display_form.addRow('Up Next',self.overlay_up_next)
        self.overlay_title_size=QLineEdit(str(extra.get('overlay_title_size',25))); self.overlay_title_size.setFixedWidth(110); display_form.addRow('Title size (px)',self.overlay_title_size)
        self.overlay_accent=QLineEdit(str(extra.get('overlay_accent','#ef3340'))); self.overlay_accent.setFixedWidth(130); display_form.addRow('Accent color',self.overlay_accent)
        self.overlay_animation=QComboBox(); self.overlay_animation.addItems(['None','Scroll long titles']); self.overlay_animation.setCurrentText(str(extra.get('overlay_animation','Scroll long titles'))); self.overlay_animation.setFixedWidth(180); display_form.addRow('Animation',self.overlay_animation); osv.addLayout(display_form)
        display_buttons=QHBoxLayout(); save_display=QPushButton('Save Display Settings'); save_display.clicked.connect(self.save_overlay_display_settings); preview_display=QPushButton('Open Live Preview'); preview_display.clicked.connect(lambda:subprocess.Popen(['xdg-open',f'http://127.0.0.1:{OVERLAY_PORT}/overlay'])); display_buttons.addStretch(); display_buttons.addWidget(preview_display); display_buttons.addWidget(save_display); osv.addLayout(display_buttons); v.addWidget(overlay_settings_box,0,Qt.AlignHCenter)

        firebot_box=QGroupBox('Firebot Connection'); firebot_box.setMinimumWidth(720); firebot_box.setMaximumWidth(820); fv=QVBoxLayout(firebot_box); fv.setContentsMargins(18,26,18,18); fv.setSpacing(10)
        firebot_note=QLabel("StreamerBeats uses Firebot local API for chat announcements and effects."); firebot_note.setWordWrap(True); fv.addWidget(firebot_note)
        firebot_form=QFormLayout(); firebot_form.setLabelAlignment(Qt.AlignRight); firebot_form.setHorizontalSpacing(16); self.firebot_api_input=QLineEdit(str(self.ui_settings.get('firebot_api_url') or FIREBOT_API_DEFAULT)); self.firebot_api_input.setPlaceholderText(FIREBOT_API_DEFAULT); self.firebot_api_input.setToolTip('127.0.0.1 and localhost mean this computer. Leave the default unchanged when Firebot and StreamerBeats run on the same computer.') ; firebot_form.addRow('Firebot API Address',self.firebot_api_input); fv.addLayout(firebot_form)
        self.firebot_status=QLabel('Not tested'); fv.addWidget(self.firebot_status)
        firebot_buttons=QHBoxLayout(); test_firebot=QPushButton('Test Connection'); test_firebot.clicked.connect(self.test_firebot_connection); save_firebot=QPushButton('Save'); save_firebot.clicked.connect(self.save_firebot_settings); firebot_buttons.addStretch(); firebot_buttons.addWidget(test_firebot); firebot_buttons.addWidget(save_firebot); fv.addLayout(firebot_buttons); v.addWidget(firebot_box,0,Qt.AlignHCenter)
        api_box=QGroupBox('Integration'); api_box.setMinimumWidth(720); api_box.setMaximumWidth(820); av=QVBoxLayout(api_box); av.setContentsMargins(18,26,18,16)
        overlay=QLabel(f'OBS overlay URL: http://127.0.0.1:{OVERLAY_PORT}/overlay\nRecommended Browser Source size: 520 × 150\nFirebot request API: http://127.0.0.1:8765/api/firebot/request\nSonglike API: http://127.0.0.1:8765/api/firebot/songlike'); overlay.setWordWrap(True); overlay.setTextInteractionFlags(Qt.TextSelectableByMouse); av.addWidget(overlay)
        open_overlay=QPushButton('Open overlay preview in browser'); open_overlay.clicked.connect(lambda:subprocess.Popen(['xdg-open',f'http://127.0.0.1:{OVERLAY_PORT}/overlay'])); open_overlay.setMinimumHeight(38); av.addWidget(open_overlay); v.addWidget(api_box,0,Qt.AlignHCenter)
        v.addStretch(); self.tabs.addTab(page,'Settings')
    def set_announce_now_playing(self,enabled):
        self.ui_settings['announce_now_playing']=bool(enabled); save_ui_settings(self.ui_settings)
        if enabled:
            self.nowplaying_monitor_initialized=False; self.last_announced_song_id=None
        self.log.append('Now Playing chat announcements ' + ('enabled.' if enabled else 'disabled.'))
    def current_songlike_playlist(self):
        name=str(self.ui_settings.get('songlike_playlist_name') or '').strip()
        pid=str(self.ui_settings.get('songlike_playlist_id') or '').strip()
        if not name or not pid:
            raise ValueError('Configure the Songlike Playlist name and Playlist ID / Key in Settings first.')
        return {'name':name,'id':pid}
    def save_songlike_playlist(self):
        name=self.playlist_name_input.text().strip(); pid=self.playlist_id_input.text().strip()
        if not name: return QMessageBox.warning(self,'Songlike Playlist','Enter a playlist name.')
        if not pid.startswith('p.'): return QMessageBox.warning(self,'Songlike Playlist','Enter a library playlist ID beginning with p.')
        self.ui_settings['songlike_playlist_name']=name; self.ui_settings['songlike_playlist_id']=pid; save_ui_settings(self.ui_settings)
        QMessageBox.information(self,'Songlike Playlist',f'Saved {name}\n{pid}')
    def test_songlike_playlist(self):
        pid=self.playlist_id_input.text().strip(); name=self.playlist_name_input.text().strip() or 'Playlist'
        if not pid.startswith('p.'): return QMessageBox.warning(self,'Songlike Playlist','Enter a library playlist ID beginning with p.')
        try:
            payload=_unwrap_amapi(_amapi_get(f'/v1/me/library/playlists/{urllib.parse.quote(pid)}'))
            items=payload.get('data',[]) if isinstance(payload,dict) else []
            if items:
                attrs=_decode_json_value(items[0].get('attributes')) or {}; actual=str(attrs.get('name') or name)
                QMessageBox.information(self,'Songlike Playlist',f'Playlist found: {actual}')
            else: QMessageBox.warning(self,'Songlike Playlist','Playlist was not found.')
        except Exception as e: QMessageBox.warning(self,'Songlike Playlist',str(e))
    def apply_compact_view(self,compact):
        compact=bool(compact); self.ui_settings['compact_view']=compact; save_ui_settings(self.ui_settings)
        if hasattr(self,'transport_bar'): self.transport_bar.setVisible(not compact)
        if not hasattr(self,'compact_panel'):
            self.compact_panel=QWidget(); cv=QVBoxLayout(self.compact_panel); cv.setContentsMargins(10,8,10,8)
            row=QHBoxLayout(); self.compact_art=QLabel('♫'); self.compact_art.setFixedSize(72,72); self.compact_art.setAlignment(Qt.AlignCenter); row.addWidget(self.compact_art)
            info=QVBoxLayout(); self.compact_song=QLabel('Nothing playing'); self.compact_song.setObjectName('song'); self.compact_artist=QLabel(''); self.compact_album=QLabel(''); info.addWidget(self.compact_song); info.addWidget(self.compact_artist); info.addWidget(self.compact_album); row.addLayout(info,1); cv.addLayout(row)
            self.compact_progress=QProgressBar(); self.compact_progress.setRange(0,1000); cv.addWidget(self.compact_progress)
            # STREAMERBEATS_COMPACT_MASTER_VOLUME_V1
            compact_vol=QHBoxLayout(); compact_vol.addWidget(QLabel('🔊')); self.compact_volume=QSlider(Qt.Horizontal); self.compact_volume.setRange(0,100); self.compact_volume.setValue(self.master_volume.value() if hasattr(self,'master_volume') else int(float(LOCAL_MUSIC.get('volume',1.0))*100)); self.compact_volume_value=QLabel(str(self.compact_volume.value())+'%'); self.compact_volume_value.setFixedWidth(42); self.compact_volume.valueChanged.connect(self.set_master_volume); compact_vol.addWidget(self.compact_volume,1); compact_vol.addWidget(self.compact_volume_value); cv.addLayout(compact_vol)
            cr=QHBoxLayout();
            for label,callback in [('⏮',lambda:self.transport_command('/playback/previous')),('⏪ 10',lambda:self.seek_relative(-10)),('▶/⏸',self.toggle_playback),('10 ⏩',lambda:self.seek_relative(10)),('⏭',lambda:self.transport_command('/playback/next'))]:
                b=QPushButton(label); b.clicked.connect(callback); cr.addWidget(b)
            cv.addLayout(cr); cv.addWidget(QLabel('UP NEXT')); self.compact_queue=QListWidget(); self.compact_queue.setMaximumHeight(150); cv.addWidget(self.compact_queue)
            self.centralWidget().layout().insertWidget(1,self.compact_panel)
        self.compact_panel.setVisible(compact); self.tabs.setVisible(not compact); self.log.setVisible(not compact); self.compact_button.setText('Full View' if compact else 'Compact View')
        self.setMinimumSize(390,520 if compact else 0); self.resize(390,620) if compact else self.resize(1180,760)
    def toggle_compact_view(self):
        self.apply_compact_view(not bool(self.ui_settings.get('compact_view',False)))
    def transport_command(self,path):
        try:
            code,_=api(path,'POST',{})
            if code not in (200,204): raise RuntimeError('Cider did not accept the playback command.')
        except Exception as e: QMessageBox.warning(self,'Playback',str(e)); self.log.append(str(e))
    def toggle_playback(self):
        self.transport_command('/playback/pause' if cider_is_playing() else '/playback/play')
    def seek_relative(self,seconds):
        try:
            status=sanitized_status(); current=float(status.get('position',0) or 0); total=float(status.get('duration',0) or 0); target=max(0.0,current+float(seconds)); target=min(target,total) if total>0 else target
            code,_=api('/playback/seek','POST',{'position':target})
            if code not in (200,204): raise RuntimeError('Cider did not accept the seek command.')
        except Exception as e: QMessageBox.warning(self,'Seek',str(e)); self.log.append(str(e))
    def track_request_lifecycle(self):
        try: update_request_lifecycle()
        except Exception as e: self.log.append(f'Request lifecycle error: {e}')
    def monitor_now_playing_chat(self):
        try:
            if not bool(self.ui_settings.get('announce_now_playing',True)):
                return

            # Announce Local Music track changes before checking Cider.
            local = local_music_snapshot()
            local_track = local.get('track') or {}
            local_active = bool(
                local_track and
                (local.get('playing') or local.get('paused'))
            )

            if local_active:
                title = str(
                    local_track.get('title')
                    or local_track.get('file')
                    or ''
                ).strip()
                artist = str(local_track.get('artist') or '').strip()
                track_index = int(local.get('trackIndex', -1))
                filename = str(local_track.get('file') or '')
                sid = f'local:{track_index}:{filename}'

                if not self.nowplaying_monitor_initialized:
                    self.nowplaying_monitor_initialized = True
                    self.last_announced_song_id = sid
                    return

                if not title or sid == self.last_announced_song_id:
                    return

                self.last_announced_song_id = sid
                message = f'Now Playing: {title}' + (
                    f' by {artist}' if artist else ''
                )
                status, result = firebot_chat(message)

                if status not in (200, 204):
                    self.log.append(
                        f'Now Playing chat announcement failed: '
                        f'{result.get("error", result)}'
                    )
                else:
                    self.log.append(f'Chat announcement: {message}')
                return

            code,playing_payload=api('/playback/is-playing')
            playing=False
            if code==200:
                if isinstance(playing_payload,bool): playing=playing_payload
                elif isinstance(playing_payload,dict): playing=bool(playing_payload.get('is_playing',playing_payload.get('isPlaying',playing_payload.get('playing',False))))
            if not playing:
                if not self.nowplaying_monitor_initialized:
                    self.nowplaying_monitor_initialized=True
                self.last_announced_song_id=None
                return

            code,payload=api('/playback/now-playing')
            if code!=200: return
            info=info_obj(payload)
            params=info.get('playParams') or {}
            sid=str(params.get('catalogId') or params.get('id') or info.get('songId') or '')
            title=str(info.get('name') or '').strip(); artist=str(info.get('artistName') or '').strip()
            if not sid: sid=f'{title}|{artist}'

            # On StreamerBeats startup, remember an already-playing track without spamming chat.
            if not self.nowplaying_monitor_initialized:
                self.nowplaying_monitor_initialized=True; self.last_announced_song_id=sid; return
            if not title or sid==self.last_announced_song_id: return

            self.last_announced_song_id=sid
            message=f'Now Playing: {title}' + (f' by {artist}' if artist else '')
            status,result=firebot_chat(message)
            if status not in (200,204):
                self.log.append(f'Now Playing chat announcement failed: {result.get("error",result)}')
            else:
                self.log.append(f'Chat announcement: {message}')
        except Exception as e:
            self.log.append(f'Now Playing monitor error: {e}')

    # STREAMERBEATS_DASHBOARD_SPECTRUM_FAST_TIMER_V1
    def refresh_art_spectrum(self):
        if not hasattr(self,'art_spectrum'): return
        try:
            snap=AUDIO_SPECTRUM.snapshot(); self.art_spectrum.set_data(snap.get('bands'),snap.get('peaks'))
        except Exception: pass
    def refresh(self):
        self.sync_request_switch()
        code,data=self.call('/playback/active',quiet=True)
        online=code in (200,204); self.status.setText('● Cider connected' if online else '● Cider disconnected'); self.status.setObjectName('online' if online else 'offline'); self.status.style().unpolish(self.status); self.status.style().polish(self.status)
        if not online: return
        # STREAMERBEATS_LOCAL_TO_CIDER_ARTWORK_V1
        # Clear the Local Music image/cache before Cider metadata is rendered again.
        local_active=self.local_music_active() if hasattr(self,'local_music_active') else False
        was_local=bool(getattr(self,'_dashboard_was_local',False))
        if was_local and not local_active:
            self.current={}
            if hasattr(self,'art'):
                self.art.clear(); self.art.setText('♫')
        self._dashboard_was_local=local_active
        # Do not let Cider metadata overwrite the dashboard while Local Music is active.
        if not local_active:
            _,now=self.call('/playback/now-playing',quiet=True); self.update_now(now or {})
        _,queue=self.call('/playback/queue',quiet=True); self.update_cider_queue(queue or {})
        self.update_local()
        self.refresh_dashboard_source()

    def update_now(self,payload):
        i=info_obj(payload); self.current=i
        params=i.get('playParams') or {}; current_key=str(params.get('catalogId') or params.get('id') or i.get('songId') or i.get('id') or f"{i.get('name','')}|{i.get('artistName','')}")
        if hasattr(self,'heart_like') and current_key!=getattr(self,'heart_song_key',''):
            self.heart_song_key=current_key; liked=False
            sid=re.sub(r'[^0-9]','',current_key)
            if sid:
                try:
                    playlist_name=str(load_ui_settings().get('songlike_playlist_name') or SONG_LIKE_PLAYLIST)
                    row=self.conn.execute("SELECT status FROM song_likes WHERE song_id=? AND playlist_name=?",(sid,playlist_name)).fetchone(); liked=bool(row and row[0] in ('added','already-present'))
                except Exception: liked=False
            self.heart_like.blockSignals(True); self.heart_like.setChecked(liked); self.heart_like.setText('♥' if liked else '♡'); self.heart_like.blockSignals(False)
        self.song.setText(i.get('name','Nothing playing')); self.artist.setText(i.get('artistName','')); self.album.setText(i.get('albumName',''))
        requester=''
        try:
            st=sanitized_status(); requester=str(st.get('requester') or '')
        except Exception: pass
        if hasattr(self,'requested_by'): self.requested_by.setText(('Requested by @'+requester.lstrip('@')) if requester else '')
        if hasattr(self,'compact_song'):
            self.compact_song.setText(i.get('name','Nothing playing')); self.compact_artist.setText(i.get('artistName','')); self.compact_album.setText(i.get('albumName',''))
        total=float(i.get('durationInMillis',0) or 0)/1000; pos=float(i.get('currentPlaybackTime',0) or 0); self.progress.setValue(int((pos/total)*1000) if total else 0); self.progress.setFormat(f'{duration(pos*1000)} / {duration(total*1000)}')
        if hasattr(self,'compact_progress'):
            self.compact_progress.setValue(int((pos/total)*1000) if total else 0); self.compact_progress.setFormat(f'{duration(pos*1000)} / {duration(total*1000)}')
        url=((i.get('artwork') or {}).get('url') or '').replace('{w}','300').replace('{h}','300')
        if url and url!=self.art.property('url'):
            try:
                image=urllib.request.urlopen(url,timeout=4).read(); pix=QPixmap(); pix.loadFromData(QByteArray(image)); self.art.setPixmap(pix.scaled(360,360,Qt.KeepAspectRatio,Qt.SmoothTransformation)); self.art.setProperty('url',url)
                if hasattr(self,'compact_art'): self.compact_art.setPixmap(pix.scaled(72,72,Qt.KeepAspectRatio,Qt.SmoothTransformation))
            except Exception: pass

    # STREAMERBEATS_DASHBOARD_TRUE_UPNEXT_V1
    def update_cider_queue(self,payload):
        """Show only tracks after the currently playing item in Cider's combined queue."""
        try:
            # Reuse StreamerBeats's queue normalizer if present; otherwise walk common Cider shapes.
            try:
                items=queue_items(payload)
            except Exception:
                items=[]
                def walk(v):
                    if isinstance(v,list):
                        # Prefer a list that looks like media items.
                        if v and any(isinstance(x,dict) and (x.get('attributes') or x.get('name') or x.get('title')) for x in v):
                            return v
                        for x in v:
                            found=walk(x)
                            if found: return found
                    elif isinstance(v,dict):
                        for key in ('queue','items','data','results'):
                            if key in v:
                                found=walk(v[key])
                                if found: return found
                        for x in v.values():
                            found=walk(x)
                            if found: return found
                    return []
                items=walk(payload)

            # Normalize each queue item to stable comparison/display values.
            normalized=[]
            for queue_pos,raw in enumerate(items or [],1):
                if not isinstance(raw,dict): continue
                attrs=raw.get('attributes') if isinstance(raw.get('attributes'),dict) else {}
                play=attrs.get('playParams') if isinstance(attrs.get('playParams'),dict) else {}
                if not play and isinstance(raw.get('playParams'),dict): play=raw.get('playParams')
                title=str(attrs.get('name') or raw.get('name') or raw.get('title') or '').strip()
                artist=str(attrs.get('artistName') or raw.get('artistName') or raw.get('artist') or '').strip()
                ident=str(play.get('catalogId') or play.get('id') or raw.get('songId') or raw.get('id') or '').strip()
                if title: normalized.append({'id':ident,'title':title,'artist':artist,'raw':raw,'queue_index':queue_pos})

            # Current Cider item. This is authoritative for the cut point.
            _,now=self.call('/playback/now-playing',quiet=True)
            info=info_obj(now or {})
            params=info.get('playParams') if isinstance(info.get('playParams'),dict) else {}
            current_id=str(params.get('catalogId') or params.get('id') or info.get('songId') or info.get('id') or '').strip()
            current_title=str(info.get('name') or '').strip().casefold()
            current_artist=str(info.get('artistName') or '').strip().casefold()

            current_index=-1
            # Prefer ID matching; fall back to title+artist for library/catalog ID mismatches.
            if current_id:
                for i,x in enumerate(normalized):
                    if x['id'] and x['id']==current_id: current_index=i; break
            if current_index<0 and current_title:
                matches=[]
                for i,x in enumerate(normalized):
                    if x['title'].casefold()==current_title and (not current_artist or x['artist'].casefold()==current_artist):
                        matches.append(i)
                # Combined queue can contain history duplicates. The last matching current item is the safest cut point.
                if matches: current_index=matches[-1]

            upcoming=normalized[current_index+1:] if current_index>=0 else normalized

            self.cider_queue.clear()
            for number,x in enumerate(upcoming,1):
                text=f"{number:02d}  {x['title']}"
                if x['artist']: text+=f"\n      {x['artist']}"
                item=QListWidgetItem(text)
                item.setData(Qt.UserRole,x['queue_index'])
                self.cider_queue.addItem(item)
        except Exception as e:
            if hasattr(self,'log'): self.log.append(f'Cider Up Next refresh failed: {e}')
    def update_local(self):
        self.local.clear()
        for rid,sid,title,artist,requester,status,created in self.conn.execute('SELECT id,song_id,title,artist,requester,status,created_at FROM requests ORDER BY id'):
            item=QListWidgetItem(f'{title or sid} — {artist or "Unknown artist"}  •  {requester or "manual"}  [{status}]'); item.setData(Qt.UserRole,rid); self.local.addItem(item)

    def parse_id(self,value):
        value=value.strip()
        if re.fullmatch(r'\d+',value): return value
        m=re.search(r'[?&]i=(\d+)',value)
        if not m: m=re.search(r'/song/[^/?]+/(\d+)',value)
        if not m: m=re.search(r'/(\d+)(?:\?|$)',value)
        return m.group(1) if m else None

    def add_request(self,next_):
        sid=self.parse_id(self.url.text())
        if not sid: return QMessageBox.warning(self,'Request','Paste an Apple Music song URL containing a song ID, or type the numeric song ID.')
        endpoint='/playback/play-next' if next_ else '/playback/play-later'; body={'type':'songs','id':str(sid)}
        self.conn.execute('INSERT INTO requests(song_id,title,artist,requester,source_url,status) VALUES(?,?,?,?,?,?)',(sid,self.title.text().strip(),self.req_artist.text().strip(),self.requester.text().strip(),self.url.text().strip(),'sending')); self.conn.commit(); rid=self.conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        code,_=self.call(endpoint,'POST',body)
        self.conn.execute('UPDATE requests SET status=? WHERE id=?',('queued' if code==200 else 'failed',rid)); self.conn.commit(); self.url.clear(); self.title.clear(); self.req_artist.clear(); self.update_local(); self.refresh()

    def delete_local(self):
        item=self.local.currentItem()
        if item: self.conn.execute('DELETE FROM requests WHERE id=?',(item.data(Qt.UserRole),)); self.conn.commit(); self.update_local()
    def clear_local(self):
        if QMessageBox.question(
            self,
            'Clear StreamerBeats Queue',
            'Clear ALL items from the StreamerBeats request queue?'
        ) == QMessageBox.Yes:
            self.conn.execute('DELETE FROM requests')
            self.conn.commit()
            self.update_local()

    def retry_local(self):
        item=self.local.currentItem()
        if not item: return
        rid=item.data(Qt.UserRole); row=self.conn.execute('SELECT song_id FROM requests WHERE id=?',(rid,)).fetchone()
        if row:
            code,_=self.call('/playback/play-later','POST',{'type':'songs','id':str(row[0])}); self.conn.execute('UPDATE requests SET status=? WHERE id=?',('queued' if code==200 else 'failed',rid)); self.conn.commit(); self.update_local()
    def remove_cider(self):
        item=self.cider_queue.currentItem()
        if item: self.call('/playback/queue/remove-by-index','POST',{'index':item.data(Qt.UserRole)}); self.refresh()
    def clear_cider(self):
        if QMessageBox.question(self,'Clear queue','Clear all items from Cider Up Next?')==QMessageBox.Yes: self.call('/playback/queue/clear-queue','POST',{}); self.refresh()
    def set_requests_from_main(self,enabled):
        result=set_song_requests_enabled(enabled)
        if hasattr(self,'requests_enabled'):
            self.requests_enabled.blockSignals(True); self.requests_enabled.setChecked(bool(enabled)); self.requests_enabled.blockSignals(False)
        if hasattr(self,'log'): self.log.append(result['message'])
    def sync_request_switch(self):
        enabled=bool(request_control_settings().get('requests_enabled',True))
        if hasattr(self,'requests_toggle') and self.requests_toggle.isChecked()!=enabled:
            self.requests_toggle.blockSignals(True); self.requests_toggle.setChecked(enabled); self.requests_toggle.blockSignals(False)
        if hasattr(self,'requests_enabled') and self.requests_enabled.isChecked()!=enabled:
            self.requests_enabled.blockSignals(True); self.requests_enabled.setChecked(enabled); self.requests_enabled.blockSignals(False)
    def save_request_controls(self):
        try:
            settings=load_ui_settings(); settings.update({
                'requests_enabled':self.requests_enabled.isChecked(),
                'max_duration_minutes':float(self.max_duration.text().strip() or 0),
                'viewer_cooldown_seconds':int(float(self.request_cooldown.text().strip() or 0)),
                'max_requests_per_viewer':int(float(self.max_user_requests.text().strip() or 0)),
                'max_queue_length':int(float(self.max_queue_length.text().strip() or 0)),
                'prevent_duplicates':self.prevent_request_duplicates.isChecked(),
                'blocked_artists':[x.strip() for x in self.blocked_artists.text().split(',') if x.strip()],
                'blocked_songs':[x.strip() for x in self.blocked_songs.text().split(',') if x.strip()],
            }); save_ui_settings(settings); QMessageBox.information(self,'Request Controls','Request controls saved.')
        except Exception as e: QMessageBox.warning(self,'Request Controls',str(e))
    def test(self):
        code,_=self.call('/playback/active'); QMessageBox.information(self,'Connection','Cider API connection looks good.' if code in (200,204) else 'Connection failed.')

STYLE='''QWidget{background:#0c0f14;color:#e8ecf2;font-size:14px}#logo{color:#ef3340;font-size:28px;font-weight:900;letter-spacing:2px}#online{color:#55d98b;font-weight:800}#offline{color:#ff5964;font-weight:800}#song{font-size:25px;font-weight:900}#art{background:#171c25;border:1px solid #343c49;border-radius:14px;font-size:70px}QTabWidget::pane,QGroupBox{border:1px solid #303744;border-radius:10px;margin-top:8px;padding:12px}QTabBar::tab{background:#171c25;padding:10px 18px}QTabBar::tab:selected{background:#d72735}QPushButton{background:#252c37;border:1px solid #3a4351;border-radius:7px;padding:10px}QPushButton:hover{border-color:#ef3340;background:#332027}QLineEdit,QTextEdit,QListWidget{background:#10141b;border:1px solid #343d4a;border-radius:7px;padding:7px}QProgressBar{text-align:center;background:#11151c;border:1px solid #343d4a;border-radius:7px;height:22px}QProgressBar::chunk{background:#d72735;border-radius:6px}
#galleryTitle{font-size:25px;font-weight:900;color:#fff}#galleryNote{color:#aeb6c3;font-size:13px}
#overlayCard{background:#11151c;border:1px solid #303744;border-radius:13px}
#overlayCardTitle{font-size:18px;font-weight:900;color:#fff}#overlayCardDescription{color:#b8c0cc;font-size:12px}
#overlayMeta{color:#d8dde5;font-weight:700;font-size:12px}#overlayUrl{background:#0b0e13;border:1px solid #2e3642;border-radius:5px;padding:6px;color:#70b7ff;font-family:monospace;font-size:11px}#permanentUrl{background:#111820;border:1px solid #ef3340;border-radius:9px}#activeThemeLabel{color:#5bd68b;font-weight:800;padding:5px}QPushButton[activeTheme="true"]{background:#1d7547;border-color:#5bd68b;color:white;font-weight:900}
/* JRZ Broadcast Console */
QWidget#broadcastPage{background:#0a0c10}
QFrame#nowPanel{background:#0d1015;border:0;border-right:1px solid #2b3038}
QFrame#queuePanel{background:#101318;border:0}
#eyebrow,#panelTitle{color:#ef3340;font-size:13px;font-weight:900;letter-spacing:2px}
#panelNote{color:#7f8792;font-size:12px}
#heroArt{background:#090b0e;border:1px solid #2d333d;border-radius:4px;font-size:84px;color:#ef3340}
#heroSong{font-size:30px;font-weight:900;color:#f5f6f8;margin-top:8px}
#heroArtist{font-size:18px;font-weight:700;color:#d6dae0}
#heroAlbum,#heroRequester{font-size:13px;color:#999fa8}
#heroProgress{height:18px;border:0;border-radius:4px;background:#242932;color:#dce0e6;text-align:center}
#heroProgress::chunk{background:#ef3340;border-radius:4px}
QListWidget#broadcastQueue{background:#101318;border:0;border-radius:0;padding:0;font-size:14px;outline:0}
QListWidget#broadcastQueue::item{padding:10px 8px;border-bottom:1px solid #292e36;color:#f0f2f5}
QListWidget#broadcastQueue::item:selected{background:#251519;color:#ffffff;border-left:3px solid #ef3340}
QFrame#transportBar{background:#0b0d11;border-top:1px solid #292e36}
QPushButton#transportButton{background:transparent;border:1px solid #343a44;border-radius:18px;padding:7px 14px;font-size:15px;font-weight:800}
QPushButton#transportButton:hover{border-color:#ef3340;background:#211217}
QTabBar::tab{background:#0f1217;border:0;border-bottom:2px solid transparent;padding:11px 20px;color:#9da4ae;font-weight:800}
QTabBar::tab:selected{background:#0f1217;color:#ffffff;border-bottom:2px solid #ef3340}
QTabWidget::pane{border:0;border-top:1px solid #282d35}

QPushButton#heartLike{background:transparent;border:0;color:#ef3340;font-size:38px;font-weight:900;padding:0}
QPushButton#heartLike:hover{color:#ff6570;background:rgba(239,51,64,.08);border-radius:24px}
QPushButton#heartLike:checked{color:#ef3340;background:rgba(239,51,64,.12);border-radius:24px}
'''
# STREAMERBEATS_RUNTIME_ICON_V1
if __name__=='__main__':
    app=QApplication(sys.argv); app.setApplicationName('streamerbeats'); app.setApplicationDisplayName('StreamerBeats'); app.setDesktopFileName('streamerbeats'); icon=QIcon(str(Path.home()/'.local/share/icons/hicolor/512x512/apps/streamerbeats.png')); app.setWindowIcon(icon); win=App(); win.setWindowIcon(icon); win.show(); sys.exit(app.exec())
