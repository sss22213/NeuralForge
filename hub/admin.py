"""Offline backup of committed versions. Restore only from trusted snapshots."""

import argparse
import json
import os
from pathlib import Path

from .core import DATA, db, init, allrows, one
from . import storage as fs

TABLES = (
    "accounts",
    "preferences",
    "repos",
    "versions",
    "marks",
    "downloads",
    "collections",
    "items",
    "comments",
    "notices",
    "datasets",
    "dataset_formats",
    "jobs",
    "locations",
    "site_options",
    "source_index",
    "source_links",
    "source_redirects",
)


def backup(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    hashes = {}
    with db() as c:
        c.execute("set transaction isolation level repeatable read, read only")
        if one(
            c, "select 1 from jobs where phase not in ('done','failed','cancelled')"
        ):
            raise RuntimeError("請先等待所有任務完成")
        if one(c, "select 1 from drafts"):
            raise RuntimeError("請先處理未完成的草稿")
        for table in TABLES:
            out = root / (table + ".copy")
            with (
                c.cursor().copy(f"COPY {table} TO STDOUT") as rows,
                out.open("wb") as stream,
            ):
                for row in rows:
                    stream.write(row)
            hashes[table] = fs.hashfile(out)
        for v in allrows(
            c,
            "select v.*,r.place from versions v join repos r on r.id=v.repo where r.place<>'index'",
        ):
            dest = root / "objects" / v["id"]
            fs.replicate(fs.store(v["place"]) / v["id"], dest, v["files"])
            fs.manifest(dest, v)
        for d in allrows(c, "select id from datasets"):
            key = "datasets/" + d["id"]
            f = DATA / key / "train.jsonl"
            hashes[key] = fs.hashfile(f)
            fs.replicate(
                f.parent,
                root / key,
                [dict(path="train.jsonl", size=f.stat().st_size, sha256=hashes[key])],
                dataset=True,
            )
    (root / "snapshot.json").write_text(json.dumps(hashes, indent=2))


def restore(root):
    hashes = json.loads((root / "snapshot.json").read_text())
    init()
    with db() as c:
        for table in (*TABLES, "sessions", "drafts"):
            if one(c, f"select 1 from {table} limit 1"):
                raise RuntimeError("僅可還原至空資料庫")
        for table in TABLES:
            if (
                table
                in (
                    "locations",
                    "site_options",
                    "dataset_formats",
                    "preferences",
                    "source_index",
                    "source_links",
                    "source_redirects",
                )
                and table not in hashes
            ):
                continue
            f = root / (table + ".copy")
            if fs.hashfile(f) != hashes[table]:
                raise RuntimeError(f"{table} 校驗失敗")
            with (
                c.cursor().copy(f"COPY {table} FROM STDIN") as rows,
                f.open("rb") as stream,
            ):
                while chunk := stream.read(1024**2):
                    rows.write(chunk)
        for v in allrows(
            c,
            "select v.* from versions v join repos r on r.id=v.repo where r.place<>'index'",
        ):
            dest = DATA / "objects" / v["id"]
            fs.replicate(root / "objects" / v["id"], dest, v["files"])
            fs.manifest(dest, v)
        for d in allrows(c, "select id from datasets"):
            key = "datasets/" + d["id"]
            f = root / key / "train.jsonl"
            fs.replicate(
                f.parent,
                DATA / key,
                [dict(path="train.jsonl", size=f.stat().st_size, sha256=hashes[key])],
                dataset=True,
            )
        c.execute("update repos set place='local' where place<>'index'")
        c.execute("update source_index set online=false")
        c.execute("update site_options set value='local' where key='upload'")
        c.execute("update versions set runtime=null")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    init()
    (backup if args.action == "backup" else restore)(args.folder.resolve())
