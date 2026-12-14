"""DBLP publication search, https://dblp.org/faq/13501473.html."""

import json
import re
from html import unescape
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

MAX_RESPONSE = 2 * 1024 * 1024


def _text(value):
    if isinstance(value, dict):
        value = value.get("text")
    if not isinstance(value, str):
        return ""
    return unescape(re.sub(r"<[^>]+>", "", value)).strip()


def _record(info):
    title = _text(info.get("title"))
    key = _text(info.get("key"))
    if not title or not key:
        return None
    raw = info.get("authors")
    if isinstance(raw, dict):
        raw = raw.get("author")
    if not isinstance(raw, list):
        raw = [raw]
    authors = [name for name in map(_text, raw) if name]
    year = str(info.get("year") or "")
    doi = _text(info.get("doi")).lower().removeprefix("https://doi.org/")
    if not re.fullmatch(r"10\.[0-9]+/\S+", doi):
        doi = None
    venue = info.get("venue")
    if isinstance(venue, list):
        venue = ", ".join(filter(None, map(_text, venue)))
    return {
        "source": "DBLP", "sourceId": key, "title": title, "authors": authors,
        "year": int(year) if re.fullmatch(r"[1-9][0-9]{3}", year) else None,
        "venue": _text(venue) or None, "abstract": None, "doi": doi,
        "url": "https://doi.org/" + quote(doi) if doi else "https://dblp.org/rec/" + quote(key),
    }


def search(q, field, start, end, sort, limit, timeout):
    """DBLP supplies no abstracts. Apply field and year filters within its ranked hits."""
    if field == "abstract" or limit <= 0:
        return []
    query = urlencode({"q": q, "format": "json", "h": min(limit, 1000), "c": 0})
    request = Request("https://dblp.org/search/publ/api?" + query,
                      headers={"User-Agent": "PaperLens/1.2", "Accept": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200 or not response.geturl().startswith("https://"):
            raise ValueError("DBLP 未返回文献结果")
        payload = response.read(MAX_RESPONSE + 1)
    if len(payload) > MAX_RESPONSE:
        raise ValueError("DBLP 响应过大")
    result = json.loads(payload)["result"]
    hits = result["hits"]
    if str(result["status"]["@code"]) != "200" or not isinstance(hits, dict):
        raise ValueError("DBLP 查询未成功")
    rows = hits.get("hit", [] if str(hits.get("@total")) == "0" else None)
    if not isinstance(rows, list):
        raise ValueError("DBLP 结果格式异常")
    papers = []
    words = q.casefold().split()
    for hit in rows[:limit]:
        if not isinstance(hit, dict) or not isinstance(hit.get("info"), dict):
            continue
        item = _record(hit["info"])
        if item is None:
            continue
        year = item["year"]
        if (start and (not year or year < start)) or (end and (not year or year > end)):
            continue
        if field in ("title", "authors"):
            text = item["title"] if field == "title" else " ".join(item["authors"])
            if not all(word in text.casefold() for word in words):
                continue
        papers.append(item)
    if sort in ("year", "oldest"):
        direction = -1 if sort == "year" else 1
        papers.sort(key=lambda p: (p["year"] is None, direction * (p["year"] or 0)))
    return papers
