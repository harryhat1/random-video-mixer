"""Vietnamese desktop GUI for Random Video Mixer."""
from __future__ import annotations
import datetime as dt
import json, os, queue, shutil, subprocess, threading, tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, simpledialog
from . import engine as e

METHODS={
 "Auto":"Tự kiểm tra source và phần cứng: ưu tiên Fast Mix, sau đó GPU, cuối cùng CPU. GPU lỗi sẽ thử lại bằng CPU.",
 "Fast Mix":"Ghép không mã hóa lại hình ảnh. Rất nhanh, giữ chất lượng gốc. Cần H.264 đồng nhất, đúng kích thước/FPS, tắt âm gốc. Điểm cắt cuối có thể lệch vài khung hình.",
 "GPU Render":"Mã hóa H.264 bằng NVIDIA NVENC, AMD AMF hoặc Intel Quick Sync. Hữu ích khi source khác thông số. Tốc độ và chất lượng phụ thuộc GPU.",
 "CPU Render":"Mã hóa H.264 bằng libx264 trên CPU. Tương thích rộng, thường chậm hơn GPU; có thể chạy khi không có GPU chuyên dụng."}
RANDOM={"Normal":"Xáo trộn độc lập từng video, không lặp trong một vòng source.",
        "Smart":"Ưu tiên clip ít được dùng, kể cả lịch sử trước đó nếu đã bật lưu.",
        "Unique":"Dùng hết kho trước khi tái sử dụng clip trong cùng batch."}
ACCENTS={"Purple":"#8064ef","Blue":"#3478d7","Teal":"#159c89","Orange":"#c77530","Pink":"#d25c95","Slate":"#64748b"}
def fmt(n):
    if not n: return "00:00:00"
    n=round(n); return f"{n//3600:02}:{n%3600//60:02}:{n%60:02}"
def open_path(path):
    p=Path(path)
    if not p.exists(): messagebox.showwarning("Không tìm thấy",str(p)); return
    if os.name=="nt": os.startfile(str(p))
    else: subprocess.Popen(["xdg-open",str(p)])

