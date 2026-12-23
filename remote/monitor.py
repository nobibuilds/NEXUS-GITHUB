"""remote/monitor.py — real system telemetry for the phone.

Everything here is measured on this computer at the moment it is sent; a value
that cannot be measured is sent as null and the phone shows "not available".
Nothing is estimated or invented.

Sources: psutil (CPU, RAM, disks, network, battery, uptime, processes), NVML
via nvidia-ml-py (NVIDIA GPU load/temperature/memory), psutil/WMI (CPU
temperature, which many Windows PCs do not expose without vendor drivers).
"""
from __future__ import annotations

import sys
import threading
import time

_WIN = sys.platform == "win32"


class _Gpu:
    def __init__(self):
        self.ok = None
        self._lock = threading.Lock()

    def read(self) -> list[dict]:
        if self.ok is False:
            return []
        with self._lock:
            try:
                import pynvml
                pynvml.nvmlInit()
            except Exception:
                self.ok = False
                return []
            out = []
            try:
                for i in range(pynvml.nvmlDeviceGetCount()):
                    h = pynvml.nvmlDeviceGetHandleByIndex(i)
                    name = pynvml.nvmlDeviceGetName(h)
                    name = name.decode() if isinstance(name, bytes) else name
                    row = {"name": name, "util": None, "temp_c": None, "mem_used_mb": None, "mem_total_mb": None}
                    try:
                        row["util"] = float(pynvml.nvmlDeviceGetUtilizationRates(h).gpu)
                    except Exception:
                        pass
                    try:
                        row["temp_c"] = float(pynvml.nvmlDeviceGetTemperature(h, 0))
                    except Exception:
                        pass
                    try:
                        m = pynvml.nvmlDeviceGetMemoryInfo(h)
                        row["mem_used_mb"], row["mem_total_mb"] = m.used // 2**20, m.total // 2**20
                    except Exception:
                        pass
                    out.append(row)
                self.ok = True
            except Exception:
                self.ok = False
            finally:
                try:
                    pynvml.nvmlShutdown()
                except Exception:
                    pass
            return out


