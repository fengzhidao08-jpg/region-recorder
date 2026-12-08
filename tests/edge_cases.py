import sys,time,json,threading,winsound
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'app'))
from region_recorder import App,place
from recorder_engine import Recorder,audio_devices
import tkinter as tk
out=Path(__file__).parents[1]/'验收'/'edge_cases';out.mkdir(exist_ok=True)
app=App();app.save_settings=lambda:None;app.root.withdraw()
card=tk.Toplevel(app.root);card.overrideredirect(True);card.attributes('-topmost',True)
c=tk.Canvas(card,bg='#12ae70',highlightthickness=0);c.pack(fill='both',expand=True)
c.create_text(240,130,text='双输入混音 / 异常恢复测试',fill='white',font=('Microsoft YaHei UI',16));place(card,250,250,480,270)
app.root.update();time.sleep(.4)
loops,mics,default=audio_devices();loop=next(d for d in loops if d['index']==default)
rec=Recorder((250,250,480,270),30,out,loop,loop)
rec.start();winsound.PlaySound(str(out.parent/'测试音源.wav'),winsound.SND_FILENAME|winsound.SND_ASYNC)
app.root.after(5000,app.root.quit);app.root.mainloop();path,stats=rec.stop();winsound.PlaySound(None,0)
res=dict(two_input_mix=dict(path=str(path),stats=stats,note='Both inputs use loopback; no physical microphone available.'))
rec=Recorder((250,250,480,270),30,out);rec.start();time.sleep(.4);rec.process.kill();time.sleep(.3)
try:rec.stop();raise AssertionError('Expected failure')
except RuntimeError as e:
 assert not rec.output.exists();assert rec.work.exists();assert not rec.timer_active
 res['encoder_failure']=dict(error=str(e),partial_preserved=True,successful_mp4_not_created=True)
# Closing during startup must also finish saving and exit.
app.region=(250,250,480,270);app.output=out;app.system.set(False);app.mic.set(False)
app.start();app.quit();app.root.mainloop()
assert app.state=='idle';assert app.last_path and app.last_path.exists()
res['quit_during_startup']=dict(path=str(app.last_path),state=app.state)
(out/'edge_results.json').write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(res,ensure_ascii=False))
