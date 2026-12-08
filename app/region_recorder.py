# -*- coding: utf-8 -*-
"""局部录屏 2.1 — Windows portable application."""
import ctypes, os, sys, time, threading, json, traceback, queue
from ctypes import wintypes
# Must precede Tk, MSS and audio initialization. All coordinates are physical pixels.
u=ctypes.WinDLL('user32',use_last_error=True)
u.SetProcessDpiAwarenessContext.argtypes=[ctypes.c_void_p]
try:
    if not u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try: u.SetProcessDPIAware()
    except Exception: pass
u.GetParent.argtypes=[wintypes.HWND];u.GetParent.restype=wintypes.HWND
u.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT]
u.RegisterHotKey.argtypes=[wintypes.HWND,ctypes.c_int,wintypes.UINT,wintypes.UINT]
u.SetWindowDisplayAffinity.argtypes=[wintypes.HWND,wintypes.DWORD]
u.SetWindowDisplayAffinity.restype=wintypes.BOOL
u.UnregisterHotKey.argtypes=[wintypes.HWND,ctypes.c_int]
u.PeekMessageW.argtypes=[ctypes.POINTER(wintypes.MSG),wintypes.HWND,wintypes.UINT,wintypes.UINT,wintypes.UINT]
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
from recorder_engine import Recorder, audio_devices

BG='#101b2a'; PANEL='#1c2c40'; FG='#f0f4fa'; MUTED='#9baec5'; ACCENT='#55d9ac'
def bounds(): return tuple(u.GetSystemMetrics(i) for i in (76,77,78,79))
def cursor():
    p=wintypes.POINT();u.GetCursorPos(ctypes.byref(p));return p.x,p.y
def hwnd(win): return u.GetParent(win.winfo_id()) or win.winfo_id()
def place(win,x,y,w,h):
    win.update_idletasks()
    # Tk treats negative geometry offsets as distance from the right/bottom.
    # SetWindowPos supports signed virtual-desktop positions directly.
    u.SetWindowPos(hwnd(win),wintypes.HWND(-1),int(x),int(y),int(w),int(h),0x0040)

def normalized_region(p0,p1,screen):
    vx,vy,vw,vh=screen
    x=max(vx,min(p0[0],p1[0]));y=max(vy,min(p0[1],p1[1]))
    right=min(vx+vw,max(p0[0],p1[0]));bottom=min(vy+vh,max(p0[1],p1[1]))
    w=(right-x)//2*2;h=(bottom-y)//2*2
    return (x,y,w,h) if w>=40 and h>=40 else None

class GlobalHotkey:
    """Dedicated message thread: Tcl must never consume our WM_HOTKEY."""
    def __init__(self):
        self.events=queue.Queue();self.ready=threading.Event();self.done=threading.Event();self.ok=False
        self.thread=threading.Thread(target=self.run,daemon=True,name='F9-hotkey');self.thread.start();self.ready.wait(3)
    def run(self):
        self.thread_id=ctypes.windll.kernel32.GetCurrentThreadId()
        self.ok=bool(u.RegisterHotKey(None,0x5247,0x4000,0x78));self.ready.set()
        try:
            msg=wintypes.MSG()
            while not self.done.wait(.01):
                while u.PeekMessageW(ctypes.byref(msg),None,0x312,0x312,1):
                    if msg.wParam==0x5247:self.events.put('toggle')
        finally:
            if self.ok:u.UnregisterHotKey(None,0x5247)
    def close(self):
        self.done.set();self.thread.join(timeout=2)

