import threading
from concurrent.futures import Future
import json, os, struct, socket, shutil, subprocess, sys, re, tempfile, time
from pathlib import Path, PurePosixPath
from hashlib import sha256
from .core import DATA, guard, db, one, allrows, need, J, fail

PART = 64 * 1024 * 1024
WINDOW = 8 * 1024 * 1024
MAX_FILE = int(os.getenv("HUB_MAX_GIB", "50")) * 1024**3
ALLOWED = {".gguf", ".safetensors", ".json", ".md", ".txt", ".vocab", ".tiktoken"}


class Invalid(ValueError):
    pass


class Waiting(OSError):
    pass


def check_name(s):
    if (
        not s
        or len(s) > 480
        or s.startswith("/")
        or any(x in s for x in ("\\", ":", "//"))
        or any(ord(x) < 32 for x in s)
        or any(
            not x
            or x.startswith(".")
            or x.endswith((" ", "."))
            or len(x.encode()) > 230
            for x in s.split("/")
        )
        or len(s.split("/")) > 12
    ):
        raise Invalid("不合法的檔案路徑")
    p = PurePosixPath(s)
    if p.suffix.lower() not in ALLOWED and p.name not in (
        "LICENSE",
        "NOTICE",
        "tokenizer.model",
        "spiece.model",
        "sentencepiece.bpe.model",
    ):
        raise Invalid(f"不支援的檔案類型：{s}")
    return s


def plan_ok(plan):
    if not 1 <= len(plan) <= 2000:
        raise Invalid("一次上傳 1 至 2,000 個檔案")
    seen = set()
    for x in plan:
        name = check_name(x["path"]).casefold()
        if name in seen:
            raise Invalid("有重複路徑")
        seen.add(name)
        if not 0 < x["size"] <= MAX_FILE:
            raise Invalid("不支援空檔或超過單檔限制")
    if any(str(p) in seen for x in seen for p in PurePosixPath(x).parents):
        raise Invalid("檔名與資料夾衝突")


def clam(data=None):
    with socket.create_connection(
        (os.getenv("CLAM_HOST", "127.0.0.1"), int(os.getenv("CLAM_PORT", "13310"))),
        timeout=2,
    ) as s:
        s.settimeout(2 if data is None else 120)
        if data is None:
            s.sendall(b"zVERSION\0")
        else:
            s.sendall(b"zINSTREAM\0")
            for block in data:
                s.sendall(struct.pack("!I", len(block)))
                s.sendall(block)
            s.sendall(b"\0" * 4)
        out = s.makefile("rb").read(4096).rstrip(b"\0\n").decode(errors="replace")
        if data is None:
            if not out.startswith("ClamAV "):
                raise Waiting("ClamAV 尚未就緒")
            return out
        if out.endswith(" FOUND"):
            raise Invalid("偵測到惡意特徵，檔案已隔離")
        if out != "stream: OK":
            raise Waiting("防毒掃描未完成")


def hashfile(p):
    with p.open("rb") as f:
        return __import__("hashlib").file_digest(f, "sha256").hexdigest()