class App:
    def __init__(self,root):
        self.root=root; self.data=e.settings_path(); self.statefile=self.data/"settings.json"
        raw=e.load_json(self.statefile,{})
        if not isinstance(raw,dict): raw={}
        self.cfg={**e.DEFAULTS,**raw}
        if not self.cfg["restore_music"]: self.cfg["music"]=[]; self.cfg["selected"]=[]
        self.source=list(self.cfg["source"]); self.music=list(self.cfg["music"]); self.selected=set(self.cfg["selected"])
        self.usage=e.load_json(self.data/"usage.json",{}); self.history=e.load_json(self.data/"history.json",[])
        self.presets=e.load_json(self.data/"presets.json",{})
        self.v={k:(tk.BooleanVar(master=root,value=v) if isinstance(v,bool) else tk.StringVar(master=root,value=str(v))) for k,v in self.cfg.items() if k not in ("source","music","selected","geometry")}
        self.events=queue.Queue(); self.cancel=threading.Event(); self.pause=threading.Event()
        self.busy=False; self.scan_id=0; self.jobs=[]; self.tracks={}; self.music_errors={}; self.save_after=None
        self.root.title("Random Video Mixer  •  v"+e.VERSION)
        try: self.root.geometry(self.cfg["geometry"])
        except tk.TclError: self.root.geometry("1320x850")
        self.root.minsize(950,670)
        self.style=ttk.Style(root); self.style.theme_use("clam")
        self.theme()
        self.build()
        for key,var in self.v.items(): var.trace_add("write",lambda *_ ,k=key:self.changed(k))
        self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.root.after(100,self.poll)
        self.refresh_source(); self.refresh_music()

    def theme(self):
        mode=self.v["theme"].get()
        light=mode=="Light"
        if mode=="System" and os.name=="nt":
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                    light=bool(winreg.QueryValueEx(k,"AppsUseLightTheme")[0])
            except OSError: pass
        self.bg="#edf0f5" if light else "#10131b"; self.panel_bg="#ffffff" if light else "#1a1f2c"
        self.fg="#202735" if light else "#eef1f8"; self.muted="#59677d" if light else "#aab5ca"
        self.field_bg="#f4f6fa" if light else "#222a3b"; self.accent=ACCENTS.get(self.v["accent"].get(),"#8064ef")
        s=self.style; self.root.configure(bg=self.bg)
        s.configure(".",background=self.bg,foreground=self.fg,font=("Segoe UI",10),borderwidth=0)
        s.configure("TFrame",background=self.bg); s.configure("Panel.TFrame",background=self.panel_bg)
        s.configure("TLabel",background=self.bg,foreground=self.fg)
        s.configure("Panel.TLabel",background=self.panel_bg,foreground=self.fg)
        s.configure("Muted.TLabel",background=self.panel_bg,foreground=self.muted,font=("Segoe UI",9))
        s.configure("Title.TLabel",background=self.bg,foreground=self.fg,font=("Segoe UI",24,"bold"))
        s.configure("Section.TLabel",background=self.panel_bg,foreground=self.fg,font=("Segoe UI",13,"bold"))
        s.configure("TButton",background=self.field_bg,foreground=self.fg,padding=(11,7))
        s.map("TButton",background=[("active",self.accent),("disabled",self.panel_bg)],foreground=[("active","white"),("disabled",self.muted)])
        s.configure("Accent.TButton",background=self.accent,foreground="white",font=("Segoe UI",11,"bold"),padding=10)
        s.map("Accent.TButton",background=[("active",self.accent),("disabled",self.field_bg)],foreground=[("disabled",self.muted)])
        s.configure("TCheckbutton",background=self.panel_bg,foreground=self.fg)
        s.map("TCheckbutton",background=[("active",self.panel_bg)])
        s.configure("TEntry",fieldbackground=self.field_bg,foreground=self.fg,insertcolor=self.fg,padding=5)
        s.configure("TCombobox",fieldbackground=self.field_bg,foreground=self.fg,arrowcolor=self.fg,padding=5)
        s.map("TCombobox",fieldbackground=[("readonly",self.field_bg)],foreground=[("readonly",self.fg)])
        self.root.option_add("*TCombobox*Listbox.background",self.field_bg)
        self.root.option_add("*TCombobox*Listbox.foreground",self.fg)
        s.configure("Treeview",background=self.field_bg,fieldbackground=self.field_bg,foreground=self.fg,rowheight=29)
        s.configure("Treeview.Heading",background=self.panel_bg,foreground=self.fg,font=("Segoe UI",9,"bold"),padding=6)
        s.map("Treeview",background=[("selected",self.accent)],foreground=[("selected","white")])
        s.configure("TNotebook",background=self.bg,borderwidth=0)
        s.configure("TNotebook.Tab",background=self.panel_bg,foreground=self.muted,padding=(17,10))
        s.map("TNotebook.Tab",background=[("selected",self.accent)],foreground=[("selected","white")])
        s.configure("Horizontal.TProgressbar",background=self.accent,troughcolor=self.field_bg,thickness=9)
        if hasattr(self,"logbox"): self.logbox.configure(bg=self.field_bg,fg=self.fg,insertbackground=self.fg)
        if hasattr(self,"scroll_canvas"): self.scroll_canvas.configure(bg=self.bg)

    def current(self):
        return {**e.DEFAULTS,**{k:v.get() for k,v in self.v.items()},"source":self.source[:],"music":self.music[:],"selected":sorted(self.selected),"geometry":self.root.geometry()}
    def save(self,force=False):
        self.save_after=None
        if force or self.v["autosave"].get():
            e.save_json(self.statefile,self.current())
    def changed(self,k):
        if k in ("theme","accent"): self.theme()
        if k=="autosave": self.save(True)
        if k=="method" and hasattr(self,"method_hint"): self.method_hint.configure(text=METHODS.get(self.v[k].get(),""))
        if k=="random_mode" and hasattr(self,"random_hint"): self.random_hint.configure(text=RANDOM.get(self.v[k].get(),""))
        if k=="recursive" and hasattr(self,"source_info"): self.refresh_source(); self.refresh_music()
        if k in ("use_music","duration_mode","count","hours","minutes","seconds") and hasattr(self,"summary"): self.update_summary()
        if self.save_after: self.root.after_cancel(self.save_after)
        self.save_after=self.root.after(350,self.save)
    def panel(self,parent,title,subtitle=None):
        box=ttk.Frame(parent,style="Panel.TFrame",padding=14)
        ttk.Label(box,text=title,style="Section.TLabel").pack(anchor="w",pady=(0,4))
        if subtitle: ttk.Label(box,text=subtitle,style="Muted.TLabel",wraplength=520).pack(anchor="w",pady=(0,8))
        return box
    def label(self,p,text,muted=False):
        return ttk.Label(p,text=text,style="Muted.TLabel" if muted else "Panel.TLabel")
    def field(self,p,key,values=None):
        if values is None: return ttk.Entry(p,textvariable=self.v[key])
        return ttk.Combobox(p,textvariable=self.v[key],values=values,state="readonly")
    def row(self,p,title,key,values=None):
        row=ttk.Frame(p,style="Panel.TFrame"); row.pack(fill="x",pady=3)
        self.label(row,title).pack(side="left")
        w=self.field(row,key,values); w.pack(side="right",fill="x",expand=True,padx=(12,0))
        return w
    def check(self,p,title,key):
        b=ttk.Checkbutton(p,text=title,variable=self.v[key]); b.pack(anchor="w",pady=2); return b
    def buttons(self,p,items):
        row=ttk.Frame(p,style="Panel.TFrame"); row.pack(fill="x",pady=5)
        for title,func in items: ttk.Button(row,text=title,command=func).pack(side="left",padx=(0,5))
        return row
    def tree(self,p,cols,widths,height=7):
        wrap=ttk.Frame(p,style="Panel.TFrame"); wrap.pack(fill="both",expand=True,pady=5)
        t=ttk.Treeview(wrap,columns=cols,show="headings",height=height,selectmode="extended")
        for c,w in zip(cols,widths): t.heading(c,text=c); t.column(c,width=w,minwidth=55,stretch=True)
        sc=ttk.Scrollbar(wrap,orient="vertical",command=t.yview); t.configure(yscrollcommand=sc.set)
        t.pack(side="left",fill="both",expand=True); sc.pack(side="right",fill="y"); return t

    def build(self):
        base=ttk.Frame(self.root,padding=16); base.pack(fill="both",expand=True)
        top=ttk.Frame(base); top.pack(fill="x",pady=(0,12))
        ttk.Label(top,text="Random Video Mixer",style="Title.TLabel").pack(side="left")
        ttk.Label(top,text="WINDOWS DESKTOP  /  v"+e.VERSION,foreground=self.muted).pack(side="right")
        self.tabs=ttk.Notebook(base); self.tabs.pack(fill="both",expand=True)
        self.create=ttk.Frame(self.tabs,padding=8); self.queue_tab=ttk.Frame(self.tabs,padding=10)
        self.hist_tab=ttk.Frame(self.tabs,padding=10); self.preset_tab=ttk.Frame(self.tabs,padding=10)
        self.settings_tab=ttk.Frame(self.tabs,padding=10); self.about_tab=ttk.Frame(self.tabs,padding=10)
        for page,title in [(self.create,"Tạo video"),(self.queue_tab,"Hàng đợi"),(self.hist_tab,"Lịch sử"),(self.preset_tab,"Preset"),(self.settings_tab,"Cài đặt"),(self.about_tab,"Giới thiệu")]: self.tabs.add(page,text=title)
        footer=ttk.Frame(self.create); footer.pack(side="bottom",fill="x",pady=(8,0))
        self.summary=ttk.Label(footer,text="Chọn source và nhạc để bắt đầu"); self.summary.pack(side="left")
        self.preview_btn=ttk.Button(footer,text="Xem trước / lập hàng đợi",command=lambda:self.prepare(False)); self.preview_btn.pack(side="right",padx=6)
        self.start_btn=ttk.Button(footer,text="Bắt đầu xuất",style="Accent.TButton",command=lambda:self.prepare(True)); self.start_btn.pack(side="right")
        self.scroll_canvas=tk.Canvas(self.create,bg=self.bg,highlightthickness=0)
        scroll=ttk.Scrollbar(self.create,orient="vertical",command=self.scroll_canvas.yview)
        self.scroll_canvas.configure(yscrollcommand=scroll.set); scroll.pack(side="right",fill="y"); self.scroll_canvas.pack(side="left",fill="both",expand=True)
        content=ttk.Frame(self.scroll_canvas); win=self.scroll_canvas.create_window((0,0),window=content,anchor="nw")
        content.bind("<Configure>",lambda _:self.scroll_canvas.configure(scrollregion=self.scroll_canvas.bbox("all")))
        self.scroll_canvas.bind("<Configure>",lambda ev:self.scroll_canvas.itemconfigure(win,width=ev.width))
        def wheel(ev):
            if self.tabs.select()==str(self.create) and not isinstance(ev.widget,ttk.Treeview): self.scroll_canvas.yview_scroll(-int(ev.delta/120),"units")
        self.root.bind_all("<MouseWheel>",wheel)
        content.columnconfigure(0,weight=5,uniform="cols"); content.columnconfigure(1,weight=4,uniform="cols")
        left=ttk.Frame(content); left.grid(row=0,column=0,sticky="nsew",padx=(0,7))
        right=ttk.Frame(content); right.grid(row=0,column=1,sticky="nsew",padx=(7,0))
        src=self.panel(left,"Nguồn video","Thêm thư mục hoặc từng clip. Video nguồn luôn được giữ nguyên."); src.pack(fill="x",pady=(0,8))
        self.buttons(src,[("+ File",self.add_source_files),("+ Thư mục",self.add_source_folder),("Xóa danh sách",self.clear_source)])
        self.source_tree=self.tree(src,("Đường dẫn nguồn",),(400,),3)
        self.source_info=self.label(src,"0 source",True); self.source_info.pack(anchor="w")
        self.check(src,"Quét cả thư mục con","recursive")
        music=self.panel(left,"Danh sách nhạc","Tích chọn đúng bài muốn dùng. Mỗi bài tạo một video riêng."); music.pack(fill="both",expand=True)
        self.check(music,"Sử dụng nhạc nền","use_music")
        self.buttons(music,[("+ File nhạc",self.add_music_files),("+ Thư mục",self.add_music_folder),("Xóa danh sách",self.clear_music)])
        self.search=tk.StringVar(master=self.root); ttk.Entry(music,textvariable=self.search).pack(fill="x",pady=4)
        self.search.trace_add("write",lambda *_:self.draw_tracks())
        self.label(music,"Tìm theo tên bài hoặc đường dẫn",True).pack(anchor="w")
        self.music_tree=self.tree(music,("Chọn","Tên bài","Thời lượng"),(52,300,90),10)
        self.music_tree.bind("<Button-1>",self.toggle_click); self.music_tree.bind("<space>",self.toggle_keyboard)
        self.music_tree.bind("<Double-Button-1>",lambda ev:self.toggle_keyboard(ev) if self.music_tree.identify_column(ev.x)!="#1" else None)
        self.buttons(music,[("Chọn tất cả (lọc)",lambda:self.select_all(True)),("Bỏ chọn (lọc)",lambda:self.select_all(False)),("Bỏ chọn toàn bộ",self.deselect_all),("Quét lại",self.refresh_music)])
        self.music_status=self.label(music,"0 bài",True); self.music_status.pack(anchor="w",pady=4)
        timing=self.panel(right,"Thời lượng & xáo trộn"); timing.pack(fill="x",pady=(0,8))
        self.row(timing,"Thời lượng","duration_mode",["music","custom"])
        self.label(timing,"music = Theo nhạc · custom = Tùy chỉnh",True).pack(anchor="w")
        line=ttk.Frame(timing,style="Panel.TFrame"); line.pack(fill="x",pady=4)
        for title,key in [("Giờ","hours"),("Phút","minutes"),("Giây","seconds")]:
            col=ttk.Frame(line,style="Panel.TFrame"); col.pack(side="left",fill="x",expand=True,padx=(0,4))
            self.label(col,title,True).pack(anchor="w"); self.field(col,key).pack(fill="x")
        self.row(timing,"Số phiên bản / bài","count")
        self.row(timing,"Chế độ random","random_mode",list(RANDOM))
        self.random_hint=self.label(timing,RANDOM.get(self.v["random_mode"].get(),""),True); self.random_hint.configure(wraplength=430); self.random_hint.pack(anchor="w")
        self.check(timing,"Lặp khi dùng hết kho source","repeat")
        self.check(timing,"Tắt âm thanh gốc của video","mute")
        self.row(timing,"Nhạc ngắn hơn video","short_music",["Loop","Silence"])
        self.label(timing,"Loop = Lặp nhạc · Silence = Im lặng phần dư",True).pack(anchor="w")
        self.row(timing,"Âm lượng nhạc (%)","music_volume")
        self.row(timing,"Âm lượng source (%)","source_volume")
        out=self.panel(right,"Xuất video","MP4 · H.264 · Ghép nối trực tiếp, không chuyển cảnh."); out.pack(fill="x")
        self.row(out,"Độ phân giải","resolution",["Original","720p","1080p","1440p","2160p"])
        self.row(out,"FPS","fps",["Original","24","25","30","50","60"])
        self.row(out,"Phương thức xử lý","method",list(METHODS))
        self.method_hint=self.label(out,METHODS.get(self.v["method"].get(),""),True); self.method_hint.configure(wraplength=430); self.method_hint.pack(anchor="w",pady=(2,5))
        self.row(out,"Đặt tên","naming",["Original","Prefix","Suffix","Both","Number"])
        hint=self.label(out,"Original = Tên nhạc · Prefix/Suffix = Tiền/Hậu tố · Number = Đánh số",True); hint.configure(wraplength=430); hint.pack(anchor="w")
        self.row(out,"Tiền tố","prefix"); self.row(out,"Hậu tố","suffix")
        self.label(out,"Thư mục thành phẩm").pack(anchor="w",pady=(4,0))
        l=ttk.Frame(out,style="Panel.TFrame"); l.pack(fill="x")
        self.field(l,"output").pack(side="left",fill="x",expand=True); ttk.Button(l,text="Chọn",command=self.choose_output).pack(side="right",padx=(5,0))
        self.label(out,"Tự thêm số nếu trùng tên; không ghi đè file cũ.",True).pack(anchor="w",pady=(5,0))
        self.build_queue(); self.build_history(); self.build_presets(); self.build_settings(); self.build_about()
        if hasattr(self.root,"drop_target_register"):
            from tkinterdnd2 import DND_FILES
            for tree,kind in ((self.source_tree,"video"),(self.music_tree,"audio")):
                tree.drop_target_register(DND_FILES); tree.dnd_bind("<<Drop>>",lambda ev,k=kind:self.drop_paths(ev,k))
    def drop_paths(self,event,kind):
        paths=[p for p in self.root.tk.splitlist(event.data) if Path(p).is_dir() or Path(p).suffix.lower() in (e.VIDEO_EXT if kind=="video" else e.AUDIO_EXT)]
        if kind=="video": self.add_paths(self.source,paths); self.refresh_source()
        else: self.add_paths(self.music,paths); self.refresh_music(True)
    def choose_output(self):
        p=filedialog.askdirectory(initialdir=self.v["output"].get() or None)
        if p: self.v["output"].set(p)
    def add_paths(self,target,paths):
        for p in paths:
            if p not in target: target.append(p)
        self.save()
    def add_source_files(self):
        self.add_paths(self.source,filedialog.askopenfilenames(filetypes=[("Video"," ".join("*"+x for x in sorted(e.VIDEO_EXT))),("All","*.*")])); self.refresh_source(); self.save()
    def add_source_folder(self):
        p=filedialog.askdirectory()
        if p: self.add_paths(self.source,[p]); self.refresh_source(); self.save()
    def clear_source(self):
        self.source=[]; self.refresh_source(); self.save()
    def refresh_source(self):
        self.source_tree.delete(*self.source_tree.get_children())
        for p in self.source: self.source_tree.insert("","end",values=(p+(" [Không tồn tại]" if not Path(p).exists() else ""),))
        self.source_info.configure(text=f"{len(self.source)} đường dẫn nguồn · kiểm tra clip khi lập hàng đợi")
    def add_music_files(self):
        paths=filedialog.askopenfilenames(filetypes=[("Music"," ".join("*"+x for x in sorted(e.AUDIO_EXT))),("All","*.*")])
        if paths: self.add_paths(self.music,paths); self.refresh_music(True)
    def add_music_folder(self):
        p=filedialog.askdirectory()
        if p: self.add_paths(self.music,[p]); self.refresh_music(True)
    def clear_music(self):
        self.music=[]; self.selected.clear(); self.tracks={}; self.music_errors={}; self.scan_id+=1; self.draw_tracks(); self.save()
    def refresh_music(self,auto_select=False):
        self.scan_id+=1; token=self.scan_id
        paths=self.music[:]; recursive=self.v["recursive"].get(); previous=set(self.tracks)
        self.music_status.configure(text="Đang quét nhạc...")
        def worker():
            try:
                files=e.scan(paths,e.AUDIO_EXT,recursive)
                result={}; errors={}
                for p in files:
                    try: result[str(p)]=e.probe(p,"audio")
                    except Exception as ex: errors[str(p)]=str(ex)
                self.events.put(("music",(token,result,errors,auto_select,previous)))
            except Exception as ex: self.events.put(("music",(token,{},{"scan":str(ex)},False,previous)))
        threading.Thread(target=worker,daemon=True).start()
    def visible_tracks(self):
        q=self.search.get().casefold()
        return [p for p in self.tracks if q in p.casefold()]
    def draw_tracks(self):
        old=self.music_tree.yview(); self.music_tree.delete(*self.music_tree.get_children()); self.track_ids={}
        for i,p in enumerate(self.visible_tracks()):
            iid=str(i); self.track_ids[iid]=p
            self.music_tree.insert("","end",iid=iid,values=("☑" if p in self.selected else "☐",Path(p).name,fmt(self.tracks[p].duration)))
        if old: self.music_tree.yview_moveto(old[0])
        self.music_status.configure(text=f"{len(self.selected & self.tracks.keys())}/{len(self.tracks)} bài đã chọn  ·  {len(self.music_errors)} lỗi / không đọc được")
        self.update_summary()
    def toggle_click(self,ev):
        if self.music_tree.identify_column(ev.x)=="#1":
            iid=self.music_tree.identify_row(ev.y)
            if iid in self.track_ids: self.toggle([iid]); return "break"
    def toggle_keyboard(self,ev):
        self.toggle(self.music_tree.selection()); return "break"
    def toggle(self,ids):
        for iid in ids:
            p=self.track_ids.get(iid)
            if p: self.selected.symmetric_difference_update([p])
        self.draw_tracks(); self.save()
    def select_all(self,on):
        visible=set(self.visible_tracks())
        if on: self.selected.update(visible)
        else: self.selected.difference_update(visible)
        self.draw_tracks(); self.save()
    def deselect_all(self):
        self.selected.clear(); self.draw_tracks(); self.save()
    def update_summary(self):
        try:
            cfg=self.current(); n=max(1,int(cfg["count"]))
            songs=[self.tracks[p] for p in self.selected if p in self.tracks]
            count=len(songs)*n if cfg["use_music"] else n
            seconds=sum(x.duration for x in songs)*n if cfg["use_music"] and cfg["duration_mode"]=="music" else e.duration_value(cfg)*count
            self.summary.configure(text=f"{count} video dự kiến   ·   Tổng thời lượng {fmt(seconds)}")
        except Exception: self.summary.configure(text="Kiểm tra thời lượng / số phiên bản")
    def build_queue(self):
        panel=self.panel(self.queue_tab,"Hàng đợi xuất video","Lập kế hoạch trước khi xử lý. Tạm dừng sau đoạn đang chạy; Dừng hủy tác vụ hiện tại."); panel.pack(fill="both",expand=True)
        self.queue_tree=self.tree(panel,("Tên thành phẩm","Thời lượng","Source","Tiến độ","Trạng thái"),(300,95,75,85,220),9)
        self.progress=ttk.Progressbar(panel,maximum=100); self.progress.pack(fill="x",pady=(6,3))
        self.qstatus=self.label(panel,"Chưa có hàng đợi",True); self.qstatus.pack(anchor="w")
        self.buttons(panel,[("Chạy hàng đợi",self.start_queue),("Tạm dừng / Tiếp tục",self.toggle_pause),("Dừng",self.stop),("Mở output",lambda:open_path(self.v["output"].get())),("Lưu nhật ký",self.export_log)])
        self.logbox=tk.Text(panel,height=8,wrap="word",bg=self.field_bg,fg=self.fg,font=("Consolas",9),relief="flat")
        self.logbox.pack(fill="both",expand=True)
    def build_history(self):
        p=self.panel(self.hist_tab,"Lịch sử xuất video","Lịch sử chỉ lưu cục bộ. Không xóa video khi xóa lịch sử."); p.pack(fill="both",expand=True)
        self.hist_tree=self.tree(p,("Thời gian","Video","Thời lượng","Phương thức"),(155,410,95,130),15)
        self.buttons(p,[("Mở video đã chọn",self.open_history),("Xóa lịch sử",self.clear_history)])
        self.draw_history()
    def draw_history(self):
        self.hist_tree.delete(*self.hist_tree.get_children())
        for i,r in enumerate(reversed(self.history[-5000:])):
            self.hist_tree.insert("","end",iid=str(i),values=(r.get("time",""),r.get("output",""),fmt(r.get("duration",0)),r.get("encoder","")))
    def open_history(self):
        sel=self.hist_tree.selection()
        if sel: open_path(self.hist_tree.item(sel[0],"values")[1])
    def clear_history(self):
        if messagebox.askyesno("Xóa lịch sử","Chỉ xóa lịch sử; không xóa video?"):
            self.history=[]; e.save_json(self.data/"history.json",self.history); self.draw_history()
    def build_presets(self):
        p=self.panel(self.preset_tab,"Preset","Lưu cấu hình riêng theo kênh. Gồm đường dẫn, danh sách nhạc, thông số video và output."); p.pack(fill="both",expand=True)
        self.preset_tree=self.tree(p,("Tên preset","Source","Output"),(180,360,360),13)
        self.buttons(p,[("Lưu preset mới",self.save_preset),("Áp dụng",self.apply_preset),("Xóa preset",self.delete_preset)])
        self.draw_presets()
    def draw_presets(self):
        self.preset_tree.delete(*self.preset_tree.get_children()); self.preset_names=list(sorted(self.presets))
        for i,name in enumerate(self.preset_names):
            c=self.presets[name]; self.preset_tree.insert("","end",iid=str(i),values=(name,"; ".join(c.get("source",[])),c.get("output","")))
    def save_preset(self):
        name=simpledialog.askstring("Preset","Tên preset:",parent=self.root)
        if name and (name not in self.presets or messagebox.askyesno("Preset","Ghi đè preset cùng tên?")):
            self.presets[name]=self.current(); e.save_json(self.data/"presets.json",self.presets); self.draw_presets()
    def chosen_preset(self):
        s=self.preset_tree.selection(); return self.preset_names[int(s[0])] if s else None
    def apply_preset(self):
        name=self.chosen_preset()
        if name: self.apply_config(self.presets[name])
    def delete_preset(self):
        name=self.chosen_preset()
        if name and messagebox.askyesno("Preset",f"Xóa preset {name}?"):
            del self.presets[name]; e.save_json(self.data/"presets.json",self.presets); self.draw_presets()
    def build_settings(self):
        p=self.panel(self.settings_tab,"Cài đặt chung"); p.pack(fill="x")
        self.row(p,"Giao diện","theme",["Light","Dark","System"])
        self.row(p,"Màu chủ đạo","accent",list(ACCENTS))
        for label,key in [("Tự động lưu cấu hình gần nhất","autosave"),("Khôi phục danh sách nhạc khi mở app","restore_music"),("Lưu lịch sử xuất video","save_history"),("Lưu số lượt sử dụng source (Random Smart)","save_usage"),("Thông báo khi hoàn thành batch","notify"),("Cache source đã chuẩn hóa để tăng tốc lần sau","cache")]: self.check(p,label,key)
        hint=self.label(p,"Xử lý tuần tự 1 video/lần để tránh quá tải. Cache có thể chiếm nhiều dung lượng; có thể xóa khi không render.",True); hint.configure(wraplength=700); hint.pack(anchor="w")
        self.buttons(p,[("Lưu ngay",lambda:self.save(True)),("Xuất cấu hình",self.export_config),("Nhập cấu hình",self.import_config),("Mặc định",self.reset),("Mở thư mục data",lambda:open_path(self.data))])
        self.buttons(p,[("Xóa cache",self.clear_cache),("Xóa thống kê source",self.clear_usage)])
    def apply_config(self,raw):
        if self.busy: messagebox.showinfo("Đang xử lý","Dừng batch trước khi nạp cấu hình."); return
        if not isinstance(raw,dict): raise ValueError("Cấu hình không hợp lệ.")
        cfg={**e.DEFAULTS,**raw}
        self.source=list(cfg["source"]); self.music=list(cfg["music"]); self.selected=set(cfg["selected"])
        for k in self.v: self.v[k].set(cfg[k])
        self.refresh_source(); self.refresh_music(); self.save()
    def export_config(self):
        p=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("JSON","*.json")],initialfile="rvm-settings.json")
        if p: e.save_json(p,self.current())
    def import_config(self):
        p=filedialog.askopenfilename(filetypes=[("JSON","*.json")])
        if p:
            try: self.apply_config(json.loads(Path(p).read_text(encoding="utf-8")))
            except Exception as ex: messagebox.showerror("Lỗi cấu hình",str(ex))
    def reset(self):
        if messagebox.askyesno("Mặc định","Đặt lại cấu hình, không xóa lịch sử hoặc video?"): self.apply_config(e.DEFAULTS); self.save(True)
    def clear_cache(self):
        if self.busy: return messagebox.showinfo("Đang xử lý","Không xóa cache khi đang xuất.")
        if messagebox.askyesno("Cache","Xóa các clip đã chuẩn hóa? Không xóa source gốc."):
            shutil.rmtree(self.data/"cache",ignore_errors=True)
    def clear_usage(self):
        if self.busy: return messagebox.showinfo("Đang xử lý","Không xóa khi đang xuất.")
        if messagebox.askyesno("Thống kê","Đặt lượt dùng source về 0?"):
            self.usage={}; e.save_json(self.data/"usage.json",{})
    def build_about(self):
        p=self.panel(self.about_tab,"Random Video Mixer  •  v"+e.VERSION,"Công cụ ghép video ngẫu nhiên và xuất theo nhạc. Hoạt động offline, xử lý cục bộ."); p.pack(fill="both",expand=True)
        for line in ["Nền tảng: Windows 10 / 11  •  Python + FFmpeg","Video engine: H.264 / MP4  •  FFprobe kiểm tra source","Cách dùng: Thêm source → Thêm và tích nhạc → Chọn thời lượng → Chọn output → Bắt đầu xuất.",
                     "Fast Mix yêu cầu thông số tương thích; Auto chọn GPU hoặc CPU khi cần. Không có hiệu ứng chuyển cảnh.",
                     "Quyền riêng tư: Không gửi video/nhạc lên máy chủ. Lịch sử và cấu hình lưu trên máy.",
                     "Thư viện: Python (PSF), Tcl/Tk, FFmpeg (giấy phép tùy bản FFmpeg cài). Xem README và THIRD_PARTY_NOTICES."]:
            l=self.label(p,line); l.configure(wraplength=850); l.pack(anchor="w",pady=5)
        self.buttons(p,[("Kiểm tra FFmpeg / GPU",self.check_system),("Mở hướng dẫn",lambda:open_path(e.BASE/"README.md")),("Mở thư mục data",lambda:open_path(self.data))])
        self.system_status=self.label(p,"Chưa kiểm tra hệ thống.",True); self.system_status.configure(wraplength=800); self.system_status.pack(anchor="w",pady=10)
    def check_system(self):
        self.system_status.configure(text="Đang kiểm tra bộ mã hóa thực tế...")
        def check():
            try:
                ff=e.exe("ffmpeg"); fp=e.exe("ffprobe")
                vals=[f"FFmpeg: {ff}",f"FFprobe: {fp}"]
                for name in ("libx264","h264_nvenc","h264_amf","h264_qsv"): vals.append(f"{name}: "+("Hoạt động" if e.test_encoder(name) else "Không khả dụng"))
                vals.append(f"Ổ data còn {shutil.disk_usage(self.data).free/1024**3:.1f} GB")
                self.events.put(("system","\n".join(vals)))
            except Exception as ex: self.events.put(("system",str(ex)))
        threading.Thread(target=check,daemon=True).start()
    def export_log(self):
        p=filedialog.asksaveasfilename(defaultextension=".txt",initialfile="rvm-log.txt")
        if p: Path(p).write_text(self.logbox.get("1.0","end"),encoding="utf-8")
    def log(self,s):
        self.logbox.insert("end",dt.datetime.now().strftime("[%H:%M:%S] ")+s+"\n"); self.logbox.see("end")
    def set_busy(self,on):
        self.busy=on
        for b in (self.preview_btn,self.start_btn): b.configure(state="disabled" if on else "normal")
    def prepare(self,auto):
        if self.busy: return
        cfg=self.current()
        try:
            e.exe("ffmpeg"); e.exe("ffprobe")
            if not cfg["source"]: raise e.MixerError("Hãy thêm video source.")
            if not cfg["output"]: raise e.MixerError("Hãy chọn thư mục xuất.")
            # Output cannot be input source itself; nested output is excluded during scan.
            o=Path(cfg["output"]).resolve()
            for p in self.source:
                x=Path(p).resolve()
                if x.is_dir() and (o==x or o in x.parents): raise e.MixerError("Hãy chọn thư mục output riêng, không trùng hoặc chứa thư mục source.")
            if cfg["use_music"] and not self.selected: raise e.MixerError("Hãy tích chọn ít nhất 1 bài hoặc tắt nhạc nền.")
        except Exception as ex: messagebox.showerror("Kiểm tra cấu hình",str(ex)); return
        self.set_busy(True); self.cancel.clear(); self.pause.clear(); self.tabs.select(self.queue_tab)
        self.jobs=[]; self.queue_tree.delete(*self.queue_tree.get_children()); self.qstatus.configure(text="Đang kiểm tra source và lập kế hoạch..."); self.progress["value"]=0
        def prep():
            try:
                clips=[]; errors=0
                for p in e.scan(cfg["source"],e.VIDEO_EXT,cfg["recursive"],cfg["output"]):
                    if self.cancel.is_set(): raise e.Cancelled("Đã dừng.")
                    try: clips.append(e.probe(p))
                    except Exception as ex: errors+=1; self.events.put(("log",f"Bỏ qua {p.name}: {ex}"))
                songs=[]
                if cfg["use_music"]:
                    for p in cfg["selected"]:
                        if self.cancel.is_set(): raise e.Cancelled("Đã dừng.")
                        songs.append(e.probe(p,"audio"))
                jobs=e.plan_jobs(clips,songs,cfg,self.usage if cfg["save_usage"] else {})
                self.events.put(("log",f"{len(clips)} source hợp lệ · {errors} lỗi · {len(jobs)} video"))
                self.events.put(("planned",(jobs,cfg,auto)))
            except Exception as ex: self.events.put(("planerror",str(ex)))
        threading.Thread(target=prep,daemon=True).start()
    def start_queue(self):
        if self.busy or not self.jobs:
            return
        cfg=self.job_cfg; jobs=[(i,j) for i,j in enumerate(self.jobs) if self.queue_tree.set(str(i),"Trạng thái")!="Hoàn thành"]
        if not jobs: return
        self.set_busy(True); self.cancel.clear(); self.pause.clear()
        def work():
            enc=e.Engine(self.data/"cache",self.cancel,self.pause,lambda s:self.events.put(("log",s)))
            done=0
            for i,j in jobs:
                try:
                    enc.checkpoint()
                    self.events.put(("job",(i,0,"Đang xử lý")))
                    result=enc.render(j,cfg,lambda v:self.events.put(("job",(i,v,"Đang xử lý"))))
                    self.events.put(("done",(i,j,result,cfg)))
                except e.Cancelled:
                    self.events.put(("job",(i,0,"Đã dừng"))); break
                except Exception as ex:
                    self.events.put(("log",f"LỖI {j.output.name}: {ex}")); self.events.put(("job",(i,0,"Lỗi - xem nhật ký")))
                finally: done+=1; self.events.put(("total",100*done/len(jobs)))
            self.events.put(("finished",self.cancel.is_set()))
        threading.Thread(target=work,daemon=True).start()
    def toggle_pause(self):
        if self.busy:
            if self.pause.is_set(): self.pause.clear(); self.qstatus.configure(text="Tiếp tục xử lý...")
            else: self.pause.set(); self.qstatus.configure(text="Sẽ tạm dừng sau đoạn đang xử lý.")
    def stop(self):
        if self.busy: self.cancel.set(); self.pause.clear(); self.qstatus.configure(text="Đang dừng...")
    def poll(self):
        try:
            while True:
                kind,data=self.events.get_nowait()
                if kind=="music":
                    token,tracks,errors,auto,prev=data
                    if token!=self.scan_id: continue
                    self.tracks=tracks; self.music_errors=errors; self.selected.intersection_update(tracks)
                    if auto: self.selected.update(set(tracks)-prev)
                    self.draw_tracks(); self.save()
                    for p,err in errors.items(): self.log(f"Nhạc lỗi: {p}: {err}")
                elif kind=="planned":
                    self.jobs,self.job_cfg,auto=data
                    for i,j in enumerate(self.jobs): self.queue_tree.insert("","end",iid=str(i),values=(j.output.name,fmt(j.duration),len(j.segments),"0%","Chờ"))
                    self.set_busy(False); self.qstatus.configure(text=f"{len(self.jobs)} video đã lập kế hoạch")
                    if auto: self.start_queue()
                elif kind=="planerror":
                    self.set_busy(False); self.qstatus.configure(text=data); self.log(data); messagebox.showwarning("Không thể lập kế hoạch",data)
                elif kind=="log": self.log(data)
                elif kind=="system": self.system_status.configure(text=data)
                elif kind=="job":
                    i,v,s=data; self.queue_tree.set(str(i),"Tiến độ",f"{v*100:.0f}%"); self.queue_tree.set(str(i),"Trạng thái",s)
                elif kind=="done":
                    i,j,enc,cfg=data; self.queue_tree.set(str(i),"Tiến độ","100%"); self.queue_tree.set(str(i),"Trạng thái","Hoàn thành")
                    self.log("Hoàn thành: "+str(j.output))
                    if cfg["save_history"]:
                        self.history.append(dict(time=dt.datetime.now().isoformat(timespec="seconds"),output=str(j.output),duration=j.duration,encoder=enc)); e.save_json(self.data/"history.json",self.history); self.draw_history()
                    if cfg["save_usage"]:
                        for s in j.segments: p=str(s.clip.path); self.usage[p]=self.usage.get(p,0)+1
                        e.save_json(self.data/"usage.json",self.usage)
                elif kind=="total": self.progress["value"]=data
                elif kind=="finished":
                    self.set_busy(False)
                    completed=sum(self.queue_tree.set(i,"Trạng thái")=="Hoàn thành" for i in self.queue_tree.get_children())
                    s=f"{'Đã dừng' if data else 'Đã xử lý'} · {completed}/{len(self.jobs)} video hoàn thành."
                    self.qstatus.configure(text=s); self.log(s)
                    if self.v["notify"].get(): messagebox.showinfo("Random Video Mixer",s)
        except queue.Empty: pass
        finally: self.root.after(100,self.poll)
    def close(self):
        if self.busy:
            if not messagebox.askyesno("Đang xử lý","Dừng batch rồi đóng app?"): return
            self.stop(); self.root.after(150,self.close_when_idle); return
        self.save(); self.root.destroy()
    def close_when_idle(self):
        if self.busy: self.root.after(150,self.close_when_idle)
        else: self.save(); self.root.destroy()

