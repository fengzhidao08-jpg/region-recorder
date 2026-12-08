from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).parents[1]/'app'))
from region_recorder import App
import mss.tools
app=App();app.root.attributes("-topmost",True);app.root.update();time.sleep(.7);app.root.update_idletasks()
x,y=app.root.winfo_rootx(),app.root.winfo_rooty();w,h=app.root.winfo_width(),app.root.winfo_height()
with mss.MSS() as s:
 shot=s.grab(dict(left=x,top=y,width=w,height=h));mss.tools.to_png(shot.rgb,shot.size,output=str(Path(__file__).parents[1]/'验收'/'应用界面.png'))
app.hotkey_service.close();app.root.destroy()
