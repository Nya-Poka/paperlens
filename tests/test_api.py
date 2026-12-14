import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
import engine


class APIContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "papers.db"
        fixture = Path(__file__).resolve().parents[1] / "samples" / "acceptance.json"
        engine.import_records(path, json.loads(fixture.read_text(encoding="utf8")))
        self.client = self.enterContext(TestClient(create_app(path)))

    def test_search_browse_and_detail(self):
        response = self.client.get("/api/papers", params={"q": "TCP 拥塞"})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual([p["sourceId"] for p in result["items"]], ["A","D","B"])
        first = result["items"][0]
        self.assertEqual(self.client.get(f"/api/papers/{first['id']}").json(), first)
        self.assertEqual(self.client.get("/api/stats").json()["count"], 4)
        recent = self.client.get("/api/library").json()
        self.assertEqual([p["sourceId"] for p in recent["items"]], ["B","C","A","D"])
        oldest = self.client.get("/api/library?sort=oldest").json()
        self.assertEqual([p["sourceId"] for p in oldest["items"]], ["A","C","B","D"])
        self.assertEqual(self.client.get("/api/papers?q=nosuchtopic").json()["items"], [])

    def test_invalid_inputs_and_read_only(self):
        for url in ["/api/papers", "/api/papers?q=tcp&from=2025&to=2022",
                    "/api/papers?q=a&q=b", "/api/papers/0", "/api/papers?q=tcp&page=0"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 400)
        self.assertEqual(self.client.get("/api/papers/99").status_code, 404)
        self.assertEqual(self.client.post("/api/papers").status_code, 405)
        self.assertEqual(self.client.get("/data/papers.db").status_code, 404)
        with patch("engine.search", side_effect=sqlite3.OperationalError("locked")):
            res = self.client.get("/api/papers?q=TCP")
            self.assertEqual(res.status_code, 503)
            self.assertEqual(set(res.json()), {"message", "code"})

    def test_omit_queries_in_logs(self):
        with self.assertLogs("uvicorn.error", level="INFO") as messages:
            self.client.get("/api/papers?q=privateText")
        self.assertNotIn("privateText", str(messages.output))
        self.assertIn("/api/papers 200", str(messages.output))
