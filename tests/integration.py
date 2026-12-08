"""Own-app integration test. No mouse/keyboard injection or user-app automation."""
import sys, time, math, json, threading, wave, winsound, importlib.util
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).parents[1]/'app'))
import region_recorder as gui
import tkinter as tk
import numpy as np
from recorder_engine import Recorder,audio_devices
OUT=Path(__file__).parents[1]/'验收';OUT.mkdir(exist_ok=True)
results={'coordinate_cases':[],'recordings':[],'limits':['OS scaling currently 100%; other scaling cases use coordinate unit tests, not OS changes.','No physical microphone found.','Physical mouse/F9 GUI test was interrupted; application methods tested in-process.']}
for screen,p0,p1,expected in [((0,0,1920,1080),(250,250),(890,610),(250,250,640,360)),((-1920,0,3840,1080),(-1700,200),(-1000,600),(-1700,200,700,400)),((0,-1080,1920,2160),(800,-400),(100,-900),(100,-900,700,500)),((0,0,1920,1080),(-20,-30),(641,361),(0,0,640,360))]:
    actual=gui.normalized_region(p0,p1,screen);assert actual==expected,(actual,expected)
    results['coordinate_cases'].append(dict(screen=screen,p0=p0,p1=p1,actual=actual))
assert gui.normalized_region((10,10),(12,12),(0,0,1920,1080)) is None
app=gui.App();app.save_settings=lambda:None;app.output=OUT;app.root.withdraw()
card=tk.Toplevel(app.root);card.title('局部录屏自动验收板');card.overrideredirect(True);card.configure(bg='#183048');card.attributes('-topmost',True)
vx,vy,vw,vh=gui.bounds();gui.place(card,vx,vy,vw,vh)
c=tk.Canvas(card,bg='#183048',highlightthickness=0);c.pack(fill='both',expand=True)
for x in range(0,vw,100):c.create_line(x,0,x,vh,fill='#456078');c.create_text(x+5,40,text=f'X={x}',fill='white',anchor='nw')
for y in range(0,vh,100):c.create_line(0,y,vw,y,fill='#456078');c.create_text(10,y+8,text=f'Y={y}',fill='white',anchor='nw')
c.create_rectangle(250,250,890,610,fill='#12ae70',outline='')
c.create_rectangle(250,250,270,270,fill='#ff3040',outline='')
c.create_rectangle(870,590,890,610,fill='#3070ff',outline='')
c.create_text(570,310,text='640 × 360  PHYSICAL PIXELS',fill='white',font=('Consolas',20))
c.create_text(570,365,text='系统声音 / 动画连续性验收',fill='white',font=('Microsoft YaHei UI',18))
ball=c.create_oval(280,430,320,470,fill='#ffe04b',outline='')
clock=c.create_text(570,555,fill='white',font=('Consolas',20));start=time.perf_counter()
def animate():
    s=time.perf_counter()-start;x=290+500*(.5+.5*math.sin(s*2))
    c.coords(ball,x,430,x+30,460);c.itemconfigure(clock,text=f'{s:09.3f}')
    app.root.after(16,animate)
animate()
loops,mics,default=audio_devices();loop=next((d for d in loops if d['index']==default),None)
results['devices']=dict(loopback=loop,microphones=mics,hotkey_registered=app.hotkey)
# Known waveform: silence / 440 Hz / silence / 880 Hz / silence.
sr=48000;t=np.arange(sr*8)/sr
signal=np.zeros(len(t),dtype=np.float64)
mask=(t>=1)&(t<3);signal[mask]=.22*np.sin(2*np.pi*440*t[mask])
mask=(t>=4)&(t<6);signal[mask]=.22*np.sin(2*np.pi*880*t[mask])
tone=OUT/'测试音源.wav'
with wave.open(str(tone),'wb') as w:w.setnchannels(2);w.setsampwidth(2);w.setframerate(sr);w.writeframes(np.repeat((signal*32767).astype('<i2')[:,None],2,axis=1).tobytes())

def run_case(label,fps,system=False,duration=5,region=(250,250,640,360)):
    done=threading.Event();box={}
    rec=Recorder(region,fps,OUT,system_device=loop if system else None)
    rec.start()
    if system:winsound.PlaySound(str(tone),winsound.SND_FILENAME|winsound.SND_ASYNC)
    def finish():
        try:box['value']=rec.stop()
        except Exception as e:box['error']=str(e)
        finally:done.set()
    app.root.after(int(duration*1000),lambda:threading.Thread(target=finish,daemon=True).start())
    def wait():
        if done.is_set():app.root.quit()
        else:app.root.after(30,wait)
    app.root.after(30,wait);app.root.mainloop()
    if system:winsound.PlaySound(None,0)
    assert 'error' not in box,box
    path,stats=box['value'];results['recordings'].append(dict(case=label,path=str(path),stats=stats))
    (OUT/'integration_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')

# Keep own card covering user desktop. Test baseline logic without altering original.
def baseline():
    spec=importlib.util.spec_from_file_location('original',Path(__file__).parents[1]/'source_original'/'region_recorder.py')
    original=importlib.util.module_from_spec(spec);spec.loader.exec_module(original)
    old=original.App();old.close_selector();old.selecting=False;old.region=(250,250,640,360);old.build_ui()
    saved={}
    def baseline_saved(ok,err): saved.update(ok=ok,err=err)
    old.after_save=baseline_saved
    old.out_dir=str(OUT);old.cursor_var.set(False);old.start()
    app.root.after(5000,old.stop)
    def wait():
        if saved:
            assert saved['ok'],saved['err']
            results['baseline']=dict(path=old.last_path,region=old.region,result=saved)
            old.quit();app.root.quit()
        else:app.root.after(40,wait)
    app.root.after(50,wait);app.root.mainloop()

app.root.update();time.sleep(.5);app.root.update();baseline()
run_case('silent_30fps',30)
run_case('system_30fps',30,True,8)
run_case('silent_60fps',60)
run_case('fullhd_30fps',30,False,5,(0,0,vw//2*2,vh//2*2))
# In-process selector events and lifecycle, at Tk 150% font scaling.
card.withdraw();app.root.tk.call('tk','scaling',1.5)
app.select();app.root.update();gui.cursor=lambda:(250,250);app.down(None);gui.cursor=lambda:(890,610);app.up(None)
assert app.region==(250,250,640,360)
results['selector_internal']=dict(region=app.region,tk_scaling=app.root.tk.call('tk','scaling'),hotkey_registered=app.hotkey)
app.clear_border();app.root.withdraw();card.deiconify();app.root.update()
app.system.set(False);app.mic.set(False);app.fps.set(30);app.hotkey_service.events.put('toggle')
def stop_lifecycle():app.hotkey_service.events.put('toggle')
app.root.after(4000,stop_lifecycle)
def wait_lifecycle():
    if app.last_path is not None:
        results['ui_lifecycle']=dict(path=str(app.last_path),state=app.state,status=app.status.get());app.root.quit()
    else:app.root.after(50,wait_lifecycle)
app.root.after(50,wait_lifecycle);app.root.mainloop()
assert app.state=='idle';assert app.last_path.exists()
# Restore user-facing defaults; don't persist test-only settings/output.
app.system.set(True);app.mic.set(False);app.fps.set(30);app.output=Path.home()/'Videos'/'局部录屏'
app.hotkey_service.close();app.root.destroy()
(OUT/'integration_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(results,ensure_ascii=False,indent=2))
