"""Generated evaluation data independent of the Windows fixture. Never reads the desktop."""
import json
import secrets
import statistics
import string
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil
from PIL import Image, ImageFont, ImageDraw
from core import omnivision as ov
from core.screenview import Element
from core.omni_pixels import words, shapes
from core.voice import VoiceState

def run():
    proc = psutil.Process()
    proc.cpu_percent()
    state = (("demo.exe","Preview",1,77),(-1920,0,1700,960),"virtual",(-1920,0,0,1080))
    times, frame_times, ocr_times = [], [], []
    correct = bad = matches = count = found = 0
    wall = time.monotonic()
    for _ in range(16):
        cells = [Element(j,"button",secrets.token_hex(2),"",-1880+(j%8)*200,40+(j//8)*80,130,40)
                 for j in range(64)]
        t = time.perf_counter()
        scene = ov.assemble(state,cells)
        times.append(1000*(time.perf_counter()-t))
        for e in cells:
            count+=1
            hit = scene.at(e.center)
            correct += bool(hit and hit.rect==e.rect)
            bad += bool(scene.at((e.center[0],e.center[1]+35)))
    if sys.platform=="win32":
        detector = VoiceState()
        with ThreadPoolExecutor(max_workers=1) as pool:
            for font in ("arial","consola","segoeui"):
                image = Image.new("RGB",(1050,370),"white")
                draw = ImageDraw.Draw(image)
                tokens = [str(secrets.randbelow(800)+100) for _ in range(12)]
                for i,token in enumerate(tokens):
                    x,y = 20+250*(i%4), 18+112*(i//4)
                    draw.rectangle((x,y,x+180,y+75),outline="black",width=2)
                    draw.text((x+50,y+13),token,font=ImageFont.truetype(font+".ttf",34),fill="black")
                boxes = list(shapes(image))
                for i in range(12):
                    a,b = 20+250*(i%4),18+112*(i//4)
                    found += any(abs(a-x)<5 and abs(b-y)<5 and abs(w-180)<6 and abs(h-75)<6 for x,y,w,h in boxes)
                start = time.monotonic()
                job = pool.submit(words,image)
                while not job.done():
                    t=time.perf_counter()
                    detector.snapshot()
                    frame_times.append((time.perf_counter()-t)*1000)
                    time.sleep(.01)
                ocr_times.append(round((time.monotonic()-start)*1000))
                for i,token in enumerate(tokens):
                    matches += any(token==text and (x-20)//250==i%4 and (y-18)//112==i//4
                                   for text,(x,y,w,h) in job.result())
    return dict(targets=[correct,count],empty_hits=bad,scene_median_ms=statistics.median(times),
                ocr=[matches,36], shapes=[found,36],ocr_ms=ocr_times,voice_ticks=len(frame_times),
                voice_snapshot_max_ms=max(frame_times,default=None),seconds=time.monotonic()-wall,
                process_cpu_percent=proc.cpu_percent(),rss_mib=proc.memory_info().rss/2**20,
                model_calls=ov.engine.requests)

if __name__=="__main__":
    print(json.dumps(run(),indent=2))
