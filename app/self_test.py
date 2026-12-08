"""Packaged smoke test with a self-owned calibration window only."""
import json,time,threading
from pathlib import Path

def run(folder):
    from region_recorder import App,place
    from recorder_engine import Recorder,audio_devices
    import tkinter as tk
    import imageio_ffmpeg
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    app=App();app.save_settings=lambda:None;app.root.withdraw()
    card=tk.Toplevel(app.root);card.overrideredirect(True);card.attributes('-topmost',True)
    cv=tk.Canvas(card,bg='#12ae70',highlightthickness=0);cv.pack(fill='both',expand=True)
    cv.create_text(240,80,text='局部录屏 · 应用程序自检',font=('Microsoft YaHei UI',18),fill='white')
    ball=cv.create_oval(20,160,50,190,fill='#ffe04b',outline='')
    place(card,200,200,480,270)
    loops,mics,default=audio_devices();loop=next((d for d in loops if d['index']==default),None)
    app.output=folder;app.region=(200,200,480,270);app.system.set(bool(loop));app.mic.set(False);app.fps.set(30)
    if loop:app.loop_combo.set(next(k for k,d in app.loop_devices.items() if d['index']==loop['index']))
    start=time.perf_counter();outcome={}
    def animate():
        x=20+int((time.perf_counter()-start)*100)%400;cv.coords(ball,x,160,x+30,190)
        app.root.after(16,animate)
    animate()
    def begin():
        app.hotkey=False  # Regression: clicking must work even when F9 registration fails.
        app.rec_btn.invoke()
    app.root.after(600,begin)
    app.root.after(4500,lambda:app.stop_btn.invoke())
    def check():
        if app.last_path:
            outcome.update(ok=True,path=str(app.last_path),hotkey_registered=app.hotkey,ffmpeg=imageio_ffmpeg.get_ffmpeg_exe(),microphones=len(mics),system_audio=bool(loop),button_start_stop=True,f9_disabled_during_test=True,stopbar_excluded=app.stopbar_excluded);app.root.quit()
        elif time.perf_counter()-start>30:
            outcome.update(ok=False,state=app.state,error='self test timeout');app.root.quit()
        else:app.root.after(50,check)
    app.root.after(50,check);app.root.mainloop()
    app.hotkey_service.close();app.root.destroy()
    (folder/'packaged_self_test.json').write_text(json.dumps(outcome,ensure_ascii=False,indent=2),encoding='utf8')
    return 0 if outcome.get('ok') else 1