def scan(folder, plan, kind, parts=None, *, record=None, fetch=None):
    plan_ok(plan)
    engine = clam()
    names = {x["path"] for x in plan}
    out = []
    for idx, x in enumerate(plan):
        n = x["path"]
        if fetch:
            fetch(idx)
        p = folder / n
        if (
            not p.is_file()
            or p.is_symlink()
            or p.stat().st_size != x["size"]
            or not p.resolve().is_relative_to(folder.resolve())
        ):
            raise Invalid("缺檔或大小不符：" + n)
        h = sha256()
        part = sha256()
        count = number = 0
        tail = b""
        with p.open("rb") as f:
            while b := f.read(WINDOW):
                h.update(b)
                if record:
                    record(n, b)
                if parts is not None:
                    offset = 0
                    while offset < len(b):
                        length = min(PART - count, len(b) - offset)
                        part.update(memoryview(b)[offset : offset + length])
                        count += length
                        offset += length
                        if count == PART or number * PART + count == x["size"]:
                            if parts.get((idx, number)) != part.hexdigest():
                                raise Invalid("分段校驗失敗，請重新傳送：" + n)
                            number += 1
                            part = sha256()
                            count = 0
                try:
                    clam([tail, b] if tail else [b])
                except Invalid as e:
                    raise Invalid(f"{n}：{e}") from e
                tail = b[-65536:]
        try:
            r = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(Path(__file__).with_name("inspect_file.py")),
                    str(p),
                ],
                capture_output=True,
                timeout=90,
                check=True,
            )
            meta = json.loads(r.stdout)
        except (subprocess.SubprocessError, ValueError):
            raise Invalid("結構檢查未通過：" + n)
        for s in meta.pop("shards", []):
            target = str(PurePosixPath(n).parent / check_name(s))
            if target not in names:
                raise Invalid("索引缺少分片：" + target)
        out.append({**x, "sha256": h.hexdigest(), **meta})
    if kind == "GGUF" and not any(n.endswith(".gguf") for n in names):
        raise Invalid("缺少 GGUF 權重")
    if (
        kind == "LoRA"
        and not {"adapter_config.json", "adapter_model.safetensors"} <= names
    ):
        raise Invalid("缺少 LoRA 設定或權重")
    if kind == "Safetensors" and not (
        "config.json" in names and any(n.endswith(".safetensors") for n in names)
    ):
        raise Invalid("缺少 config.json 或權重")
    for n in names:
        if match := re.fullmatch(r"(.+)-(\d{5})-of-(\d{5})\.safetensors", n):
            pre, num, count = match.groups()
            if int(count) > len(names) or not 1 <= int(num) <= int(count):
                raise Invalid("分片數量不符：" + n)
            if num == "00001" or f"{pre}-00001-of-{count}.safetensors" not in names:
                for i in range(1, int(count) + 1):
                    part = f"{pre}-{i:05}-of-{count}.safetensors"
                    if part not in names:
                        raise Invalid("缺少分片：" + part)
    return out, dict(
        engine=engine,
        checked=int(time.time()),
        coverage="逐檔分段特徵檢查（8 MiB，重疊 64 KiB）及格式驗證",
        bytes=sum(x["size"] for x in out),
    )


def nas():
    path = os.getenv("NAS_ROOT", "")
    marker = os.getenv("NAS_MARKER", "")
    source = os.getenv("NAS_SOURCE", "")
    if not path or not marker or not source:
        raise Waiting("NAS 尚未設定")
    root = Path(path)
    if not root.is_absolute() or root.resolve() != root:
        raise Waiting("NAS 路徑不符")
    try:
        mount = json.loads(
            subprocess.check_output(
                [
                    "findmnt",
                    "--nofsroot",
                    "-J",
                    "-T",
                    path,
                    "-o",
                    "SOURCE,FSTYPE,TARGET",
                ],
                timeout=5,
            )
        )["filesystems"][0]
    except (subprocess.SubprocessError, ValueError, KeyError, IndexError) as e:
        raise Waiting("無法確認 NAS 掛載") from e
    identity = root / ".hub-id"
    if (
        mount["source"] != source
        or mount["fstype"] not in ("cifs", "smb3", "nfs", "nfs4")
        or identity.is_symlink()
        or not identity.is_file()
        or identity.read_bytes().strip() != marker.encode()
    ):
        raise Waiting("NAS 掛載來源或識別碼不符")
    return root


def check_directory(name):
    if not name:
        return
    if any(ord(c) < 32 or c in ("\\", ":") for c in name) or any(
        not s or s.startswith(".") or len(s.encode()) > 220 or s.endswith((" ", "."))
        for s in name.split("/")
    ):
        fail("只能使用相對子目錄，不允許隱藏目錄、絕對路徑或跳脫路徑", 422)


def directory(base, name):
    check_directory(name)
    candidate = base / name
    if candidate.resolve() != candidate:
        raise Invalid("不可經過符號連結")
    return candidate


def upload_folder(kind, path, create=False):
    base = DATA if kind == "upload_local" else nas()
    folder = directory(base, "uploads/" + path)
    if create:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(dir=folder):
            pass
    if not folder.is_dir():
        raise Waiting("上傳位置離線或不存在")
    return folder


def preferred(c):
    opt = one(c, "select value from site_options where key='upload'")
    return opt["value"] if opt else "local"


