"""Read-only source inventory. Discovery never waits for weights to be scanned."""

import hashlib, json
import logging
import os
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
import httpx

from . import management, sources, storage as fs
from .core import DATA, J, db, allrows, one, need, uid, fail, guard

router = APIRouter(prefix="/api/admin")
LOG = logging.getLogger(__name__)
wake = threading.Event()
INTERVAL = 60


def schedule(c, location):
    c.execute(
        """insert into source_sync(location) values(%s)
        on conflict(location) do update set state='pending',error=''""",
        (location,),
    )


def forget(c, location):
    """Remove only repositories owned by the index. Never open the source."""
    # When two roots cover the same folder, keep the index under the remaining root.
    c.execute("delete from source_links where location=%s", (location,))
    c.execute(
        """update source_index i set location=a.location,
        item=jsonb_set(i.item,'{folder}',to_jsonb(a.folder))
        from (select distinct on(slot) slot,location,folder from source_links order by slot,location) a
        where i.location=%s and i.slot=a.slot""",
        (location,),
    )
    ids = [
        x["repo"]
        for x in allrows(
            c,
            """select distinct v.repo from source_index i
        join versions v on i.vid=v.id join repos r on v.repo=r.id
        where i.location=%s and r.place='index'""",
            location,
        )
    ]
    if not ids:
        return
    versions = [
        x["id"] for x in allrows(c, "select id from versions where repo=any(%s)", ids)
    ]
    if one(
        c,
        """select 1 from jobs where phase not in ('done','failed','cancelled')
        and (vid=any(%s) or params->>'base'=any(%s))""",
        versions,
        versions,
    ):
        fail("作業進行中，請稍後重試", 409)
    # Collections, discussions and notices resolve through published versions.
    # Dropping the index hides their references without erasing user submissions.
    c.execute("delete from versions where repo=any(%s)", (ids,))
    c.execute("delete from repos where id=any(%s)", (ids,))


def new_repo(c, name):
    repo = uid()
    for label in (name, name[:85] + "-" + repo[:10]):
        if one(
            c,
            """insert into repos(id,owner,name,place) values(%s,%s,%s,'index')
            on conflict(owner,name) do nothing returning id""",
            repo,
            management.ADMIN,
            label,
        ):
            return repo
    raise ValueError("repository collision")


