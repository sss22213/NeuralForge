"""Manage the configured Ollama server without giving browsers access to its API."""

import hashlib
import json
import logging
import re
import threading
import time
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import catalog, jobs, management, storage as fs
from .core import allrows, create_job, db, fail, guard, one, version

router = APIRouter(prefix="/api/admin/ollama")
LOG = logging.getLogger(__name__)
OFFLINE = "Ollama 無法連線或回應逾時"
CHANGED = "Ollama 模型已變更，請更新清單"
EXISTS = "此引擎名稱已存在，請勿重複匯入"
BUSY = "作業進行中，請稍後重試"
REJECTED = "Ollama 拒絕操作，請檢查模型名稱、格式及空間"
PROTECTED = "此標籤由平台管理"
QUEUE = "ollama_queue"
RUNNING = "ollama_running"


class Action(BaseModel):
    action: Literal["pull", "copy", "load", "unload", "delete"]
    model: str = Field(min_length=1, max_length=320)
    digest: str = Field(default="", max_length=128)
    destination: str = Field(default="", max_length=160)


def canonical(name):
    key = name.lower().removeprefix("registry.ollama.ai/").removeprefix("library/")
    return key if ":" in key.split("/")[-1] else key + ":latest"


def new_name(value):
    # User-supplied pulls only go to the default registry. No host or URL input.
    value = value.strip()
    if (
        not re.fullmatch(r"(?:[\w-]+/)?[\w][\w.-]*(?::[\w][\w.-]*)?", value, re.ASCII)
        or ".." in value
    ):
        fail("請輸入 Ollama 模型名稱，例如 qwen3:8b", 422)
    if canonical(value).startswith("mh-"):
        fail(PROTECTED, 409)
    return value


def models(path):
    rows = jobs.req("OLLAMA", path)["models"]
    if not isinstance(rows, list) or not all(
        isinstance(m, dict)
        and isinstance(m.get("name"), str)
        and m["name"]
        and isinstance(m.get("digest"), str)
        and m["digest"]
        for m in rows
    ):
        raise ValueError()
    return rows


def inventory(u):
    tags = models("/api/tags")
    running = {m["name"]: m for m in models("/api/ps")}
    with db() as c:
        links = {
            x["runtime"]["model"]: x
            for x in allrows(
                c,
                """select v.id,v.runtime,r.owner,r.name from versions v join repos r on r.id=v.repo
             where v.runtime is not null""",
            )
        }
    result = []
    for tag in tags:
        name = tag["name"]
        link = links.get(name)
        if link and link["owner"] != u:
            continue
        active = running.get(name)
        info = tag.get("details") or {}
        result.append(
            dict(
                name=name,
                digest=tag["digest"],
                size=tag.get("size", 0),
                modified=tag.get("modified_at"),
                family=info.get("family"),
                parameters=info.get("parameter_size"),
                quant=info.get("quantization_level"),
                format=info.get("format"),
                context=(active or {}).get("context_length")
                or info.get("context_length"),
                loaded=bool(active),
                vram=(active or {}).get("size_vram", 0),
                protected=bool(
                    (canonical(name).startswith("mh-") and not link)
                    or (link and link["runtime"]["digest"] != tag["digest"])
                    or (jobs.JUDGE and canonical(name) == canonical(jobs.JUDGE))
                ),
                linked=link["id"]
                if link and link["runtime"]["digest"] == tag["digest"]
                else None,
                title=link["name"] if link else None,
            )
        )
    return sorted(result, key=lambda m: (not m["loaded"], m["name"].lower()))