class Monitor:
    def __init__(self):
        self._gpu = _Gpu()
        self._net_prev = None
        self._disk_prev = None
        self._temp = (0.0, None)
        self._procs_primed = 0.0
        self._lock = threading.Lock()
        self._alert_at: dict[str, float] = {}
        self._cpu_hot = 0

    def _cpu_temp(self):
        t, val = self._temp
        if time.monotonic() - t < 15:
            return val
        val = None
        try:
            import psutil
            temps = getattr(psutil, "sensors_temperatures", lambda: {})() or {}
            for name in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
                if temps.get(name):
                    val = float(temps[name][0].current)
                    break
        except Exception:
            pass
        if val is None and _WIN:
            try:
                import pythoncom
                import wmi
                pythoncom.CoInitialize()
                try:
                    tz = wmi.WMI(namespace="root/wmi").MSAcpi_ThermalZoneTemperature()
                    if tz:
                        c = tz[0].CurrentTemperature / 10.0 - 273.15
                        if 5 < c < 120:
                            val = round(c, 1)
                finally:
                    pythoncom.CoUninitialize()
            except Exception:
                pass
        self._temp = (time.monotonic(), val)
        return val

    def snapshot(self, processes: bool = False) -> dict:
        import psutil
        now = time.time()
        with self._lock:
            vm = psutil.virtual_memory()
            out = {
                "ts": now,
                "cpu": {"percent": psutil.cpu_percent(interval=None),
                        "per_core": psutil.cpu_percent(interval=None, percpu=True),
                        "cores": psutil.cpu_count(logical=True),
                        "freq_mhz": None, "temp_c": self._cpu_temp()},
                "ram": {"percent": vm.percent, "used_gb": round(vm.used / 2**30, 2),
                        "total_gb": round(vm.total / 2**30, 2)},
                "gpu": self._gpu.read(),
                "disks": [], "net": {}, "battery": None,
                "uptime_s": int(now - psutil.boot_time()),
            }
            try:
                f = psutil.cpu_freq()
                out["cpu"]["freq_mhz"] = round(f.current) if f else None
            except Exception:
                pass
            for part in psutil.disk_partitions(all=False):
                if "cdrom" in (part.opts or "") or not part.fstype:
                    continue
                try:
                    u = psutil.disk_usage(part.mountpoint)
                except OSError:
                    continue
                if u.total < 2**30:
                    continue
                out["disks"].append({"mount": part.mountpoint, "percent": u.percent,
                                     "used_gb": round(u.used / 2**30, 1), "total_gb": round(u.total / 2**30, 1)})
            try:
                n = psutil.net_io_counters()
                cur = (time.monotonic(), n.bytes_sent, n.bytes_recv)
                if self._net_prev:
                    dt = max(0.001, cur[0] - self._net_prev[0])
                    out["net"] = {"up_bps": max(0, (cur[1] - self._net_prev[1]) / dt),
                                  "down_bps": max(0, (cur[2] - self._net_prev[2]) / dt),
                                  "sent_total": n.bytes_sent, "recv_total": n.bytes_recv}
                else:
                    out["net"] = {"up_bps": None, "down_bps": None,
                                  "sent_total": n.bytes_sent, "recv_total": n.bytes_recv}
                self._net_prev = cur
            except Exception:
                pass
            try:
                b = psutil.sensors_battery()
                if b is not None:
                    out["battery"] = {"percent": round(b.percent), "plugged": b.power_plugged,
                                      "secs_left": None if b.secsleft in (psutil.POWER_TIME_UNLIMITED,
                                                                         psutil.POWER_TIME_UNKNOWN) else b.secsleft}
            except Exception:
                pass
            if processes:
                out["processes"] = self.top_processes()
        return out

    def top_processes(self, n: int = 12) -> list[dict]:
        import psutil
        rows = []
        for p in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                cpu = p.cpu_percent(interval=None)
                mem = p.info["memory_info"].rss if p.info.get("memory_info") else 0
                rows.append({"pid": p.info["pid"], "name": p.info.get("name") or "?",
                             "cpu": cpu, "mem_mb": round(mem / 2**20)})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        primed = time.monotonic() - self._procs_primed < 600
        self._procs_primed = time.monotonic()
        rows.sort(key=lambda r: (r["cpu"] if primed else 0, r["mem_mb"]), reverse=True)
        return rows[:n]

    def alerts(self, snap: dict) -> list[tuple[str, str]]:
        """Health warnings, each at most every 10 minutes."""
        out = []

        def add(key, title, body):
            if time.monotonic() - self._alert_at.get(key, -1e9) > 600:
                self._alert_at[key] = time.monotonic()
                out.append((title, body))

        cpu = snap["cpu"]["percent"]
        self._cpu_hot = self._cpu_hot + 1 if cpu >= 92 else 0
        if self._cpu_hot >= 3:
            add("cpu", "CPU is very busy", f"CPU has been at {cpu:.0f}% for a while.")
        if snap["ram"]["percent"] >= 92:
            add("ram", "Memory almost full", f"RAM is at {snap['ram']['percent']:.0f}%.")
        t = snap["cpu"].get("temp_c")
        if t and t >= 90:
            add("temp", "CPU is hot", f"CPU temperature is {t:.0f} °C.")
        for g in snap["gpu"]:
            if g.get("temp_c") and g["temp_c"] >= 88:
                add("gpu_temp", "GPU is hot", f"{g['name']} is at {g['temp_c']:.0f} °C.")
        for d in snap["disks"]:
            if d["percent"] >= 95:
                add("disk" + d["mount"], "Disk almost full", f"{d['mount']} is {d['percent']:.0f}% full.")
        b = snap.get("battery")
        if b and not b["plugged"] and b["percent"] <= 15:
            add("battery", "Battery low", f"Battery at {b['percent']}% and not charging.")
        return out