def identity(loc, item):
    folder = str(Path(loc["path"]) / item["folder"])
    slot = json.dumps(
        [loc["kind"], folder, loc["revision"], item["format"], item["variant"]]
    )
    signature = hashlib.sha256(
        json.dumps(
            [
                item["commit"],
                [{k: v for k, v in f.items() if k != "source"} for f in item["files"]],
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return slot, signature


def reconcile(c, loc, items):
    redirects = {
        r["slot"]: r["signature"]
        for r in allrows(c, "select slot,signature from source_redirects")
    }
    previous = {
        row["slot"]: row
        for row in allrows(
            c,
            """select i.vid,i.slot,i.signature,i.online,v.repo
        from source_index i join versions v on v.id=i.vid where location=%s and current_entry for update of i""",
            loc["id"],
        )
    }
    for item in items:
        slot, signature = identity(loc, item)
        if redirects.get(slot) == signature:
            continue
        if slot in redirects:
            c.execute("delete from source_redirects where slot=%s", (slot,))
        old = previous.pop(slot, None)
        if not old:
            other = one(
                c,
                """select location,signature,online,exists(select 1 from source_redirects d
                    where d.vid=i.vid and d.origin=%s) as moved_from_here
                   from source_index i where slot=%s and current_entry""",
                loc["id"],
                slot,
            )
            if other and other["moved_from_here"]:
                continue
            c.execute(
                "insert into source_links values(%s,%s,%s) on conflict do nothing",
                (loc["id"], slot, item["folder"]),
            )
            if other:
                if other["signature"] != signature or not other["online"]:
                    schedule(c, other["location"])
                    wake.set()
                continue
        if old and old["signature"] == signature:
            if not old["online"]:
                c.execute(
                    "update source_index set online=true where vid=%s", (old["vid"],)
                )
            continue
        if old:
            repo = old["repo"]
            c.execute(
                """update source_index set current_entry=false, state='replaced',blocks=null,error=''
                where vid=%s""",
                (old["vid"],),
            )
            c.execute(
                "update versions set published=false,runtime=null where id=%s",
                (old["vid"],),
            )
        else:
            repo = new_repo(c, item["name"])
        # A changed source gets a fresh private version, never a previous scan or publication.
        vid = uid()
        card = dict(
            format=item["format"],
            task="文字生成",
            language="未指定",
            license="",
            base="",
            tags="",
            relation="來源索引",
            readme=item["name"],
            notes="",
        )
        files = [dict(path=f["path"], size=f["size"]) for f in item["files"]]
        c.execute(
            """insert into versions(id,repo,tag,card,files,scan) values(%s,%s,%s,%s,%s,%s)""",
            (
                vid,
                repo,
                "src-" + vid[:10],
                J(card),
                J(files),
                J({"bytes": item["bytes"]}),
            ),
        )
        c.execute(
            """insert into source_index(vid,location,slot,signature,item) values(%s,%s,%s,%s,%s)""",
            (vid, loc["id"], slot, signature, J(item)),
        )
    missing = [x["vid"] for x in previous.values() if x["online"]]
    if missing:
        c.execute("update source_index set online=false where vid=any(%s)", (missing,))


def sync(loc):
    # A discovery snapshot cannot straddle publication of a relocated model.
    with guard("source-snapshot"):
        _sync(loc)


def _sync(loc):
    try:
        items = sources.discover(loc)
        error = ""
    except (fs.Invalid, fs.Waiting) as e:
        error = str(e) or "來源無法連線"
    except HTTPException as e:
        error = e.detail if isinstance(e.detail, str) and e.detail else "來源無法連線"
    except PermissionError:
        error = "沒有權限讀取來源目錄"
    except (OSError, httpx.HTTPError):
        error = "來源無法連線"
    with db() as c:
        if one(c, "select * from locations where id=%s for update", loc["id"]) != loc:
            return
        if error:
            c.execute(
                "update source_index set online=false where location=%s and current_entry",
                (loc["id"],),
            )
        else:
            reconcile(c, loc, items)
        c.execute(
            """insert into source_sync(location,state,checked,error) values(%s,%s,now(),%s)
            on conflict(location) do update set state=excluded.state,checked=excluded.checked,error=excluded.error""",
            (loc["id"], "offline" if error else "ready", error),
        )


def refresh():
    with db() as c:
        rows = allrows(
            c,
            """select l.* from locations l left join source_sync s on s.location=l.id
          where l.kind not in ('upload_local','upload_nas') and
          (s.checked is null or s.state='pending' or s.checked<now()-make_interval(secs=>%s))
          order by s.checked nulls first, l.created""",
            INTERVAL,
        )
    for loc in rows:
        try:
            sync(loc)
        except Exception:
            LOG.exception("Index update failed for %s", loc["id"])


@router.post("/locations/{i}/refresh", status_code=202)
def refresh_location(i: str, u=Depends(management.administrator)):
    with db() as c:
        sources.location(c, i)
        schedule(c, i)
    wake.set()
    return True


@router.get("/locations/{i}/index")
def inventory(i: str, u=Depends(management.administrator)):
    with db() as c:
        sources.location(c, i)
        return allrows(
            c,
            """select v.id,r.name, v.card->>'format' format,v.published,
            a.folder,i.item->>'variant' variant,i.item->>'commit' as commit,
            (i.item->>'bytes')::bigint bytes,
            array(select f->>'path' from jsonb_array_elements(v.files) f) files,
            case when i.online then i.state else 'offline' end state, i.error
            from source_index i join versions v on v.id=i.vid join repos r on r.id=v.repo
            join source_links a on a.slot=i.slot where a.location=%s and i.current_entry and r.owner=%s order by r.name""",
            i,
            u,
        )


@router.post("/index/{vid}/scan", status_code=202)
def expedite(vid: str, u=Depends(management.administrator)):
    with db() as c:
        need(
            one(
                c,
                """update source_index i set state='pending',priority=true,error=''
            from versions v join repos r on r.id=v.repo where v.id=i.vid and i.vid=%s and r.owner=%s
            and current_entry and online and state in ('pending','blocked','waiting') returning vid""",
                vid,
                u,
            )
        )
    return True


def local_path(loc, item):
    folder = sources.base_dir(loc)
    if item["folder"] != ".":
        folder = fs.directory(folder, item["folder"])
    for f in item["files"]:
        path = fs.file_at(folder, f["path"])
        s = path.stat()
        if not path.is_file() or (
            s.st_size,
            s.st_mtime_ns,
            s.st_ctime_ns,
            s.st_ino,
        ) != (f["size"], f["mtime"], f["ctime"], f["inode"]):
            raise fs.Waiting("來源檔案已變更，請重新掃描")
    return folder


def get_entry(c, vid):
    return need(
        one(
            c,
            """select i.*, l.kind,l.path,l.revision from source_index i
        join locations l on i.location=l.id where i.vid=%s""",
            vid,
        )
    )


def require(c, v, *, moving=False):
    if v["place"] != "index":
        return
    if not moving:
        c.execute(
            "select pg_advisory_xact_lock_shared(hashtextextended(%s,0))", (v["id"],)
        )
        if one(
            c,
            "select 1 from jobs where vid=%s and kind='relocate' and phase not in ('done','cancelled','failed')",
            v["id"],
        ):
            fail("模型搬移中", 409)
    entry = get_entry(c, v["id"])
    if not entry["online"] or entry["state"] != "ready" or not entry["current_entry"]:
        fail("來源離線或尚未通過檔案掃描", 409)
    if entry["kind"] != "hf":
        try:
            fs.bounded(lambda: local_path(entry, entry["item"]))
        except (OSError, fs.Invalid, HTTPException):
            changed(entry)
            fail("來源檔案已變更，請重新掃描", 409)
    return entry


def changed(entry):
    with db() as c:
        c.execute(
            "update source_index set online=false where vid=%s and signature=%s",
            (entry["vid"], entry["signature"]),
        )
        c.execute(
            "update source_sync set state='pending' where location=%s",
            (entry["location"],),
        )
    wake.set()


def scan_one(stop):
    with db() as c:
        row = one(
            c,
            """select i.vid from source_index i join versions v on v.id=i.vid
            join repos r on r.id=v.repo where current_entry and online and r.owner=%s and
            (state='pending' or (state='waiting' and i.updated<now()-interval '90 seconds'))
            order by priority desc, (v.scan->>'bytes')::bigint, i.updated limit 1 for update of i skip locked""",
            management.ADMIN,
        )
        if not row:
            return False
        vid = row["vid"]
        entry = get_entry(c, vid)
        c.execute(
            "update source_index set state='checking',priority=false,error='' where vid=%s",
            (vid,),
        )
    item = entry["item"]
    plan = [dict(path=f["path"], size=f["size"]) for f in item["files"]]
    blocks = {f["path"]: [] for f in plan}
    last = time.monotonic()

    def check():
        nonlocal last
        if stop.is_set():
            raise InterruptedError()
        if time.monotonic() - last > 3:
            last = time.monotonic()
            with db() as c:
                if not one(
                    c,
                    "select 1 from source_index where vid=%s and current_entry and online",
                    vid,
                ):
                    raise InterruptedError()

    def record(name, data):
        check()
        blocks[name].append(hashlib.sha256(data).hexdigest())

    try:
        with scan_folder(entry, check) as (folder, fetch):
            files, report = fs.scan(
                folder, plan, item["format"], record=record, fetch=fetch
            )
            if not item["commit"]:
                local_path(entry, item)
        state, error = "ready", ""
    except fs.Invalid as e:
        state, error = "blocked", str(e)
    except (OSError, httpx.HTTPError, HTTPException):
        state, error = "waiting", "檔案、磁碟、掃描服務或掛載無法使用"
    except Exception:
        LOG.exception("Source scan failed for %s", vid)
        state, error = "waiting", "服務異常，請查看站台日誌"
    with db() as c:
        if not one(
            c,
            """update source_index set state=%s,error=%s,updated=now(),blocks=%s
            where vid=%s and current_entry and state='checking' returning vid""",
            state,
            error,
            J(blocks) if state == "ready" else None,
            vid,
        ):
            return True
        if state == "ready":
            c.execute(
                "update versions set files=%s,scan=%s where id=%s",
                (J(files), J(report), vid),
            )
    return True


@contextmanager
def scan_folder(entry, check):
    item = entry["item"]
    if not item["commit"]:
        yield local_path(entry, item), None
        return
    # A remote file must be available to the isolated format reader. Retain only one at a time.
    with tempfile.TemporaryDirectory(dir=DATA / "pending", prefix="source-") as tmp:
        folder = Path(tmp)

        def fetch(idx):
            if idx:
                (folder / item["files"][idx - 1]["path"]).unlink()
            f = item["files"][idx]
            if shutil.disk_usage(folder).free < f["size"] + 2**30:
                raise fs.Waiting("本機暫存空間不足")
            h = hashlib.sha256()
            with (folder / f["path"]).open("xb") as out:
                for chunk in sources.remote_chunks(entry, item["commit"], f):
                    check()
                    if out.tell() + len(chunk) > f["size"]:
                        raise fs.Invalid("來源大小不符")
                    h.update(chunk)
                    out.write(chunk)
                if out.tell() != f["size"] or (
                    f.get("sha256") and h.hexdigest() != f["sha256"]
                ):
                    raise fs.Invalid("來源大小或雜湊不符")

        yield folder, fetch


def run(stop):
    if not management.enabled(management.ADMIN):
        return []
    with db() as c:
        c.execute("update source_index set state='pending' where state='checking'")
        c.execute("update source_sync set state='pending'")

    def loop(scan):
        with guard("catalog-scan" if scan else "catalog-sync", False):
            while not stop.is_set():
                try:
                    if scan:
                        if scan_one(stop):
                            continue
                    else:
                        wake.clear()
                        refresh()
                except Exception:
                    LOG.exception("Source worker error")
                if scan:
                    stop.wait(1)
                else:
                    wake.wait(2)

    threads = [
        threading.Thread(target=loop, args=(mode,), daemon=True)
        for mode in (True, False)
    ]
    for t in threads:
        t.start()
    return threads


def verified(entry, file, start=0, end=None):
    """Only yield byte ranges whose full scan block still matches."""
    item = entry["item"]
    name = file["path"]
    end = file["size"] if end is None else end
    offset = start // fs.WINDOW * fs.WINDOW

    def raw():
        if item["commit"]:
            f = next(x for x in item["files"] if x["path"] == name)
            yield from sources.remote_chunks(entry, item["commit"], f)
        else:
            path = fs.file_at(local_path(entry, item), name)
            with path.open("rb") as reader:
                reader.seek(offset)
                while chunk := reader.read(fs.WINDOW):
                    yield chunk

    if item["commit"]:
        offset = 0
    stream = raw()
    try:
        remaining = b""
        while offset < end:
            length = min(fs.WINDOW, file["size"] - offset)
            while len(remaining) < length:
                chunk = next(stream, None)
                if not chunk:
                    raise fs.Waiting("來源大小不符")
                remaining += chunk
            block, remaining = remaining[:length], remaining[length:]
            if (
                hashlib.sha256(block).hexdigest()
                != entry["blocks"][name][offset // fs.WINDOW]
            ):
                raise fs.Waiting("來源大小或雜湊不符")
            if offset + length > start:
                yield block[max(0, start - offset) : end - offset]
            offset += length
    except (OSError, httpx.HTTPError, fs.Invalid, HTTPException):
        changed(entry)
        raise
    finally:
        stream.close()


def download(entry, v, idx, request):
    import datetime
    import re
    from urllib.parse import quote
    from fastapi.responses import StreamingResponse
    from stream_zip import stream_zip, ZIP_64

    if idx < 0:
        items = (
            (f["path"], datetime.datetime.now(), 0o100644, ZIP_64, verified(entry, f))
            for f in v["files"]
        )
        return StreamingResponse(
            stream_zip(items) if request.method == "GET" else iter(()),
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="model-{v["tag"]}.zip"'
            },
        )
    f = v["files"][idx]
    size = f["size"]
    headers = {
        "ETag": '"' + f["sha256"] + '"',
        "Accept-Ranges": "bytes",
        "Content-Disposition": "attachment; filename*=UTF-8''" + quote(f["path"]),
    }
    start, end = 0, size
    value = request.headers.get("range")
    if value:
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
        if not match or not any(match.groups()):
            fail("Range", 416)
        lo, hi = match.groups()
        if lo:
            start = int(lo)
            end = min(size, int(hi) + 1) if hi else size
        else:
            start = max(0, size - int(hi))
        if start >= end:
            fail("Range", 416)
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
    headers["Content-Length"] = str(end - start)
    return StreamingResponse(
        verified(entry, f, start, end) if request.method == "GET" else iter(()),
        status_code=206 if value else 200,
        media_type="application/octet-stream",
        headers=headers,
    )


def stage(v, folder):
    """Write verified blocks only into the GPU service's existing staging area."""
    with db() as c:
        entry = require(c, v)
    if folder.resolve() != folder:
        raise fs.Invalid("不允許符號連結")
    folder.mkdir(parents=True, exist_ok=True)
    for f in v["files"]:
        path = fs.file_at(folder, f["path"])
        if path.is_file() and fs.hashfile(path) == f["sha256"]:
            continue
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as out:
            try:
                for chunk in verified(entry, f):
                    out.write(chunk)
                out.close()
                os.replace(out.name, path)
            finally:
                Path(out.name).unlink(missing_ok=True)
