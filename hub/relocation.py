"""Move one verified, indexed version between configured sources."""

import os
import shutil
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import catalog, jobs, management, sources, storage as fs
from .core import J, allrows, create_job, db, fail, guard, one, version

router = APIRouter(prefix="/api/admin/index")
MARKER = ".modelbay-moving"


class Move(BaseModel):
    target: str = Field(min_length=1, max_length=64)
    remove_original: bool = False


def writable(folder):
    return os.access(folder, os.W_OK | os.X_OK) and not (
        os.statvfs(folder).f_flag & os.ST_RDONLY
    )


def folder_name(v):
    # Also keep the directory discoverable under the GPU output filters.
    name = v["name"]
    if name.startswith(("mh-", "checkpoint-")):
        name = "model-" + name
    if len(name.encode()) > 210:
        name = name[:60] + "-" + v["id"][:8]
    fs.check_directory(name)
    return name


def destination(loc, v):
    if loc["kind"] == "hf":
        return dict(reason="唯讀來源")
    root = sources.source_root(loc)
    base = fs.directory(root, loc["path"])
    parent = base
    while parent != root and not parent.exists():
        parent = parent.parent
    if not parent.is_dir():
        return dict(reason="來源無法連線")
    if not writable(parent):
        return dict(reason="唯讀來源")
    folder = fs.directory(base, folder_name(v))
    if folder.exists():
        return dict(reason="目的地已有同名目錄")
    free = shutil.disk_usage(parent).free
    return dict(
        free=free,
        create=not base.exists(),
        reason="" if free >= v["scan"]["bytes"] else "目的地空間不足",
    )


def options(locations, v, entry):
    removable = entry["kind"] != "hf" and writable(
        catalog.local_path(entry, entry["item"])
    )
    rows = []
    for loc in locations:
        try:
            info = destination(loc, v)
        except (HTTPException, fs.Invalid, OSError):
            info = dict(reason="來源無法連線")
        rows.append(dict(id=loc["id"], kind=loc["kind"], label=loc["label"], **info))
    return dict(targets=rows, removable=removable)


def current(c, vid, u, *, moving=False):
    v = version(c, vid, u, True)
    if v["place"] != "index":
        fail("找不到資源", 404)
    entry = catalog.require(c, v, moving=moving)
    src = sources.location(c, entry["location"])
    return v, entry, src


@router.get("/{vid}/destinations")
def destinations(vid: str, u=Depends(management.administrator)):
    with db() as c:
        v, entry, src = current(c, vid, u)
        rows = allrows(
            c,
            """select * from locations where kind in ('local','nas','heretic','forge','hf')
            and id<>%s order by created""",
            src["id"],
        )
    # A disconnected network mount must not block the other choices.
    fast = [x for x in rows if x["kind"] != "nas"]
    slow = [x for x in rows if x["kind"] == "nas"]
    data = fs.bounded(lambda: options(fast, v, entry))
    if slow:
        try:
            data["targets"].extend(
                fs.bounded(lambda: options(slow, v, entry), 2)["targets"]
            )
        except OSError:
            data["targets"].extend(
                dict(
                    id=x["id"], kind=x["kind"], label=x["label"], reason="來源無法連線"
                )
                for x in slow
            )
    return dict(
        name=v["name"],
        source=src["label"],
        folder=folder_name(v),
        bytes=v["scan"]["bytes"],
        **data,
    )


@router.post("/{vid}/move", status_code=202)
def move(vid: str, x: Move, u=Depends(management.administrator)):
    with db() as c:
        c.execute("select pg_advisory_xact_lock(hashtextextended(%s,0))", (vid,))
        v, entry, src = current(c, vid, u)
        if x.target == src["id"]:
            fail("請選擇其他來源", 422)
        target = sources.location(c, x.target)
        if one(
            c,
            """select 1 from jobs where phase not in ('done','failed','cancelled')
           and (vid=%s or params->>'base'=%s)""",
            vid,
            vid,
        ):
            fail("作業進行中，請稍後重試", 409)
        info = fs.bounded(lambda: options([target], v, entry))
        if info["targets"][0]["reason"]:
            fail(info["targets"][0]["reason"], 409)
        if x.remove_original and not info["removable"]:
            fail("唯讀來源", 409)
        return create_job(
            c,
            u,
            "relocate",
            dict(
                location=src["id"],
                target=x.target,
                sourceLabel=src["label"],
                targetLabel=target["label"],
                folder=folder_name(v),
                remove_original=x.remove_original,
                total=v["scan"]["bytes"],
            ),
            vid,
            phase="saving",
        )


