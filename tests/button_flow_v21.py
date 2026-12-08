from pathlib import Path
import sys,time,json,subprocess,tkinter as tk,numpy as np
sys.path.insert(0,str(Path(__file__).parents[1]/'app'))
from region_recorder import App,place,bounds
out=Path(__file__).parents[1]/'验收'/'2.1回归';out.mkdir(exist_ok=True)
a=App();a.save_settings=lambda:None;a.hotkey=False;a.system.set(False);a.mic.set(False);a.root.withdraw();a.output=out
vx,vy,vw,vh=bounds()
card=tk.Toplevel(a.root);card.overrideredirect(True);card.attributes('-topmost',True);card.configure(bg='#12ae70');place(card,vx,vy,vw,vh)
a.root.update();time.sleep(.4)
results=[]
for name,region in [('region',(250,250,640,360)),('fullscreen',(vx,vy,vw//2*2,vh//2*2))]:
 a.region=region;a.last_path=None;a.rec_btn.invoke();a.root.update();bar=a.stopbar_rect;excluded=a.stopbar_excluded
 a.root.after(1800,lambda:a.stop_btn.invoke())
 deadline=time.perf_counter()+15
 def wait():
  if a.last_path:a.root.quit()
  elif time.perf_counter()>deadline:raise RuntimeError('button flow timeout')
  else:a.root.after(30,wait)
 a.root.after(30,wait);a.root.mainloop()
 assert a.state=='idle' and a.last_path.exists()
 a.clear_border();a.root.withdraw();card.lift();a.root.update()
 if name=='fullscreen':
  px,py,bw,bh=bar
  raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(a.last_path),'-vf',f'crop={bw//2*2}:{bh//2*2}:{px-vx}:{py-vy}','-pix_fmt','rgb24','-f','rawvideo','-'])
  frames=np.frombuffer(raw,dtype=np.uint8).reshape(-1,bh//2*2,bw//2*2,3)
  error=int(abs(frames.astype(np.int16)-[18,174,112]).max());assert error<15,('stop button visible',error)
 else:error=None
 results.append(dict(case=name,path=str(a.last_path),f9_available=False,button_start_stop=True,bar=bar,excluded=excluded,bar_crop_max_error=error))
a.hotkey_service.close();a.root.destroy()
(out/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(results,ensure_ascii=False))
