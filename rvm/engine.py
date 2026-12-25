"""Local FFmpeg engine. No network or source modifications."""
from __future__ import annotations
import hashlib, json, math, os, random, re, shutil, subprocess, tempfile, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from fractions import Fraction
from statistics import median
from pathlib import Path

VERSION="1.3.0"
VIDEO_EXT={".mp4",".mov",".mkv",".avi",".webm",".m4v",".mts",".m2ts",".ts",".wmv"}
AUDIO_EXT={".mp3",".wav",".flac",".m4a",".aac",".ogg",".opus",".wma",".aiff"}
BASE=Path(__import__("sys").executable).parent if getattr(__import__("sys"),"frozen",False) else Path(__file__).resolve().parents[1]
DEFAULTS=dict(source=[], music=[], selected=[], output="", recursive=True, use_music=True,
              duration_mode="music", hours="0", minutes="3", seconds="0", count="1",
              random_mode="Smart", repeat=True, mute=True, short_music="Loop", resolution="1080p",
              fps="30", frame_mode="Fit", method="Auto", name_mode="Music", custom_names="", prefix="", suffix="", theme="Dark",
              accent="Emerald", autosave=True, restore_music=True, save_history=True, save_usage=True,
              notify=True, cache=True, geometry="1320x850", source_volume="30", music_volume="100")
FRAME_MODES=("Fit","Fill","Blur")
class MixerError(RuntimeError): pass
class Cancelled(MixerError): pass

def normalize_config(raw):
    """Upgrade older settings/presets without applying previously inactive affixes."""
    raw=raw if isinstance(raw,dict) else {}
    cfg={**DEFAULTS,**raw}
    if "name_mode" not in raw:
        rule=raw.get("naming","Original")
        cfg["name_mode"]="Auto" if rule=="Number" else "Music"
        if rule not in ("Prefix","Both"): cfg["prefix"]=""
        if rule not in ("Suffix","Both"): cfg["suffix"]=""
        cfg["accent"]="Emerald"
    cfg.pop("naming",None)
    if not cfg["use_music"]:
        cfg["duration_mode"]="custom"
        if cfg["name_mode"]=="Music": cfg["name_mode"]="Auto"
    if cfg["frame_mode"] not in FRAME_MODES: cfg["frame_mode"]="Fit"
    if cfg["name_mode"] not in ("Music","Auto","Custom"): cfg["name_mode"]="Music" if cfg["use_music"] else "Auto"
    return cfg

def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default

def save_json(path, obj):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
        json.dump(obj,f,ensure_ascii=False,indent=2); tmp=Path(f.name)
    try: os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)

def settings_path():
    p=BASE/"data"
    try: p.mkdir(parents=True,exist_ok=True)
    except OSError:
        p=Path(os.getenv("LOCALAPPDATA",str(Path.home())))/"RandomVideoMixer"; p.mkdir(parents=True,exist_ok=True)
    return p

def exe(name):
    for p in (BASE/"bin"/(name+".exe"), BASE/"bin"/name):
        if p.is_file(): return str(p)
    p=shutil.which(name)
    if not p: raise MixerError("Không tìm thấy "+name+". Hãy chạy Setup-FFmpeg.bat hoặc cài FFmpeg vào PATH.")
    return p

