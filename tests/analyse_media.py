import sys,json,subprocess
from pathlib import Path
import numpy as np
from PIL import Image
folder=Path(__file__).parents[1]/'验收'
results=json.loads((folder/'integration_results.json').read_text(encoding='utf8'))
checks=[]
for case in results['recordings']:
 p=Path(case['path']);meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)]))
 subprocess.run(['ffmpeg','-v','error','-i',str(p),'-f','null','-'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
 stream=next(s for s in meta['streams'] if s['codec_type']=='video')
 rgb=subprocess.check_output(['ffmpeg','-v','error','-ss','1','-i',str(p),'-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
 frame=np.frombuffer(rgb,dtype=np.uint8).reshape(stream['height'],stream['width'],3)
 if stream['width']==640:
  Image.fromarray(frame).save(folder/(case['case']+'_frame.png'))
  # Interior 20-pixel fiducials anchor the exact crop origin & bottom right.
  assert np.max(abs(frame[10,10].astype(int)-[255,48,64]))<15,frame[10,10]
  assert np.max(abs(frame[-10,-10].astype(int)-[48,112,255]))<15,frame[-10,-10]
  assert np.max(abs(frame[25,25].astype(int)-[18,174,112]))<15,frame[25,25]
 detail=dict(case=case['case'],width=stream['width'],height=stream['height'],fps=stream['avg_frame_rate'],frames=int(stream['nb_frames']),duration=float(meta['format']['duration']),decode='passed',fiducials='passed' if stream['width']==640 else 'full desktop')
 if case['case']=='system_30fps':
  audio=subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-map','0:a:0','-ac','1','-ar','48000','-f','f32le','-'])
  a=np.frombuffer(audio,dtype='<f4');rms=[]
  for start,end in [(0.1,.7),(1.3,2.6),(3.3,3.8),(4.3,5.6),(6.5,7.5)]:
   window=a[int(start*48000):int(end*48000)];rms.append(float(np.sqrt(np.mean(window**2))))
  peaks=[]
  for start in [1.5,4.5]:
   x=a[int(start*48000):int((start+.5)*48000)];peaks.append(float(np.fft.rfftfreq(len(x),1/48000)[np.argmax(abs(np.fft.rfft(x)))]))
  assert rms[1]>.01 and rms[3]>.01,(rms,peaks)
  assert abs(peaks[0]-440)<5 and abs(peaks[1]-880)<5,peaks
  detail.update(audio_codec=next(s['codec_name'] for s in meta['streams'] if s['codec_type']=='audio'),rms=rms,peaks_hz=peaks)
 checks.append(detail)
(folder/'media_checks.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps(checks,ensure_ascii=False,indent=2))
