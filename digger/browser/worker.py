"""Thread do navegador: captura de rede, leitura do DOM e PDFs na sessão."""
from __future__ import annotations

import base64
import os
import queue
import threading
from typing import Any

import requests
from playwright.sync_api import BrowserContext, Page, Response, sync_playwright

from ..config import STATE_PATH, Profile
from ..core.auth import load_auth_from_state
from ..core.downloader import Job, output_path, status_event
from ..core.media import classify_media, extract_media_id, is_useful_title, normalize_embed_url
from ..core.store import DONE, FAILED, RUNNING
from .dom import collect_iframe_titles, read_page_title

_FETCH_PDF_JS = """
async ({ targetUrl, tokenKey }) => {
    const token = tokenKey ? localStorage.getItem(tokenKey) : null;
    const headers = { 'Accept': 'application/pdf,*/*' };
    if (token) headers['Authorization'] = 'Bearer ' + token;
    const resp = await fetch(targetUrl, { method: 'GET', credentials: 'include', headers });
    if (!resp.ok) return { ok: false, status: resp.status };
    const bytes = new Uint8Array(await resp.arrayBuffer());
    let bin = '';
    for (let i = 0; i < bytes.length; i += 0x8000) {
        bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return { ok: true, b64: btoa(bin) };
}
"""


def fetch_pdf_bytes_in_page(page: Page, url: str, token_key: str) -> bytes:
    result = page.evaluate(_FETCH_PDF_JS, {"targetUrl": url, "tokenKey": token_key})
    if not result or not result.get("ok"):
        raise RuntimeError(f"HTTP {(result or {}).get('status', '?')} ao buscar PDF na sessão")
    return base64.b64decode(result["b64"])


def perform_login(page: Page, context: BrowserContext, cfg: Profile) -> None:
    login_url = (cfg.get("login_url") or "").strip()
    email = os.getenv("DIGGER_EMAIL") or os.getenv("APROVA_EMAIL") or ""
    password = os.getenv("DIGGER_PASSWORD") or os.getenv("APROVA_PASSWORD") or ""
    if not (cfg.get("auto_login") and login_url and email and password):
        return
    page.goto(login_url, wait_until="domcontentloaded")
    page.locator(cfg.get("login_email_selector") or "input[type='email']").first.fill(email)
    page.locator(cfg.get("login_password_selector") or "input[type='password']").first.fill(password)
    button = (cfg.get("login_button_text") or "Entrar").strip()
    page.get_by_role("button", name=button, exact=True).click()
    page.wait_for_function("() => !window.location.pathname.includes('/login')", timeout=45000)
    page.wait_for_timeout(1500)
    context.storage_state(path=str(STATE_PATH))


