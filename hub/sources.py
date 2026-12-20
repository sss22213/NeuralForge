"""Read-only discovery, version-pinned transfers and private ingestion."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import time
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from . import storage as fs, jobs, management
from .core import DATA, db, one, need, uid, fail, digest, create_job
from .management import administrator
from .models import new_draft

router = APIRouter(prefix="/api/admin")
TOKEN = management.HF_TOKEN
HF = "https://huggingface.co"
EXTRAS = {
    "config.json",
    "generation_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "tokenizer.model",
    "sentencepiece.bpe.model",
    "spiece.model",
    "vocab.json",
    "vocab.txt",
    "merges.txt",
    "added_tokens.json",
    "preprocessor_config.json",
    "chat_template.json",
    "tokenizer.tiktoken",
    "LICENSE",
    "LICENSE.md",
    "NOTICE",
    "README.md",
}


def location(c, i):
    return need(
        one(
            c,
            "select * from locations where id=%s and kind in ('local','nas','heretic','forge','hf') for share",
            i,
        )
    )


def source_root(loc):
    if loc["kind"] == "nas":
        base = fs.nas() / "sources"
    elif loc["kind"] == "heretic":
        base = jobs.HER / "outputs"
    elif loc["kind"] == "forge":
        base = jobs.WORK / "outputs"
    else:
        base = DATA / "sources"
    return base


def base_dir(loc):
    path = fs.directory(source_root(loc), loc["path"])
    if not path.is_dir():
        fail("來源目錄尚未建立或未掛載", 422)
    return path


def hf_url(loc, ref):
    return (
        HF
        + "/api/models/"
        + loc["path"]
        + "/revision/"
        + quote(ref, safe="")
        + "?blobs=true"
    )


def headers():
    return {"Authorization": "Bearer " + TOKEN} if TOKEN else {}


def check_response(r):
    if r.status_code in (401, 403):
        raise fs.Invalid("無權下載此模型，請檢查授權及 HF_TOKEN")
    if r.status_code == 404:
        raise fs.Invalid("找不到 Hugging Face 模型、版本或檔案")
    if r.status_code != 200:
        raise fs.Invalid(f"Hugging Face 回應異常（HTTP {r.status_code}）")


def remote_files(loc):
    try:
        r = httpx.get(
            hf_url(loc, loc["revision"]),
            headers=headers(),
            timeout=httpx.Timeout(5, connect=2),
            trust_env=False,
        )
        check_response(r)
        obj = r.json()
        commit = obj["sha"]
        if not re.fullmatch("[0-9a-f]{40}", commit):
            raise ValueError()
        files = {}
        for entry in obj["siblings"]:
            path = entry["rfilename"]
            try:
                fs.check_name(path)
            except fs.Invalid:
                continue
            files[path] = dict(
                size=int(entry.get("size") or 0),
                sha256=(entry.get("lfs") or {}).get("sha256"),
            )
        return commit, files
    except fs.Invalid:
        raise
    except httpx.TimeoutException as e:
        raise fs.Invalid("Hugging Face 連線逾時") from e
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        raise fs.Invalid("讀取 Hugging Face 清單失敗，請確認連線、模型及版本") from e


def local_files(loc):
    root = base_dir(loc)
    files = {}
    count = 0

    def denied(e):
        raise e

    for folder, dirs, names in os.walk(root, onerror=denied):
        if ".modelbay-moving" in names:
            dirs.clear()
            continue
        parent = Path(folder)
        relative = parent.relative_to(root)
        dirs[:] = sorted(
            d
            for d in dirs
            if len(relative.parts) < 4
            and not d.startswith((".", "checkpoint-"))
            and not (loc["kind"] in ("forge", "heretic") and d.startswith("mh-"))
            and not (parent / d).is_symlink()
        )
        count += len(names) + len(dirs)
        if count > 40000:
            raise fs.Invalid("目錄過大，請改選較小的子目錄")
        for name in names:
            path = (relative / name).as_posix()
            try:
                fs.check_name(path)
            except fs.Invalid:
                continue
            f = parent / name
            if f.is_symlink() or not f.is_file():
                continue
            st = f.stat()
            files[path] = dict(
                size=st.st_size,
                mtime=st.st_mtime_ns,
                ctime=st.st_ctime_ns,
                inode=st.st_ino,
            )
    return "", files


def discover(loc):
    if loc["kind"] in ("hf", "nas"):
        scan = remote_files if loc["kind"] == "hf" else local_files
        try:
            commit, files = fs.bounded(lambda: scan(loc), 8)
        except TimeoutError as e:
            raise fs.Invalid("來源掃描逾時") from e
    else:
        commit, files = local_files(loc)
    groups = {}
    for path, meta in files.items():
        p = PurePosixPath(path)
        if meta["size"] > 0:
            groups.setdefault(str(p.parent), {})[p.name] = dict(source=path, **meta)
    choices = []
    for folder, entries in sorted(groups.items()):

        def offer(fmt, weights, label):
            selected = sorted(set(weights) | EXTRAS.intersection(entries))
            plan = [dict(path=name, **entries[name]) for name in selected]
            if not plan:
                return
            key = digest(
                json.dumps([loc["id"], loc["path"], fmt, commit, plan], sort_keys=True)
            )
            model = (
                loc["path"].split("/")[-1]
                if loc["kind"] == "hf"
                else (loc["path"].split("/")[-1] or loc["label"])
            )
            if folder != ".":
                parts = folder.split("/")
                model = (
                    parts[-2]
                    if len(parts) > 1 and parts[-1] == "adapter"
                    else parts[-1]
                )
            if fmt == "GGUF":
                model = label.rsplit(".", 1)[0]
            model = (
                re.sub(r"[^a-zA-Z0-9一-鿿._-]+", "-", model).strip(".-_")[:96]
                or "model"
            )
            choices.append(
                dict(
                    id=key,
                    name=model,
                    folder=folder,
                    variant=label,
                    format=fmt,
                    commit=commit,
                    bytes=sum(x["size"] for x in plan),
                    files=plan,
                )
            )

        sf = [
            n
            for n in entries
            if n.endswith(".safetensors") and n != "adapter_model.safetensors"
        ]
        if sf and "config.json" in entries:
            offer(
                "Safetensors",
                sf + [n for n in entries if n.endswith(".safetensors.index.json")],
                "完整權重",
            )
        if {"adapter_config.json", "adapter_model.safetensors"} <= entries.keys():
            offer(
                "LoRA", ["adapter_config.json", "adapter_model.safetensors"], "Adapter"
            )
        variants = {}
        for name in sorted(entries):
            if name.lower().endswith(".gguf"):
                variant = re.sub(r"-\d{5}-of-\d{5}\.gguf$", ".gguf", name)
                variants.setdefault(variant, []).append(name)
        for variant, parts in variants.items():
            if parts[0] != variant:
                total = int(parts[0][-10:-5])
                if total != len(parts) or any(
                    not p.endswith(f"-{n:05d}-of-{total:05d}.gguf")
                    for n, p in enumerate(parts, 1)
                ):
                    continue
            offer("GGUF", parts, variant)
    return choices


@router.get("/locations/{i}/models")
def inventory(i: str, u=Depends(administrator)):
    with db() as c:
        loc = location(c, i)
    result = discover(loc)
    return [{**x, "files": [f["path"] for f in x["files"]]} for x in result]


class ImportRequest(BaseModel):
    candidate: str = Field(pattern=r"^[a-f0-9]{64}$")
    name: str = Field(pattern="^[a-zA-Z0-9一-鿿][a-zA-Z0-9一-鿿_.-]{0,95}$")
    tag: str = Field(default="v1", pattern="^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,60}$")
    place: str = Field(default="", max_length=64)
    task: str = Field(default="文字生成", min_length=1, max_length=60)
    base: str = Field(default="", max_length=150)
    license: str = Field(default="", max_length=100)


@router.post("/locations/{i}/import", status_code=202)
def schedule(i: str, x: ImportRequest, u=Depends(administrator)):
    with db() as c:
        src = location(c, i)
    item = next((m for m in discover(src) if m["id"] == x.candidate), None)
    if not item:
        fail("來源版本或檔案已變動，請重新掃描來源", 409)
    if item["bytes"] > shutil.disk_usage(DATA).free:
        fail("本機暫存空間不足", 507)
    draft_id = uid()
    with db() as c:
        if location(c, i) != src:
            fail("來源設定已變更，請重新掃描", 409)
        card = dict(
            format=item["format"],
            task=x.task,
            language="未指定",
            license=x.license.strip(),
            base=x.base.strip(),
            relation="匯入",
            tags="",
            readme="由管理員匯入。公開前請確認用途、限制與授權。",
            notes="來源匯入",
        )
        plan = [dict(path=f["path"], size=f["size"]) for f in item["files"]]
        d = new_draft(c, u, x.name, x.tag, x.place, plan, card, draft_id)
        if d["id"] != draft_id:
            fail("已有同名草稿", 409)
        place = one(c, "select place from repos where id=%s", d["repo"])["place"]
        if x.place and place != x.place:
            fail("同名模型庫已有儲存位置，請先搬移或使用其他名稱", 409)
        c.execute("update drafts set stage='checking' where id=%s", (draft_id,))
        params = dict(
            location=i,
            draft=draft_id,
            place=place,
            title=x.name + " · " + x.tag,
            sourceLabel=src["label"],
            commit=item["commit"],
            files=item["files"],
            total=item["bytes"],
        )
        return create_job(c, u, "ingest", params, phase="saving")


def remote_chunks(src, commit, f):
    url = (
        HF
        + "/"
        + src["path"]
        + "/resolve/"
        + commit
        + "/"
        + quote(f["source"], safe="/")
    )
    # Follow only HTTPS redirects to Hub file storage. Never send tokens to the CDN.
    with httpx.Client(timeout=httpx.Timeout(90, connect=2), trust_env=False) as client:
        for _ in range(7):
            with client.stream(
                "GET", url, headers=headers() if str(url).startswith(HF + "/") else {}
            ) as r:
                if r.is_redirect and "location" in r.headers:
                    url = r.url.join(r.headers["location"])
                    if (
                        url.scheme != "https"
                        or url.port not in (None, 443)
                        or not (
                            url.host in ("huggingface.co", "hf.co")
                            or url.host.endswith((".huggingface.co", ".hf.co"))
                        )
                    ):
                        raise fs.Invalid("非預期的 Hugging Face 下載位置")
                    continue
                check_response(r)
                yield from r.iter_bytes(chunk_size=1024**2)
                return
    raise fs.Invalid("Hugging Face 重新導向次數過多")


def local_chunks(src, f):
    path = fs.file_at(base_dir(src), f["source"])
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_mtime_ns != f["mtime"]:
            raise fs.Invalid("來源檔案已變更，請重新掃描")
        while chunk := stream.read(1024**2):
            yield chunk
        if os.fstat(stream.fileno()).st_mtime_ns != f["mtime"]:
            raise fs.Invalid("來源檔案在匯入期間變動")


def transfer(j):
    p = j["params"]
    i = p["draft"]
    with db() as c:
        if one(c, "select 1 from versions where id=%s", i):
            return {"vid": i}
        d = need(one(c, "select * from drafts where id=%s", i))
        src = location(c, p["location"])
    if not management.enabled(j["owner"]):
        raise fs.Invalid("設定管理員已變更")
    folder = DATA / "pending" / i
    folder.mkdir(exist_ok=True, mode=0o700)
    done = 0
    last = 0
    for f in p["files"]:
        path = fs.file_at(folder, f["path"])
        write_to = path.with_name("." + path.name + ".part")
        if (
            path.exists()
            and path.stat().st_size == f["size"]
            and (not f.get("sha256") or fs.hashfile(path) == f["sha256"])
        ):
            done += f["size"]
            continue
        h = hashlib.sha256()
        count = 0
        chunks = (
            remote_chunks(src, p["commit"], f) if p["commit"] else local_chunks(src, f)
        )
        if write_to.is_symlink():
            raise fs.Invalid("暫存路徑異常")
        with write_to.open("wb") as stream:
            for chunk in chunks:
                count += len(chunk)
                if count > f["size"]:
                    raise fs.Invalid("來源大小不符")
                stream.write(chunk)
                h.update(chunk)
                if time.monotonic() - last > 0.6:
                    if jobs.get_job(j["id"])["cancel"]:
                        raise fs.Invalid("已停止匯入")
                    jobs.update(j["id"], result=dict(transferred=done + count))
                    last = time.monotonic()
            stream.flush()
            os.fsync(stream.fileno())
        if count != f["size"] or f.get("sha256") and h.hexdigest() != f["sha256"]:
            raise fs.Invalid("來源大小或雜湊不符")
        write_to.replace(path)
        done += count
    if jobs.get_job(j["id"])["cancel"]:
        raise fs.Invalid("已停止匯入")
    jobs.update(j["id"], result=dict(transferred=done))
    d.pop("stage")
    fs.ingest(d)
    return {"vid": i}


def cleanup(job):
    i = job["params"]["draft"]
    with db() as c:
        c.execute("delete from drafts where id=%s", (i,))
    shutil.rmtree(DATA / "pending" / i, ignore_errors=True)
