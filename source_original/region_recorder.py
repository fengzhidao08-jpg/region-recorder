# -*- coding: utf-8 -*-
"""
局部录屏工具（Windows）
像截图一样框选屏幕上的任意区域，之后固定只录这一块。
F9 开始/停止录制。视频保存到：用户文件夹/Videos/局部录屏
"""
import os
import sys
import time
import ctypes
import threading
import subprocess
import datetime
import tkinter as tk
from tkinter import messagebox

# 必须在创建任何窗口之前设置，这样坐标是真实像素，不会被系统缩放干扰
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import numpy as np
import mss
import imageio_ffmpeg

user32 = ctypes.windll.user32

YELLOW = "#ffd23f"
RED = "#e5322d"
INK = "#1b2430"
KEY = "#010203"          # 透明色（边框窗口的中间镂空）
PAD = 4                  # 边框厚度，画在选区外面，不会被录进去
FONT = ("Microsoft YaHei UI", 10)


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def virtual_screen():
    """所有显示器合起来的范围：x, y, 宽, 高"""
    return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
            user32.GetSystemMetrics(78), user32.GetSystemMetrics(79))


def exclude_from_capture(win):
    """让这个窗口不出现在录屏里（Windows 10 2004 及以上有效）"""
    try:
        win.update_idletasks()
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        user32.SetWindowDisplayAffinity(hwnd, 0x11)
    except Exception:
        pass


def draw_cursor(arr, ox, oy):
    """在画面上画一个黄色半透明圆点标出鼠标位置"""
    pt = POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    cx, cy = pt.x - ox, pt.y - oy
    r = 14
    h, w = arr.shape[:2]
    x0, x1 = max(cx - r, 0), min(cx + r + 1, w)
    y0, y1 = max(cy - r, 0), min(cy + r + 1, h)
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
    sub = arr[y0:y1, x0:x1, :3]
    color = np.array([0, 210, 255], dtype=np.float32)   # BGR
    sub[mask] = (sub[mask].astype(np.float32) * 0.45 + color * 0.55).astype(np.uint8)


