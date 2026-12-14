import io
import json
import sqlite3
import ssl
import tempfile
import time
import unittest
from contextlib import closing, redirect_stderr
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import engine
import manage


DEMO = [
    dict(source="demo", sourceId="A", title="TCP 拥塞控制", authors=["陈静"], year=2022, abstract="传输层性能"),
    dict(source="demo", sourceId="B", title="TCP 性能研究", authors=["王宁"], year=2025, abstract="拥塞窗口变化"),
    dict(source="demo", sourceId="C", title="拥塞与队列管理", authors=["陈静"], year=2024, abstract="路由器排队"),
    dict(source="demo", sourceId="D", title="TCP 拥塞实验", authors=["王宁"]),
]


class EngineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "论文库.db"
        engine.import_records(self.db, DEMO)

    def ids(self, q, **params):
        return "".join(i["sourceId"] for i in engine.search(self.db, dict(q=q, **params))["items"])

    def test_sample(self):
        self.assertEqual(self.ids(" tcp  TCP  拥塞 "), "ADB")
        self.assertEqual(self.ids("tcp 拥塞", sort="year"), "BAD")
        self.assertEqual(self.ids("tcp 拥塞", field="title"), "AD")
        self.assertEqual(self.ids("王宁", field="authors", **{"from": "2025", "to": "2025"}), "B")
        self.assertEqual(self.ids("TCP", to="2025"), "BA")
        self.assertEqual(self.ids("暂无摘要"), "")
        self.assertEqual(self.ids("窗口", field="abstract"), "B")
        self.assertEqual(self.ids("陈静 拥塞"), "CA")

    def test_literal_and_bounds(self):
        for q in ("%", "_", "' OR 1=1 --", "x" * 100):
            self.assertEqual(self.ids(q), "")
        for args in ({"q": "  "}, {"q": "x" * 101}, {"page": "0"}, {"field": "other"},
                     {"sort": "asc"}, {"from": "2026", "to": "2025"}, {"to": "0100"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                engine.search(self.db, {"q": "tcp", **args})

    def test_browse_and_pagination(self):
        self.assertEqual([i["sourceId"] for i in engine.browse(self.db, {})["items"]], list("BCAD"))
        engine.import_records(self.db, [dict(source="demo", sourceId=str(i), title="网络") for i in range(11)])
        first = engine.search(self.db, {"q": "网络"})
        second = engine.search(self.db, {"q": "网络", "page": "2"})
        last = engine.search(self.db, {"q": "网络", "page": "3"})
        self.assertEqual([i["id"] for i in first["items"] + second["items"]], list(range(5, 16)))
        self.assertEqual(last, dict(total=11, page=3, pageSize=10, items=[]))

    def test_merge_and_conflict(self):
        self.assertEqual(engine.import_records(self.db, DEMO)["unchanged"], 4)
        batch = [
            dict(DEMO[0], doi=" HTTPS://doi.org/10.1234/ABC ", url="javascript:noop()"),
            dict(source="other", sourceId="X", doi="10.1234/abc", title="修订题名"),
            dict(DEMO[1], doi="10.1234/abc"),
            dict(DEMO[1], title=" "),
        ]
        result = engine.import_records(self.db, batch)
        self.assertEqual(result["updated"], 2)
        self.assertEqual([e["index"] for e in result["errors"]], [3, 4])
        item = engine.detail(self.db, 1)
        self.assertEqual(item["url"], "https://doi.org/10.1234/abc")
        self.assertEqual(item["authors"], ["陈静"])
        self.assertEqual(item["title"], "修订题名")
        self.assertEqual(engine.stats(self.db)["count"], 4)

    def test_write_failure_rolls_back_all(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON papers
                         BEGIN SELECT RAISE(ABORT, 'write error'); END;""")
        with self.assertRaises(sqlite3.IntegrityError):
            engine.import_records(self.db, [dict(DEMO[0], title="new"), dict(DEMO[1], sourceId="new")])
        self.assertEqual(engine.detail(self.db, 1)["title"], DEMO[0]["title"])

    def test_bad_file(self):
        file = self.db.with_suffix(".json")
        file.write_text("[", encoding="utf-8")
        before = engine.stats(self.db)
        with patch.object(manage, "DB_PATH", self.db), redirect_stderr(io.StringIO()):
            self.assertEqual(manage.main(["import", str(file)]), 1)
        self.assertEqual(engine.stats(self.db), before)

    def test_crossref(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.geturl.return_value = "https://api.crossref.org/works"
        item = {"DOI": "10.1234/test", "published": {"date-parts": [[2022]]}, "title": ["TCP"],
                "abstract": "<jats:p>A &amp; B</jats:p>", "author": [{"given": "A", "family": "B"}]}
        data = {"status": "ok", "message": {"items": [item] * 21}}
        response.read.return_value = json.dumps(data).encode()
        with patch.object(manage, "urlopen", return_value=response):
            records = manage.fetch_records("网络")
        self.assertEqual(len(records), 20)
        self.assertEqual(records[0]["authors"], ["A B"])
        self.assertEqual(records[0]["abstract"], "A & B")
        self.assertEqual(records[0]["year"], 2022)
        response.read.return_value = b"{}"
        with patch.object(manage, "urlopen", return_value=response), self.assertRaisesRegex(ValueError, "格式"):
            manage.fetch_records("网络")

    def test_crossref_failures(self):
        for exc, msg in [(HTTPError("https://api.crossref.org", 429, "", {}, None), "429"),
                         (URLError(ssl.SSLCertVerificationError()), "证书")]:
            with patch.object(manage, "urlopen", side_effect=exc), self.assertRaisesRegex(ValueError, msg):
                manage.fetch_records("TCP")
        with patch.object(manage, "_fetch", side_effect=lambda *_: time.sleep(.3)):
            with self.assertRaisesRegex(ValueError, "超时"):
                manage.fetch_records("TCP", timeout=.02)
