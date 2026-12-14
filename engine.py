"""PaperLens 的本地论文库。查询使用独立的只读连接，不在请求中访问外网。"""

import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import quote, urlsplit


DB_PATH = Path(os.getenv("PAPER_DB") or Path(__file__).parent / "data" / "papers.db")
PAGE_SIZE = 10


def init_db(path=DB_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS papers (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                author_text TEXT NOT NULL,
                year INTEGER,
                venue TEXT,
                abstract TEXT,
                doi TEXT UNIQUE,
                url TEXT,
                source TEXT NOT NULL,
                sourceId TEXT
            );
            CREATE TABLE IF NOT EXISTS aliases (
                source TEXT NOT NULL,
                sourceId TEXT NOT NULL,
                paper_id INTEGER NOT NULL REFERENCES papers(id),
                PRIMARY KEY (source, sourceId)
            );
            CREATE TABLE IF NOT EXISTS imports (
                id INTEGER PRIMARY KEY,
                completed TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                added INTEGER, updated INTEGER, unchanged INTEGER, skipped INTEGER
            );
        """)


def _read(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    db.row_factory = sqlite3.Row
    return db


def stats(path):
    with closing(_read(path)) as db:
        return dict(db.execute("""
            SELECT (SELECT count(*) FROM papers) AS count,
                   (SELECT completed FROM imports ORDER BY id DESC LIMIT 1) AS updatedAt
        """).fetchone())


def _paper(row):
    item = dict(row)
    item.pop("author_text")
    item["authors"] = json.loads(item["authors"])
    if not item["url"] and item["doi"]:
        item["url"] = "https://doi.org/" + quote(item["doi"], safe="/")
    return item


def detail(path, id):
    if type(id) is not int or id < 1:
        raise ValueError("论文编号必须是正整数")
    if id > 2**63 - 1:
        return None
    with closing(_read(path)) as db:
        row = db.execute("SELECT * FROM papers WHERE id = ?", (id,)).fetchone()
        return _paper(row) if row else None


def search(path, params):
    return _query(path, params, browse_only=False)


def browse(path, params):
    if params.keys() - {"page", "from", "to", "sort"} or params.get("sort","year") not in ("year", "oldest"):
        raise ValueError("浏览接口仅支持年份筛选、年份排序和页码")
    return _query(path, dict(params, sort=params.get("sort", "year")), browse_only=True)


def _query(path, params, browse_only):
    if params.keys() - {"q", "page", "sort", "field", "from", "to"}:
        raise ValueError("存在不支持的查询参数")
    q = params.get("q", "").strip()
    if not browse_only and not 1 <= len(q) <= 100:
        raise ValueError("请输入 1 至 100 个字符的检索词")
    field = params.get("field", "all")
    sort = params.get("sort", "relevance")
    if field not in ("all", "title", "authors", "abstract"):
        raise ValueError("检索字段无效")
    if sort not in ("relevance", "year", "oldest"):
        raise ValueError("排序方式无效")
    raw_page = params.get("page", "1")
    if not re.fullmatch(r"[0-9]{1,15}", raw_page) or int(raw_page) < 1:
        raise ValueError("页码必须是正整数且最多 15 位")
    page = int(raw_page)
    start, end = params.get("from"), params.get("to")
    conditions, args = [], {}
    for name, op, value in (("start", ">=", start), ("end", "<=", end)):
        if value is not None:
            if not re.fullmatch(r"[1-9][0-9]{3}", value):
                raise ValueError("年份须为四位正整数")
            conditions.append(f"year {op} :{name}")
            args[name] = int(value)
    if start and end and start > end:
        raise ValueError("起始年份不能晚于结束年份")

    # 每个词分别取最高字段权重。instr 让百分号和下划线按原文匹配。
    columns = [("title", 3), ("authors", 2), ("abstract", 1)]
    scores = []
    for i, word in enumerate(dict.fromkeys(q.lower().split())):
        key = f"word{i}"
        args[key] = word
        matches = []
        for name, weight in columns:
            if field in ("all", name):
                col = "author_text" if name == "authors" else name
                matches.append((f"instr(lower({col}), :{key}) > 0", weight))
        conditions.append("(" + " OR ".join(m for m, _ in matches) + ")")
        when = " ".join(f"WHEN {m} THEN {w}" for m, w in matches)
        scores.append(f"(CASE {when} ELSE 0 END)")
    where = " AND ".join(conditions) or "1"
    order = "year IS NULL, year ASC, id ASC" if sort == "oldest" else "year DESC, id ASC"
    if sort == "relevance":
        order = " + ".join(scores) + " DESC, " + order
    offset = (page - 1) * PAGE_SIZE
    with closing(_read(path)) as db:
        # 同一次检索的总数和当页数据使用同一快照，即使刚好有导入完成。
        db.execute("BEGIN")
        total = db.execute(f"SELECT count(*) FROM papers WHERE {where}", args).fetchone()[0]
        items = []
        if offset < total:
            sql = f"SELECT * FROM papers WHERE {where} ORDER BY {order} LIMIT :size OFFSET :offset"
            rows = db.execute(sql, dict(args, offset=offset, size=PAGE_SIZE))
            items = [_paper(row) for row in rows]
    return {"total": total, "page": page, "pageSize": PAGE_SIZE, "items": items}


def _text(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("文本字段类型错误")
    value.encode("utf-8")
    return value.strip() or None


def _https(value):
    if not value or re.search(r"[\x00-\x20\\]", value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.hostname and not parts.username and parts.port != 0:
            return value
    except ValueError:
        pass
    return None


def _normalize(item):
    if not isinstance(item, dict):
        raise ValueError("记录须为对象")
    title = _text(item.get("title"))
    source = _text(item.get("source"))
    if not title or not source:
        raise ValueError("缺少题名" if not title else "缺少来源")
    doi = _text(item.get("doi"))
    if doi:
        doi = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", doi.lower()).strip()
        if not re.fullmatch(r"10\.[0-9]+/\S+", doi):
            raise ValueError("DOI 格式无效")
    sid = _text(item.get("sourceId"))
    if not doi and not sid:
        raise ValueError("缺少 DOI 和来源编号")
    authors = item.get("authors")
    if authors is None:
        authors = []
    if not isinstance(authors, list) or not all(isinstance(a, str) for a in authors):
        raise ValueError("作者须为字符串数组")
    authors = list(filter(None, map(_text, authors)))
    year = item.get("year")
    if year is not None and (type(year) is not int or not 1000 <= year <= 9999):
        raise ValueError("年份须为四位正整数")
    return dict(title=title, source=source, sourceId=sid, doi=doi,
                authors=json.dumps(authors, ensure_ascii=False), author_text="\n".join(authors),
                year=year, venue=_text(item.get("venue")), abstract=_text(item.get("abstract")),
                url=_https(_text(item.get("url"))))


def _store(db, item):
    pair = (item["source"], item["sourceId"])
    rows = db.execute("""
        SELECT * FROM papers WHERE doi = ? OR id = (
            SELECT paper_id FROM aliases WHERE source = ? AND sourceId = ?
        )
    """, (item["doi"], *pair)).fetchall()
    if len(rows) > 1 or (rows and rows[0]["doi"] and item["doi"] and rows[0]["doi"] != item["doi"]):
        raise ValueError("DOI 与来源编号冲突")
    if rows:
        old = dict(rows[0])
        paper_id = old.pop("id")
        if item["source"] != old["source"]:
            # 跨来源更新时，始终将来源与其编号当成一对。
            item["source"], item["sourceId"] = old["source"], old["sourceId"]
        if not item["author_text"]:
            item["authors"] = old["authors"]
        merged = {k: item[k] or old[k] for k in old}
        status = "unchanged"
        if merged != old:
            setters = ", ".join(f"{key} = :{key}" for key in merged)
            db.execute(f"UPDATE papers SET {setters} WHERE id = :id", dict(merged, id=paper_id))
            status = "updated"
    else:
        columns = ", ".join(item)
        params = ", ".join(f":{key}" for key in item)
        paper_id = db.execute(f"INSERT INTO papers ({columns}) VALUES ({params})", item).lastrowid
        status = "added"
    if pair[1]:
        db.execute("INSERT OR IGNORE INTO aliases VALUES (?, ?, ?)", (*pair, paper_id))
    return status


def import_records(path, records):
    if not isinstance(records, list):
        raise ValueError("导入文件顶层须为数组")
    report = dict(added=0, updated=0, unchanged=0, skipped=0, errors=[])
    init_db(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        for i, raw in enumerate(records, 1):
            try:
                status = _store(db, _normalize(raw))
            except ValueError as exc:
                status = "skipped"
                report["errors"].append({"index": i, "reason": str(exc)})
            report[status] += 1
        db.execute("""
            INSERT INTO imports (added, updated, unchanged, skipped)
            VALUES (:added, :updated, :unchanged, :skipped)
        """, report)
    return report
