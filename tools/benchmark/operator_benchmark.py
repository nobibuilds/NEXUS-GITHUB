"""Offline regression sample. Run as python -m tools.benchmark.operator_benchmark."""
import json
import statistics
import time

import psutil
from core.operator_plan import compile_plan, tool_call
from tools.test_operator import OperatorTests


def measure():
    examples = {
        "check cpu": "operator_probe",
        "open Calculator then maximize it": "open_app window_control",
        "list windows": "window_control",
        "read screen": "desktop_context",
        "click Apply expecting Saved": "desktop_context",
        "visit https://example.org then read page": "browser_control browser_control",
        "search weather": "browser_control",
        "download https://example.org/file.pdf": "operator_download",
        "find sample.pdf": "file_controller",
        "create note.docx: example": "operator_output",
        r"inspect C:\example": "project_workspace",
        r"test C:\example": "project_workspace",
    }
    case = OperatorTests()
    process = psutil.Process()
    try:
        case.setUp()
        before = process.cpu_times()
        rss = [process.memory_info().rss]
        start = time.perf_counter()
        matched = sum(" ".join(tool_call(s)[0] for s in compile_plan(text)) == expected
                      for text, expected in examples.items())
        folder = case.path/"out"
        folder.mkdir()
        actions, times = [], []
        success = restored = 0
        for i, ext in enumerate("txt md docx xlsx pptx pdf".split()*2):
            name = f"sample{i}.{ext}"
            collision = i % 3 == 0
            if collision:
                (folder/name).write_bytes(b"original")
            tick = time.perf_counter()
            task = case.finish(case.queue("metrics then create " + name + ": {{result}}"))
            times.append(round(1000*(time.perf_counter()-tick), 2))
            rss.append(process.memory_info().rss)
            state = task["op_state"]
            actions.extend(state["attempts"])
            dest = folder/(f"sample{i} (2).{ext}" if collision else name)
            ok = task["status"] == "done" and dest.is_file() and dest.stat().st_size > 0
            success += int(ok)
            if collision and ok and state["repairs"] and (folder/name).read_bytes() == b"original":
                restored += 1
        wall = time.perf_counter()-start
        after = process.cpu_times()
        def latency(values):
            return {"median": statistics.median(values), "p95": sorted(values)[int(.95*len(values))]}
        print(json.dumps(dict(routes=[matched,len(examples)], verified_attempts=[sum(a["verified"] for a in actions),len(actions)],
                              verified_missions=[success,len(times)], recovered=[restored,4],
                              step_ms=latency([a["ms"] for a in actions]), mission_ms=latency(times),
                              wall_s=round(wall,3), cpu_s=round(after.user+after.system-before.user-before.system,3),
                              rss_mib=[round(x/1048576,1) for x in (rss[0], max(rss))])))
        return matched == len(examples) and success == len(times) and restored == 4
    finally:
        case.doCleanups()


if __name__ == "__main__":
    raise SystemExit(0 if measure() else 1)