@router.get("")
def listing(u=Depends(management.administrator)):
    if not jobs.ENABLED:
        fail("此站尚未啟用 GPU 派工", 503)
    try:
        return fs.bounded(lambda: inventory(u), 4)
    except (OSError, httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
        fail(OFFLINE, 503)


@router.post("", status_code=202)
def enqueue(x: Action, u=Depends(management.administrator)):
    if not jobs.ENABLED:
        fail("此站尚未啟用 GPU 派工", 503)
    if x.action == "pull":
        x.model = new_name(x.model)
    elif not x.digest:
        fail(CHANGED, 422)
    if x.action == "copy":
        x.destination = new_name(x.destination)
    else:
        x.destination = ""
    with db() as c:
        c.execute("select pg_advisory_xact_lock(hashtext('ollama-actions'))")
        if one(
            c,
            "select 1 from jobs where kind='ollama' and phase in (%s,%s) and (params->>'model'=%s or params->>'destination'=%s)",
            QUEUE,
            RUNNING,
            x.model,
            x.model,
        ):
            fail(BUSY, 409)
        return create_job(
            c, u, "ollama", dict(**x.model_dump(), title=x.model), phase=QUEUE
        )


def progress(j, completed, total):
    if jobs.get_job(j["id"])["cancel"]:
        raise fs.Invalid("已取消")
    jobs.update(j["id"], result={"transferred": completed, "total": total})


def stream_status(client, j, path, body):
    last = 0
    success = False
    with client.stream("POST", path, json={**body, "stream": True}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            event = json.loads(line)
            if event.get("error"):
                raise fs.Invalid(REJECTED)
            success = event.get("status") == "success"
            if path == "/api/pull" and time.monotonic() - last > 0.5:
                progress(j, event.get("completed", 0), event.get("total", 0))
                last = time.monotonic()
    if not success:
        raise fs.Invalid("Ollama 未確認完成，請更新清單")


def ensure_free(name):
    if any(canonical(m["name"]) == canonical(name) for m in models("/api/tags")):
        raise fs.Invalid(EXISTS)


def manage(client, j):
    if not management.enabled(j["owner"]):
        raise fs.Invalid("設定管理員已變更")
    p = j["params"]
    action, name = p["action"], p["model"]
    if action == "pull":
        ensure_free(new_name(name))
        stream_status(client, j, "/api/pull", dict(model=name))
        return
    item = next((m for m in inventory(j["owner"]) if m["name"] == name), None)
    if not item or item["digest"] != p["digest"]:
        raise fs.Invalid(CHANGED)
    if item["protected"] and action in ("delete", "copy"):
        raise fs.Invalid(PROTECTED)
    if action == "copy":
        dest = new_name(p["destination"])
        ensure_free(dest)
        client.post(
            "/api/copy", json=dict(source=name, destination=dest)
        ).raise_for_status()
        return
    if action == "delete":
        if item["loaded"]:
            raise fs.Invalid("請先釋放此模型的記憶體")
        with db() as c:
            vid = item["linked"]
            if vid:
                jobs.lock_runtime(c, vid)
                v = version(c, vid, j["owner"], True)
                if v["runtime"] != {"model": name, "digest": item["digest"]}:
                    raise fs.Invalid(CHANGED)
                if one(
                    c,
                    "select 1 from jobs where vid=%s and phase not in ('done','failed','cancelled')",
                    vid,
                ):
                    raise fs.Invalid(BUSY)
            client.request(
                "DELETE", "/api/delete", json=dict(model=name), timeout=5
            ).raise_for_status()
            if vid:
                c.execute("update versions set runtime=null where id=%s", (vid,))
        return
    if item["loaded"] != (action == "unload"):
        raise fs.Invalid(CHANGED)
    with guard("ollama-memory", False):
        with db() as c:
            if one(
                c,
                "select 1 from jobs where phase in ('running','dispatching','unknown')",
            ):
                raise fs.Invalid(BUSY)
        response = client.post(
            "/api/generate",
            json=dict(
                model=name, stream=False, keep_alive=0 if action == "unload" else "5m"
            ),
        )
        response.raise_for_status()
        if response.json().get("done") is not True:
            raise fs.Invalid(REJECTED)


def import_gguf(client, j):
    with db() as c:
        v = version(c, j["vid"], j["owner"], True)
        entry = catalog.require(c, v)
    name = "mh-" + v["id"] + ":latest"
    ensure_free(name)
    files = [f for f in v["files"] if f["path"].endswith(".gguf")]
    if not files or v["card"]["format"] != "GGUF":
        raise fs.Invalid("缺少 GGUF 權重")
    total = sum(f["size"] for f in files)
    sent = 0
    last = 0
    manifest = {}
    for f in files:
        digest = "sha256:" + f["sha256"]
        path = "/api/blobs/" + digest
        manifest[f["path"]] = digest
        check = client.head(path)
        if check.status_code == 200:
            sent += f["size"]
            progress(j, sent, total)
            continue
        if check.status_code != 404:
            check.raise_for_status()

        def chunks():
            nonlocal sent, last
            h = hashlib.sha256()

            def local():
                with fs.file_at(fs.locate(v), f["path"]).open("rb") as src:
                    while data := src.read(fs.WINDOW):
                        yield data

            for data in catalog.verified(entry, f) if entry else local():
                h.update(data)
                sent += len(data)
                if time.monotonic() - last > 0.5:
                    progress(j, sent, total)
                    last = time.monotonic()
                yield data
            if h.hexdigest() != f["sha256"]:
                raise fs.Invalid("來源大小或雜湊不符")

        client.post(
            path, content=chunks(), headers={"Content-Length": str(f["size"])}
        ).raise_for_status()
    progress(j, sent, total)
    with db() as c:
        catalog.require(c, version(c, v["id"], j["owner"], True))
    ensure_free(name)
    stream_status(client, j, "/api/create", dict(model=name, files=manifest))


def tick():
    with db() as c:
        j = one(
            c,
            "select * from jobs where phase=%s order by created limit 1 for update skip locked",
            QUEUE,
        )
        if not j:
            return
        c.execute(
            "update jobs set phase=%s,updated=now() where id=%s", (RUNNING, j["id"])
        )
    try:
        if not jobs.ENABLED:
            raise fs.Invalid("此站尚未啟用 GPU 派工")
        with httpx.Client(
            base_url=jobs.HOSTS["OLLAMA"],
            timeout=httpx.Timeout(120, connect=2),
            trust_env=False,
        ) as client:
            if j["kind"] == "import":
                import_gguf(client, j)
            else:
                manage(client, j)
        jobs.update(
            j["id"], phase="saving" if j["kind"] == "import" else "done", error=""
        )
        return
    except HTTPException as e:
        msg = e.detail
    except (fs.Waiting, fs.Invalid) as e:
        msg = str(e)
    except httpx.HTTPStatusError:
        msg = REJECTED
    except (OSError, httpx.HTTPError):
        msg = OFFLINE
    except Exception:
        LOG.exception("Ollama job failed")
        msg = REJECTED
    cancelled = jobs.get_job(j["id"])["cancel"]
    jobs.update(
        j["id"],
        phase="cancelled" if cancelled else "failed",
        error="" if cancelled else msg,
    )


def run(stop):
    def loop():
        with guard("worker-ollama", False):
            with db() as c:
                c.execute(
                    "update jobs set phase='failed',error='Ollama 未確認完成，請更新清單' where phase=%s",
                    (RUNNING,),
                )
            while not stop.is_set():
                try:
                    tick()
                except Exception:
                    LOG.exception("Ollama worker failed")
                stop.wait(0.8)

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()
    return thread