def copy_files(j, v, entry, folder):
    done = 0
    last = 0
    for f in v["files"]:
        path = fs.file_at(folder, f["path"])
        with path.open("xb") as out:
            for block in catalog.verified(entry, f):
                out.write(block)
                done += len(block)
                if time.monotonic() - last > 1:
                    jobs.update(j["id"], result=dict(transferred=done))
                    last = time.monotonic()
            out.flush()
            os.fsync(out.fileno())
    jobs.update(j["id"], result=dict(transferred=done))


def verified_item(v, entry, folder):
    """Re-read the destination and build exactly the manifest discovery will see."""
    files = []
    for f in v["files"]:
        path = fs.file_at(folder, f["path"])
        s = path.stat()
        if (
            s.st_size != f["size"]
            or fs.hashfile(path) != f["sha256"]
            or s.st_ctime_ns != path.stat().st_ctime_ns
        ):
            raise fs.Invalid("複製後校驗失敗")
        files.append(
            dict(
                path=f["path"],
                source=folder_name(v) + "/" + f["path"],
                size=s.st_size,
                mtime=s.st_mtime_ns,
                ctime=s.st_ctime_ns,
                inode=s.st_ino,
            )
        )
    if {x.name for x in folder.iterdir()} != {MARKER, *(f["path"] for f in files)}:
        raise fs.Invalid("目的地已有同名目錄")
    return dict(
        entry["item"], files=files, commit="", folder=folder_name(v), name=v["name"]
    )


def reserve_and_rename(temp, final):
    # Exclusive mkdir prevents overwriting an existing directory.
    final.mkdir()
    try:
        temp.rename(final)
    except OSError:
        try:
            final.rmdir()  # Only remove an empty reservation.
        except OSError:
            pass
        raise


def publish(j, v, entry, target, item, temp, final):
    slot, signature = catalog.identity(target, item)
    with db() as c:
        before = catalog.get_entry(c, v["id"])
        if (
            not before["current_entry"]
            or not before["online"]
            or before["location"] != entry["location"]
            or before["signature"] != entry["signature"]
        ):
            raise fs.Invalid("來源檔案已變更，請重新掃描")
        if sources.location(c, target["id"]) != target:
            raise fs.Invalid("來源設定已變更，請重新掃描")
        if one(c, "select 1 from source_index where slot=%s and current_entry", slot):
            raise fs.Invalid("目的地已有同名目錄")
        if entry["kind"] != "hf":
            catalog.local_path(entry, entry["item"])
        if temp != final:
            reserve_and_rename(temp, final)
        catalog.local_path(target, item)
        c.execute("delete from source_links where slot=%s", (entry["slot"],))
        c.execute("delete from source_redirects where slot=%s", (slot,))
        c.execute(
            """insert into source_redirects(slot,signature,origin,vid) values(%s,%s,%s,%s)
            on conflict(slot) do update set signature=excluded.signature,origin=excluded.origin,vid=excluded.vid""",
            (entry["slot"], entry["signature"], entry["location"], v["id"]),
        )
        c.execute(
            "insert into source_links values(%s,%s,%s)",
            (target["id"], slot, item["folder"]),
        )
        # Keep the version ID and the repository's private history together.
        c.execute(
            """update source_index set location=%s,slot=%s where vid in
            (select id from versions where repo=%s)""",
            (target["id"], slot, v["repo"]),
        )
        c.execute(
            "update source_index set item=%s,signature=%s,updated=now() where vid=%s",
            (J(item), signature, v["id"]),
        )
        c.execute(
            "update jobs set result=%s where id=%s",
            (J(dict(committed=True, transferred=item["bytes"])), j["id"]),
        )


