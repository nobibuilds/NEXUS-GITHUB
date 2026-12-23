"""Reproducible synthetic audio jitter and local routing measurements, no live services."""
import statistics
import time
import json
import psutil
from core.voice.playback import PlaybackEngine
from core import command_scope


def playback(delay):
    clock=[0.]
    device=PlaybackEngine(clock=lambda:clock[0],preroll_ms=delay)
    heard=[]
    for tick in range(12):
        clock[0]=tick*.020
        if tick in (0,3,4,5,6):
            device.enqueue(1,b"\x00\x20"*480)
        block=bytearray(960)
        device._callback(block,480,None,None)
        if any(block):
            heard.append(tick)
    assert len(heard)==5
    return {"first_ms":heard[0]*20,"silent_blocks_between":heard[-1]-heard[0]+1-len(heard)}


def run():
    proc=psutil.Process()
    proc.cpu_percent()
    goals=["what is 33*7","open calculator","extract the visible table to Excel",
           "open Notepad then maximize it","open Chrome settings","calculator kholo","نوٹ پیڈ کھولو",
           "research chips and create a presentation","highlight the number 9 button",
           "create notes from my screen","navigate to about:blank"]
    avoid=["could you explain what a calculator is?", "what is daylight?", "search for today's weather",
           "can a PDF contain pictures?"]
    latencies=[]
    correct=0
    for goal in goals+avoid:
        for _ in range(100):
            start=time.perf_counter_ns()
            direct=command_scope.direct(goal)
            latencies.append((time.perf_counter_ns()-start)/1e6)
        correct+=direct==(goal in goals)
    return {"local_decisions":[correct,len(goals+avoid)],"median_ms":statistics.median(latencies),
            "p95_ms":sorted(latencies)[int(.95*len(latencies))],
            "immediate":playback(0),"preroll":playback(60),"rss_mib":proc.memory_info().rss/2**20,
            "cpu_percent":proc.cpu_percent()}


if __name__=="__main__":
    print(json.dumps(run(),indent=2))