def creation():
    return {"creationflags":subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {}

def scan(paths, exts, recursive=True, exclude=None):
    found={}; excluded=Path(exclude).resolve() if exclude else None
    for name in paths:
        p=Path(name).expanduser()
        candidates=(p.rglob("*") if recursive else p.glob("*")) if p.is_dir() else [p]
        for item in candidates:
            if item.suffix.lower() not in exts or not item.is_file(): continue
            real=item.resolve()
            if excluded and (real==excluded or excluded in real.parents): continue
            found[str(real)]=real
    return sorted(found.values(), key=lambda p:str(p).casefold())

def num(value, default=0.0):
    try:
        f=float(value); return f if math.isfinite(f) else default
    except (ValueError,TypeError): return default

def rate(value):
    try: return float(Fraction(value))
    except (ValueError, ZeroDivisionError, TypeError): return 0.0

@dataclass(frozen=True)
class Clip:
    path: Path
    duration: float
    width: int=0
    height: int=0
    fps: float=0
    signature: tuple=()
    audio: bool=False
    rotation: int=0

def probe(path, kind="video"):
    path=Path(path)
    cmd=[exe("ffprobe"),"-v","error","-show_streams","-show_format","-show_data_hash","sha256","-of","json",str(path)]
    try:
        r=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=35,**creation())
        if r.returncode: raise MixerError(r.stderr.strip()[-1200:])
        d=json.loads(r.stdout)
    except (subprocess.TimeoutExpired,OSError,ValueError) as e: raise MixerError(str(e)) from e
    streams=d.get("streams",[])
    v=next((s for s in streams if s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic")),None)
    a=next((s for s in streams if s.get("codec_type")=="audio"),None)
    s=v if kind=="video" else a
    if not s: raise MixerError(f"Không tìm thấy luồng {kind}: {path.name}")
    duration=num(s.get("duration")) or num(d.get("format",{}).get("duration"))
    if duration<=0: raise MixerError(f"Không xác định được thời lượng: {path.name}")
    rot=next((int(x.get("rotation",0)) for x in s.get("side_data_list",[]) if "rotation" in x),0)
    sig=tuple(s.get(k) for k in ("codec_name","profile","level","width","height","pix_fmt","sample_aspect_ratio","field_order","time_base","r_frame_rate","avg_frame_rate","extradata_hash","color_space","color_range"))
    return Clip(path,duration,int(s.get("width",0)),int(s.get("height",0)),rate(s.get("avg_frame_rate")) or rate(s.get("r_frame_rate")),sig,a is not None,rot)

class ProbeCache:
    """Remembers FFprobe results so unchanged files are read only once.

    A file is probed again whenever its size or modification time changes.
    Errors are never remembered.
    """
    VERSION=1; LIMIT=100000
    def __init__(self, path=None):
        self.path=Path(path) if path else None; self.lock=threading.Lock(); self.items={}; self.dirty=False
        raw=load_json(self.path,{}) if self.path else {}
        if isinstance(raw,dict) and raw.get("version")==self.VERSION and isinstance(raw.get("items"),dict): self.items=raw["items"]

    def get(self, path, kind="video"):
        path=Path(path)
        try: st=path.stat()
        except OSError as ex: raise MixerError(str(ex)) from ex
        key=kind+"|"+str(path); stamp=[st.st_size,st.st_mtime_ns]
        with self.lock: hit=self.items.get(key)
        try:
            if hit and hit[0]==stamp:
                d,w,h,fps,sig,audio,rot=hit[1]
                return Clip(path,float(d),int(w),int(h),float(fps),tuple(sig),bool(audio),int(rot))
        except (TypeError,ValueError,IndexError,KeyError): pass
        c=probe(path,kind)
        with self.lock:
            self.items.pop(key,None)
            self.items[key]=[stamp,[c.duration,c.width,c.height,c.fps,list(c.signature),c.audio,c.rotation]]
            self.dirty=True
        return c

    def save(self):
        with self.lock:
            if not self.path or not self.dirty: return
            while len(self.items)>self.LIMIT: del self.items[next(iter(self.items))]
            try: save_json(self.path,{"version":self.VERSION,"items":self.items}); self.dirty=False
            except OSError: pass  # Only a speed-up: never stop an export for it.

    def many(self, paths, kind="video", cancelled=lambda:False, progress=lambda done,total:None):
        """Probe files in parallel. Returns (clips, [(path, error)]), both in input order."""
        paths=list(paths); found={}; errors={}
        pool=ThreadPoolExecutor(max_workers=max(4,min(12,os.cpu_count() or 4)))
        try:
            futures={pool.submit(self.get,p,kind):i for i,p in enumerate(paths)}
            for done,f in enumerate(as_completed(futures),1):
                if cancelled(): raise Cancelled("Đã dừng.")
                i=futures[f]
                try: found[i]=f.result()
                except Exception as ex: errors[i]=str(ex)
                progress(done,len(paths))
        finally:
            pool.shutdown(wait=True,cancel_futures=True); self.save()
        return [found[i] for i in sorted(found)],[(paths[i],errors[i]) for i in sorted(errors)]

@dataclass(frozen=True)
class Segment:
    clip: Clip
    duration: float

@dataclass
class Job:
    music: Clip|None
    duration: float
    output: Path
    segments: list[Segment]


class QueueTiming:
    """Estimate a sequential queue using measured progress and completed jobs.

    All timestamps are monotonic seconds. Paused time is excluded from rate
    estimates but included in the actual elapsed time displayed to the user.
    No estimate is invented before a usable sample exists.
    """
    def __init__(self, durations, now):
        self.durations={i:max(.01,float(n)) for i,n in durations.items()}
        self.started=now; self.ended=None; self.finished=set()
        self.active=None; self.job_started=None; self.attempt_started=None
        self.encoder=None; self.progress=0.; self.samples=[]
        self.paused_since=None; self.paused_total=0.

    def clock(self,now):
        paused=self.paused_total+(max(0.,now-self.paused_since) if self.paused_since is not None else 0.)
        return now-paused

    def elapsed(self,now):
        return max(0.,(self.ended if self.ended is not None else now)-self.started)

    def set_paused(self,on,now):
        if on and self.paused_since is None:
            self.paused_since=now
        elif not on and self.paused_since is not None:
            self.paused_total+=max(0.,now-self.paused_since); self.paused_since=None

    def begin(self,i,now):
        self.active=i; self.job_started=now; self.attempt_started=self.clock(now)
        self.encoder=None; self.progress=0.

    def method(self,i,encoder,now):
        if self.active!=i: return
        # A fallback starts a fresh encoding attempt; do not retain old progress.
        if self.encoder!=encoder:
            self.encoder=encoder; self.attempt_started=self.clock(now); self.progress=0.

    def step(self,i,progress):
        if self.active==i:
            self.progress=max(self.progress,min(.99,max(0.,float(progress))))

    def complete(self,i,now,success):
        actual=max(0.,now-self.job_started) if self.active==i else 0.
        if self.active==i:
            if success and self.encoder and self.attempt_started is not None:
                active=max(.01,self.clock(now)-self.attempt_started)
                self.samples.append((self.encoder,active/self.durations[i]))
                self.samples=self.samples[-12:]
            self.active=None; self.job_started=None; self.attempt_started=None
            self.encoder=None; self.progress=0.
        self.finished.add(i)
        return actual

    def finish(self,now):
        self.set_paused(False,now); self.ended=now

    def forecast(self,now):
        """Return (remaining seconds or None, {row: (estimated runtime, finish offset)})."""
        if self.ended is not None: return 0.,{}
        recent=[r for enc,r in self.samples if self.encoder is None or enc==self.encoder][-4:]
        prior=median(recent) if recent else None
        current_rate=None
        if self.active is not None:
            d=self.durations[self.active]
            active=max(0.,self.clock(now)-self.attempt_started)
            if self.progress>=.05 and active>=1.:
                current_rate=active/(d*self.progress)
                if prior is not None:
                    # As progress grows, rely increasingly on this job (cache and
                    # encoding speeds can differ greatly among videos).
                    weight=min(1.,self.progress*2)
                    current_rate=weight*current_rate+(1-weight)*prior
            else:
                current_rate=prior
        general=median([r for _,r in self.samples][-4:]) if self.samples else None
        future_rate=current_rate if current_rate is not None else general
        rows={}; cumulative=0.
        for i,d in self.durations.items():
            if i in self.finished: continue
            if i==self.active:
                rem=None if current_rate is None else max(.1,d*(1-self.progress)*current_rate)
                elapsed=max(0.,now-self.job_started)
                estimate=None if rem is None else elapsed+rem
            else:
                rem=None if future_rate is None else max(.1,d*future_rate)
                estimate=rem
            cumulative=None if cumulative is None or rem is None else cumulative+rem
            rows[i]=(estimate,cumulative)
        return cumulative,rows


def safe_name(name):
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]',"_",name)[:150]
    if not name.strip(" ."): name="Video"
    if name.split(".")[0].strip(" .").upper() in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}: name="_"+name
    return name