def remove_originals(entry):
    root = catalog.local_path(entry, entry["item"])
    names = {x["path"] for x in entry["item"]["files"]}
    # Sidecars may belong to another quantization, adapter or full model in the same folder.
    shared = any(
        p.name not in names and p.suffix.lower() in (".gguf", ".safetensors")
        for p in root.iterdir()
    )
    for f in entry["item"]["files"]:
        if shared and f["path"] in sources.EXTRAS:
            continue
        path = fs.file_at(root, f["path"])
        s = path.stat()
        if (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) != (
            f["inode"],
            f["size"],
            f["mtime"],
            f["ctime"],
        ):
            raise fs.Waiting("來源檔案已變更，請重新掃描")
        path.unlink()


def execute(j):
    if not management.enabled(j["owner"]):
        raise fs.Invalid("設定管理員已變更")
    p = j["params"]
    with db() as c:
        if j["result"].get("committed"):
            v = version(c, j["vid"], j["owner"], True)
            entry = catalog.get_entry(c, v["id"])
            src = sources.location(c, entry["location"])
        else:
            v, entry, src = current(c, j["vid"], j["owner"], moving=True)
        target = sources.location(c, p["target"])
    base = fs.directory(sources.source_root(target), target["path"])
    final = fs.directory(base, folder_name(v))
    temp = base / (".modelbay-" + j["id"])
    result = dict(vid=v["id"], transferred=p["total"], retained=True)
    if j["result"].get("committed"):
        # A restart after commit must never delete a newly changed original.
        if src["id"] != target["id"]:
            raise fs.Invalid("來源設定已變更，請重新掃描")
        marker = final / MARKER
        if (
            marker.exists()
            and not marker.is_symlink()
            and marker.read_text() == j["id"]
        ):
            marker.unlink()
        with db() as c:
            catalog.schedule(c, target["id"])
        catalog.wake.set()
        result["cleanup_skipped"] = p["remove_original"]
        return result
    if src["id"] != p["location"] or target["kind"] == "hf":
        raise fs.Invalid("來源設定已變更，請重新掃描")
    if final.exists():
        marker = final / MARKER
        if not marker.is_file() or marker.is_symlink() or marker.read_text() != j["id"]:
            raise fs.Invalid("目的地已有同名目錄")
        temp = final
    else:
        reason = destination(target, v)["reason"]
        if reason:
            raise fs.Invalid(reason)
        base.mkdir(parents=True, exist_ok=True)
        if temp.exists():
            if (
                temp.is_symlink()
                or not (temp / MARKER).is_file()
                or (temp / MARKER).read_text() != j["id"]
            ):
                raise fs.Invalid("暫存路徑異常")
            shutil.rmtree(temp)
        temp.mkdir(mode=0o750)
        (temp / MARKER).write_text(j["id"])
    try:
        if temp != final:
            copy_files(j, v, entry, temp)
            if target["kind"] == "nas":
                # SMB can refresh cached client timestamps on rename. Hash the
                # server's final files while the marker still excludes discovery.
                with guard("source-snapshot"):
                    reserve_and_rename(temp, final)
        ready = final if target["kind"] == "nas" else temp
        try:
            item = verified_item(v, entry, ready)
        except fs.Invalid:
            if ready != temp:
                marker = ready / MARKER
                expected = {MARKER, *(f["path"] for f in v["files"])}
                if (
                    not ready.is_symlink()
                    and not marker.is_symlink()
                    and marker.read_text() == j["id"]
                    and {p.name for p in ready.iterdir()} == expected
                ):
                    reserve_and_rename(ready, temp)
            raise
        with guard("source-snapshot"):
            publish(j, v, entry, target, item, ready, final)
            (final / MARKER).unlink()
    finally:
        if temp != final and temp.exists() and not temp.is_symlink():
            shutil.rmtree(temp)
    if p["remove_original"]:
        try:
            # Recheck the mounted destination after the index commit, before deleting originals.
            catalog.local_path(target, item)
            remove_originals(entry)
            result["retained"] = False
        except (fs.Invalid, OSError, HTTPException):
            result["cleanup_skipped"] = True
    with db() as c:
        for loc in (src, target):
            catalog.schedule(c, loc["id"])
    catalog.wake.set()
    return result