def select_place(c, place):
    place = place or preferred(c)
    if place == "nas":
        if not os.getenv("NAS_ROOT"):
            fail("尚未啟用 NAS", 422)
    elif place != "local":
        if not one(
            c,
            "select 1 from locations where id=%s and kind in ('upload_local','upload_nas') for share",
            place,
        ):
            fail("上傳位置不存在，請重新選擇", 422)
    return place


def store(place, conn=None):
    if place == "local":
        return DATA / "objects"
    if place == "nas":
        return nas()
    sql = "select kind,path from locations where id=%s and kind in ('upload_local','upload_nas')"
    if conn is None:
        with db() as c:
            row = one(c, sql, place)
    else:
        row = one(conn, sql, place)
    if not row:
        raise Waiting("儲存位置未設定")
    return upload_folder(row["kind"], row["path"])


# A stalled network mount may block inside the kernel beyond any socket timeout.
# Bound both the request wait and the number of outstanding blocking calls.
_slots = threading.BoundedSemaphore(4)


def bounded(fn, seconds=3):
    if not _slots.acquire(blocking=False):
        raise Waiting("服務忙碌")
    future = Future()

    def call():
        try:
            future.set_result(fn())
        except Exception as error:
            future.set_exception(error)
        finally:
            _slots.release()

    threading.Thread(target=call, daemon=True).start()
    return future.result(timeout=seconds)


def checked_store(place):
    if place == "local":
        return store(place)
    return bounded(lambda: store(place))


def capacities(options):
    result = {}
    for x in options:
        try:
            path = (
                store(x["id"])
                if x["kind"] in ("local", "nas")
                else upload_folder(x["kind"], x["path"])
            )
            total, _, free = shutil.disk_usage(path)
            result[x["id"]] = dict(total=total, free=free)
        except (OSError, Invalid):
            pass
    return result


def status(admin=False):
    with db() as c:
        rows = allrows(
            c,
            "select id,kind,label,path from locations where kind in ('upload_local','upload_nas') order by created",
        )
        default = preferred(c)
    config = bool(os.getenv("NAS_ROOT"))
    options = [
        dict(id="local", label="本機", kind="local"),
        dict(id="nas", label="異地 NAS", kind="nas"),
        *rows,
    ]
    result = dict(
        local=None, nas=None, configured=config, default=default, options=options
    )
    local = [x for x in options if x["kind"] in ("local", "upload_local")]
    remote = [x.copy() for x in options if x["kind"] in ("nas", "upload_nas")]
    available = capacities(local)
    if config:
        try:
            available.update(bounded(lambda: capacities(remote), 2))
        except OSError:
            pass
    for x in options:
        space = available.get(x["id"])
        x.update(online=bool(space), **(space or {}))
        if x["id"] in ("local", "nas"):
            result[x["id"]] = space
        if not admin:
            x.pop("path", None)
    return result


def file_at(root, name, *, dataset=False):
    if not (dataset and name == "train.jsonl"):
        check_name(name)
    dest = root / name
    if dest.resolve() != dest or not dest.is_relative_to(root):
        raise Invalid("不允許符號連結")
    return dest


def replicate(src, dst, files, *, dataset=False):
    """Compare existing blocks on restart, overwrite only changed ranges, read back before commit."""
    if dst.resolve() != dst or src.resolve() != src:
        raise Invalid("不允許符號連結")
    dst.mkdir(parents=True, exist_ok=True)
    for x in files:
        a = file_at(src, x["path"], dataset=dataset)
        b = file_at(dst, x["path"], dataset=dataset)
        b.parent.mkdir(parents=True, exist_ok=True)
        if b.exists() and b.stat().st_size == x["size"] and hashfile(b) == x["sha256"]:
            continue
        temp = b.with_name("." + b.name + ".part")
        if temp.is_symlink():
            raise Invalid("暫存檔無效")
        with a.open("rb") as reader, temp.open("r+b" if temp.exists() else "w+b") as w:
            while data := reader.read(WINDOW):
                start = w.tell()
                if data != w.read(len(data)):
                    w.seek(start)
                    w.write(data)
            w.truncate()
            w.flush()
            os.fsync(w.fileno())
        if temp.stat().st_size != x["size"] or hashfile(temp) != x["sha256"]:
            temp.unlink()
            raise Waiting("複製後校驗失敗")
        temp.replace(b)


