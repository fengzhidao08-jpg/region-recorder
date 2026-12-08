"""Windows capture engine; no Tk calls from worker threads."""
import ctypes, datetime, json, os, queue, subprocess, threading, time, wave
from pathlib import Path
import mss
import numpy as np
import imageio_ffmpeg
import pyaudiowpatch as pa

CREATE_NO_WINDOW = 0x08000000

def audio_devices():
    with pa.PyAudio() as p:
        devices = list(p.get_device_info_generator())
        loops = [d for d in devices if d.get('isLoopbackDevice')]
        mics = [d for d in devices if d['maxInputChannels'] > 0 and not d.get('isLoopbackDevice')
                and p.get_host_api_info_by_index(d['hostApi'])['type'] == pa.paWASAPI]
        try: default_loop = p.get_default_wasapi_loopback()['index']
        except Exception: default_loop = None
        return loops, mics, default_loop

class AudioTrack:
    def __init__(self, p, device, path):
        self.path = Path(path)
        self.rate = int(device['defaultSampleRate'])
        self.channels = min(2, int(device['maxInputChannels']))
        self.wave = wave.open(str(path), 'wb')
        self.wave.setnchannels(self.channels); self.wave.setsampwidth(2); self.wave.setframerate(self.rate)
        self.samples = 0; self.t0 = None; self.error = None; self.overflows = 0
        self.stream = None
        try:
            self.stream = p.open(format=pa.paInt16, channels=self.channels, rate=self.rate,
                                 input=True, input_device_index=device['index'],
                                 frames_per_buffer=1024, stream_callback=self.callback, start=False)
        except Exception:
            self.wave.close()
            raise

    def silence_to(self, count):
        missing = count - self.samples
        while missing > 0:
            n = min(missing, self.rate)
            self.wave.writeframesraw(bytes(n * self.channels * 2))
            self.samples += n; missing -= n

    def callback(self, data, count, info, status):
        try:
            if status: self.overflows += 1
            # WASAPI may stop delivering buffers while the output is silent.
            # Place each callback on the common wall clock, keeping silent gaps.
            position = max(0, round((time.perf_counter() - self.t0) * self.rate) - count)
            if position - self.samples > self.rate // 20:
                self.silence_to(position)
            self.wave.writeframesraw(data); self.samples += len(data) // (self.channels * 2)
            return (None, pa.paContinue)
        except Exception as e:
            self.error = str(e)
            return (None, pa.paAbort)

    def start(self, t0):
        self.t0 = t0
        self.stream.start_stream()

    def close(self, duration):
        if self.stream is not None:
            self.stream.stop_stream(); self.stream.close()
        self.silence_to(round(duration * self.rate))
        self.wave.close()