def make_root():
    try:
        from tkinterdnd2 import TkinterDnD
        root=TkinterDnD.Tk()
    except (ImportError,RuntimeError,tk.TclError): root=tk.Tk()
    return root

def smoke_test(result_path):
    """Exercise the actual GUI in the packaged Windows application without touching user settings."""
    import tempfile, traceback
    result=Path(result_path).resolve()
    root=None
    original_settings_path=e.settings_path
    try:
        with tempfile.TemporaryDirectory(prefix="rvm-smoke-") as td:
            e.settings_path=lambda:Path(td)
            root=make_root()
            root.withdraw()
            errors=[]
            root.report_callback_exception=lambda typ, value, tb:errors.append("".join(traceback.format_exception(typ,value,tb)))
            app=App(root)
            root.update()
            assert len(app.tabs.tabs())==6, "Missing application tabs"
            for theme in ("Light","Dark","System"):
                app.v["theme"].set(theme)
                for tab in app.tabs.tabs():
                    app.tabs.select(tab); root.update()
            app.v["method"].set("CPU Render")
            root.update()
            assert app.method_hint.cget("text")==METHODS["CPU Render"]
            assert callable(app.panel) and callable(app.field)
            app.save(True)
            assert e.load_json(app.statefile,{})["method"]=="CPU Render"
            assert not errors, "\n".join(errors)
            root.destroy(); root=None
            result.write_text("PASS: 6 tabs, themes, settings, processing description, packaged GUI startup.\n",encoding="utf-8")
    except BaseException:
        result.write_text(traceback.format_exc(),encoding="utf-8")
        raise
    finally:
        e.settings_path=original_settings_path
        if root is not None:
            try: root.destroy()
            except tk.TclError: pass

def main():
    import sys
    if len(sys.argv)==3 and sys.argv[1]=="--smoke-test":
        try: smoke_test(sys.argv[2])
        except BaseException: raise SystemExit(1)
        return
    root=make_root()
    App(root); root.mainloop()