def even(n):
    return max(2, int(n) // 2 * 2)


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.region = None            # (x, y, w, h) 屏幕真实像素
        self.recording = False
        self.selecting = False
        self.border = None
        self.bar = None
        self.ov = None
        self.hint = None
        self.fps_var = tk.IntVar(value=30)
        self.cursor_var = tk.BooleanVar(value=True)
        self.prev_f9 = False
        self.prev_esc = False
        self.proc = None
        self.thread = None
        self.stop_evt = threading.Event()
        self.rec_error = None
        self.result = None
        self.started_at = 0
        self.last_path = None
        self.out_dir = os.path.join(os.path.expanduser("~"), "Videos", "局部录屏")
        self.start_select()
        self.root.after(60, self.poll)

    # ---------------- 框选区域（像截图一样） ----------------
    def start_select(self):
        self.selecting = True
        for w in (self.border, self.bar):
            if w:
                w.withdraw()
        vx, vy, vw, vh = virtual_screen()
        self.vorig = (vx, vy)
        ov = tk.Toplevel(self.root)
        ov.overrideredirect(True)
        ov.attributes("-topmost", True)
        ov.attributes("-alpha", 0.35)
        ov.configure(bg="black")
        ov.geometry(f"{vw}x{vh}{vx:+d}{vy:+d}")
        cv = tk.Canvas(ov, bg="black", highlightthickness=0, cursor="crosshair")
        cv.pack(fill="both", expand=True)
        cv.bind("<ButtonPress-1>", self.sel_down)
        cv.bind("<B1-Motion>", self.sel_move)
        cv.bind("<ButtonRelease-1>", self.sel_up)
        self.ov, self.cv = ov, cv
        self.rect = None
        self.label = None
        self.p0 = None

        hint = tk.Toplevel(self.root)
        hint.overrideredirect(True)
        hint.attributes("-topmost", True)
        tk.Label(hint, text="拖动鼠标框选录制区域　　Esc 取消", bg=INK, fg="white",
                 font=("Microsoft YaHei UI", 12), padx=16, pady=8).pack()
        hint.update_idletasks()
        pw = user32.GetSystemMetrics(0)
        hint.geometry(f"+{max(pw // 2 - hint.winfo_reqwidth() // 2, 0)}+40")
        self.hint = hint
        ov.focus_force()

    def sel_down(self, e):
        self.p0 = (e.x_root, e.y_root)
        vx, vy = self.vorig
        x, y = e.x_root - vx, e.y_root - vy
        self.rect = self.cv.create_rectangle(x, y, x, y, outline=YELLOW, width=2)
        self.label = self.cv.create_text(x, y, text="", fill=YELLOW, anchor="sw",
                                         font=("Microsoft YaHei UI", 12, "bold"))

    def sel_move(self, e):
        if not self.p0:
            return
        vx, vy = self.vorig
        x0, y0 = self.p0[0] - vx, self.p0[1] - vy
        x1, y1 = e.x_root - vx, e.y_root - vy
        self.cv.coords(self.rect, x0, y0, x1, y1)
        self.cv.itemconfigure(self.label,
                              text=f"{even(abs(x1 - x0))} × {even(abs(y1 - y0))}")
        self.cv.coords(self.label, min(x0, x1), max(min(y0, y1) - 6, 22))

    def sel_up(self, e):
        if not self.p0:
            return
        vx, vy, vw, vh = virtual_screen()
        x0, y0 = self.p0
        x1, y1 = e.x_root, e.y_root
        self.p0 = None
        left, right = max(min(x0, x1), vx), min(max(x0, x1), vx + vw)
        top, bottom = max(min(y0, y1), vy), min(max(y0, y1), vy + vh)
        w, h = right - left, bottom - top
        if w < 40 or h < 40:               # 误点一下，不算选区，继续选
            self.cv.delete("all")
            return
        self.close_selector()
        self.region = (left, top, even(w), even(h))
        self.selecting = False
        self.build_ui()

    def close_selector(self):
        for w in (self.ov, self.hint):
            if w:
                w.destroy()
        self.ov = self.hint = None

    def cancel_select(self):
        self.close_selector()
        self.selecting = False
        if self.region is None:
            self.quit()
        else:
            self.border.deiconify()
            self.bar.deiconify()

    # ---------------- 边框 + 控制条 ----------------
    def build_ui(self):
        for w in (self.border, self.bar):
            if w:
                w.destroy()
        x, y, w, h = self.region
        vx, vy, vw, vh = virtual_screen()

        # 选区边框：中间镂空、可点穿，画在选区外侧一圈
        b = tk.Toplevel(self.root)
        b.overrideredirect(True)
        b.attributes("-topmost", True)
        b.configure(bg=KEY)
        b.attributes("-transparentcolor", KEY)
        bw, bh = w + 2 * PAD, h + 2 * PAD
        b.geometry(f"{bw}x{bh}{x - PAD:+d}{y - PAD:+d}")
        c = tk.Canvas(b, bg=KEY, highlightthickness=0)
        c.pack(fill="both", expand=True)
        self.border_rect = c.create_rectangle(PAD / 2, PAD / 2, bw - PAD / 2, bh - PAD / 2,
                                              outline=YELLOW, width=PAD)
        self.border_cv = c
        self.border = b
        exclude_from_capture(b)

        # 控制条
        bar = tk.Toplevel(self.root)
        bar.overrideredirect(True)
        bar.attributes("-topmost", True)
        bar.configure(bg=INK)
        self.bar = bar

        def btn(text, cmd, bg="#2c3a4a"):
            return tk.Button(bar, text=text, command=cmd, bg=bg, fg="white", font=FONT,
                             relief="flat", bd=0, padx=10, pady=4, cursor="hand2",
                             activebackground="#44566b", activeforeground="white")

        handle = tk.Label(bar, text="⠿", bg=INK, fg="#8c9aa9", font=("Microsoft YaHei UI", 14),
                          cursor="fleur", padx=6)
        handle.pack(side="left")
        handle.bind("<ButtonPress-1>", self.drag_start)
        handle.bind("<B1-Motion>", self.drag_move)

        self.btn_rec = btn("● 开始录制 (F9)", self.toggle, bg=RED)
        self.btn_rec.pack(side="left", padx=3, pady=6)
        self.time_lbl = tk.Label(bar, text="00:00", bg=INK, fg="white", font=FONT, width=6)
        self.time_lbl.pack(side="left")
        self.size_lbl = tk.Label(bar, text=f"{w}×{h}", bg=INK, fg="#8c9aa9", font=FONT)
        self.size_lbl.pack(side="left", padx=(0, 6))
        tk.Checkbutton(bar, text="标出鼠标", variable=self.cursor_var, bg=INK, fg="white",
                       selectcolor=INK, activebackground=INK, activeforeground="white",
                       font=FONT).pack(side="left")
        fps = tk.OptionMenu(bar, self.fps_var, 24, 30, 60)
        fps.configure(bg="#2c3a4a", fg="white", font=FONT, relief="flat", bd=0,
                      highlightthickness=0, activebackground="#44566b", activeforeground="white")
        fps["menu"].configure(font=FONT)
        fps.pack(side="left", padx=3)
        tk.Label(bar, text="帧", bg=INK, fg="#8c9aa9", font=FONT).pack(side="left")
        self.btn_resel = btn("重选区域", self.reselect)
        self.btn_resel.pack(side="left", padx=3)
        btn("打开文件夹", self.open_folder).pack(side="left", padx=3)
        btn("退出", self.quit, bg="#44566b").pack(side="left", padx=(3, 8))

        bar.update_idletasks()
        brw, brh = bar.winfo_reqwidth(), bar.winfo_reqheight()
        bx = min(max(x + w // 2 - brw // 2, vx), vx + vw - brw)
        by = y + h + PAD + 8
        if by + brh > vy + vh:
            by = y - PAD - 8 - brh
        if by < vy:
            by = y + h - brh - 12       # 实在没地方，放进选区内（已设为不被录进视频）
        bar.geometry(f"+{bx}+{by}")
        exclude_from_capture(bar)

    def drag_start(self, e):
        self._dx = e.x_root - self.bar.winfo_x()
        self._dy = e.y_root - self.bar.winfo_y()

    def drag_move(self, e):
        self.bar.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def reselect(self):
        if not self.recording and not self.selecting:
            self.start_select()

    def open_folder(self):
        os.makedirs(self.out_dir, exist_ok=True)
        os.startfile(self.out_dir)

    # ---------------- 录制 ----------------
    def toggle(self):
        if self.selecting or self.region is None:
            return
        if self.recording:
            self.stop()
        elif self.btn_rec["state"] != "disabled":
            self.start()

    def start(self):
        x, y, w, h = self.region
        fps = int(self.fps_var.get())
        os.makedirs(self.out_dir, exist_ok=True)
        name = datetime.datetime.now().strftime("局部录屏_%Y%m%d_%H%M%S.mp4")
        self.last_path = os.path.join(self.out_dir, name)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}",
               "-framerate", str(fps), "-i", "-",
               "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", self.last_path]
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                         creationflags=0x08000000)   # 不弹黑窗口
        except Exception as e:
            self.time_lbl.configure(text="出错")
            messagebox.showerror("无法启动录制", str(e))
            return
        self.rec_error = None
        self.stop_evt.clear()
        self.recording = True
        self.started_at = time.time()
        self.btn_rec.configure(text="■ 停止 (F9)")
        self.btn_resel.configure(state="disabled")
        self.border_cv.itemconfigure(self.border_rect, outline=RED)
        self.thread = threading.Thread(target=self._loop,
                                       args=(x, y, w, h, fps, bool(self.cursor_var.get())),
                                       daemon=True)
        self.thread.start()

    def _loop(self, x, y, w, h, fps, show_cursor):
        mon = {"left": x, "top": y, "width": w, "height": h}
        dt = 1.0 / fps
        try:
            with mss.mss() as sct:
                t0 = time.perf_counter()
                written = 0
                while not self.stop_evt.is_set():
                    img = sct.grab(mon)
                    if show_cursor:
                        arr = np.array(img)
                        draw_cursor(arr, x, y)
                        data = arr.tobytes()
                    else:
                        data = bytes(img.raw)
                    # 按真实时间补帧，保证视频时长和实际一致
                    due = int((time.perf_counter() - t0) * fps) + 1
                    while written < due:
                        self.proc.stdin.write(data)
                        written += 1
                    wait = t0 + written * dt - time.perf_counter()
                    if wait > 0:
                        time.sleep(wait)
        except Exception as e:
            self.rec_error = str(e)

    def stop(self):
        if not self.recording:
            return
        self.recording = False
        self.stop_evt.set()
        self.btn_rec.configure(text="保存中…", state="disabled")
        threading.Thread(target=self._finalize, daemon=True).start()

    def _finalize(self):
        try:
            self.thread.join(timeout=10)
        except Exception:
            pass
        err = ""
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=120)
            err = self.proc.stderr.read().decode("utf-8", "ignore")
        except Exception as e:
            err = str(e)
        ok = (self.proc.returncode == 0 and self.last_path and os.path.exists(self.last_path))
        self.result = (bool(ok), err or self.rec_error or "")

    def after_save(self, ok, err):
        self.btn_rec.configure(text="● 开始录制 (F9)", state="normal")
        self.btn_resel.configure(state="normal")
        self.border_cv.itemconfigure(self.border_rect, outline=YELLOW)
        if ok:
            self.time_lbl.configure(text="已保存")
        else:
            self.time_lbl.configure(text="失败")
            print("录制失败：", err)

    # ---------------- 全局快捷键 + 定时刷新 ----------------
    def poll(self):
        try:
            f9 = bool(user32.GetAsyncKeyState(0x78) & 0x8000)
            if f9 and not self.prev_f9:
                self.toggle()
            self.prev_f9 = f9
            esc = bool(user32.GetAsyncKeyState(0x1B) & 0x8000)
            if esc and not self.prev_esc and self.selecting:
                self.cancel_select()
            self.prev_esc = esc

            if self.recording:
                s = int(time.time() - self.started_at)
                self.time_lbl.configure(text=f"{s // 60:02d}:{s % 60:02d}")
                if self.rec_error:          # 录制线程出错，自动收尾
                    self.stop()
            if self.result is not None:
                ok, err = self.result
                self.result = None
                self.after_save(ok, err)
        except Exception as e:
            print("poll error:", e)
        self.root.after(40, self.poll)

    def quit(self):
        if self.recording:
            self.stop_evt.set()
            try:
                self.thread.join(timeout=5)
                self.proc.stdin.close()
                self.proc.wait(timeout=30)
            except Exception:
                pass
        self.root.destroy()


if __name__ == "__main__":
    if sys.platform != "win32":
        print("这个版本只支持 Windows。")
        sys.exit(1)
    App().root.mainloop()