class BrowserWorker:
    def __init__(
        self, cfg: Profile, config_queue: queue.Queue, events: queue.Queue,
        pdf_jobs: queue.Queue, stop: threading.Event,
    ) -> None:
        self.cfg = dict(cfg)
        self.config_queue = config_queue
        self.events = events
        self.pdf_jobs = pdf_jobs
        self.stop = stop
        self.title = ""
        self.iframes: dict[str, Any] = {"by_url": {}, "by_id": {}, "page_iframe_title": ""}
        self.page: Page

    def say(self, text: str) -> None:
        self.events.put({"type": "status", "text": text})

    def run(self) -> None:
        try:
            self._session()
        except Exception as exc:
            if not self.stop.is_set():
                self.events.put({"type": "browser_closed", "detail": str(exc).splitlines()[0]})

    def _session(self) -> None:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            kwargs = {"storage_state": str(STATE_PATH)} if STATE_PATH.exists() else {}
            context = browser.new_context(**kwargs)
            self.page = context.new_page()
            self.page.on("response", self._on_response)
            self.events.put({"type": "browser_ready"})
            self._goto(self.cfg.get("start_url") or "https://www.google.com/")
            if self.cfg.get("auto_login") and "/login" in self.page.url:
                try:
                    perform_login(self.page, context, self.cfg)
                except Exception as exc:
                    self.say(f"Login automático falhou: {exc}")

            last = ("", "")
            while not self.stop.is_set():
                if self.page.is_closed() or not browser.is_connected():
                    raise RuntimeError("A janela do navegador foi fechada.")
                self._apply_config()
                last = self._scan(last)
                self._download_pdfs()
                self.page.wait_for_timeout(400)
            try:
                context.storage_state(path=str(STATE_PATH))
            finally:
                browser.close()

    def _goto(self, url: str) -> None:
        try:
            self.page.goto(url, wait_until="domcontentloaded")
        except Exception as exc:  # URL inválida ou sem rede não deve derrubar a sessão
            self.say(f"Não foi possível abrir {url}: {str(exc).splitlines()[0]}")

    def _apply_config(self) -> None:
        while True:
            try:
                update = self.config_queue.get_nowait()
            except queue.Empty:
                return
            self.cfg = dict(update["cfg"])
            if update.get("navigate") and self.cfg.get("start_url"):
                self._goto(self.cfg["start_url"])

    def _scan(self, last: tuple[str, str]) -> tuple[str, str]:
        try:
            url = self.page.url
            self.iframes = collect_iframe_titles(self.page)
            iframe_title = self.iframes["page_iframe_title"]
            title = read_page_title(self.page, self.cfg.get("title_selectors") or [], iframe_title)
        except Exception:
            return last  # página em navegação; tenta no próximo ciclo
        self.title = title or self.title
        if (url, title) != last:
            self.events.put({
                "type": "page_url", "url": url, "title": title, "from_iframe": is_useful_title(iframe_title),
            })
        if self.cfg.get("capture_embeds", True):
            for embed in self.iframes["embeds"]:
                named = embed["has_title"] == "1"
                self.events.put({
                    "type": "media", "url": embed["url"], "page_url": url,
                    "title": embed["title"] if named else (iframe_title or title),
                    "from_iframe": named or is_useful_title(iframe_title),
                    "is_embed": True, "embed_kind": embed["kind"],
                })
        return url, title

    def _iframe_title_for(self, url: str, frame_url: str) -> str:
        for candidate in (frame_url, url):
            if candidate and is_useful_title(self.iframes["by_url"].get(candidate, "")):
                return self.iframes["by_url"][candidate]
        for candidate in (url, frame_url):
            media_id = extract_media_id(candidate)
            if media_id and is_useful_title(self.iframes["by_id"].get(media_id, "")):
                return self.iframes["by_id"][media_id]
        return self.iframes["page_iframe_title"]

    def _on_response(self, resp: Response) -> None:
        content_type = (resp.headers or {}).get("content-type", "")
        ok, is_master, is_pdf, is_embed = classify_media(resp.url, content_type, self.cfg)
        if not ok:
            return
        try:
            frame_url = resp.frame.url
        except Exception:
            frame_url = ""
        iframe_title = self._iframe_title_for(resp.url, frame_url)
        embed = normalize_embed_url(resp.url, title=iframe_title) if is_embed else None
        if is_useful_title(iframe_title):
            title, from_iframe = iframe_title, True
        else:
            title = self.title if (is_master or is_pdf or is_embed) else ""
            from_iframe = False
        self.events.put({
            "type": "media", "url": embed["url"] if embed else resp.url, "page_url": self.page.url,
            "title": title, "from_iframe": from_iframe, "is_master": is_master, "is_pdf": is_pdf,
            "is_embed": is_embed, "embed_kind": embed["kind"] if embed else "",
        })

    def _download_pdfs(self) -> None:
        while not self.stop.is_set():
            try:
                job: Job = self.pdf_jobs.get_nowait()
            except queue.Empty:
                return
            self.events.put(status_event(job, RUNNING))
            try:
                out_file = output_path(job, "pdf")
                out_file.write_bytes(self._pdf_bytes(job))
                self.events.put(status_event(job, DONE, str(out_file)))
            except Exception as exc:
                self.events.put(status_event(job, FAILED, str(exc)))

    def _pdf_bytes(self, job: Job) -> bytes:
        token_key = (job.token_key or self.cfg.get("auth_localstorage_key") or "").strip()
        try:
            return fetch_pdf_bytes_in_page(self.page, job.url, token_key)
        except Exception as first:
            origin = (job.origin or self.cfg.get("origin") or "").strip()
            token, jar = load_auth_from_state(origin, token_key)
            headers = {"Referer": job.referer, "Origin": origin,
                       "Authorization": f"Bearer {token}" if token else ""}
            try:
                resp = requests.get(job.url, headers={k: v for k, v in headers.items() if v},
                                    cookies=jar, timeout=30)
                resp.raise_for_status()
            except Exception as second:
                raise RuntimeError(f"{first} | {second}") from second
            return resp.content
