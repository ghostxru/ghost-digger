"""Fila de vídeos: yt-dlp (com progresso) ou ffmpeg."""
from __future__ import annotations

import queue
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .media import sanitize_filename
from .store import DONE, FAILED, RUNNING


@dataclass
class Job:
    iid: str
    seq: int
    url: str
    title: str
    out_dir: Path
    referer: str = ""
    origin: str = ""
    token_key: str = ""


def output_path(job: Job, extension: str) -> Path:
    job.out_dir.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time())
    name = f"{job.seq:02d} - {sanitize_filename(job.title, fallback=f'item_{stamp}')}"
    path = job.out_dir / f"{name}.{extension}"
    return path if not path.exists() else job.out_dir / f"{name}_{stamp}.{extension}"


def build_command(job: Job, out_file: Path) -> list[str]:
    headers = [(k, v) for k, v in (("Referer", job.referer), ("Origin", job.origin)) if v]
    if shutil.which("yt-dlp"):
        cmd = ["yt-dlp", "--newline", "-o", str(out_file)]
        if job.referer:
            cmd += ["--referer", job.referer]
        for key, value in headers:
            cmd += ["--add-header", f"{key}: {value}"]
        return [*cmd, "--", job.url]
    if shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-y", "-nostdin"]
        if headers:
            cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers)]
        return [*cmd, "-i", job.url, "-c", "copy", str(out_file)]
    raise RuntimeError("Instale o yt-dlp ou o ffmpeg e reabra o programa.")


def status_event(job: Job, status: str, detail: str = "") -> dict[str, str]:
    return {"type": "item_status", "iid": job.iid, "status": status, "detail": detail}


def run_job(job: Job, events: queue.Queue, stop: threading.Event) -> None:
    events.put(status_event(job, RUNNING))
    try:
        out_file = output_path(job, "mp4")
        tail: deque[str] = deque(maxlen=15)
        proc = subprocess.Popen(
            build_command(job, out_file),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
        )
        # encerra o processo filho se o programa for fechado
        threading.Thread(target=_kill_on_stop, args=(proc, stop), daemon=True).start()
        assert proc.stdout is not None
        last = ""
        for line in proc.stdout:
            tail.append(line.strip())
            match = re.search(r"\[download\]\s+([\d.]+)%", line)
            if match and (percent := f"{float(match.group(1)):.0f}%") != last:
                last = percent
                events.put(status_event(job, RUNNING, percent))
        proc.wait()
        if stop.is_set():
            return
        if proc.returncode != 0:
            log = "\n".join(tail)
            reason = "403: link expirado. Reabra a aula para capturar de novo." if "403" in log else (
                next((ln for ln in reversed(tail) if ln), "erro desconhecido"))
            events.put(status_event(job, FAILED, reason))
            return
        events.put(status_event(job, DONE, str(out_file)))
    except Exception as exc:  # o worker não pode morrer por causa de um item
        events.put(status_event(job, FAILED, str(exc)))


def _kill_on_stop(proc: subprocess.Popen, stop: threading.Event) -> None:
    while proc.poll() is None:
        if stop.wait(0.3):
            proc.terminate()
            return


def run_download_worker(jobs: queue.Queue, events: queue.Queue, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            job = jobs.get(timeout=0.3)
        except queue.Empty:
            continue
        run_job(job, events, stop)
