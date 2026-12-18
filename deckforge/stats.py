"""What the Monitor widgets show: CPU, GPU (amdgpu), RAM, disks, network, media and volume."""
from __future__ import annotations

import glob
import shutil
import threading
import time
from pathlib import Path

from . import audio, prefs
from .system import run


def read(path: str, default: str = "") -> str:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


class Sampler:
    """CPU load and network speed are differences between two calls."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.prev: tuple | None = None
        self.last = (0.0, [], 0.0, 0.0)

    def sample(self) -> tuple[float, list[float], float, float]:
        with self.lock:
            now = time.monotonic()
            if self.prev and now - self.prev[0] < 0.5:
                return self.last
            cpu = {}
            for line in read("/proc/stat").splitlines():
                if line.startswith("cpu"):
                    name, *v = line.split()
                    n = [int(x) for x in v[:8]]
                    cpu[name] = (sum(n), n[3] + n[4])
            rx = tx = 0
            for line in read("/proc/net/dev").splitlines()[2:]:
                dev, data = line.split(":", 1)
                if dev.strip().startswith(("en", "eth", "wl")):
                    f = data.split()
                    rx, tx = rx + int(f[0]), tx + int(f[8])
            if self.prev:
                then, old, orx, otx = self.prev
                load = {}
                for k, (total, idle) in cpu.items():
                    dt = total - old.get(k, (0, 0))[0]
                    di = idle - old.get(k, (0, 0))[1]
                    load[k] = round(100 * (dt - di) / dt, 1) if dt > 0 else 0.0
                cores = [load[k] for k in sorted((k for k in load if k != "cpu"), key=lambda k: int(k[3:]))]
                self.last = (load.get("cpu", 0.0), cores, (rx - orx) / (now - then), (tx - otx) / (now - then))
            self.prev = (now, cpu, rx, tx)
            return self.last


SAMPLER = Sampler()


def hwmon(name: str) -> str | None:
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        if read(f"{d}/name") == name:
            return d
    return None


def number(path: str, div: float = 1.0) -> float | None:
    v = read(path)
    return round(int(v) / div, 1) if v.lstrip("-").isdigit() else None


def disks() -> list[dict]:
    out, seen = [], set()
    for line in read("/proc/mounts").splitlines():
        dev, mount = line.split()[:2]
        if not dev.startswith("/dev/") or dev in seen or mount.startswith("/boot"):
            continue
        seen.add(dev)
        u = shutil.disk_usage(mount)
        out.append({"name": "System" if mount in ("/", "/home") else Path(mount).name,
                    "used": u.used, "total": u.total})
    return out


def stats() -> dict:
    cpu, cores, rx, tx = SAMPLER.sample()
    mem = {k: int(v.split()[0]) * 1024 for k, v in
           (l.split(":", 1) for l in read("/proc/meminfo").splitlines())}
    core, amd = hwmon("coretemp") or hwmon("k10temp"), hwmon("amdgpu")
    gpu = {}
    if amd:
        dev = f"{amd}/device"
        gpu = {
            "load": number(f"{dev}/gpu_busy_percent"),
            "temp": number(f"{amd}/temp1_input", 1000),
            "hotspot": number(f"{amd}/temp2_input", 1000),
            "power": number(f"{amd}/power1_average", 1e6),
            "fan": number(f"{amd}/fan1_input"),
            "vram_used": number(f"{dev}/mem_info_vram_used"),
            "vram_total": number(f"{dev}/mem_info_vram_total"),
        }
    freqs = [int(read(f, "0")) for f in glob.glob("/sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq")]
    return {
        "cpu": {"load": cpu, "cores": cores, "temp": number(f"{core}/temp1_input", 1000) if core else None,
                "ghz": round(max(freqs, default=0) / 1e6, 2)},
        "gpu": gpu,
        "ram": {"used": mem["MemTotal"] - mem["MemAvailable"], "total": mem["MemTotal"]},
        "disks": disks(),
        "net": {"rx": rx, "tx": tx},
        "media": run(["playerctl", "metadata", "--format", "{{artist}} – {{title}}"], timeout=3).out.strip(" –"),
        "playing": run(["playerctl", "status"], timeout=3).out == "Playing",
        "volume": run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout=3).out,
        "mic": audio.mic_text(),
        "soundboard": prefs.load()["soundboard_volume"],
        "time": time.time(),
    }
