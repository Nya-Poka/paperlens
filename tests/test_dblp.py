import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import dblp


class DBLPTests(unittest.TestCase):
    def setUp(self):
        self.fetch = self.enterContext(patch("dblp.urlopen"))
        self.response = self.fetch.return_value.__enter__.return_value
        self.response.status = 200
        self.response.geturl.return_value = "https://dblp.org/search/publ/api"

    def fixture(self, hits):
        data = {"result": {"status": {"@code": "200"}, "hits": hits}}
        self.response.read.return_value = json.dumps(data).encode()

    def test_mapping_and_filters(self):
        self.fixture({"hit": [
            {"info": {"key": "conf/a", "title": "<i>Net</i> &amp; TCP", "year": "2021",
                      "authors": {"author": {"text": "Alice Li"}}, "doi": "10.123/X"}},
            {"info": {"key": "conf/b", "title": "Net", "year": "2023",
                      "authors": {"author": ["Wang", {"text": "J Li"}]}}},
            {"info": {"key": "conf/c", "title": "Net"}},
            {"info": {"key": "conf/d"}},
        ]})
        items = dblp.search("Net", "title", 2021, 2023, "year", 40, 3)
        self.assertEqual([p["year"] for p in items], [2023, 2021])
        self.assertEqual(items[0]["authors"], ["Wang", "J Li"])
        self.assertEqual(items[0]["url"], "https://dblp.org/rec/conf/b")
        self.assertEqual(items[1]["title"], "Net & TCP")
        self.assertEqual(items[1]["url"], "https://doi.org/10.123/x")
        self.assertEqual(dblp.search("alice li", "authors", None, None, "year", 40, 3), items[1:])

    def test_unsupported_and_empty(self):
        self.assertEqual(dblp.search("TCP", "abstract", None, None, "year", 40, 3), [])
        self.fetch.assert_not_called()
        self.fixture({"@total": "0"})
        self.assertEqual(dblp.search("TCP & 网络", "all", None, None, "relevance", 40, 3), [])
        request = self.fetch.call_args.args[0]
        self.assertEqual(parse_qs(urlsplit(request.full_url).query)["q"], ["TCP & 网络"])

    def test_invalid_response_is_not_an_empty_result(self):
        self.response.status = 202
        with self.assertRaises(ValueError):
            dblp.search("TCP", "all", None, None, "year", 40, 3)
        self.response.status = 200
        self.response.read.return_value = b"x" * (dblp.MAX_RESPONSE + 1)
        with self.assertRaisesRegex(ValueError, "过大"):
            dblp.search("TCP", "all", None, None, "year", 40, 3)
