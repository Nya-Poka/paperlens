"""Rank and merge a bounded set of live results without writing to the local library."""
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor, wait
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from threading import BoundedSemaphore, Lock
from time import monotonic
from unicodedata import normalize
from urllib.parse import quote

import dblp
import providers
from engine import PAGE_SIZE


LIMIT = 40
TIMEOUT = 6.5
DEADLINE = 7.5
# No unbounded executor work queue when many unrelated requests arrive at once.
_MAX_REQUESTS = 25  # five concurrent searches, up to five providers each
_pool = ThreadPoolExecutor(max_workers=_MAX_REQUESTS, thread_name_prefix="papers")
_slots = BoundedSemaphore(_MAX_REQUESTS)
_lock = Lock()
_inflight = {}
_cache = OrderedDict()
_MAX_BYTES = 12 * 1024 * 1024

_TOPICS = {
    "计算机网络": "computer networks", "拥塞控制": "congestion control",
    "拥塞": "congestion", "网络安全": "network security", "路由": "routing",
    "路由协议": "routing protocols", "域名系统": "domain name system",
    "物联网": "internet of things", "无线网络": "wireless networks",
    "边缘计算": "edge computing", "云计算": "cloud computing",
    "分布式系统": "distributed systems", "操作系统": "operating systems",
    "计算机视觉": "computer vision", "人工智能": "artificial intelligence",
    "机器学习": "machine learning", "深度学习": "deep learning",
    "强化学习": "reinforcement learning", "神经网络": "neural networks",
    "图神经网络": "graph neural networks", "卷积神经网络": "convolutional neural networks",
    "自然语言处理": "natural language processing", "大模型": "large language models",
    "大语言模型": "large language models", "多模态": "multimodal learning",
    "注意力机制": "attention mechanism", "生成式人工智能": "generative AI",
    "量子计算": "quantum computing", "量子通信": "quantum communication",
    "自动驾驶": "autonomous driving", "机器人": "robotics", "区块链": "blockchain",
    "推荐系统": "recommender systems", "信息检索": "information retrieval",
    "气候变化": "climate change", "太阳能": "solar energy",
    "锂电池": "lithium batteries", "超导": "superconductivity",
    "癌症": "cancer", "糖尿病": "diabetes", "阿尔茨海默病": "Alzheimer disease",
    "抑郁症": "depression", "心理健康": "mental health", "经济增长": "economic growth",
    "经济学": "economics", "行为经济学": "behavioral economics", "基因编辑": "gene editing",
    "量子物理": "quantum physics", "医学": "medicine", "新冠": "COVID-19",
    "太阳能电池": "solar cells", "新能源汽车": "electric vehicles", "金融": "finance",
    "无线通信": "wireless communication", "无人机": "unmanned aerial vehicle",
    "计算机科学": "computer science", "大数据": "big data", "水污染": "water pollution",
    "人脸识别": "face recognition", "图像识别": "image recognition", "目标检测": "object detection",
    "网络拥塞控制": "network congestion control", "数据库": "database", "算法": "algorithm",
}


def _parse(params):
    if params.keys() - {"q", "field", "from", "to", "sort", "page"}:
        raise ValueError("存在不支持的查询参数")
    query = params.get("q", "").strip()
    if not 1 <= len(query) <= 100:
        raise ValueError("请输入 1 至 100 个字符的检索词")
    field = params.get("field", "all")
    sort = params.get("sort", "relevance")
    if field not in ("all", "title", "authors", "abstract"):
        raise ValueError("检索字段无效")
    if sort not in ("relevance", "year", "oldest"):
        raise ValueError("排序方式无效")
    page = params.get("page", "1")
    if not re.fullmatch(r"[0-9]{1,15}", page) or int(page) < 1:
        raise ValueError("页码必须是正整数且最多 15 位")
    years = []
    for name in ("from", "to"):
        if name in params and not re.fullmatch(r"[1-9][0-9]{3}", params[name]):
            raise ValueError("年份须为四位正整数")
        years.append(int(params[name]) if name in params else None)
    start, end = years
    if start and end and start > end:
        raise ValueError("起始年份不能晚于结束年份")
    # Expand only recognized standalone topics. Leave names and free text intact.
    terms = re.sub(r"(?<=[A-Za-z])(?=[一-鿿])", " ", query).split()
    effective = " ".join(_TOPICS.get(t, t) for t in terms) if field != "authors" else query
    return (effective, field, start, end, sort), int(page)


def _fetch(key):
    active = dict(providers.PROVIDERS)
    if key[1] != "abstract":
        active["DBLP"] = dblp.search
    jobs = {}
    for name, fetch in active.items():
        if _slots.acquire(blocking=False):
            job = _pool.submit(fetch, *key, LIMIT, TIMEOUT)
            job.add_done_callback(lambda _: _slots.release())
            jobs[name] = job
    done, _ = wait(jobs.values(), timeout=DEADLINE)
    results = {}
    # Preserve registry order, independent of network completion order.
    for name, job in jobs.items():
        if job in done and not job.exception() and isinstance(job.result(), list):
            results[name] = job.result()[:LIMIT]
    return results, [name for name in active if name not in results]