def unique_path(folder, stem, reserved):
    i=0
    while True:
        p=folder/(stem+(f"_{i:02d}" if i else "")+".mp4")
        key=str(p).casefold()
        if key not in reserved and not p.exists():
            reserved.add(key); return p
        i+=1

def duration_value(cfg):
    try:
        h,m,s=(int(cfg[k]) for k in ("hours","minutes","seconds"))
        if not (h>=0 and 0<=m<60 and 0<=s<60): raise ValueError
        n=h*3600+m*60+s
        if n<=0 or n>86400: raise ValueError
        return n
    except (ValueError,TypeError,KeyError): raise MixerError("Thời lượng phải lớn hơn 0, tối đa 24 giờ; phút/giây từ 0–59.")

def custom_names(text):
    names=[]
    for line in str(text).splitlines():
        name=line.strip()
        if name.lower().endswith(".mp4"): name=name[:-4].rstrip()
        if name: names.append(name)
    return names

def output_specs(songs,cfg):
    """Shared naming and duration rules for previews and actual planning."""
    cfg=normalize_config(cfg)
    use_music=cfg["use_music"]
    if use_music and not songs: raise MixerError("Hãy chọn ít nhất một bài nhạc hoặc tắt nhạc nền.")
    tracks=list(songs) if use_music else [None]
    mode=cfg["name_mode"]
    if mode=="Custom":
        names=custom_names(cfg["custom_names"])
        if not names: raise MixerError("Nhập ít nhất một tên video (mỗi dòng một tên).")
        if len(names)>10000: raise MixerError("Tối đa 10.000 video mỗi batch.")
        if use_music and len(names)!=len(tracks):
            raise MixerError(f"Cần {len(tracks)} tên cho {len(tracks)} bài nhạc đã chọn; hiện có {len(names)} tên.")
        pairs=zip(tracks if use_music else [None]*len(names),names)
    else:
        try:
            count=int(cfg["count"])
            if not 1<=count<=1000: raise ValueError
        except (ValueError,TypeError): raise MixerError("Số video / phiên bản phải từ 1 đến 1000.")
        if len(tracks)*count>10000: raise MixerError("Tối đa 10.000 video mỗi batch.")
        pairs=[]
        for song in tracks:
            for n in range(count):
                if mode=="Music" and song:
                    stem=song.path.stem+(f"_{n+1:02d}" if count>1 else "")
                else:
                    stem=f"Video_{len(pairs)+1:03d}"
                pairs.append((song,stem))
    specs=[]
    for song,stem in pairs:
        duration=song.duration if song and cfg["duration_mode"]=="music" else duration_value(cfg)
        if not math.isfinite(duration) or duration<=0 or duration>86400: raise MixerError("Thời lượng không hợp lệ (tối đa 24 giờ).")
        specs.append((song,duration,safe_name(str(cfg["prefix"])+stem+str(cfg["suffix"]))))
    return specs