def manifest(path, v):
    f = path / ".manifest.json"
    raw = json.dumps(
        {k: v[k] for k in ["id", "tag", "files", "card"]},
        ensure_ascii=False,
        sort_keys=True,
    )
    with tempfile.NamedTemporaryFile(dir=path, delete=False) as t:
        t.write(raw.encode())
        t.flush()
        os.fsync(t.fileno())
    os.replace(t.name, f)
    if f.read_text() != raw:
        raise Waiting("清單校驗失敗")


def cached(v):
    cache = DATA / "cache" / v["id"]
    return cache if (cache / ".ready").is_file() else None


def locate(v):
    return cached(v) or store(v["place"]) / v["id"]


def prepare(v):
    if v["place"] == "local":
        return locate(v)
    with guard("cache" + v["id"]):
        cache = DATA / "cache" / v["id"]
        if not cached(v):
            evict(sum(x["size"] for x in v["files"]), v["id"])
            replicate(store(v["place"]) / v["id"], cache, v["files"])
        (cache / ".ready").touch()
        return cache


def evict(needed, keep):
    limit = int(os.getenv("CACHE_GIB", "128")) * 1024**3
    paths = sorted((DATA / "cache").glob("*/.ready"), key=lambda f: f.stat().st_mtime)
    sizes = {
        f.parent: sum(p.stat().st_size for p in f.parent.rglob("*") if p.is_file())
        for f in paths
    }
    for p, size in sizes.items():
        if (
            sum(sizes.values()) + needed <= limit
            and shutil.disk_usage(DATA).free > needed + 2**30
        ):
            break
        if p.name == keep:
            continue
        with db() as c:
            if one(
                c,
                "select 1 from jobs where (vid=%s or params->>'base'=%s) and phase not in ('done','failed','cancelled')",
                p.name,
                p.name,
            ):
                continue
            x = one(
                c,
                "select r.place from versions v join repos r on v.repo=r.id where v.id=%s",
                p.name,
            )
        if x and (store(x["place"]) / p.name / ".manifest.json").exists():
            shutil.rmtree(p)
            sizes[p] = 0
    if sum(sizes.values()) + needed > limit or shutil.disk_usage(DATA).free < needed:
        raise Waiting("本機快取空間不足")


def ingest(d):
    folder = DATA / "pending" / d["id"]
    with guard(d["id"]):
        with db() as c:
            if one(c, "select 1 from versions where id=%s", d["id"]):
                return
            repo = need(one(c, "select * from repos where id=%s", d["repo"]))
        with guard("repo" + repo["id"]):
            with db() as c:
                repo = need(one(c, "select * from repos where id=%s", d["repo"]))
            with db() as c:
                parts = (
                    {
                        (a["idx"], a["part"]): a["sha"]
                        for a in allrows(
                            c, "select * from parts where draft=%s", d["id"]
                        )
                    }
                    if "stage" in d
                    else None
                )
            files, report = scan(folder, d["plan"], d["card"]["format"], parts)
            target = store(repo["place"]) / d["id"]
            replicate(folder, target, files)
            manifest(target, {**d, "files": files})
            with db() as c:
                c.execute(
                    "insert into versions(id,repo,tag,card,files,scan) values(%s,%s,%s,%s,%s,%s) on conflict(id) do nothing",
                    (d["id"], d["repo"], d["tag"], J(d["card"]), J(files), J(report)),
                )
                c.execute("delete from drafts where id=%s", (d["id"],))
            shutil.rmtree(folder, ignore_errors=True)


def migrate(repo, place):
    with guard("repo" + repo):
        with db() as c:
            old = need(one(c, "select place from repos where id=%s", repo))["place"]
            versions = allrows(c, "select * from versions where repo=%s", repo)
        if old == place:
            return
        for v in versions:
            target = store(place) / v["id"]
            replicate(store(old) / v["id"], target, v["files"])
            manifest(target, v)
        with db() as c:
            c.execute("update repos set place=%s where id=%s", (place, repo))
