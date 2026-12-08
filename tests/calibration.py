import tkinter as tk
import ctypes,time,math,winsound,threading,wave,struct
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
r=tk.Tk();r.title('录屏验收标定板');r.geometry('1100x720+100+100');r.attributes('-topmost',True)
c=tk.Canvas(r,bg='#132338',highlightthickness=0);c.pack(fill='both',expand=True)
for x in range(0,1100,100):
 c.create_line(x,0,x,720,fill='#426078');c.create_text(x+5,25,text=str(x),fill='white',anchor='nw')
for y in range(0,720,100):
 c.create_line(0,y,1100,y,fill='#426078');c.create_text(5,y+35,text=str(y),fill='white',anchor='nw')
c.create_rectangle(150,150,790,510,fill='#17aa68',outline='#ff3a57',width=4)
c.create_text(470,230,text='640 × 360  /  物理像素标定区',fill='white',font=('Microsoft YaHei UI',22))
c.create_text(470,280,text='系统音频测试 440 Hz · 动画与计时',fill='white',font=('Microsoft YaHei UI',16))
b=c.create_oval(180,350,220,390,fill='#ffe24b',outline='');t=c.create_text(470,460,fill='white',font=('Consolas',22))
t0=time.perf_counter()
def tick():
 s=time.perf_counter()-t0;x=180+500*(0.5+0.5*math.sin(s*2));c.coords(b,x,350,x+40,390);c.itemconfigure(t,text=f'{s:09.3f}');r.after(16,tick)
tick()
r.mainloop()