class Recorder:
    def __init__(self, region, fps, folder, system_device=None, mic_device=None, cursor=False):
        self.region = tuple(map(int, region)); self.fps = int(fps); self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        self.output = self.folder / f'局部录屏_{stamp}.mp4'
        self.work = self.folder / f'.录制临时_{stamp}'
        self.work.mkdir()
        self.system_device = system_device; self.mic_device = mic_device; self.cursor = cursor
        self.stop_event = threading.Event(); self.frames = queue.Queue(maxsize=3)
        self.error = None; self.audio = []; self.p = None; self.process = None
        self.threads = []; self.t0 = None; self.duration = 0.; self.written = 0
        self.stats = dict(region=self.region, fps=fps, captured=0, dropped=0, duplicated=0)
        self.log = None; self.timer_active = False

    def start(self):
        x,y,w,h = self.region
        try:
            self.timer_active = ctypes.windll.winmm.timeBeginPeriod(1) == 0
            self.p = pa.PyAudio() if self.system_device or self.mic_device else None
            for name, device in [('system',self.system_device),('mic',self.mic_device)]:
                if device:
                    self.audio.append(AudioTrack(self.p,device,self.work / f'{name}.wav'))
            self.log = open(self.work/'ffmpeg.log','wb')
            cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','warning','-n',
                 '-f','rawvideo','-pix_fmt','bgra','-s',f'{w}x{h}','-framerate',str(self.fps),'-i','pipe:0',
                 '-an','-c:v','libx264','-preset','ultrafast','-crf','20','-pix_fmt','yuv420p',
                 '-movflags','+faststart',str(self.work/'video.mp4')]
            self.process=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                                          stderr=self.log,creationflags=CREATE_NO_WINDOW)
            self.t0=time.perf_counter()
            for track in self.audio: track.start(self.t0)
            self.threads=[threading.Thread(target=self.capture,name='screen-capture',daemon=True),
                          threading.Thread(target=self.encode,name='video-encoder',daemon=True)]
            for thread in self.threads: thread.start()
        except Exception:
            for track in self.audio:
                try: track.close(0)
                except Exception: pass
            if self.p: self.p.terminate()
            if self.process: self.process.kill(); self.process.wait()
            if self.log: self.log.close()
            self.release_timer()
            raise

    def capture(self):
        x,y,w,h=self.region
        try:
            with mss.MSS() as sct:
                tick=0
                while not self.stop_event.is_set():
                    self.stop_event.wait(max(0,self.t0+tick/self.fps-time.perf_counter()))
                    if self.stop_event.is_set(): break
                    stamp=time.perf_counter()-self.t0
                    shot=sct.grab(dict(left=x,top=y,width=w,height=h))
                    data=shot.bgra
                    if self.cursor:
                        from ctypes import wintypes
                        pt=wintypes.POINT(); ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
                        cx,cy=pt.x-x,pt.y-y
                        arr=np.frombuffer(data,dtype=np.uint8).reshape(h,w,4).copy()
                        if 0<=cx<w and 0<=cy<h:
                            x0,x1=max(0,cx-8),min(w,cx+9);y0,y1=max(0,cy-8),min(h,cy+9)
                            yy,xx=np.ogrid[y0:y1,x0:x1];mask=(xx-cx)**2+(yy-cy)**2<=64
                            sub=arr[y0:y1,x0:x1,:3];sub[mask]=(sub[mask]*.4+np.array([0,210,255])*.6).astype('uint8')
                        data=arr.tobytes()
                    item=(max(0,int(stamp*self.fps)),data)
                    try: self.frames.put_nowait(item)
                    except queue.Full:
                        try: self.frames.get_nowait();self.stats['dropped']+=1
                        except queue.Empty: pass
                        self.frames.put_nowait(item)
                    self.stats['captured']+=1
                    tick=max(tick+1,int((time.perf_counter()-self.t0)*self.fps)+1)
        except Exception as e:
            self.error=f'屏幕采集失败：{e}';self.stop_event.set()
        finally:
            # Encoder always drains until sentinel, even during stop.
            self.frames.put(None)

    def encode(self):
        previous=None
        try:
            while True:
                item=self.frames.get()
                if item is None: break
                index,data=item
                while self.written<index:
                    self.process.stdin.write(previous or data)
                    self.written+=1;self.stats['duplicated']+=1
                if self.written==index:
                    self.process.stdin.write(data);self.written+=1;previous=data
            end=max(1,round(self.duration*self.fps))
            while previous is not None and self.written<end:
                self.process.stdin.write(previous);self.written+=1;self.stats['duplicated']+=1
        except Exception as e:
            self.error=f'视频编码失败：{e}';self.stop_event.set()
            # Release producer if queue was full when encoder failed.
            while True:
                try:
                    if self.frames.get(timeout=.2) is None: break
                except queue.Empty:
                    if not self.threads[0].is_alive(): break
        finally:
            try: self.process.stdin.close()
            except Exception: pass

    def release_timer(self):
        if self.timer_active:
            ctypes.windll.winmm.timeEndPeriod(1);self.timer_active=False

    def stop(self):
        self.duration=time.perf_counter()-self.t0
        self.stop_event.set()
        for track in self.audio:
            try: track.close(self.duration)
            except Exception as e: self.error=f'声音录制失败：{e}'
            if track.error: self.error=f'声音设备中断：{track.error}'
        if self.p: self.p.terminate()
        self.release_timer()
        for thread in self.threads:
            thread.join(timeout=20)
        if any(t.is_alive() for t in self.threads):
            self.process.kill()
            raise RuntimeError(f'编码超时；临时文件已保留：{self.work}')
        try: rc=self.process.wait(timeout=45)
        except subprocess.TimeoutExpired:
            self.process.kill();self.process.wait();rc=-1
        self.log.close()
        if self.error or rc or not self.written:
            raise RuntimeError(f'{self.error or (self.work/"ffmpeg.log").read_text(errors="replace")}\n临时文件：{self.work}')
        video_duration=self.written/self.fps
        if self.audio:
            cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-n','-i',str(self.work/'video.mp4')]
            for track in self.audio: cmd+=['-i',str(track.path)]
            if len(self.audio)==2:
                cmd+=['-filter_complex','[1:a][2:a]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95:latency=1,apad[a]', '-map','0:v:0','-map','[a]']
            else:
                cmd+=['-map','0:v:0','-map','1:a:0','-af','apad']
            cmd+=['-c:v','copy','-c:a','aac','-b:a','192k','-t',str(video_duration),'-movflags','+faststart',str(self.work/'final.mp4')]
            result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=CREATE_NO_WINDOW,timeout=120)
            if result.returncode: raise RuntimeError(result.stderr.decode('utf8','replace')+f'\n临时文件：{self.work}')
            os.replace(self.work/'final.mp4',self.output)
        else: os.replace(self.work/'video.mp4',self.output)
        self.stats.update(duration=video_duration,wall_seconds=self.duration,frames=self.written,
                          audio=[t.path.stem for t in self.audio],audio_status=[t.overflows for t in self.audio],
                          output=str(self.output))
        self.output.with_suffix('.json').write_text(json.dumps(self.stats,ensure_ascii=False,indent=2),encoding='utf8')
        # Only remove our own successful session files; failures stay recoverable.
        import shutil
        shutil.rmtree(self.work)
        return self.output,self.stats
