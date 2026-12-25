"""Random Video Mixer — Qt desktop interface."""
from __future__ import annotations

import datetime as dt
import json
import os
import queue
import re
import shutil
import threading
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, QSize
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPalette, QIcon, QPixmap, QPainter, QPen, QPolygonF, QWheelEvent
from PySide6.QtCore import QPoint, QPointF
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QCheckBox,
    QRadioButton, QButtonGroup, QComboBox, QLineEdit, QSpinBox, QSlider, QGroupBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView, QScrollArea,
    QHBoxLayout, QVBoxLayout, QGridLayout, QStackedWidget, QProgressBar,
    QPlainTextEdit, QFileDialog, QMessageBox, QInputDialog, QSizePolicy, QGraphicsOpacityEffect
)
from . import engine as e

METHODS = {
    "Auto": "Tự kiểm tra source và phần cứng: ưu tiên Fast Mix, sau đó GPU, cuối cùng CPU. GPU lỗi sẽ thử lại bằng CPU.",
    "Fast Mix": "Ghép không mã hóa lại hình ảnh. Rất nhanh, giữ chất lượng gốc. Cần H.264 đồng nhất, đúng kích thước/FPS, tắt âm gốc. Điểm cắt cuối có thể lệch vài khung hình.",
    "GPU Render": "Mã hóa H.264 bằng NVIDIA NVENC, AMD AMF hoặc Intel Quick Sync. Hữu ích khi source khác thông số. Tốc độ và chất lượng phụ thuộc GPU.",
    "CPU Render": "Mã hóa H.264 bằng libx264 trên CPU. Tương thích rộng, thường chậm hơn GPU; có thể chạy khi không có GPU chuyên dụng.",
}
RANDOM = {
    "Normal": "Xáo trộn độc lập từng video, không lặp trong một vòng source.",
    "Smart": "Ưu tiên clip ít được dùng, kể cả lịch sử trước đó nếu đã bật lưu.",
    "Unique": "Dùng hết kho trước khi tái sử dụng clip trong cùng batch.",
}
FRAMES = {
    "Fit": "Giữ trọn hình, phần dư là viền đen.",
    "Fill": "Phóng to cho kín khung, cắt bớt phần thừa ở rìa. Không có viền.",
    "Blur": "Giữ trọn hình, phần dư là chính hình đó phóng to và làm mờ. Render chậm hơn.",
}
ACCENTS = {"Emerald": "#25b96d", "Purple": "#9060f6", "Blue": "#367bdc", "Teal": "#159c89", "Orange": "#cd7836", "Pink": "#d25c95", "Slate": "#64748b"}
USER = Qt.ItemDataRole.UserRole
CHECKED = Qt.CheckState.Checked
UNCHECKED = Qt.CheckState.Unchecked
Q_NAME,Q_DURATION,Q_SOURCE,Q_METHOD,Q_PROGRESS,Q_STATUS,Q_RUNTIME,Q_FINISH=range(8)
ENCODER_LABELS={
    "copy":"Fast Mix",
    "libx264":"CPU · x264",
    "h264_nvenc":"GPU · NVIDIA",
    "h264_amf":"GPU · AMD",
    "h264_qsv":"GPU · Intel QSV",
}
def finish_clock(seconds=0):
    try:
        now=dt.datetime.now()
        end=now+dt.timedelta(seconds=max(0.,seconds))
        return end.strftime("%H:%M:%S" if end.date()==now.date() else "%d/%m %H:%M:%S")
    except (ValueError,OverflowError):
        return "—"


def fmt(n):
    n = round(n or 0)
    return f"{n//3600:02}:{n%3600//60:02}:{n%60:02}"

