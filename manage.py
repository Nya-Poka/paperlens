"""仅供维护者在服务器终端执行的论文导入与更新命令。"""

import argparse
import json
import queue
import sqlite3
import ssl
import sys
import threading
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from engine import DB_PATH, import_records


class _Text(HTMLParser):
    """Crossref 摘要可能带有 JATS 标记。"""

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_endtag(self, tag):
        if tag.split(":")[-1] in ("p", "title", "sec"):
            self.parts.append(" ")


def _plain(raw):
    if not raw:
        return None
    parser = _Text()
    parser.feed(raw)
    parser.close()
    return " ".join("".join(parser.parts).split())


def _crossref_item(item):
    year = None
    for key in ("published", "published-print", "published-online", "issued"):
        dates = (item.get(key) or {}).get("date-parts")
        if dates and dates[0] and dates[0][0]:
            year = dates[0][0]
            break
    authors = []
    for author in item.get("author") or []:
        authors.append(author.get("name") or
                       " ".join(filter(None, (author.get("given"), author.get("family")))))
    return {
        "title": _plain((item.get("title") or [None])[0]),
        "authors": authors,
        "venue": _plain((item.get("container-title") or [None])[0]),
        "year": year,
        "abstract": _plain(item.get("abstract")),
        "source": "Crossref",
        "doi": item.get("DOI"),
        "url": item.get("URL"),
    }


def _fetch(topic, timeout):
    query = urlencode({"query": topic, "filter": "type:journal-article", "rows": 20})
    req = Request("https://api.crossref.org/works?" + query,
                  headers={"User-Agent": "PaperLens/1.1", "Accept": "application/json"})
    with urlopen(req, timeout=timeout, context=ssl.create_default_context()) as response:
        payload = response.read(8 * 1024 * 1024 + 1)
        if len(payload) > 8 * 1024 * 1024:
            raise ValueError("响应过大")
        if not response.geturl().startswith("https://"):
            raise ValueError("响应地址无效")
    data = json.loads(payload)
    items = data["message"]["items"]
    if data["status"] != "ok" or not isinstance(items, list):
        raise ValueError("响应格式错误")
    return [_crossref_item(i) for i in items[:20]]


def fetch_records(topic, timeout=10):
    topic = topic.strip()
    if not 1 <= len(topic) <= 100:
        raise ValueError("更新主题长度须为 1 至 100 个字符")
    # socket 超时只限制一次读写。这里额外限制 DNS、TLS 和整个响应的总耗时。
    # 子线程不接触数据库，超时后即使收到迟到的响应也不会改动原库。
    output = queue.Queue(maxsize=1)

    def run():
        try:
            records = _fetch(topic, timeout)
        except HTTPError as e:
            e.close()
            output.put("Crossref 请求受限（429）" if e.code == 429 else f"Crossref 返回 HTTP {e.code}")
        except (URLError, OSError, HTTPException) as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, ssl.SSLCertVerificationError):
                output.put("Crossref 证书校验失败")
            elif isinstance(reason, TimeoutError):
                output.put("Crossref 请求超时")
            else:
                output.put("无法连接 Crossref，请检查网络")
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, AssertionError, RecursionError):
            output.put("Crossref 响应格式错误")
        else:
            output.put(records)

    threading.Thread(target=run, daemon=True).start()
    try:
        result = output.get(timeout=timeout)
    except queue.Empty:
        raise ValueError("Crossref 请求超时") from None
    if isinstance(result, str):
        raise ValueError(result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("import", help="导入本地 JSON 数组").add_argument("file", type=Path)
    sub.add_parser("update", help="从 Crossref 更新至多 20 条记录").add_argument("topic")
    args = parser.parse_args(argv)
    try:
        if args.action == "import":
            records = json.loads(args.file.read_text(encoding="utf-8-sig"))
        else:
            records = fetch_records(args.topic)
        report = import_records(DB_PATH, records)
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"导入失败，原有记录未更改。{exc}", file=sys.stderr)
        return 1
    print("新增 {added} 条，更新 {updated} 条，未变 {unchanged} 条，跳过 {skipped} 条。".format(**report))
    for error in report["errors"]:
        print("第 {index} 条跳过，{reason}。".format(**error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
