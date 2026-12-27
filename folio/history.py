"""每个本机文献库有独立研究记录。用量表只存统计，不写入提示词或凭据。"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime

from .config import Config

gate = threading.RLock()


def now():
    return datetime.now().astimezone().isoformat(timespec="microseconds")


def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


@contextmanager
def connect(cfg: Config):
    cfg.work_dir.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(cfg.work_dir / "research.sqlite3", timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:
            con.execute("""CREATE TABLE IF NOT EXISTS research(
                id TEXT PRIMARY KEY, kind TEXT, title TEXT, created TEXT, updated TEXT,
                model TEXT, fingerprint TEXT, papers TEXT, body TEXT)""")
            con.execute("CREATE INDEX IF NOT EXISTS by_inputs ON research(kind,fingerprint,updated)")
            con.execute("""CREATE TABLE IF NOT EXISTS calls(
                stamp TEXT, task TEXT, model TEXT, status TEXT, input INTEGER, output INTEGER,
                total INTEGER, cost REAL, subject TEXT)""")
            con.execute("CREATE TABLE IF NOT EXISTS rates(model TEXT PRIMARY KEY, input REAL, output REAL)")
            # Keep the original research table intact for existing installations.
            con.execute("CREATE TABLE IF NOT EXISTS folders(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE)")
            con.execute("CREATE TABLE IF NOT EXISTS filing(record TEXT PRIMARY KEY, folder TEXT NOT NULL)")
            con.execute("CREATE INDEX IF NOT EXISTS by_folder ON filing(folder)")
            con.execute("""CREATE VIEW IF NOT EXISTS filed_research AS
                SELECT research.*,coalesce(filing.folder,'') AS folder
                FROM research LEFT JOIN filing ON research.id=filing.record""")
            yield con
    finally:
        con.close()


def unpack(row):
    if not row:
        raise ValueError("记录不存在或已删除")
    item = dict(row)
    for field in ("papers", "body"):
        if field in item:
            item[field] = json.loads(item[field])
    return item


def records(cfg, query="", kind=""):
    with connect(cfg) as db:
        rows = db.execute("""SELECT id,kind,title,created,updated,model,papers,folder FROM filed_research
            WHERE (?='' OR kind=?) AND (?='' OR instr(lower(title||papers||body||model),lower(?))>0)
            ORDER BY updated DESC""", (kind, kind, query, query))
        return [unpack(r) for r in rows]


def get(cfg, key):
    with connect(cfg) as db:
        return unpack(db.execute("SELECT * FROM filed_research WHERE id=?", (key,)).fetchone())


def previous(cfg, kind, fingerprint, folder=None):
    with connect(cfg) as db:
        row = db.execute("""SELECT * FROM filed_research WHERE kind=? AND fingerprint=?
                            AND (? IS NULL OR folder=?) ORDER BY updated DESC LIMIT 1""",
                         (kind, fingerprint, folder, folder)).fetchone()
        return unpack(row) if row else None


def folders(cfg):
    with connect(cfg) as db:
        rows = db.execute("""SELECT id,name,count(record) AS count FROM folders
            LEFT JOIN filing ON id=folder GROUP BY id ORDER BY folders.rowid DESC""")
        return [dict(row) for row in rows]


def edit_folder(cfg, name, key=None):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 42:
        raise ValueError("文件夹名称需为 1 至 42 字")
    name = name.strip()
    with connect(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        if any(row["id"] != key and row["name"].casefold() == name.casefold()
               for row in db.execute("SELECT * FROM folders")):
            raise ValueError("已存在同名文件夹")
        if key is None:
            key = uuid.uuid4().hex
            db.execute("INSERT INTO folders VALUES(?,?)", (key, name))
        elif not db.execute("UPDATE folders SET name=? WHERE id=?", (name, key)).rowcount:
            raise ValueError("文件夹不存在")
    return {"id": key, "name": name}


def check_folder(db, folder):
    if not isinstance(folder, str) or (folder and not db.execute(
            "SELECT 1 FROM folders WHERE id=?", (folder,)).fetchone()):
        raise ValueError("文件夹不存在，请刷新后重试")


def move(cfg, key, folder):
    with connect(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        check_folder(db, folder)
        if not db.execute("SELECT 1 FROM research WHERE id=?", (key,)).fetchone():
            raise ValueError("记录不存在或已删除")
        db.execute("DELETE FROM filing WHERE record=?", (key,))
        if folder:
            db.execute("INSERT INTO filing VALUES(?,?)", (key, folder))
    return {"id": key, "folder": folder}


def save(cfg, kind, title, model, papers, body, fingerprint="", *, replace=None, folder=""):
    key = replace["id"] if replace else uuid.uuid4().hex
    stamp = now()
    value = json.dumps(body, ensure_ascii=False)
    with connect(cfg) as db:
        if replace:
            cursor = db.execute("""UPDATE research SET updated=?,model=?,body=?,fingerprint=?
                WHERE id=? AND updated=?""", (stamp, model, value, fingerprint, key, replace["updated"]))
            if not cursor.rowcount:
                raise ValueError("该记录已修改，请重新打开")
        else:
            db.execute("INSERT INTO research VALUES(?,?,?,?,?,?,?,?,?)",
                       (key, kind, title[:180], stamp, stamp, model, fingerprint,
                        json.dumps(papers, ensure_ascii=False), value))
            check_folder(db, folder)
            if folder:
                db.execute("INSERT INTO filing VALUES(?,?)", (key, folder))
    return get(cfg, key)


def rename(cfg, key, title):
    if not title.strip() or len(title) > 180:
        raise ValueError("标题需为 1 至 180 字")
    with connect(cfg) as db:
        db.execute("UPDATE research SET title=? WHERE id=?", (title.strip(), key))
    return get(cfg, key)


def delete(cfg, key):
    with connect(cfg) as db:
        if not db.execute("DELETE FROM research WHERE id=?", (key,)).rowcount:
            raise ValueError("记录已删除")
        db.execute("DELETE FROM filing WHERE record=?", (key,))
    return {"ok": True}


def clear(cfg):
    with connect(cfg) as db:
        db.execute("DELETE FROM filing")
        db.execute("DELETE FROM folders")
        db.execute("DELETE FROM calls")
        return db.execute("DELETE FROM research").rowcount


def snapshot(cfg, slug, paper, kind, text, model, *, legacy=False):
    if not text.strip():
        return
    name = paper.get("title") or slug
    signature = digest([slug, text])
    if legacy and previous(cfg, kind, signature):
        return
    save(cfg, kind, name, model, [{"slug": slug, "title": name}], {"text": text}, signature)


def set_rate(cfg, model, rates):
    if any(type(x) not in (float, int) or not math.isfinite(x) or not 0 <= x <= 1e7 for x in rates):
        raise ValueError("请填写有效的人民币单价")
    with connect(cfg) as db:
        db.execute("INSERT OR REPLACE INTO rates VALUES(?,?,?)", (model, *rates))


def record_call(cfg, task, model, status, usage, subject):
    def count(*keys):
        for key in keys:
            n = usage.get(key)
            if type(n) is int and 0 <= n < 2**60:
                return n
    usage = usage if isinstance(usage, dict) else {}
    a, b = count("prompt_tokens", "input_tokens"), count("completion_tokens", "output_tokens")
    total = count("total_tokens")
    if total is None and None not in (a, b):
        total = a + b
    with connect(cfg) as db:
        rate = db.execute("SELECT * FROM rates WHERE model=?", (model,)).fetchone()
        cost = None if not rate or None in (a, b) else (a * rate["input"] + b * rate["output"]) / 1e6
        db.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?,?)",
                   (now(), task, model, status, a, b, total, cost, subject[:180]))


def usage_report(cfg, model):
    with connect(cfg) as db:
        rate = db.execute("SELECT * FROM rates WHERE model=?", (model,)).fetchone()
        summary = db.execute("""SELECT count(*) AS attempts,count(total) AS measured,sum(total) AS tokens,
            count(cost) AS priced,sum(cost) AS cost FROM calls""").fetchone()
        return {"model": model, "rate": dict(rate) if rate else None, "summary": dict(summary),
                "items": [dict(row) for row in db.execute("SELECT * FROM calls ORDER BY rowid DESC LIMIT 300")]}