def icon(kind, color, size=24):
    """Small, resolution-aware line icons; no platform emoji fonts needed."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size/24, size/24)
    p.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    def line(x,y,a,b): p.drawLine(QPointF(x,y), QPointF(a,b))
    def poly(points): p.drawPolyline(QPolygonF([QPointF(*pt) for pt in points]))
    if kind in ("film","logo"):
        p.drawRoundedRect(3,5,18,14,2,2)
        for x in (6,18):
            line(x,5,x,19)
            for y in (9,15): line(x-3 if x==6 else x,y,x if x==6 else x+3,y)
        if kind=="logo": poly([(10,9),(15,12),(10,15),(10,9)])
    elif kind=="clock":
        p.drawEllipse(3,3,18,18); line(12,12,12,6); line(12,12,16,14)
    elif kind=="shuffle":
        poly([(3,6),(7,6),(16,18),(21,18)]); poly([(17,14),(21,18),(17,22)])
        poly([(3,18),(7,18),(16,6),(21,6)]); poly([(17,2),(21,6),(17,10)])
    elif kind=="music":
        poly([(9,18),(9,5),(20,3),(20,16)]); line(9,9,20,7)
        p.drawEllipse(3,15,6,5); p.drawEllipse(14,13,6,5)
    elif kind=="folder":
        poly([(3,19),(3,5),(10,5),(12,8),(21,8),(21,19),(3,19)])
    elif kind=="queue":
        for y in (5,12,19): line(4,y,6,y); line(10,y,20,y)
    elif kind=="history":
        p.drawArc(3,3,18,18,35*16,300*16); poly([(2,5),(2,11),(8,11)]); line(12,12,12,6); line(12,12,16,14)
    elif kind=="settings":
        p.drawEllipse(5,5,14,14); p.drawEllipse(9,9,6,6)
        for x,y,a,b in [(12,2,12,5),(12,19,12,22),(2,12,5,12),(19,12,22,12),(5,5,3,3),(19,19,21,21),(19,5,21,3),(5,19,3,21)]: line(x,y,a,b)
    elif kind=="info":
        p.drawEllipse(3,3,18,18); line(12,11,12,17); line(12,7,12,7.2)
    elif kind=="upload":
        p.drawArc(3,8,18,12,0,180*16); poly([(3,14),(3,20),(21,20),(21,14)])
        poly([(8,10),(12,6),(16,10)]); line(12,6,12,17)
    elif kind=="play":
        poly([(8,5),(19,12),(8,19),(8,5)])
    else:
        p.drawRoundedRect(4,5,16,14,2,2); line(8,9,16,9); line(8,14,16,14)
    p.end()
    return QIcon(pm)

def layout(parent=None, horizontal=False, margins=(0,0,0,0), spacing=6):
    lay = QHBoxLayout(parent) if horizontal else QVBoxLayout(parent)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay

def label(text="", role=""):
    w = QLabel(text)
    if role: w.setObjectName(role)
    return w

def row(container, spacing=8):
    w = QWidget(); l = layout(w, True, spacing=spacing); container.addWidget(w)
    return l

def wrapped(text="", role="muted"):
    w=label(text,role); w.setWordWrap(True); return w

class ComboBox(QComboBox):
    """Changes only through its opened menu; the wheel scrolls the page instead."""
    def wheelEvent(self,event): event.ignore()

class SpinBox(QSpinBox):
    def wheelEvent(self,event): event.ignore()

class DropFrame(QFrame):
    def __init__(self, callback):
        super().__init__()
        self.callback=callback; self.setAcceptDrops(True)
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()
    def dropEvent(self,event):
        self.callback([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
        event.acceptProposedAction()

class DropTable(QTableWidget):
    def __init__(self, callback=None):
        super().__init__()
        self.callback=callback
        if callback:
            self.setAcceptDrops(True); self.viewport().setAcceptDrops(True)
            self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
    def dragEnterEvent(self,event):
        if self.callback and event.mimeData().hasUrls(): event.acceptProposedAction()
        else: super().dragEnterEvent(event)
    def dragMoveEvent(self,event):
        if self.callback and event.mimeData().hasUrls(): event.acceptProposedAction()
        else: super().dragMoveEvent(event)
    def dropEvent(self,event):
        if self.callback and event.mimeData().hasUrls():
            self.callback([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
            event.acceptProposedAction()
        else: super().dropEvent(event)

class App(QMainWindow):
    def __init__(self):
        super().__init__()
        self.data=e.settings_path(); self.statefile=self.data/"settings.json"
        raw=e.load_json(self.statefile,{})
        self.cfg=e.normalize_config(raw)
        if not self.cfg["restore_music"]: self.cfg["music"]=[]; self.cfg["selected"]=[]
        self.source=list(self.cfg["source"]); self.music=list(self.cfg["music"]); self.selected=set(self.cfg["selected"])
        self.usage=e.load_json(self.data/"usage.json",{}); self.history=e.load_json(self.data/"history.json",[])
        self.presets=e.load_json(self.data/"presets.json",{})
        self.probes=e.ProbeCache(self.data/"probe.json")
        self.controls={}; self.icon_widgets=[]; self.nav=[]; self.busy=False; self.loading=True
        self.events=queue.Queue(); self.cancel=threading.Event(); self.pause=threading.Event()
        self.queue_timing=None; self.queue_elapsed_previous=0.; self.queue_finish_time=None
        self.scan_id=0; self.source_scan_id=0; self.jobs=[]; self.tracks={}; self.music_errors={}; self.closing=False
        self.setWindowTitle("Random Video Mixer  •  v"+e.VERSION)
        self.setMinimumSize(1040,680)
        match=re.match(r"(\d+)x(\d+)(?:([+-]\d+)([+-]\d+))?",str(self.cfg.get("geometry","")))
        if match:
            self.resize(int(match[1]),int(match[2]))
            if match[3] and match[4]:
                x,y=int(match[3]),int(match[4])
                if any(s.availableGeometry().contains(x+50,y+50) for s in QApplication.screens()): self.move(x,y)
        else: self.resize(1320,850)
        self.style_files=tempfile.TemporaryDirectory(prefix="rvm-style-")
        self.save_timer=QTimer(self); self.save_timer.setSingleShot(True); self.save_timer.timeout.connect(self.save)
        self.poll_timer=QTimer(self); self.poll_timer.timeout.connect(self.poll); self.poll_timer.start(100)
        self.build(); self.theme(); self.loading=False
        self.eta_timer=QTimer(self); self.eta_timer.timeout.connect(self.refresh_queue_eta); self.eta_timer.start(1000)
        self.refresh_source(); self.refresh_music(); self.update_dynamic()

    def ico(self,kind,size=20):
        w=QLabel(); w.setFixedSize(size,size); self.icon_widgets.append((w,kind,size)); return w
    def button(self,text,callback,kind=None,role="",tip=None):
        b=QPushButton(text); b.setCursor(Qt.CursorShape.PointingHandCursor)
        if role: b.setObjectName(role)
        if kind: self.icon_widgets.append((b,kind,17)); b.setIconSize(QSize(17,17))
        if tip: b.setToolTip(tip)
        b.clicked.connect(lambda _checked=False:callback())
        return b
    def card(self,title,kind,subtitle=None):
        f=QFrame(); f.setObjectName("card")
        l=layout(f,margins=(14,10,14,10),spacing=6)
        head=row(l); head.addWidget(self.ico(kind,21)); head.addWidget(label(title,"section")); head.addStretch()
        if subtitle: l.addWidget(wrapped(subtitle))
        return f,l,head
    def scroll(self,content):
        s=QScrollArea(); s.setWidgetResizable(True); s.setFrameShape(QFrame.Shape.NoFrame)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); s.setWidget(content)
        return s
    def check(self,text,key):
        w=QCheckBox(text); w.setChecked(bool(self.cfg[key])); self.controls[key]=w
        w.toggled.connect(lambda value,k=key:self.changed(k,value)); return w
    def combo(self,key,choices):
        w=ComboBox()
        for item in choices:
            data,text=(item,item) if isinstance(item,str) else item
            w.addItem(text,data)
        i=w.findData(str(self.cfg[key])); w.setCurrentIndex(max(0,i))
        self.controls[key]=w; w.currentIndexChanged.connect(lambda _,k=key,c=w:self.changed(k,c.currentData()))
        return w
    def edit(self,key,placeholder=""):
        w=QLineEdit(str(self.cfg[key])); w.setPlaceholderText(placeholder); self.controls[key]=w
        w.textChanged.connect(lambda value,k=key:self.changed(k,value)); return w
    def spin(self,key,lo,hi):
        w=SpinBox(); w.setRange(lo,hi)
        try: w.setValue(int(self.cfg[key]))
        except (TypeError,ValueError): w.setValue(lo)
        w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.controls[key]=w; w.valueChanged.connect(lambda val,k=key:self.changed(k,str(val))); return w
    def field(self,lay,title,w):
        lay.addWidget(label(title,"fieldLabel")); lay.addWidget(w)
    def table(self,heads,widths,drop=None):
        t=DropTable(drop); t.setColumnCount(len(heads)); t.setHorizontalHeaderLabels(heads)
        t.verticalHeader().hide(); t.verticalHeader().setDefaultSectionSize(31)
        t.setShowGrid(False); t.setAlternatingRowColors(True); t.setWordWrap(False)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        t.horizontalHeader().setHighlightSections(False)
        t.horizontalHeader().setMinimumSectionSize(30)
        for i,width in enumerate(widths):
            if width==0: t.horizontalHeader().setSectionResizeMode(i,QHeaderView.ResizeMode.Stretch)
            else: t.horizontalHeader().setSectionResizeMode(i,QHeaderView.ResizeMode.Fixed); t.setColumnWidth(i,width)
        return t
    def append(self,t,values):
        r=t.rowCount(); t.insertRow(r)
        for c,v in enumerate(values):
            it=QTableWidgetItem(str(v)); it.setToolTip(str(v)); t.setItem(r,c,it)
        return r
    def build(self):
        root=QWidget(); root.setObjectName("root"); self.setCentralWidget(root)
        base=layout(root,spacing=0)
        top=QFrame(); top.setObjectName("top"); top.setFixedHeight(66)
        h=layout(top,True,(20,7,20,7),12)
        h.addWidget(self.ico("logo",37))
        title=QWidget(); tl=layout(title,spacing=1)
        trow=row(tl,6); trow.addWidget(label("Random Video Mixer","brand")); trow.addWidget(label("v"+e.VERSION,"version")); trow.addStretch()
        tl.addWidget(label("Ghép video ngẫu nhiên · Xuất hàng loạt","muted")); h.addWidget(title,1)
        h.addWidget(self.button("Giao diện",self.cycle_theme,"settings",tip="Chuyển sáng / tối / hệ thống"))
        base.addWidget(top)
        body=row(base,0)
        side=QFrame(); side.setObjectName("sidebar"); side.setFixedWidth(175)
        sl=layout(side,margins=(9,15,9,12),spacing=7)
        for i,(name,kind) in enumerate([("Tạo video","film"),("Hàng đợi xuất","queue"),("Lịch sử","history"),("Cài đặt","settings"),("Preset","shuffle"),("Giới thiệu","info")]):
            b=self.button(name,lambda i=i:self.navigate(i),kind,"nav"); b.setCheckable(True); b.setMinimumHeight(43)
            self.nav.append(b); sl.addWidget(b)
        sl.addStretch(); footer=label("FFmpeg  •  Offline","muted"); footer.setAlignment(Qt.AlignmentFlag.AlignCenter); sl.addWidget(footer)
        body.addWidget(side)
        self.pages=QStackedWidget(); body.addWidget(self.pages,1)
        self.build_create(); self.build_queue(); self.build_history(); self.build_settings(); self.build_presets(); self.build_about()
        self.navigate(0)
    def navigate(self,i):
        self.pages.setCurrentIndex(i)
        for n,b in enumerate(self.nav): b.setChecked(i==n)
    def build_create(self):
        page=QWidget(); self.pages.addWidget(page)
        outer=layout(page,margins=(16,12,16,12),spacing=10)
        headline=row(outer)
        headline.addWidget(label("Tạo video","pageTitle")); headline.addStretch()
        headline.addWidget(label("MP4 · H.264","muted"))
        body=QWidget(); columns=layout(body,True,spacing=12)
        outer.addWidget(body,1)
        left=QWidget(); lv=layout(left,margins=(0,0,3,0),spacing=10)
        src,s,head=self.card("Nguồn video","film")
        r=row(s); r.addWidget(self.button("Thêm file",self.add_source_files,"upload"),1)
        r.addWidget(self.button("Thêm thư mục",self.add_source_folder,"folder"),1)
        r.addWidget(self.button("Xóa",self.remove_source,tip="Xóa mục đang chọn hoặc toàn bộ danh sách."))
        self.source_tree=self.table(["Đường dẫn nguồn"],[0],lambda p:self.drop_paths(p,"video"))
        self.source_tree.setFixedHeight(75); self.source_tree.horizontalHeader().hide()
        s.addWidget(self.source_tree)
        self.source_info=label("0 nguồn  ·  Kéo thả file hoặc thư mục","muted"); s.addWidget(self.source_info)
        s.addWidget(self.check("Quét cả thư mục con","recursive")); lv.addWidget(src)

        timing,t,_=self.card("Cấu hình video","clock")
        self.music_radio=QRadioButton("Theo nhạc")
        self.custom_radio=QRadioButton("Tùy chỉnh")
        self.duration_group=QButtonGroup(self); self.duration_group.addButton(self.music_radio); self.duration_group.addButton(self.custom_radio)
        self.music_radio.setChecked(self.cfg["duration_mode"]=="music")
        self.custom_radio.setChecked(self.cfg["duration_mode"]!="music")
        self.music_radio.toggled.connect(lambda on:self.changed("duration_mode","music") if on else None)
        self.custom_radio.toggled.connect(lambda on:self.changed("duration_mode","custom") if on else None)
        t.addWidget(label("Thời lượng","fieldLabel"))
        r=row(t); r.addWidget(self.music_radio); r.addWidget(self.custom_radio); r.addStretch()
        r=row(t,6); self.time_spins=[]
        for key,hi,name in [("hours",24,"Giờ"),("minutes",59,"Phút"),("seconds",59,"Giây")]:
            col=QWidget(); cl=layout(col,spacing=3)
            cl.addWidget(label(name,"fieldLabel")); w=self.spin(key,0,hi); cl.addWidget(w)
            self.time_spins.append(w); r.addWidget(col,1)
        r=row(t); self.count_label=label("Số video / bài","fieldLabel"); r.addWidget(self.count_label,1)
        n=self.spin("count",1,1000); n.setFixedWidth(86); r.addWidget(n)
        r=row(t,10)
        for name,key,choices in [
            ("Độ phân giải","resolution",[("Original","Gốc"),("720p","720p · HD"),("1080p","1080p · Full HD"),("1440p","1440p · 2K"),("2160p","2160p · 4K")]),
            ("FPS","fps",[("Original","Gốc")]+[(n,n+" FPS") for n in ("24","25","30","50","60")])]:
            col=QWidget(); cl=layout(col,spacing=3); cl.addWidget(label(name,"fieldLabel")); cl.addWidget(self.combo(key,choices)); r.addWidget(col,1)
        self.field(t,"Khi video khác tỷ lệ khung",self.combo("frame_mode",[("Fit","Viền đen"),("Fill","Cắt đầy khung"),("Blur","Nền mờ")]))
        self.frame_hint=wrapped(); t.addWidget(self.frame_hint)
        lv.addWidget(timing)

        advanced,a,ah=self.card("Tùy chọn nâng cao","settings")
        self.advanced_toggle=self.button("Mở rộng ▾",self.toggle_advanced,role="small"); ah.addWidget(self.advanced_toggle)
        self.advanced_body=QWidget(); adv=layout(self.advanced_body,spacing=8)
        self.field(adv,"Phương thức xử lý",self.combo("method",[("Auto","Auto (khuyến nghị)"),"Fast Mix","GPU Render","CPU Render"]))
        self.method_hint=wrapped(); adv.addWidget(self.method_hint)
        self.field(adv,"Chế độ xáo trộn",self.combo("random_mode",[("Smart","Random Smart"),("Normal","Random thường"),("Unique","Unique · dùng hết kho")]))
        self.random_hint=wrapped(); adv.addWidget(self.random_hint)
        adv.addWidget(self.check("Cho phép xáo lại khi hết kho source","repeat"))
        adv.addWidget(self.check("Tắt âm thanh gốc của video","mute"))
        r=row(adv); r.addWidget(label("Âm lượng âm gốc (%)","fieldLabel"),1); r.addWidget(self.spin("source_volume",0,200))
        self.music_advanced=QWidget(); ma=layout(self.music_advanced,spacing=6)
        self.field(ma,"Nhạc ngắn hơn video",self.combo("short_music",[("Loop","Lặp nhạc"),("Silence","Im lặng phần dư")]))
        r=row(ma); r.addWidget(label("Âm lượng nhạc (%)","fieldLabel"),1); r.addWidget(self.spin("music_volume",0,200))
        adv.addWidget(self.music_advanced)
        adv.addWidget(self.check("Cache source đã chuẩn hóa","cache"))
        a.addWidget(self.advanced_body); self.advanced_body.hide(); lv.addWidget(advanced); lv.addStretch()
        columns.addWidget(self.scroll(left),46)

        right=QWidget(); rv=layout(right,margins=(0,0,3,0),spacing=10)
        music,mu,mhead=self.card("Nhạc nền","music")
        self.use_music=self.check("Dùng nhạc nền","use_music"); mhead.addWidget(self.use_music)
        self.music_content=QWidget(); mc=layout(self.music_content,spacing=6)
        r=row(mc); r.addWidget(self.button("Thêm file",self.add_music_files,"upload"),1)
        r.addWidget(self.button("Thêm thư mục",self.add_music_folder,"folder"),1)
        r.addWidget(self.button("Xóa danh sách",self.clear_music,role="small"))
        r=row(mc); self.search=QLineEdit(); self.search.setPlaceholderText("Tìm tên bài nhạc…"); self.search.textChanged.connect(self.draw_tracks)
        r.addWidget(self.search,1); self.music_status=label("Đã chọn: 0 / 0","muted"); r.addWidget(self.music_status)
        self.music_tree=self.table(["✓","Tên file nhạc","Thời lượng","Nghe"],[40,0,82,50],lambda p:self.drop_paths(p,"audio"))
        self.music_tree.setFixedHeight(166); self.music_tree.itemChanged.connect(self.track_changed); self.music_tree.cellDoubleClicked.connect(self.preview_track)
        self.music_tree.cellClicked.connect(lambda r,c:self.preview_track(r,c) if c==3 else None)
        mc.addWidget(self.music_tree)
        r=row(mc,5)
        r.addWidget(self.button("Chọn tất cả",lambda:self.select_all(True),role="small"))
        r.addWidget(self.button("Bỏ chọn (lọc)",lambda:self.select_all(False),role="small"))
        r.addWidget(self.button("Bỏ chọn tất cả",self.remove_selected_music,role="small"))
        r.addStretch(); r.addWidget(self.button("Quét lại",self.refresh_music,role="small"))
        mc.addWidget(wrapped("Kéo thả vào danh sách hoặc chọn file nhạc từ máy."))
        mu.addWidget(self.music_content); rv.addWidget(music)
        self.music_opacity=QGraphicsOpacityEffect(self.music_content); self.music_opacity.setOpacity(1.0); self.music_content.setGraphicsEffect(self.music_opacity)

        naming,o,_=self.card("Đặt tên & xuất","folder")
        self.field(o,"Tên thành phẩm",self.combo("name_mode",[("Music","Theo tên file nhạc"),("Auto","Tự đánh số · Video_001"),("Custom","Nhập danh sách tên")]))
        self.custom_box=QWidget(); cb=layout(self.custom_box,spacing=4)
        self.custom_label=label("Mỗi dòng một tên · 0 video","fieldLabel"); cb.addWidget(self.custom_label)
        names=QPlainTextEdit(str(self.cfg["custom_names"])); names.setPlaceholderText("Midnight Love\nLost in Dreams\nOcean Eyes")
        names.setFixedHeight(88); self.controls["custom_names"]=names
        names.textChanged.connect(lambda:self.changed("custom_names",names.toPlainText()))
        cb.addWidget(names); o.addWidget(self.custom_box)
        r=row(o,8)
        for title,key,placeholder in [("Tiền tố (tùy chọn)","prefix","VD: 01. "),("Hậu tố (tùy chọn)","suffix","VD:  (Remix)")]:
            col=QWidget(); cl=layout(col,spacing=3); cl.addWidget(label(title,"fieldLabel")); cl.addWidget(self.edit(key,placeholder)); r.addWidget(col,1)
        self.name_preview=wrapped("Xem trước tên: —"); self.name_preview.setTextFormat(Qt.TextFormat.PlainText); o.addWidget(self.name_preview)
        o.addWidget(label("Thư mục xuất","fieldLabel"))
        r=row(o); r.addWidget(self.edit("output","Chọn thư mục lưu video"),1); r.addWidget(self.button("Chọn",self.choose_output,"folder"))
        rv.addWidget(naming); rv.addStretch()
        columns.addWidget(self.scroll(right),54)

        footer=QFrame(); footer.setObjectName("summaryCard"); ft=layout(footer,True,(14,10,14,10),13)
        for kind,title,attr in [("film","Video sẽ xuất","summary_count"),("clock","Tổng thời lượng","summary_time")]:
            ft.addWidget(self.ico(kind,25)); col=QWidget(); cl=layout(col,spacing=1)
            cl.addWidget(label(title,"muted")); value=label("0" if kind=="film" else "00:00:00","stat")
            setattr(self,attr,value); cl.addWidget(value); ft.addWidget(col)
        ft.addStretch()
        self.preview_btn=self.button("Xem trước",lambda:self.prepare(False),"queue")
        self.start_btn=self.button("Bắt đầu xuất",lambda:self.prepare(True),"play","hero")
        self.start_btn.setMinimumHeight(39); ft.addWidget(self.preview_btn); ft.addWidget(self.start_btn)
        outer.addWidget(footer)
    def toggle_advanced(self):
        visible=self.advanced_body.isHidden()
        self.advanced_body.setVisible(visible)
        self.advanced_toggle.setText("Thu gọn ▴" if visible else "Mở rộng ▾")
    def new_page(self,title,kind,subtitle):
        page=QWidget(); self.pages.addWidget(page); lay=layout(page,margins=(14,14,14,14),spacing=10)
        card,cl,_=self.card(title,kind,subtitle); lay.addWidget(card,1)
        return cl
    def build_queue(self):
        p=self.new_page("Hàng đợi xuất video","queue","Kiểm tra kế hoạch, theo dõi tiến độ và nhật ký xử lý.")
        self.queue_tree=self.table(["Tên thành phẩm","Thời lượng","Source","Phương thức","Tiến độ","Trạng thái","TG xử lý","Dự kiến xong"],[0,83,51,130,62,112,92,112]); p.addWidget(self.queue_tree,2)
        self.queue_tree.horizontalHeaderItem(Q_METHOD).setToolTip("Bộ mã hóa video thực tế được FFmpeg sử dụng; cập nhật khi Auto đổi phương thức.")
        self.queue_tree.horizontalHeaderItem(Q_RUNTIME).setToolTip("Thời gian xử lý ước tính toàn video; khi kết thúc là thời gian thực tế.")
        self.queue_tree.horizontalHeaderItem(Q_FINISH).setToolTip("Giờ dự kiến xuất xong theo đồng hồ máy; khi hoàn thành là giờ thực tế.")
        self.progress=QProgressBar(); self.progress.setRange(0,100); p.addWidget(self.progress)
        self.qstatus=wrapped("Chưa có hàng đợi"); p.addWidget(self.qstatus)
        self.eta_status=wrapped("Đã chạy: 00:00:00  •  Tổng dự kiến: —  •  Còn lại: —  •  Xong lúc: —","etaStatus")
        self.eta_status.setToolTip("Ước tính từ tốc độ render thực tế; thời gian đã chạy gồm cả thời gian tạm dừng.")
        p.addWidget(self.eta_status)
        r=row(p); r.addWidget(self.button("Chạy hàng đợi",self.start_queue,"play","primary")); r.addWidget(self.button("Tạm dừng / Tiếp tục",self.toggle_pause))
        r.addWidget(self.button("Dừng",self.stop)); r.addWidget(self.button("Mở output",lambda:self.open_path(self.cfg["output"]),"folder"))
        r.addStretch(); r.addWidget(self.button("Lưu nhật ký",self.export_log))
        self.logbox=QPlainTextEdit(); self.logbox.setReadOnly(True); p.addWidget(self.logbox,1)
    def build_history(self):
        p=self.new_page("Lịch sử xuất video","history","Lịch sử lưu cục bộ; xóa lịch sử không xóa video.")
        self.hist_tree=self.table(["Thời gian","Video","Thời lượng","Phương thức"],[166,0,95,130]); p.addWidget(self.hist_tree,1)
        r=row(p); r.addWidget(self.button("Mở video đã chọn",self.open_history,"play")); r.addWidget(self.button("Xóa lịch sử",self.clear_history)); r.addStretch()
        self.draw_history()
    def build_settings(self):
        p=self.new_page("Cài đặt chung","settings","Cá nhân hóa giao diện và quản lý dữ liệu.")
        r=row(p); r.addWidget(label("Giao diện")); r.addWidget(self.combo("theme",[("Dark","Tối"),("Light","Sáng"),("System","Theo hệ thống")]),1)
        r.addWidget(label("Màu chủ đạo")); r.addWidget(self.combo("accent",[("Emerald","Xanh lá · Emerald"),("Purple","Tím neon"),("Blue","Xanh dương"),("Teal","Xanh ngọc"),("Orange","Cam"),("Pink","Hồng"),("Slate","Xám")]),1)
        for text,key in [("Tự động lưu cấu hình gần nhất","autosave"),("Khôi phục danh sách nhạc khi mở app","restore_music"),("Lưu lịch sử xuất video","save_history"),("Lưu số lượt sử dụng source (Random Smart)","save_usage"),("Thông báo khi hoàn thành batch","notify")]:
            p.addWidget(self.check(text,key))
        p.addWidget(wrapped("Xử lý tuần tự một video/lần. Bật/tắt cache trong Tùy chọn nâng cao. Cache có thể chiếm dung lượng; chỉ xóa khi không render."))
        r=row(p); r.addWidget(self.button("Lưu ngay",lambda:self.save(True),role="primary")); r.addWidget(self.button("Xuất cấu hình",self.export_config)); r.addWidget(self.button("Nhập cấu hình",self.import_config)); r.addWidget(self.button("Mặc định",self.reset)); r.addStretch()
        r=row(p); r.addWidget(self.button("Mở thư mục data",lambda:self.open_path(self.data),"folder")); r.addWidget(self.button("Xóa cache",self.clear_cache)); r.addWidget(self.button("Xóa thống kê source",self.clear_usage)); r.addStretch(); p.addStretch()
    def build_presets(self):
        p=self.new_page("Preset","shuffle","Lưu cấu hình riêng theo kênh: source, nhạc, thông số và thư mục xuất.")
        self.preset_tree=self.table(["Tên preset","Source","Output"],[155,0,260]); p.addWidget(self.preset_tree,1)
        r=row(p); r.addWidget(self.button("Lưu preset mới",self.save_preset,role="primary")); r.addWidget(self.button("Áp dụng",self.apply_preset)); r.addWidget(self.button("Xóa preset",self.delete_preset)); r.addStretch()
        self.draw_presets()
    def build_about(self):
        p=self.new_page("Random Video Mixer  •  v"+e.VERSION,"logo","Công cụ ghép video ngẫu nhiên và xuất hàng loạt theo nhạc.")
        for text in ["Windows 10 / 11  •  Python + Qt + FFmpeg","Video engine: H.264 / MP4  •  FFprobe kiểm tra source","Thêm source → Nhạc (tùy chọn) → Cấu hình video → Đặt tên & xuất.","Fast Mix yêu cầu source tương thích; Auto chọn GPU hoặc CPU khi cần.","Quyền riêng tư: Xử lý hoàn toàn cục bộ. Không tải file lên máy chủ.","Thư viện: Python, PySide6 / Qt, FFmpeg. Xem README và THIRD_PARTY_NOTICES."]:
            p.addWidget(wrapped(text,"bodyText"))
        r=row(p); r.addWidget(self.button("Kiểm tra FFmpeg / GPU",self.check_system,role="primary")); r.addWidget(self.button("Mở hướng dẫn",lambda:self.open_path(e.BASE/"README.md"))); r.addWidget(self.button("Mở thư mục data",lambda:self.open_path(self.data),"folder")); r.addStretch()
        self.system_status=wrapped("Chưa kiểm tra hệ thống."); p.addWidget(self.system_status); p.addStretch()
    def theme(self):
        mode=self.cfg["theme"]; light=mode=="Light"
        if mode=="System" and os.name=="nt":
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                    light=bool(winreg.QueryValueEx(key,"AppsUseLightTheme")[0])
            except OSError: pass
        elif mode=="System":
            light=QApplication.styleHints().colorScheme()==Qt.ColorScheme.Light
        a=ACCENTS.get(self.cfg["accent"],ACCENTS["Emerald"])
        dark_accent=QColor(a).darker(145).name()
        if light:
            bg="#f1f5f2"; panel="#ffffff"; field="#f7faf8"; alt="#eef4f0"; border="#d5dfd8"; fg="#172820"; muted="#53675b"; header="#f0f6f2"; sidebar="#e8f0eb"; hover="#e3eee7"
        else:
            bg="#0e1512"; panel="#18211d"; field="#111a16"; alt="#1b2721"; border="#304139"; fg="#edf5ef"; muted="#a0b3a8"; header="#1b2721"; sidebar="#131d18"; hover="#25372c"
        def blend(base,accent,ratio):
            x,y=QColor(base),QColor(accent)
            return QColor(*(round(i*(1-ratio)+j*ratio) for i,j in zip(x.getRgb()[:3],y.getRgb()[:3]))).name()
        selected=blend(field,a,.24 if light else .30)
        navbg=blend(sidebar,a,.18 if light else .23)
        primary=QColor(a).darker(158).name()
        self._accent=a
        self._selected_color=selected
        # Paint compact, antialiased indicators rather than native Windows borders.
        def art(kind):
            path=Path(self.style_files.name)/(kind+"-"+a[1:]+("L" if light else "D")+".png")
            if not path.exists():
                size=18 if kind.startswith(("check","radio")) else 12
                pm=QPixmap(size*2,size*2); pm.fill(Qt.GlobalColor.transparent)
                painter=QPainter(pm); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.scale(2,2)
                if kind.startswith(("check","radio")):
                    on=kind.endswith("On")
                    painter.setPen(QPen(QColor(a if on else muted),1.25))
                    painter.setBrush(QColor(a if on else field))
                    if kind.startswith("radio"):
                        painter.drawEllipse(2,2,14,14)
                        if on:
                            painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor("#ffffff")); painter.drawEllipse(6,6,6,6)
                    else:
                        painter.drawRoundedRect(2,2,14,14,3,3)
                        if on:
                            painter.setPen(QPen(QColor("#ffffff"),1.7,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
                            painter.drawPolyline(QPolygonF([QPointF(5,9),QPointF(8,12),QPointF(13,6)]))
                else:
                    painter.setPen(QPen(QColor(muted),1.6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
                    points=[QPointF(3,8),QPointF(6,4),QPointF(9,8)] if kind=="up" else [QPointF(3,4),QPointF(6,8),QPointF(9,4)]
                    painter.drawPolyline(QPolygonF(points))
                painter.end()
                pm.save(str(path))
            return path.as_posix()
        check_off,check_on,radio_off,radio_on,down,up=(art(x) for x in ("checkOff","checkOn","radioOff","radioOn","down","up"))
        pal=QPalette()
        for role,c in [(QPalette.ColorRole.Window,bg),(QPalette.ColorRole.WindowText,fg),(QPalette.ColorRole.Base,field),(QPalette.ColorRole.AlternateBase,alt),(QPalette.ColorRole.Text,fg),(QPalette.ColorRole.Button,field),(QPalette.ColorRole.ButtonText,fg),(QPalette.ColorRole.Highlight,a),(QPalette.ColorRole.HighlightedText,"#ffffff"),(QPalette.ColorRole.PlaceholderText,muted)]:
            pal.setColor(role,QColor(c))
        QApplication.instance().setPalette(pal)
        self.setStyleSheet(f"""
            QWidget {{ color:{fg}; font-family:'Segoe UI','DejaVu Sans'; font-size:13px; }}
            QMainWindow, QWidget#root, QStackedWidget, QScrollArea {{ background:{bg}; }}
            QLabel {{ background:transparent; }}
            QLabel#brand {{ font-size:23px; font-weight:700; }}
            QLabel#version, QLabel#muted {{ color:{muted}; font-size:11px; }}
            QLabel#fieldLabel {{ color:{muted}; font-size:12px; }}
            QLabel#section {{ font-size:16px; font-weight:700; }}
            QLabel#pageTitle {{ font-size:22px; font-weight:700; }}
            QLabel#dropTitle {{ font-size:14px; font-weight:600; }}
            QLabel#stat {{ font-size:23px; font-weight:700; color:{primary if light else a}; }}
            QLabel#bodyText {{ font-size:14px; padding:5px 0; }}
            QLabel#etaStatus {{ font-size:13px; font-weight:600; color:{fg}; background:{field}; border:1px solid {border}; border-radius:6px; padding:6px 9px; }}
            QFrame#top {{ background:{panel}; border-bottom:1px solid {border}; }}
            QFrame#sidebar {{ background:{sidebar}; border-right:1px solid {border}; }}
            QFrame#card, QFrame#summaryCard {{ background:{panel}; border:1px solid {border}; border-radius:10px; }}
            QFrame#drop {{ background:{field}; border:1px dashed {a}; border-radius:8px; }}
            QPushButton {{ background:{field}; border:1px solid {border}; border-radius:6px; padding:5px 9px; min-height:19px; }}
            QPushButton:hover {{ background:{hover}; border-color:{a}; }}
            QPushButton:pressed {{ background:{navbg}; }}
            QPushButton:disabled {{ color:{muted}; background:{alt}; border-color:{border}; }}
            QPushButton#nav {{ background:transparent; text-align:left; border:1px solid transparent; border-radius:7px; padding:9px 10px; }}
            QPushButton#nav:hover {{ background:{hover}; }}
            QPushButton#nav:checked {{ background:{navbg}; border-left:3px solid {a}; font-weight:600; }}
            QPushButton#small {{ font-size:11px; padding:3px 7px; min-height:17px; }}
            QPushButton#primary, QPushButton#hero {{ color:white; font-weight:600; border:1px solid {primary}; background:{primary}; }}
            QPushButton#primary:hover, QPushButton#hero:hover {{ background:{dark_accent}; }}
            QPushButton#hero {{ font-size:14px; border-radius:7px; min-height:32px; padding:7px 18px; }}
            QPushButton#hero:disabled, QPushButton#primary:disabled {{ color:{muted}; background:{field}; border-color:{border}; }}
            QLineEdit,QComboBox,QSpinBox,QPlainTextEdit {{ background:{field}; border:1px solid {border}; border-radius:5px; padding:4px 7px; min-height:19px; selection-background-color:{a}; }}
            QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QPlainTextEdit:focus {{ border-color:{a}; }}
            QComboBox::drop-down {{ border:0; width:22px; }}
            QComboBox::down-arrow {{ image:url("{down}"); width:12px; height:12px; }}
            QSpinBox::up-button,QSpinBox::down-button {{ border:0; width:16px; background:transparent; }}
            QSpinBox::up-arrow {{ image:url("{up}"); width:10px; height:10px; }}
            QSpinBox::down-arrow {{ image:url("{down}"); width:10px; height:10px; }}
            QComboBox QAbstractItemView {{ background:{panel}; color:{fg}; selection-background-color:{navbg}; border:1px solid {border}; padding:3px; }}
            QCheckBox,QRadioButton {{ spacing:7px; padding:1px 0; }}
            QCheckBox::indicator,QRadioButton::indicator,QTableWidget::indicator {{ width:18px; height:18px; }}
            QCheckBox::indicator:unchecked,QTableWidget::indicator:unchecked {{ image:url("{check_off}"); }}
            QCheckBox::indicator:checked,QTableWidget::indicator:checked {{ image:url("{check_on}"); }}
            QRadioButton::indicator:unchecked {{ image:url("{radio_off}"); }}
            QRadioButton::indicator:checked {{ image:url("{radio_on}"); }}
            QCheckBox:disabled,QRadioButton:disabled,QSpinBox:disabled,QLineEdit:disabled,QComboBox:disabled,QPlainTextEdit:disabled {{ color:{muted}; }}
            QTableWidget {{ background:{field}; alternate-background-color:{alt}; border:1px solid {border}; border-radius:6px; selection-background-color:{selected}; selection-color:{fg}; outline:none; }}
            QTableWidget::item {{ padding:3px 5px; }}
            QHeaderView::section {{ background:{header}; color:{muted}; border:0; border-bottom:1px solid {border}; padding:6px 5px; font-size:11px; font-weight:600; }}
            QScrollBar:vertical {{ width:7px; background:transparent; margin:2px 0; }}
            QScrollBar:horizontal {{ height:7px; background:transparent; }}
            QScrollBar::handle {{ background:{border}; border-radius:3px; min-height:25px; min-width:25px; }}
            QScrollBar::handle:hover {{ background:{a}; }}
            QScrollBar::add-line,QScrollBar::sub-line {{ width:0; height:0; }}
            QScrollBar::add-page,QScrollBar::sub-page {{ background:transparent; }}
            QProgressBar {{ background:{field}; border:1px solid {border}; border-radius:5px; text-align:center; min-height:19px; }}
            QProgressBar::chunk {{ background:{a}; border-radius:4px; }}
        """)
        # Widgets without explicit backgrounds inherit the surrounding card naturally.
        for w,k,size in self.icon_widgets:
            ic=icon(k,"#ffffff" if isinstance(w,QPushButton) and w.objectName() in ("hero","primary") else a,size)
            if isinstance(w,QPushButton): w.setIcon(ic)
            else: w.setPixmap(ic.pixmap(QSize(size,size)))
        self.setWindowIcon(icon("logo",a,32))
        if hasattr(self,"music_tree"): self.draw_tracks()
    def cycle_theme(self):
        choices=["Dark","Light","System"]; i=choices.index(self.cfg["theme"]) if self.cfg["theme"] in choices else 0
        c=self.controls["theme"]; c.setCurrentIndex(c.findData(choices[(i+1)%3]))
    def changed(self,key,value):
        self.cfg[key]=value
        if self.loading: return
        if key in ("theme","accent"): self.theme()
        if key=="autosave": self.save(True)
        if key=="recursive": self.refresh_source(); self.refresh_music()
        self.update_dynamic(); self.save_timer.start(350)
    def update_dynamic(self):
        self.method_hint.setText(METHODS.get(self.cfg["method"],""))
        self.frame_hint.setText(FRAMES.get(self.cfg["frame_mode"],""))
        self.random_hint.setText(RANDOM.get(self.cfg["random_mode"],""))
        use_music=bool(self.cfg["use_music"])
        self.music_content.setEnabled(use_music); self.music_opacity.setOpacity(1.0 if use_music else .42)
        self.music_advanced.setEnabled(use_music)
        self.music_radio.setEnabled(use_music)
        if not use_music and self.cfg["duration_mode"]=="music": self.custom_radio.setChecked(True)
        mode=self.controls["name_mode"]
        mode.model().item(mode.findData("Music")).setEnabled(use_music)
        if not use_music and self.cfg["name_mode"]=="Music": mode.setCurrentIndex(mode.findData("Auto"))
        custom=self.cfg["name_mode"]=="Custom"
        self.custom_box.setVisible(custom)
        self.music_tree.setFixedHeight(104 if not use_music else (120 if custom else 166))
        self.controls["count"].setEnabled(not custom); self.controls["count"].setVisible(not custom)
        if custom:
            count=len(e.custom_names(self.cfg["custom_names"]))
            self.count_label.setText(f"Số video theo danh sách: {count}")
            self.custom_label.setText(f"Mỗi dòng một tên · {count} video"+(" · 1 tên/bài nhạc" if use_music else ""))
        else:
            self.count_label.setText("Số phiên bản / bài" if use_music else "Số video")
        for w in self.time_spins: w.setEnabled(self.cfg["duration_mode"]=="custom")
        self.controls["source_volume"].setEnabled(not self.cfg["mute"])
        self.update_summary()
    def current(self):
        g=self.geometry()
        return {**self.cfg,"source":self.source[:],"music":self.music[:],"selected":sorted(self.selected,key=str.casefold),"geometry":f"{g.width()}x{g.height()}{g.x():+d}{g.y():+d}"}
    def save(self,force=False):
        if force or self.cfg["autosave"]:
            e.save_json(self.statefile,self.current())
    def warn(self,title,text): QMessageBox.warning(self,title,str(text))
    def info(self,title,text): QMessageBox.information(self,title,str(text))
    def confirm(self,title,text): return QMessageBox.question(self,title,text)==QMessageBox.StandardButton.Yes
    def open_path(self,path):
        if not path or not Path(path).exists(): self.warn("Không tìm thấy",path or "Chưa chọn đường dẫn"); return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).resolve())))
    def choose_output(self):
        p=QFileDialog.getExistingDirectory(self,"Chọn thư mục xuất",self.cfg["output"])
        if p: self.controls["output"].setText(p)
    def add_paths(self,target,paths):
        for p in paths:
            if p not in target: target.append(p)
        self.save()
    def file_dialog(self,kind):
        exts=e.VIDEO_EXT if kind=="video" else e.AUDIO_EXT
        return QFileDialog.getOpenFileNames(self,"Chọn file "+kind,"","Media ("+" ".join("*"+x for x in sorted(exts))+");;Tất cả (*)")[0]
    def drop_paths(self,paths,kind):
        if kind=="audio" and not self.cfg["use_music"]: return
        exts=e.VIDEO_EXT if kind=="video" else e.AUDIO_EXT
        paths=[p for p in paths if Path(p).is_dir() or Path(p).suffix.lower() in exts]
        if kind=="video": self.add_paths(self.source,paths); self.refresh_source()
        else: self.add_paths(self.music,paths); self.refresh_music(True)
    def add_source_files(self): self.drop_paths(self.file_dialog("video"),"video")
    def add_source_folder(self):
        p=QFileDialog.getExistingDirectory(self,"Chọn thư mục video")
        if p: self.drop_paths([p],"video")
    def remove_source(self):
        selected={r.row() for r in self.source_tree.selectionModel().selectedRows()}
        if selected: self.source=[p for i,p in enumerate(self.source) if i not in selected]
        elif self.source and self.confirm("Xóa danh sách","Xóa tất cả đường dẫn source khỏi danh sách?"): self.source=[]
        self.refresh_source(); self.save()
    def refresh_source(self):
        self.source_tree.setRowCount(0)
        for p in self.source: self.append(self.source_tree,[p+(" [Không tồn tại]" if not Path(p).exists() else "")])
        self.source_info.setText(f"{len(self.source)} đường dẫn  •  Kéo thả source")
        self.source_scan_id+=1; token=self.source_scan_id
        paths=self.source[:]; recursive=self.cfg["recursive"]; output=self.cfg["output"]
        if not paths: return
        def count():
            try: self.events.put(("source_count",(token,len(e.scan(paths,e.VIDEO_EXT,recursive,output or None)))))
            except Exception: pass
        threading.Thread(target=count,daemon=True).start()
    def add_music_files(self):
        files=self.file_dialog("audio")
        if files: self.drop_paths(files,"audio")
    def add_music_folder(self):
        p=QFileDialog.getExistingDirectory(self,"Chọn thư mục nhạc")
        if p: self.drop_paths([p],"audio")
    def remove_selected_music(self):
        self.selected.clear(); self.draw_tracks(); self.save()
    def clear_music(self):
        if self.music and not self.confirm("Xóa danh sách","Xóa danh sách nhạc khỏi ứng dụng? File gốc vẫn được giữ nguyên."): return
        self.music=[]; self.selected.clear(); self.tracks={}; self.music_errors={}; self.scan_id+=1; self.draw_tracks(); self.save()
    def refresh_music(self,auto_select=False):
        self.scan_id+=1; token=self.scan_id; paths=self.music[:]; recursive=self.cfg["recursive"]; previous=set(self.tracks)
        self.music_status.setText("Đang quét nhạc…")
        def worker():
            try:
                clips,bad=self.probes.many(e.scan(paths,e.AUDIO_EXT,recursive),"audio",lambda:token!=self.scan_id)
                result={str(c.path):c for c in clips}; errors={str(p):err for p,err in bad}
                self.events.put(("music",(token,result,errors,auto_select,previous)))
            except Exception as ex: self.events.put(("music",(token,{},{"scan":str(ex)},False,previous)))
        threading.Thread(target=worker,daemon=True).start()
    def visible_tracks(self):
        q=self.search.text().casefold(); return [p for p in sorted(self.tracks,key=str.casefold) if q in p.casefold()]
    def draw_tracks(self,*_):
        t=self.music_tree; scroll=t.verticalScrollBar().value(); t.blockSignals(True); t.setRowCount(0)
        for p in self.visible_tracks():
            r=self.append(t,["",Path(p).name,fmt(self.tracks[p].duration)[3:] if self.tracks[p].duration<3600 else fmt(self.tracks[p].duration),"▶"])
            i=t.item(r,0); i.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsSelectable); i.setData(USER,p)
            i.setCheckState(CHECKED if p in self.selected else UNCHECKED)
            t.item(r,1).setToolTip(p); t.item(r,1).setIcon(icon("music",self._accent,17))
            for c in (2,3): t.item(r,c).setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            t.item(r,3).setToolTip("Mở file nhạc bằng trình phát mặc định")
            self.color_track(r,p in self.selected)
        t.blockSignals(False); t.verticalScrollBar().setValue(scroll); self.update_summary()
    def color_track(self,r,on):
        for c in range(4):
            item=self.music_tree.item(r,c)
            if on:
                item.setBackground(QColor(self._selected_color))
            else: item.setBackground(Qt.GlobalColor.transparent)
    def track_changed(self,item):
        if item.column()!=0: return
        p=item.data(USER)
        if p:
            if item.checkState()==CHECKED: self.selected.add(p)
            else: self.selected.discard(p)
            self.music_tree.blockSignals(True); self.color_track(item.row(),p in self.selected); self.music_tree.blockSignals(False)
            self.update_summary(); self.save()
    def preview_track(self,r,c):
        item=self.music_tree.item(r,0)
        if item and c!=0: self.open_path(item.data(USER))
    def select_all(self,on):
        visible=set(self.visible_tracks())
        if on: self.selected.update(visible)
        else: self.selected.difference_update(visible)
        self.draw_tracks(); self.save()
    def update_summary(self):
        songs=[self.tracks[p] for p in sorted(self.selected,key=str.casefold) if p in self.tracks]
        self.music_status.setText(f"Đã chọn: {len(songs)} / {len(self.tracks)}"+(f"  ·  {len(self.music_errors)} lỗi" if self.music_errors else ""))
        try:
            specs=e.output_specs(songs,self.cfg)
            count=len(specs); seconds=sum(d for _,d,_ in specs)
            self.summary_count.setText(str(count)); self.summary_time.setText(fmt(seconds))
            reserved=set()
            folder=Path(self.cfg["output"]) if self.cfg["output"] else None
            names=[e.unique_path(folder,stem,reserved).name if folder is not None else stem+".mp4" for _,_,stem in specs[:2]]
            self.name_preview.setText("Xem trước: "+"  ·  ".join(names)+(f"  (+{count-2} video)" if count>2 else ""))
            self.start_btn.setText(f"Bắt đầu xuất ({count})")
        except e.MixerError as ex:
            custom=self.cfg["name_mode"]=="Custom"
            self.summary_count.setText(str(len(e.custom_names(self.cfg["custom_names"]))) if custom else "0")
            self.summary_time.setText("—"); self.start_btn.setText("Bắt đầu xuất")
            self.name_preview.setText(str(ex))
    def draw_history(self):
        self.hist_tree.setRowCount(0)
        for r in reversed(self.history[-5000:]): self.append(self.hist_tree,[r.get("time",""),r.get("output",""),fmt(r.get("duration",0)),r.get("encoder","")])
    def open_history(self):
        r=self.hist_tree.currentRow()
        if r>=0: self.open_path(self.hist_tree.item(r,1).text())
    def clear_history(self):
        if self.confirm("Xóa lịch sử","Chỉ xóa lịch sử; không xóa video?"):
            self.history=[]; e.save_json(self.data/"history.json",self.history); self.draw_history()
    def draw_presets(self):
        self.preset_tree.setRowCount(0)
        for name in sorted(self.presets):
            c=self.presets[name]; self.append(self.preset_tree,[name,"; ".join(c.get("source",[])),c.get("output","")])
    def save_preset(self):
        name,ok=QInputDialog.getText(self,"Preset","Tên preset:")
        if ok and name and (name not in self.presets or self.confirm("Preset","Ghi đè preset cùng tên?")):
            self.presets[name]=self.current(); e.save_json(self.data/"presets.json",self.presets); self.draw_presets()
    def chosen_preset(self):
        r=self.preset_tree.currentRow(); return self.preset_tree.item(r,0).text() if r>=0 else None
    def apply_preset(self):
        name=self.chosen_preset()
        if name: self.apply_config(self.presets[name])
    def delete_preset(self):
        name=self.chosen_preset()
        if name and self.confirm("Preset",f"Xóa preset {name}?"):
            del self.presets[name]; e.save_json(self.data/"presets.json",self.presets); self.draw_presets()
    def apply_config(self,raw):
        if self.busy: self.info("Đang xử lý","Dừng batch trước khi nạp cấu hình."); return
        if not isinstance(raw,dict): raise ValueError("Cấu hình không hợp lệ.")
        cfg=e.normalize_config(raw); self.loading=True; self.cfg=cfg
        self.source=list(cfg["source"]); self.music=list(cfg["music"]); self.selected=set(cfg["selected"])
        for k,w in self.controls.items():
            if isinstance(w,QCheckBox): w.setChecked(bool(cfg[k]))
            elif isinstance(w,QComboBox): w.setCurrentIndex(max(0,w.findData(str(cfg[k]))))
            elif isinstance(w,QSpinBox):
                try: w.setValue(int(cfg[k]))
                except (TypeError,ValueError): w.setValue(w.minimum())
            elif isinstance(w,QLineEdit): w.setText(str(cfg[k]))
            elif isinstance(w,QPlainTextEdit): w.setPlainText(str(cfg[k]))
        (self.music_radio if cfg["duration_mode"]=="music" else self.custom_radio).setChecked(True)
        self.loading=False; self.theme(); self.refresh_source(); self.refresh_music(); self.update_dynamic(); self.save()
    def export_config(self):
        p,_=QFileDialog.getSaveFileName(self,"Xuất cấu hình","rvm-settings.json","JSON (*.json)")
        if p: e.save_json(p,self.current())
    def import_config(self):
        p,_=QFileDialog.getOpenFileName(self,"Nhập cấu hình","","JSON (*.json)")
        if p:
            try: self.apply_config(json.loads(Path(p).read_text(encoding="utf-8")))
            except Exception as ex: self.warn("Lỗi cấu hình",ex)
    def reset(self):
        if self.confirm("Mặc định","Đặt lại cấu hình, không xóa lịch sử hoặc video?"): self.apply_config(e.DEFAULTS); self.save(True)
    def clear_cache(self):
        if self.busy: self.info("Đang xử lý","Không xóa cache khi đang xuất."); return
        if self.confirm("Cache","Xóa các clip đã chuẩn hóa? Không xóa source gốc."): shutil.rmtree(self.data/"cache",ignore_errors=True)
    def clear_usage(self):
        if self.busy: self.info("Đang xử lý","Không xóa khi đang xuất."); return
        if self.confirm("Thống kê","Đặt lượt dùng source về 0?"): self.usage={}; e.save_json(self.data/"usage.json",{})
    def check_system(self):
        self.system_status.setText("Đang kiểm tra bộ mã hóa thực tế…")
        def check():
            try:
                vals=[f"FFmpeg: {e.exe('ffmpeg')}",f"FFprobe: {e.exe('ffprobe')}"]
                for name in ("libx264","h264_nvenc","h264_amf","h264_qsv"): vals.append(f"{name}: "+("Hoạt động" if e.test_encoder(name) else "Không khả dụng"))
                vals.append(f"Ổ data còn {shutil.disk_usage(self.data).free/1024**3:.1f} GB")
                self.events.put(("system","\n".join(vals)))
            except Exception as ex: self.events.put(("system",str(ex)))
        threading.Thread(target=check,daemon=True).start()
    def export_log(self):
        p,_=QFileDialog.getSaveFileName(self,"Lưu nhật ký","rvm-log.txt","Text (*.txt)")
        if p: Path(p).write_text(self.logbox.toPlainText(),encoding="utf-8")
    def log(self,s): self.logbox.appendPlainText(dt.datetime.now().strftime("[%H:%M:%S] ")+s)
    def set_busy(self,on):
        self.busy=on; self.preview_btn.setEnabled(not on); self.start_btn.setEnabled(not on)
    def prepare(self,auto):
        if self.busy: return
        cfg=self.current()
        try:
            e.exe("ffmpeg"); e.exe("ffprobe")
            if not cfg["source"]: raise e.MixerError("Hãy thêm video source.")
            if not cfg["output"]: raise e.MixerError("Hãy chọn thư mục xuất.")
            o=Path(cfg["output"]).resolve()
            for p in self.source:
                x=Path(p).resolve()
                if x.is_dir() and (o==x or o in x.parents): raise e.MixerError("Hãy chọn thư mục output riêng, không trùng hoặc chứa thư mục source.")
            if cfg["use_music"] and not self.selected: raise e.MixerError("Hãy tích chọn ít nhất 1 bài hoặc tắt nhạc nền.")
            if cfg["name_mode"]=="Custom":
                n=len(e.custom_names(cfg["custom_names"]))
                if not n: raise e.MixerError("Hãy nhập danh sách tên video.")
                if cfg["use_music"] and n!=len(self.selected): raise e.MixerError("Số tên phải bằng số bài nhạc đã chọn.")
        except Exception as ex: self.warn("Kiểm tra cấu hình",ex); return
        self.set_busy(True); self.cancel.clear(); self.pause.clear(); self.navigate(1)
        self.jobs=[]; self.queue_timing=None; self.queue_elapsed_previous=0.; self.queue_finish_time=None; self.queue_tree.setRowCount(0); self.qstatus.setText("Đang kiểm tra source và lập kế hoạch…"); self.progress.setValue(0); self.refresh_queue_eta()
        def prep():
            try:
                started=time.monotonic()
                files=e.scan(cfg["source"],e.VIDEO_EXT,cfg["recursive"],cfg["output"])
                clips,bad=self.probes.many(files,"video",self.cancel.is_set,
                    lambda done,total:self.events.put(("reading",(done,total))))
                errors=len(bad)
                for p,err in bad: self.events.put(("log",f"Bỏ qua {p.name}: {err}"))
                self.events.put(("log",f"Đọc {len(files)} file source trong {time.monotonic()-started:.1f} giây"))
                songs=[]
                if cfg["use_music"]:
                    for p in cfg["selected"]:
                        if self.cancel.is_set(): raise e.Cancelled("Đã dừng.")
                        songs.append(self.probes.get(p,"audio"))
                jobs=e.plan_jobs(clips,songs,cfg,self.usage if cfg["save_usage"] else {})
                self.events.put(("log",f"{len(clips)} source hợp lệ · {errors} lỗi · {len(jobs)} video"))
                self.events.put(("planned",(jobs,cfg,auto)))
            except Exception as ex: self.events.put(("planerror",str(ex)))
        threading.Thread(target=prep,daemon=True).start()
    def start_queue(self):
        if self.busy or not self.jobs: return
        cfg=self.job_cfg; jobs=[(i,j) for i,j in enumerate(self.jobs) if self.queue_tree.item(i,Q_STATUS).text()!="Hoàn thành"]
        if not jobs: return
        self.set_busy(True); self.cancel.clear(); self.pause.clear()
        if self.queue_timing is not None and self.queue_timing.ended is not None:
            self.queue_elapsed_previous+=self.queue_timing.elapsed(self.queue_timing.ended)
        self.queue_timing=e.QueueTiming({i:j.duration for i,j in jobs},time.monotonic())
        self.queue_finish_time=None
        for i,_ in jobs:
            for c,value in ((Q_METHOD,"Chờ"),(Q_PROGRESS,"0%"),(Q_STATUS,"Chờ"),(Q_RUNTIME,"—"),(Q_FINISH,"—")):
                self.queue_cell(i,c,value,value)
        self.progress.setValue(0); self.refresh_queue_eta()
        def work():
            enc=e.Engine(self.data/"cache",self.cancel,self.pause,lambda s:self.events.put(("log",s)),
                         lambda on:self.events.put(("paused",(on,time.monotonic()))))
            done=0
            for i,j in jobs:
                try:
                    enc.checkpoint(); self.events.put(("job_begin",(i,time.monotonic())))
                    result=enc.render(j,cfg,
                        lambda v:self.events.put(("job",(i,v))),
                        lambda name:self.events.put(("encoder",(i,name,time.monotonic()))))
                    self.events.put(("done",(i,j,result,cfg,time.monotonic(),dt.datetime.now())))
                except e.Cancelled:
                    self.events.put(("job_end",(i,"Đã dừng",time.monotonic()))); break
                except Exception as ex:
                    self.events.put(("log",f"LỖI {j.output.name}: {ex}")); self.events.put(("job_end",(i,"Lỗi - xem nhật ký",time.monotonic())))
                finally: done+=1; self.events.put(("total",100*done/len(jobs)))
            self.events.put(("finished",(self.cancel.is_set(),time.monotonic(),dt.datetime.now())))
        threading.Thread(target=work,daemon=True).start()
    def queue_cell(self,i,c,text,tip=None):
        item=self.queue_tree.item(i,c)
        if item is not None:
            if item.text()!=text: item.setText(text)
            if tip is not None: item.setToolTip(tip)

    def refresh_queue_eta(self):
        timing=self.queue_timing
        if timing is None:
            self.eta_status.setText("Đã chạy: 00:00:00  •  Tổng dự kiến: —  •  Còn lại: —  •  Xong lúc: —")
            return
        now=time.monotonic()
        elapsed=self.queue_elapsed_previous+timing.elapsed(now)
        if timing.ended is not None:
            end=self.queue_finish_time.strftime("%H:%M:%S") if self.queue_finish_time else "—"
            self.eta_status.setText(f"Tổng thời gian đã chạy: {fmt(elapsed)}  •  Kết thúc lúc: {end}")
            return
        remaining,rows=timing.forecast(now)
        paused=self.pause.is_set() or timing.paused_since is not None
        for i,(estimate,finish) in rows.items():
            self.queue_cell(i,Q_RUNTIME,"Đang tính…" if estimate is None and i==timing.active else ("—" if estimate is None else "~"+fmt(estimate)),"Tổng thời gian xử lý dự kiến của video")
            self.queue_cell(i,Q_FINISH,"Tạm dừng" if paused else ("—" if finish is None else "~"+finish_clock(finish)),"Giờ hoàn thành dự kiến, tính cả những video đứng trước")
        total="Đang tính…" if remaining is None else "~"+fmt(elapsed+remaining)
        rem="Đang tính…" if remaining is None else "~"+fmt(remaining)
        end="Tạm dừng" if paused else ("—" if remaining is None else "~"+finish_clock(remaining))
        self.eta_status.setText(f"Đã chạy: {fmt(elapsed)}  •  Tổng dự kiến: {total}  •  Còn lại: {rem}  •  Xong lúc: {end}")

    def toggle_pause(self):
        if self.busy:
            if self.pause.is_set(): self.pause.clear(); self.qstatus.setText("Tiếp tục xử lý…")
            else: self.pause.set(); self.qstatus.setText("Sẽ tạm dừng sau đoạn đang xử lý.")
            self.refresh_queue_eta()
    def stop(self):
        if self.busy: self.cancel.set(); self.pause.clear(); self.qstatus.setText("Đang dừng…")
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
                elif kind=="source_count":
                    token,n=data
                    if token==self.source_scan_id: self.source_info.setText(f"{len(self.source)} đường dẫn  •  {n} clip video")
                elif kind=="reading":
                    done,total=data
                    if not self.cancel.is_set():
                        self.qstatus.setText(f"Đang đọc source: {done}/{total} file…" if done<total else "Đang lập kế hoạch…"); self.progress.setValue(100*done//total)
                elif kind=="planned":
                    self.jobs,self.job_cfg,auto=data
                    for j in self.jobs: self.append(self.queue_tree,[j.output.name,fmt(j.duration),len(j.segments),"Chờ","0%","Chờ","—","—"])
                    self.set_busy(False); self.qstatus.setText(f"{len(self.jobs)} video đã lập kế hoạch"); self.progress.setValue(0)
                    if auto and not self.closing and not self.cancel.is_set(): self.start_queue()
                elif kind=="planerror":
                    self.set_busy(False); self.progress.setValue(0); self.qstatus.setText(data); self.log(data)
                    if not self.closing: self.warn("Không thể lập kế hoạch",data)
                elif kind=="log": self.log(data)
                elif kind=="system": self.system_status.setText(data)
                elif kind=="job_begin":
                    i,t=data; self.queue_timing.begin(i,t)
                    self.queue_cell(i,Q_METHOD,"Đang chọn…"); self.queue_cell(i,Q_PROGRESS,"0%"); self.queue_cell(i,Q_STATUS,"Đang xử lý"); self.refresh_queue_eta()
                elif kind=="encoder":
                    i,enc,t=data; self.queue_timing.method(i,enc,t)
                    self.queue_cell(i,Q_METHOD,ENCODER_LABELS.get(enc,enc),f"FFmpeg: {enc}")
                    self.queue_cell(i,Q_PROGRESS,"0%"); self.refresh_queue_eta()
                elif kind=="paused":
                    on,t=data; self.queue_timing.set_paused(on,t); self.refresh_queue_eta()
                elif kind=="job":
                    i,v=data; self.queue_timing.step(i,v)
                    self.queue_cell(i,Q_PROGRESS,f"{min(v,.99)*100:.0f}%")
                elif kind=="job_end":
                    i,status,t=data; actual=self.queue_timing.complete(i,t,False)
                    self.queue_cell(i,Q_STATUS,status); self.queue_cell(i,Q_RUNTIME,fmt(actual),"Thời gian thực tế trước khi dừng/lỗi"); self.queue_cell(i,Q_FINISH,"—")
                    self.refresh_queue_eta()
                elif kind=="done":
                    i,j,enc,cfg,t,wall=data; actual=self.queue_timing.complete(i,t,True)
                    self.queue_cell(i,Q_METHOD,ENCODER_LABELS.get(enc,enc),f"FFmpeg: {enc}")
                    self.queue_cell(i,Q_PROGRESS,"100%"); self.queue_cell(i,Q_STATUS,"Hoàn thành")
                    self.queue_cell(i,Q_RUNTIME,fmt(actual),"Thời gian xử lý thực tế"); self.queue_cell(i,Q_FINISH,wall.strftime("%H:%M:%S"),"Hoàn thành thực tế: "+wall.strftime("%d/%m/%Y %H:%M:%S"))
                    self.refresh_queue_eta()
                    self.log("Hoàn thành: "+str(j.output))
                    if cfg["save_history"]:
                        self.history.append(dict(time=dt.datetime.now().isoformat(timespec="seconds"),output=str(j.output),duration=j.duration,encoder=enc)); e.save_json(self.data/"history.json",self.history); self.draw_history()
                    if cfg["save_usage"]:
                        for s in j.segments:
                            p=str(s.clip.path); self.usage[p]=self.usage.get(p,0)+1
                        e.save_json(self.data/"usage.json",self.usage)
                elif kind=="total": self.progress.setValue(round(data))
                elif kind=="finished":
                    stopped,t,wall=data; self.set_busy(False)
                    self.queue_timing.finish(t); self.queue_finish_time=wall
                    for i in self.queue_timing.durations:
                        if i not in self.queue_timing.finished:
                            self.queue_cell(i,Q_RUNTIME,"—"); self.queue_cell(i,Q_FINISH,"—")
                    self.refresh_queue_eta()
                    completed=sum(self.queue_tree.item(i,Q_STATUS).text()=="Hoàn thành" for i in range(self.queue_tree.rowCount()))
                    total=fmt(self.queue_elapsed_previous+self.queue_timing.elapsed(t))
                    s=f"{'Đã dừng' if stopped else 'Đã xử lý'} · {completed}/{len(self.jobs)} video hoàn thành."
                    self.qstatus.setText(s); self.log(s+" Tổng thời gian đã chạy: "+total)
                    if self.cfg["notify"] and not self.closing: self.info("Random Video Mixer",s+"\nTổng thời gian đã chạy: "+total)
        except queue.Empty: pass
        if self.closing and not self.busy: self.close()
    def closeEvent(self,event):
        if self.busy:
            if not self.closing and self.confirm("Đang xử lý","Dừng batch rồi đóng app?"):
                self.closing=True; self.stop()
            event.ignore(); return
        self.scan_id+=1  # Ends a music scan still reading files.
        self.save(); event.accept()

def make_app():
    app=QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI",10))
    app.setApplicationName("Random Video Mixer")
    return app

def smoke_test(result_path):
    """Test the packaged interface and capture a real rendered preview."""
    import tempfile, traceback
    result=Path(result_path).resolve(); original_settings_path=e.settings_path
    try:
        with tempfile.TemporaryDirectory(prefix="rvm-smoke-") as td:
            e.settings_path=lambda:Path(td)
            qt=make_app(); w=App(); w.resize(1320,850); w.show(); qt.processEvents()
            assert w.pages.count()==6
            for theme in ("Light","Dark","System"):
                w.controls["theme"].setCurrentIndex(w.controls["theme"].findData(theme))
                for i in range(6): w.navigate(i); qt.processEvents()
            w.controls["method"].setCurrentIndex(w.controls["method"].findData("CPU Render"))
            assert w.method_hint.text()==METHODS["CPU Render"]
            w.controls["frame_mode"].setCurrentIndex(w.controls["frame_mode"].findData("Blur"))
            assert w.frame_hint.text()==FRAMES["Blur"]
            w.save(True); saved=e.load_json(w.statefile,{}); assert saved["method"]=="CPU Render" and saved["frame_mode"]=="Blur"
            w.controls["frame_mode"].setCurrentIndex(w.controls["frame_mode"].findData("Fit"))
            w.controls["theme"].setCurrentIndex(w.controls["theme"].findData("Dark"))
            w.controls["method"].setCurrentIndex(w.controls["method"].findData("Auto"))
            w.navigate(0)
            # The wheel over a closed menu or number box must not change values.
            w.toggle_advanced(); qt.processEvents()
            def wheel(widget,delta=-120):
                pos=QPointF(widget.rect().center())
                event=QWheelEvent(pos,QPointF(widget.mapToGlobal(pos.toPoint())),QPoint(),QPoint(0,delta),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
                QApplication.sendEvent(widget,event)
            for c in w.controls.values():
                if isinstance(c,(QComboBox,QSpinBox)):
                    read=c.currentIndex if isinstance(c,QComboBox) else c.value
                    before=read(); c.setFocus()
                    wheel(c); assert read()==before
                    wheel(c,120); assert read()==before
            w.toggle_advanced()
            # Exercise real checkbox selection and totals without probing disk media.
            w.source=[td]; w.refresh_source(); w.source_tree.item(0,0).setText(r"D:\Source\Video-Clips"); w.source_info.setText("1 thư mục nguồn")
            w.tracks={str(Path(td)/name):e.Clip(Path(td)/name,seconds) for name,seconds in [("Midnight Love.mp3",205),("Lost in Dreams.mp3",252),("Ocean Eyes.wav",228),("Night Drive.mp3",306),("Feel the Rhythm.mp3",216),("Summer Memories.mp3",272),("Silent Nights.wav",232),("Deep Emotion.mp3",255)]}
            w.selected=set(list(w.tracks)[:5]); w.draw_tracks()
            assert w.summary_count.text()=="5"
            selected_item=next(w.music_tree.item(i,0) for i in range(w.music_tree.rowCount()) if w.music_tree.item(i,0).checkState()==CHECKED)
            selected_item.setCheckState(UNCHECKED); assert w.summary_count.text()=="4"
            selected_item.setCheckState(CHECKED); assert w.summary_count.text()=="5"
            w.controls["output"].setText(r"D:\Output\Video")
            qt.processEvents()
            assert w.grab().save(str(result.with_suffix(".png")))
            # Switching music off preserves the playlist and disables all music controls.
            original_selected=set(w.selected)
            w.use_music.setChecked(False); qt.processEvents()
            assert not w.music_content.isEnabled() and not w.music_advanced.isEnabled()
            assert not w.music_radio.isEnabled() and w.custom_radio.isChecked()
            assert w.cfg["name_mode"]=="Auto" and w.selected==original_selected
            w.controls["count"].setValue(7); assert w.summary_count.text()=="7"
            w.controls["name_mode"].setCurrentIndex(w.controls["name_mode"].findData("Custom"))
            w.controls["custom_names"].setPlainText("Night Drive\n\nOcean Eyes.mp4\nDeep Love")
            w.controls["prefix"].setText("01. "); w.controls["suffix"].setText(" (Remix)")
            assert w.summary_count.text()=="3" and not w.controls["count"].isEnabled()
            assert "01. Night Drive (Remix).mp4" in w.name_preview.text()
            w.toggle_advanced(); qt.processEvents()
            assert not w.controls["short_music"].isEnabled() and not w.controls["music_volume"].isEnabled()
            w.controls["mute"].setChecked(False); assert w.controls["source_volume"].isEnabled()
            w.toggle_advanced(); w.save(True); saved=e.load_json(w.statefile,{})
            assert saved["name_mode"]=="Custom" and saved["prefix"]=="01. " and saved["suffix"]==" (Remix)"
            assert saved["custom_names"]=="Night Drive\n\nOcean Eyes.mp4\nDeep Love"
            qt.processEvents(); assert w.grab().save(str(result.with_name(result.stem+"-no-music.png")))
            w.use_music.setChecked(True); assert w.music_content.isEnabled() and w.music_advanced.isEnabled()
            assert w.selected==original_selected
            cfg={**e.DEFAULTS,"notify":False,"save_history":False,"save_usage":False}
            jobs=[e.Job(None,100.,Path(td)/"One.mp4",[]),e.Job(None,200.,Path(td)/"Two.mp4",[])]
            w.events.put(("planned",(jobs,cfg,False))); w.poll()
            assert w.queue_tree.columnCount()==8
            t=time.monotonic()-20
            w.queue_timing=e.QueueTiming({0:100.,1:200.},t)
            w.events.put(("job_begin",(0,t)))
            w.events.put(("encoder",(0,"h264_qsv",t)))
            w.events.put(("job",(0,.5))); w.poll(); w.refresh_queue_eta()
            assert w.queue_tree.item(0,Q_METHOD).text()=="GPU · Intel QSV"
            assert w.queue_tree.item(1,Q_FINISH).text().startswith("~")
            w.events.put(("encoder",(0,"libx264",t+19))); w.poll()
            assert w.queue_tree.item(0,Q_METHOD).text()=="CPU · x264" and w.queue_tree.item(0,Q_PROGRESS).text()=="0%"
            w.cfg["notify"]=False
            w.events.put(("done",(0,jobs[0],"libx264",cfg,t+20,dt.datetime.now())))
            w.events.put(("finished",(True,t+20,dt.datetime.now()))); w.poll()
            assert w.queue_tree.item(0,Q_RUNTIME).text()=="00:00:20"
            assert "Tổng thời gian đã chạy: 00:00:20" in w.eta_status.text()
            w.close(); qt.processEvents(); w.style_files.cleanup()
            result.write_text("PASS: six pages, all themes, saved settings, method descriptions, wheel-safe menus, music selection, no-music mode, custom names, exact affixes, saved names, screenshots, queue encoder fallback and ETA.\n",encoding="utf-8")
    except BaseException:
        result.write_text(traceback.format_exc(),encoding="utf-8"); raise
    finally: e.settings_path=original_settings_path

def main():
    import sys
    if len(sys.argv)==3 and sys.argv[1]=="--smoke-test":
        try: smoke_test(sys.argv[2])
        except BaseException: raise SystemExit(1)
        return
    qt=make_app(); w=App(); w.show(); raise SystemExit(qt.exec())
