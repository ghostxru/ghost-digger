from __future__ import annotations

import queue
import threading

from .browser.worker import BrowserWorker
from .config import DEFAULT_PROFILE, load_profiles
from .core.downloader import run_download_worker
from .ui.main_window import MainWindow


def main() -> None:
    profiles = load_profiles()
    active = DEFAULT_PROFILE if DEFAULT_PROFILE in profiles else next(iter(profiles))
    profiles[active]["auto_login"] = False

    config_queue: queue.Queue = queue.Queue()
    events: queue.Queue = queue.Queue()
    video_jobs: queue.Queue = queue.Queue()
    pdf_jobs: queue.Queue = queue.Queue()
    stop = threading.Event()

    browser = BrowserWorker(profiles[active], config_queue, events, pdf_jobs, stop)
    browser_thread = threading.Thread(target=browser.run, daemon=True)
    download_thread = threading.Thread(target=run_download_worker, args=(video_jobs, events, stop), daemon=True)

    window = MainWindow(profiles, active, config_queue, events, video_jobs, pdf_jobs, stop)
    browser_thread.start()
    download_thread.start()
    window.run()

    stop.set()
    browser_thread.join(timeout=8)
    download_thread.join(timeout=5)