def _title(title):
    return "".join(x for x in normalize("NFKC", title).casefold() if x.isalnum())


def _merge(groups, key):
    q, field, start, end, sort = key
    by_title, by_doi, records = {}, {}, []
    for name, rows in groups.items():
        for rank, row in enumerate(rows):
            if not isinstance(row, dict) or not isinstance(row.get("title"), str):
                continue
            title = row["title"].strip()
            year = row.get("year")
            if not title or (year is not None and type(year) is not int):
                continue
            if (start and (not year or year < start)) or (end and (not year or year > end)):
                continue
            norm = _title(title)
            doi = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "",
                         str(row.get("doi") or "").strip().lower()) or None
            paper = by_doi.get(doi) if doi else None
            if not paper and norm:
                candidate = by_title.get(norm)
                # Identical generic titles can identify distinct papers.
                if candidate and (not doi or not candidate["doi"] or doi == candidate["doi"]):
                    paper = candidate
            if paper is None:
                paper = dict(title=title, year=year, doi=doi, source=name, sources=[],
                             sourceId=row.get("sourceId"), authors=[], abstract=None,
                             venue=None, url=None, rankScore=0.0)
                records.append(paper)
            for k in ("year", "venue", "url", "authors", "abstract"):
                if not paper[k] and row.get(k):
                    paper[k] = row[k]
            if doi:
                paper["doi"] = doi
                by_doi[doi] = paper
            by_title[norm] = paper
            if name not in paper["sources"]:
                paper["sources"].append(name)
                paper["rankScore"] += 10 / (10 + rank)

    tokens = set(q.casefold().split())
    def order(p):
        title = p["title"].casefold()
        authors = " ".join(p["authors"]).casefold()
        abstract = (p["abstract"] or "").casefold()
        corpus = {"title": title, "authors": authors, "abstract": abstract}
        text = corpus.get(field, title + " " + authors + " " + abstract)
        score = p.pop("rankScore")
        score += 0.35 * bool(p["authors"]) + 0.25 * bool(abstract)
        score += sum(2 * (t in text) + (t in title) for t in tokens) / len(tokens)
        score += 1.5 * (q.casefold() in title) + 3 * (q.casefold() == title)
        year = p["year"] or 0
        identity = p["doi"] or _title(title) or title
        p["id"] = "web-" + sha256(identity.encode()).hexdigest()[:24]
        if not p["url"] and p["doi"]:
            p["url"] = "https://doi.org/" + quote(p["doi"], safe="/")
        if sort == "relevance":
            exact = len(tokens) >= 3 and _title(title) == _title(q)
            # Earlier publication is useful when several records share a complete title.
            return not exact, (year or 10000) if exact else 0, -score, -year, p["id"]
        return not year, year if sort == "oldest" else -year, -score, p["id"]

    ranked = sorted(records, key=order)
    if sort == "relevance":
        # Different book chapters and articles often share a generic title.
        # Keep distinct DOIs, but show one of each title before repeating it.
        seen = {}
        def repetition(p):
            key = _title(p["title"])
            seen[key] = seen.get(key, 0) + 1
            return seen[key]
        ranked.sort(key=repetition)
    return ranked


def _snapshot(key):
    with _lock:
        if key in _cache:
            expiry, payload = _cache.pop(key)
            if monotonic() < expiry:
                _cache[key] = expiry, payload
                return json.loads(payload), True
        other = _inflight.get(key)
        if not other:
            _inflight[key] = Future()
    if other:
        return other.result(timeout=DEADLINE + 1), True
    try:
        groups, failures = _fetch(key)
        data = dict(items=_merge(groups, key), successes=list(groups), failures=failures,
                    fetchedAt=datetime.now(timezone.utc).isoformat(), effectiveQuery=key[0])
        if groups:
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            with _lock:
                _cache[key] = monotonic() + (60 if failures else 300), payload
                while len(_cache) > 128 or sum(len(v[1]) for v in _cache.values()) > _MAX_BYTES:
                    _cache.popitem(last=False)
        with _lock:
            _inflight.pop(key).set_result(data)
        return data, False
    except Exception as e:
        with _lock:
            _inflight.pop(key).set_exception(e)
        raise


def search(params: dict[str, str]) -> dict:
    key, page = _parse(params)
    data, cached = _snapshot(key)
    offset = (page - 1) * PAGE_SIZE
    return dict(data, cached=cached, total=len(data["items"]), page=page, pageSize=PAGE_SIZE,
                items=deepcopy(data["items"][offset:offset + PAGE_SIZE]))