def plan_jobs(clips, songs, cfg, usage=None, seed=None):
    cfg=normalize_config(cfg)
    if not clips: raise MixerError("Không có video source hợp lệ.")
    if not cfg.get("output"): raise MixerError("Hãy chọn thư mục xuất.")
    folder=Path(cfg["output"]).resolve()
    if folder.exists() and not folder.is_dir(): raise MixerError("Đường dẫn xuất không phải thư mục.")
    specs=output_specs(songs,cfg)
    rng=random.Random(seed); reserved=set(); jobs=[]; global_pool=[]
    mode=cfg["random_mode"]; last=None; usage=usage or {}
    # Work on plain numbers: comparing thousands of paths per segment is slow.
    clips=list({c.path:c for c in clips}.values())
    everything=range(len(clips)); used=[usage.get(str(c.path),0) for c in clips]
    for song,target,stem in specs:
        pool=global_pool if mode=="Unique" else []
        if mode!="Unique" or not jobs: pool.extend(everything)
        remaining=target; segs=[]
        while remaining>1e-6:
            if not pool:
                if not cfg["repeat"]: raise MixerError("Không đủ source để hoàn thành batch. Bật cho phép lặp hoặc thêm source.")
                pool.extend(everything)
            candidates=[i for i in pool if i!=last]
            if not candidates:
                # Avoid boundary repeats where another source can be chosen from a renewed cycle.
                if len(clips)>1 and len(pool)==1 and cfg["repeat"] and mode!="Unique":
                    candidates=[i for i in everything if i!=last]
                    pool.extend(candidates)
                else: candidates=pool[:]
            if mode=="Smart":
                low=min(used[i] for i in candidates)
                candidates=[i for i in candidates if used[i]==low]
            i=rng.choice(candidates); pool.remove(i); c=clips[i]
            d=min(remaining,c.duration)
            segs.append(Segment(c,d)); remaining-=d; used[i]+=1; last=i
            if len(segs)>100000: raise MixerError("Có quá nhiều đoạn video trong một thành phẩm.")
        jobs.append(Job(song,target,unique_path(folder,stem,reserved),segs))
    return jobs