class App:
    def __init__(self):
        self.root=tk.Tk(); self.root.title('局部录屏 2.1')
        self.root.geometry('730x680');self.root.minsize(730,680);self.root.configure(bg=BG)
        self.root.protocol('WM_DELETE_WINDOW',self.quit)
        self.region=None;self.selector=None;self.border=None;self.recorder=None;self.stopbar=None;self.stopbar_excluded=False
        self.state='idle';self.result=None;self.closing=False;self.hotkey=False
        self.output=Path.home()/'Videos'/'局部录屏'
        self.output.mkdir(parents=True,exist_ok=True)
        self.config_path=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'RegionRecorder'/'settings.json'
        self.fps=tk.IntVar(value=30);self.system=tk.BooleanVar(value=True);self.mic=tk.BooleanVar(value=False)
        self.mark_cursor=tk.BooleanVar(value=False)
        self.status=tk.StringVar(value='先选择区域，再点击开始录制；F9 为可选快捷键')
        self.region_text=tk.StringVar(value='尚未选择区域')
        self.path_text=tk.StringVar(value=str(self.output));self.elapsed=tk.StringVar(value='00:00')
        self.loop_devices={};self.mic_devices={};self.last_path=None
        self.make_ui();self.root.update_idletasks()
        self.root.geometry(f'{max(730,self.content.winfo_reqwidth())}x{max(680,self.content.winfo_reqheight())}')
        self.root.minsize(max(730,self.content.winfo_reqwidth()),max(680,self.content.winfo_reqheight()))
        self.load_settings();self.refresh_devices()
        self.hotkey_service=GlobalHotkey();self.hotkey=self.hotkey_service.ok
        if not self.hotkey:
            self.status.set('F9 暂不可用，可正常点击开始和停止按钮录制。')
        self.root.after(30,self.poll)

    def make_ui(self):
        style=ttk.Style();style.theme_use('clam')
        style.configure('TCombobox',fieldbackground=PANEL,background=PANEL,foreground='black',padding=6)
        style.configure('TCheckbutton',background=BG,foreground=FG,font=('Microsoft YaHei UI',10))
        style.map('TCheckbutton',background=[('active',BG)])
        style.configure('TRadiobutton',background=BG,foreground=FG)
        outer=tk.Frame(self.root,bg=BG,padx=26,pady=20);self.content=outer;outer.pack(fill='both',expand=True)
        tk.Label(outer,text='局部录屏',font=('Microsoft YaHei UI',24,'bold'),bg=BG,fg=FG).pack(anchor='w')
        tk.Label(outer,text='只录你选中的区域 · 系统声音 · 可选麦克风',font=('Microsoft YaHei UI',10),bg=BG,fg=MUTED).pack(anchor='w',pady=(3,16))
        row=tk.Frame(outer,bg=PANEL,padx=14,pady=12);row.pack(fill='x')
        tk.Label(row,textvariable=self.region_text,bg=PANEL,fg=FG,font=('Consolas',13)).pack(side='left')
        self.select_btn=tk.Button(row,text='框选区域',command=self.select,bg=ACCENT,fg=BG,relief='flat',padx=16,pady=7);self.select_btn.pack(side='right')
        opts=tk.Frame(outer,bg=BG);opts.pack(fill='x',pady=14)
        ttk.Checkbutton(opts,text='录制系统声音',variable=self.system).grid(row=0,column=0,sticky='w',padx=(0,10),pady=4)
        self.loop_combo=ttk.Combobox(opts,state='readonly',width=47);self.loop_combo.grid(row=0,column=1,sticky='ew')
        ttk.Checkbutton(opts,text='录制麦克风',variable=self.mic).grid(row=1,column=0,sticky='w',pady=4)
        self.mic_combo=ttk.Combobox(opts,state='readonly',width=47);self.mic_combo.grid(row=1,column=1,sticky='ew')
        opts.columnconfigure(1,weight=1)
        self.refresh_btn=tk.Button(opts,text='刷新声音设备',command=self.refresh_devices,bg=PANEL,fg=FG,relief='flat');self.refresh_btn.grid(row=2,column=1,sticky='e',pady=3)
        row=tk.Frame(outer,bg=BG);row.pack(fill='x',pady=(0,8))
        tk.Label(row,text='帧率',bg=BG,fg=MUTED).pack(side='left')
        self.fps_combo=ttk.Combobox(row,textvariable=self.fps,values=(24,30,60),state='readonly',width=5);self.fps_combo.pack(side='left',padx=10)
        ttk.Checkbutton(row,text='显示鼠标黄点',variable=self.mark_cursor).pack(side='left',padx=12)
        tk.Label(outer,text='点击开始录制；录制中点击悬浮条的停止按钮。F9 可选。',bg=BG,fg=MUTED,font=('Microsoft YaHei UI',10)).pack(anchor='w',pady=(3,12))
        row=tk.Frame(outer,bg=BG);row.pack(fill='x')
        tk.Label(row,text='保存到',bg=BG,fg=MUTED).pack(side='left')
        tk.Label(row,textvariable=self.path_text,bg=BG,fg=FG,anchor='w',wraplength=470).pack(side='left',padx=10,fill='x',expand=True)
        self.folder_btn=tk.Button(row,text='更改',command=self.choose_folder,bg=PANEL,fg=FG,relief='flat');self.folder_btn.pack(side='right')
        row=tk.Frame(outer,bg=BG);row.pack(fill='x',pady=(20,10))
        self.rec_btn=tk.Button(row,text='●  开始录制',command=self.toggle,bg=ACCENT,fg=BG,font=('Microsoft YaHei UI',13,'bold'),relief='flat',padx=20,pady=10);self.rec_btn.pack(side='left')
        tk.Label(row,textvariable=self.elapsed,bg=BG,fg=FG,font=('Consolas',23)).pack(side='right')
        tk.Label(outer,textvariable=self.status,bg=BG,fg=MUTED,anchor='w',justify='left',wraplength=660,font=('Microsoft YaHei UI',10)).pack(fill='x',pady=5)
        row=tk.Frame(outer,bg=BG);row.pack(fill='x',side='bottom',pady=(10,0))
        tk.Button(row,text='打开保存文件夹',command=lambda:os.startfile(str(self.output)),bg=PANEL,fg=FG,relief='flat',padx=12,pady=6).pack(side='left')
        tk.Label(row,text='MP4 / H.264 + AAC',bg=BG,fg=MUTED).pack(side='right')
        self.option_widgets=[]
        def walk(parent):
            for widget in parent.winfo_children():
                if isinstance(widget,ttk.Checkbutton): self.option_widgets.append(widget)
                walk(widget)
        walk(outer)

    def load_settings(self):
        try:
            data=json.loads(self.config_path.read_text(encoding='utf8'))
            self.output=Path(data['output']);self.output.mkdir(parents=True,exist_ok=True);self.path_text.set(str(self.output))
            self.fps.set(data.get('fps',30));self.system.set(data.get('system',True));self.mic.set(data.get('mic',False))
            self.mark_cursor.set(data.get('cursor',False))
        except Exception: pass
    def save_settings(self):
        try:
            self.config_path.parent.mkdir(parents=True,exist_ok=True)
            self.config_path.write_text(json.dumps(dict(output=str(self.output),fps=self.fps.get(),system=self.system.get(),mic=self.mic.get(),cursor=self.mark_cursor.get()),ensure_ascii=False,indent=2),encoding='utf8')
        except Exception: pass
    def refresh_devices(self):
        if self.state!='idle': return
        try:
            loops,mics,default=audio_devices()
            self.loop_devices={f'{d["name"]}  #{d["index"]}':d for d in loops}
            self.mic_devices={f'{d["name"]}  #{d["index"]}':d for d in mics}
            self.loop_combo['values']=list(self.loop_devices) or ['未检测到播放设备']
            self.mic_combo['values']=list(self.mic_devices) or ['未检测到麦克风']
            selected=next((k for k,v in self.loop_devices.items() if v['index']==default),None)
            self.loop_combo.set(selected or self.loop_combo['values'][0]);self.mic_combo.current(0)
        except Exception as e: self.status.set(f'读取声音设备失败：{e}')
    def choose_folder(self):
        if self.state!='idle': return
        path=filedialog.askdirectory(initialdir=self.output)
        if path: self.output=Path(path);self.path_text.set(path);self.save_settings()

    def select(self):
        if self.state!='idle': return
        self.root.withdraw();self.clear_border();self.p0=None
        vx,vy,vw,vh=bounds();self.origin=(vx,vy)
        win=tk.Toplevel(self.root);win.title('框选录制区域 - 局部录屏')
        win.attributes('-topmost',True);win.attributes('-alpha',.32)
        win.attributes('-fullscreen',True);win.configure(bg='black')
        self.selector=win
        self.canvas=tk.Canvas(win,bg='black',highlightthickness=0,cursor='crosshair');self.canvas.pack(fill='both',expand=True)
        self.canvas.create_text(vw//2,45,text='拖动框选录制区域  ·  Esc 取消',fill='white',font=('Microsoft YaHei UI',22))
        self.canvas.bind('<ButtonPress-1>',self.down);self.canvas.bind('<B1-Motion>',self.move);self.canvas.bind('<ButtonRelease-1>',self.up)
        win.bind('<Escape>',lambda e:self.cancel_select());win.protocol('WM_DELETE_WINDOW',self.cancel_select)
        place(win,vx,vy,vw,vh);win.focus_force()
    def down(self,e):
        self.p0=cursor();vx,vy=self.origin;x,y=self.p0
        self.canvas.delete('selection');self.rect=self.canvas.create_rectangle(x-vx,y-vy,x-vx,y-vy,outline='#ffe14b',width=3,tags='selection')
        self.label=self.canvas.create_text(x-vx,y-vy,text='',fill='white',anchor='sw',font=('Consolas',16),tags='selection')
    def move(self,e):
        if not self.p0:return
        x,y=cursor();vx,vy=self.origin;x0,y0=self.p0
        self.canvas.coords(self.rect,x0-vx,y0-vy,x-vx,y-vy)
        self.canvas.coords(self.label,min(x0,x)-vx,max(30,min(y0,y)-vy-10))
        self.canvas.itemconfigure(self.label,text=f'{abs(x-x0)//2*2} × {abs(y-y0)//2*2}')
    def up(self,e):
        if not self.p0:return
        region=normalized_region(self.p0,cursor(),bounds());self.p0=None
        if not region:self.canvas.delete('selection');return
        self.region=region;self.selector.destroy();self.selector=None
        x,y,w,h=region;self.region_text.set(f'{w} × {h} px    ({x}, {y})')
        self.root.deiconify();self.draw_border();self.status.set('选区已锁定。点击开始录制；录制范围为边框内侧。')
    def cancel_select(self):
        if self.selector:self.selector.destroy();self.selector=None
        self.root.deiconify()
        if self.region:self.draw_border()
    def draw_border(self):
        self.clear_border();x,y,w,h=self.region
        self.border=tk.Toplevel(self.root);self.border.overrideredirect(True);self.border.attributes('-topmost',True)
        key='#010203';self.border.configure(bg=key);self.border.attributes('-transparentcolor',key)
        cv=tk.Canvas(self.border,bg=key,highlightthickness=0);cv.pack(fill='both',expand=True)
        cv.create_rectangle(2,2,w+6,h+6,outline='#ffd23f',width=4)
        place(self.border,x-4,y-4,w+8,h+8)
    def clear_border(self):
        if self.border:self.border.destroy();self.border=None
    def show_stopbar(self):
        self.hide_stopbar()
        bar=tk.Toplevel(self.root);self.stopbar=bar
        bar.title('录制控制 - 局部录屏 2.1');bar.overrideredirect(True);bar.attributes('-topmost',True)
        bar.configure(bg=PANEL)
        tk.Label(bar,text='● 录制中',bg=PANEL,fg='#ff776d',font=('Microsoft YaHei UI',11,'bold'),padx=12).pack(side='left')
        self.stop_time=tk.Label(bar,text='00:00',bg=PANEL,fg=FG,font=('Consolas',16),padx=8);self.stop_time.pack(side='left')
        self.stop_btn=tk.Button(bar,text='■ 停止录制',command=self.stop,bg='#ff776d',fg=BG,relief='flat',font=('Microsoft YaHei UI',11,'bold'),padx=14,pady=8,state='disabled')
        self.stop_btn.pack(side='left',padx=8,pady=8)
        bar.update_idletasks();bw,bh=bar.winfo_reqwidth(),bar.winfo_reqheight()
        vx,vy,vw,vh=bounds();x,y,w,h=self.region
        # Keep control entirely outside the crop whenever space permits.
        candidates=[(vx+12,vy+12),(vx+vw-bw-12,vy+12),(vx+12,vy+vh-bh-12),(vx+vw-bw-12,vy+vh-bh-12),
                    (x,y+h+8),(x,y-bh-8),(x+w+8,y),(x-bw-8,y)]
        outside=next(((px,py) for px,py in candidates if vx<=px and vy<=py and px+bw<=vx+vw and py+bh<=vy+vh
                     and (px+bw<=x or px>=x+w or py+bh<=y or py>=y+h)),None)
        px,py=outside or (vx+max(0,(vw-bw)//2),vy+12)
        place(bar,px,py,bw,bh)
        self.stopbar_excluded=bool(u.SetWindowDisplayAffinity(hwnd(bar),0x11))
        self.stopbar_rect=(px,py,bw,bh)
        if not outside and not self.stopbar_excluded:
            self.hide_stopbar()
            raise RuntimeError('此系统无法将停止按钮排除出视频。请重选区域，在选区外留出停止按钮的位置。')
    def hide_stopbar(self):
        if self.stopbar:self.stopbar.destroy();self.stopbar=None

    def controls(self,enabled):
        state='normal' if enabled else 'disabled'
        for widget in self.option_widgets+[self.select_btn,self.refresh_btn,self.folder_btn]:widget.configure(state=state)
        for widget in (self.loop_combo,self.mic_combo,self.fps_combo):widget.configure(state='readonly' if enabled else 'disabled')
    def toggle(self):
        if self.selector or self.state in ('starting','saving'):return
        if self.state=='recording':self.stop()
        elif self.state=='idle':self.start()
    def start(self):
        if not self.region:self.select();return
        system_device=self.loop_devices.get(self.loop_combo.get()) if self.system.get() else None
        mic_device=self.mic_devices.get(self.mic_combo.get()) if self.mic.get() else None
        if self.system.get() and not system_device:messagebox.showerror('无法录制系统声音','请连接播放设备并刷新，或取消系统声音。');return
        if self.mic.get() and not mic_device:messagebox.showerror('没有麦克风','当前电脑没有可用麦克风。请连接后刷新，或取消麦克风。');return
        try:self.show_stopbar()
        except Exception as e:
            messagebox.showerror('无法显示停止按钮',str(e));return
        self.save_settings();self.state='starting';self.controls(False);self.clear_border()
        self.rec_btn.configure(state='disabled',text='正在准备…');self.status.set('准备录制…')
        self.root.withdraw()
        # Ensure windows have disappeared from compositor before first capture.
        self.root.after(250,lambda:self.begin(system_device,mic_device))
    def begin(self,system_device,mic_device):
        try:
            self.recorder=Recorder(self.region,self.fps.get(),self.output,system_device,mic_device,self.mark_cursor.get())
            self.recorder.start();self.state='recording'
            self.rec_btn.configure(state='normal',text='■  停止录制',bg='#ff776d')
            self.status.set('正在录制；点击悬浮条的停止按钮。')
            self.stop_btn.configure(state='normal')
            if self.closing:self.stop()
        except Exception as e:
            self.hide_stopbar();self.state='idle';self.root.deiconify();self.controls(True);self.rec_btn.configure(state='normal',text='●  开始录制',bg=ACCENT)
            self.status.set('启动失败');messagebox.showerror('录制启动失败',str(e))
            if self.closing:self.finish_quit()
    def stop(self):
        if self.state!='recording':return
        self.state='saving'
        if self.stopbar:self.stop_btn.configure(state='disabled',text='正在保存…')
        self.rec_btn.configure(state='disabled',text='正在保存…');self.status.set('正在合成 MP4，请稍候…')
        # Keep the excluded stop bar until capture and encoding have finished.
        threading.Thread(target=self.finalize,daemon=True).start()
    def finalize(self):
        try:self.result=(True,self.recorder.stop())
        except Exception as e:self.result=(False,str(e))
    def poll(self):
        while not self.hotkey_service.events.empty():
            self.hotkey_service.events.get_nowait();self.toggle()
        if self.state=='recording':
            seconds=int(time.perf_counter()-self.recorder.t0);self.elapsed.set(f'{seconds//60:02d}:{seconds%60:02d}')
            if self.stopbar:self.stop_time.configure(text=self.elapsed.get())
            if self.recorder.error or any(t.error for t in self.recorder.audio):self.stop()
        if self.result is not None:
            ok,value=self.result;self.result=None;self.state='idle';self.hide_stopbar()
            self.root.deiconify();self.controls(True);self.rec_btn.configure(state='normal',text='●  开始录制',bg=ACCENT)
            if ok:
                path,stats=value;self.last_path=path
                unique=max(0,stats['frames']-stats['duplicated'])
                self.status.set(f'已保存：{path.name}\n{stats["duration"]:.1f} 秒 · 实际新画面 {unique/max(stats["duration"],.01):.1f} 帧/秒')
            else:
                self.status.set('录制失败，临时素材已保留');messagebox.showerror('录制失败',value)
            if self.closing:self.finish_quit();return
            self.draw_border()
        self.root.after(30,self.poll)
    def quit(self):
        self.closing=True
        if self.state=='recording':self.stop()
        elif self.state in ('saving','starting'):return
        else:self.finish_quit()
    def finish_quit(self):
        self.hide_stopbar()
        self.save_settings()
        self.hotkey_service.close()
        self.root.destroy()

if __name__=='__main__':
    if '--self-test' in sys.argv:
        from self_test import run
        sys.exit(run(Path(sys.argv[sys.argv.index('--self-test')+1])))
    if sys.platform!='win32':raise SystemExit('仅支持 Windows')
    try:App().root.mainloop()
    except Exception:
        log=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'RegionRecorder'/'crash.log'
        log.parent.mkdir(parents=True,exist_ok=True);log.write_text(traceback.format_exc(),encoding='utf8')
        messagebox.showerror('启动失败',f'错误详情：{log}')
