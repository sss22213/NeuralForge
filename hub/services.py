"""Independent probes. HTTP requests only read the last observation."""

import os
import threading
import time
from urllib.parse import urlsplit

import httpx

from . import jobs, storage
from .core import db, one

LIMIT = 3
INTERVAL = 15


def gpu(name):
    if not jobs.ENABLED:
        return "disabled"
    info = jobs.req(name, "/api/ps" if name == "OLLAMA" else "/api/health")
    if name == "OLLAMA":
        return "ready" if isinstance(info.get("models"), list) else "unavailable"
    flag = "heretic_available" if name == "HERETIC" else "runner_available"
    if info.get("status") != "ok" or info.get(flag) is not True:
        return "unavailable"
    if any(info.get(k) for k in ("active_jobs", "active_job", "active_think_job")):
        return "busy"
    return "ready"


def scanner():
    storage.clam()
    return "ready"


def nas():
    if not os.getenv("NAS_ROOT"):
        return "unconfigured"
    storage.nas()
    return "ready"


def hf():
    with db(timeout=1) as c:
        if not one(c, "select 1 from locations where kind='hf' limit 1"):
            return "unconfigured"
    # Probe only the public API. Never include private IDs or credentials.
    result = httpx.get(
        "https://huggingface.co/api/models?limit=1", timeout=2, trust_env=False
    )
    result.raise_for_status()
    return "ready" if isinstance(result.json(), list) else "unavailable"


class Probe:
    """One single-flight worker per service, even for blocked filesystem calls."""

    def __init__(self, name, check, port=None):
        self.name, self.check, self.port = name, check, port
        self.wake = threading.Event()
        self.lock = threading.Lock()
        self.started = self.checked = self.latency = None
        self.state = "checking"

    def poll(self):
        with self.lock:
            start = self.started = time.monotonic()
        try:
            state = self.check()
        except (TimeoutError, httpx.TimeoutException):
            state = "timeout"
        except Exception:
            state = "offline"
        with self.lock:
            elapsed = time.monotonic() - start
            self.state = "timeout" if elapsed >= LIMIT else state
            self.checked = int(time.time() * 1000)
            self.latency = round(elapsed * 1000)
            self.started = None

    def snapshot(self, refresh=False):
        with self.lock:
            active = self.started is not None
            expired = active and time.monotonic() - self.started >= LIMIT
            if (
                refresh
                and not active
                and (not self.checked or time.time() * 1000 - self.checked >= 5000)
            ):
                self.wake.set()
            return dict(
                id=self.name,
                port=self.port,
                state="timeout" if expired else self.state,
                checked=self.checked,
                latency=None if expired else self.latency,
                checking=(active and not expired) or self.wake.is_set(),
            )

    def run(self, stop):
        while not stop.is_set():
            self.wake.clear()
            self.poll()
            if not stop.is_set():
                self.wake.wait(INTERVAL)


def port_for(name):
    try:
        url = urlsplit(jobs.HOSTS[name])
        return url.port or (443 if url.scheme == "https" else 80)
    except ValueError:
        return None


def monitors():
    items = [
        Probe(k.lower(), lambda name=k: gpu(name), port_for(k))
        for k in ("HERETIC", "FORGE", "OLLAMA")
    ]
    return [*items, Probe("scanner", scanner), Probe("nas", nas), Probe("hf", hf)]