def dimensions(cfg, clips):
    first=clips[0]; w,h=first.width,first.height
    if abs(first.rotation)%180==90: w,h=h,w
    if cfg["resolution"]!="Original":
        h=int(cfg["resolution"].rstrip("p")); w=int(h*16/9)
    return max(2,w//2*2),max(2,h//2*2),float(rate(str(cfg["fps"])) if cfg["fps"]!="Original" else first.fps) or 30

def fast_compatible(cfg, clips):
    if not cfg["mute"] or not clips: return False
    a=clips[0]; w,h,f=dimensions(cfg,clips)
    return (a.signature and a.signature[0]=="h264" and a.signature[5]=="yuv420p" and bool(a.signature[11])
            and all(c.signature==a.signature and c.rotation==0 and (c.width,c.height)==(w,h) and abs(c.fps-f)<0.001 for c in clips))

def frame_mode_for(cfg, clip, w, h):
    """Frame handling a clip really needs; clips already in the output ratio need none."""
    mode=cfg.get("frame_mode","Fit")
    cw,ch=clip.width,clip.height
    if abs(clip.rotation)%180==90: cw,ch=ch,cw
    if mode not in FRAME_MODES or mode=="Fit" or not cw or not ch or cw*h==ch*w: return "Fit"
    scale=min(w/cw,h/ch)
    # Only rounding pixels would be left as borders: trimming them beats blurring.
    if mode=="Blur" and w-cw*scale<=4 and h-ch*scale<=4: return "Fill"
    return mode

def frame_filter(mode, w, h):
    fit=f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    if mode=="Fill":
        return f"scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={w}:{h}"
    if mode=="Blur":
        # Blurred at quarter size: same look, far cheaper than a full-size blur.
        bw,bh=max(16,w//8*2),max(16,h//8*2); radius=max(2,min(bw,bh)//24)
        return (f"split[rvmbg][rvmfg];[rvmbg]scale={bw}:{bh}:force_original_aspect_ratio=increase:force_divisible_by=2,"
                f"crop={bw}:{bh},format=yuv420p,boxblur=lr={radius}:lp=2:cr={max(1,radius//2)}:cp=2,scale={w}:{h},setsar=1[rvmb];"
                f"[rvmfg]{fit},setsar=1[rvmf];[rvmb][rvmf]overlay=(W-w)/2:(H-h)/2")
    return f"{fit},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black"

def publish(src, dest):
    """Give a finished file its final name without copying and never overwriting."""
    if os.name=="nt":
        os.rename(src,dest); return  # Windows refuses when dest exists.
    try: os.link(src,dest)
    except FileExistsError: raise
    except OSError:
        # File systems without hard links: exclusive copy.
        with open(dest,"xb") as out:
            try:
                with open(src,"rb") as inp: shutil.copyfileobj(inp,out,1024*1024)
            except BaseException:
                out.close(); Path(dest).unlink(missing_ok=True); raise
    Path(src).unlink(missing_ok=True)

def test_encoder(name):
    try:
        r=subprocess.run([exe("ffmpeg"),"-hide_banner","-v","error","-f","lavfi","-i","color=c=black:s=320x240:r=30","-frames:v","3","-c:v",name,"-pix_fmt","yuv420p","-f","null","-"],capture_output=True,timeout=15,**creation())
        return r.returncode==0
    except (OSError,subprocess.TimeoutExpired,MixerError): return False

def concat_file(path, files):
    # FFmpeg concat quoting, absolute paths with portable slash separators.
    def escaped(p):
        s=Path(p).resolve().as_posix()
        if "\n" in s or "\r" in s: raise MixerError("Tên file chứa ký tự xuống dòng.")
        return "'"+s.replace("'","'\\''")+"'"
    path.write_text("ffconcat version 1.0\n"+"".join("file "+escaped(p)+"\n" for p in files),encoding="utf-8")

class Engine:
    def __init__(self, cache_dir, cancel=None, pause=None, log=lambda s:None, pause_changed=lambda on:None):
        self.cache=Path(cache_dir); self.cache.mkdir(parents=True,exist_ok=True)
        self.cancel=cancel or threading.Event(); self.pause=pause or threading.Event()
        self.log=log; self.pause_changed=pause_changed; self.gpu=None; self.checked_gpu=False

    def checkpoint(self):
        if self.pause.is_set():
            self.pause_changed(True)
            try:
                while self.pause.is_set():
                    if self.cancel.wait(.1): raise Cancelled("Đã dừng.")
            finally: self.pause_changed(False)
        if self.cancel.is_set(): raise Cancelled("Đã dừng.")

    def run(self, args, seconds, progress=lambda x:None):
        self.checkpoint()
        with tempfile.TemporaryDirectory() as td:
            progressfile=Path(td)/"progress"; errorfile=Path(td)/"error"
            cmd=[exe("ffmpeg"),"-hide_banner","-nostdin","-v","error","-y","-progress",str(progressfile),"-stats_period","0.2",*map(str,args)]
            with errorfile.open("wb") as ef:
                proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=ef,**creation())
                try:
                    while proc.poll() is None:
                        if self.cancel.wait(.12):
                            proc.terminate()
                            try: proc.wait(timeout=3)
                            except subprocess.TimeoutExpired: proc.kill(); proc.wait()
                            raise Cancelled("Đã dừng.")
                        if progressfile.exists():
                            try:
                                with progressfile.open("rb") as f:
                                    f.seek(max(0,progressfile.stat().st_size-16384))
                                    lines=f.read().decode("utf-8","ignore")
                                vals=re.findall(r"out_time_us=(\d+)",lines)
                                if vals: progress(min(.99,int(vals[-1])/1e6/max(seconds,.01)))
                            except OSError: pass
                    if proc.returncode: raise MixerError(errorfile.read_text(encoding="utf-8",errors="replace")[-2500:] or "FFmpeg gặp lỗi.")
                    progress(1)
                finally:
                    if proc.poll() is None: proc.kill(); proc.wait()

    def choose(self,cfg,clips):
        choice=cfg["method"]; fast=fast_compatible(cfg,clips)
        if choice=="Fast Mix":
            if not fast: raise MixerError("Fast Mix không tương thích: cần H.264 đồng nhất, đúng kích thước/FPS và tắt âm thanh gốc. Hãy chọn Auto.")
            return "copy"
        if choice=="Auto" and fast: return "copy"
        if choice in ("Auto","GPU Render"):
            if not self.checked_gpu:
                self.gpu=next((x for x in ("h264_nvenc","h264_amf","h264_qsv") if test_encoder(x)),None); self.checked_gpu=True
            if self.gpu: return self.gpu
            if choice=="GPU Render": raise MixerError("Không có bộ mã hóa GPU hoạt động. Chọn Auto hoặc CPU Render.")
        return "libx264"

    def prepared(self,seg,cfg,encoder,shape,work,progress):
        c=seg.clip; w,h,fps=shape
        st=c.path.stat()
        cut=seg.duration<c.duration-.0001
        # A partial rendered segment is re-encoded to the nearest output frame.
        d=c.duration if encoder=="copy" else math.ceil(seg.duration*fps-1e-7)/fps
        mode="Fit" if encoder=="copy" else frame_mode_for(cfg,c,w,h)
        # "Fit" keeps its previous key so caches from older versions stay valid.
        ident=(str(c.path),st.st_mtime_ns,st.st_size,encoder,shape,cfg["mute"],round(d,6),"v4")+(() if mode=="Fit" else (mode,))
        key=hashlib.sha256(repr(ident).encode()).hexdigest()
        folder=self.cache if cfg.get("cache") and not cut else work
        dest=folder/(key+".mp4")
        if dest.exists() and dest.stat().st_size>0: progress(1); return dest
        tmp=folder/(key+".partial.mp4")
        args=["-i",c.path]
        if encoder=="copy": args+=["-map","0:v:0","-an","-c:v","copy","-map_metadata","-1","-avoid_negative_ts","make_zero"]
        else:
            if not cfg["mute"] and not c.audio: args+=["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
            args+=["-map","0:v:0","-vf",f"{frame_filter(mode,w,h)},setsar=1,fps={fps:.8g},format=yuv420p,tpad=stop_mode=clone:stop_duration=1",
                   "-c:v",encoder,"-pix_fmt","yuv420p","-g",str(max(1,round(fps*2))),"-bf","0","-video_track_timescale","90000"]
            if encoder=="libx264": args+=["-preset","veryfast","-crf","18","-threads","4"]
            elif encoder=="h264_nvenc": args+=["-preset","p4","-rc","vbr","-cq","19","-b:v","0"]
            else: args+=["-b:v","8M" if h<=1080 else "24M"]
            if cfg["mute"]: args+=["-an"]
            else: args+=["-map","0:a:0" if c.audio else "1:a:0","-af","aresample=48000,apad","-c:a","aac","-ar","48000","-ac","2","-b:a","192k"]
            args+=["-t",f"{d:.6f}","-map_metadata","-1"]
        try:
            self.run([*args,tmp],d,progress); os.replace(tmp,dest)
        finally: tmp.unlink(missing_ok=True)
        return dest

    def render(self,job,cfg,progress=lambda x:None,on_encoder=lambda name:None):
        try:
            return self._render(job,cfg,progress,on_encoder)
        except Cancelled:
            raise
        except MixerError as ex:
            if cfg["method"]=="Auto" and fast_compatible(cfg,[s.clip for s in job.segments]) and not job.output.exists():
                self.log(f"Fast Mix gặp lỗi ({ex}). Thử lại bằng CPU.")
                return self._render(job,dict(cfg,method="CPU Render"),progress,on_encoder)
            raise

    def _render(self,job,cfg,progress=lambda x:None,on_encoder=lambda name:None):
        self.checkpoint()
        clips=[s.clip for s in job.segments]; encoder=self.choose(cfg,clips); on_encoder(encoder)
        self.log(f"{job.output.name}: {encoder} — "+("source tương thích, không mã hóa lại" if encoder=="copy" else "chuẩn hóa khung hình trước khi ghép"))
        shape=dimensions(cfg,clips)
        job.output.parent.mkdir(parents=True,exist_ok=True)
        if job.output.exists(): raise MixerError("File đầu ra đã tồn tại; không ghi đè.")
        # Beside the output (same drive) so the finished file only needs a rename.
        output=job.output.parent/f".rvm-{uuid.uuid4().hex}.partial.mp4"
        try: return self._assemble(job,cfg,encoder,shape,output,progress,on_encoder)
        finally: output.unlink(missing_ok=True)

    def _assemble(self,job,cfg,encoder,shape,output,progress,on_encoder):
        with tempfile.TemporaryDirectory(prefix="rvm-",dir=job.output.parent) as td:
            work=Path(td)
            files=[]; total=len(job.segments)
            for i,seg in enumerate(job.segments):
                self.checkpoint()
                try: p=self.prepared(seg,cfg,encoder,shape,work,lambda v:progress((i+v)/total*.80))
                except MixerError:
                    if encoder not in ("copy","libx264") and cfg["method"]=="Auto" and not isinstance(__import__("sys").exc_info()[1],Cancelled):
                        self.log("GPU không xử lý được source này. Chuyển toàn bộ job sang CPU.")
                        cpu=dict(cfg,method="CPU Render")
                        return self.render(job,cpu,progress,on_encoder)
                    raise
                files.append(p)
            concat=work/"list.ffconcat"; concat_file(concat,files)
            args=["-f","concat","-safe","0","-i",concat]
            if job.music:
                if cfg["short_music"]=="Loop" and job.music.duration<job.duration: args+=["-stream_loop","-1"]
                args+=["-i",job.music.path]
            args+=["-map","0:v:0","-c:v","copy"]
            mv=max(0,min(200,num(cfg.get("music_volume"),100)))/100
            sv=max(0,min(200,num(cfg.get("source_volume"),30)))/100
            if job.music and not cfg["mute"]:
                args+=["-filter_complex",f"[0:a:0]volume={sv},apad[a];[1:a:0]volume={mv},aresample=48000,apad[b];[a][b]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[aout]","-map","[aout]","-c:a","aac","-b:a","192k","-ar","48000","-ac","2"]
            elif job.music:
                args+=["-map","1:a:0","-af",f"volume={mv},apad","-c:a","aac","-b:a","192k","-ar","48000","-ac","2"]
            elif not cfg["mute"]:
                args+=["-map","0:a:0","-af",f"volume={sv},apad","-c:a","aac","-b:a","192k","-ar","48000","-ac","2"]
            else: args+=["-an"]
            args+=["-t",f"{job.duration:.6f}","-movflags","+faststart","-map_metadata","-1",output]
            self.run(args,job.duration,lambda v:progress(.8+.19*v)); self.checkpoint()
            actual=probe(output).duration
            if abs(actual-job.duration)>.5: raise MixerError(f"Đầu ra lệch thời lượng: {actual:.2f}s / {job.duration:.2f}s.")
            # Never overwrites, even if another app creates the file after planning.
            publish(output,job.output)
            progress(1)
        return encoder
