from io import BytesIO
import gzip
import json
import unittest
from unittest.mock import patch

import providers


class ProviderTests(unittest.TestCase):
    @patch("providers._request")
    def test_sources_normalize_and_preserve_ids(self, request):
        request.return_value = {"message": {"items": [
            {"title": ["<b>TCP</b> in practice"], "DOI": "10.1111/ABC",
             "published": {"date-parts": [[2023, 11]]}, "author": [{"family": "Li"}],
             "abstract": "<jats:p>A study</jats:p>"}]}}
        row, = providers.crossref("tcp", "title", 2023, 2023, "year", 50, 3)
        self.assertEqual(row["title"], "TCP in practice")
        self.assertEqual(row["authors"], ["Li"])
        self.assertEqual(row["url"], "https://doi.org/10.1111/abc")
        self.assertEqual(request.call_args.args[1]["query.title"], "tcp")
        request.return_value = {"results": [
            {"id": "https://openalex.org/W123", "title": "Sparse matrices",
             "abstract_inverted_index": {"word": [1, 2], "First": [0], "bad": [10**10]},
             "authorships": [{"author": {"display_name": "Lin Li"}}]}]}
        row, = providers.openalex("Lin", "authors", None, None, "relevance", 40, 3)
        self.assertEqual(row["abstract"], "First word word")
        self.assertEqual(row["url"], "https://openalex.org/W123")
        request.return_value = {"data": [{"id": "10.48550/arXiv.123",
            "attributes": {"titles": [{"title": "拥塞控制"}], "publicationYear": 2024,
                           "descriptions": [{"descriptionType": "Abstract",
                                             "description": "网络控制"}]}}]}
        row, = providers.datacite("网络", "abstract", 2021, 2024, "oldest", 50, 5)
        self.assertEqual(row["doi"], "10.48550/arxiv.123")
        self.assertIn("publicationYear:[2021 TO 2024]", request.call_args.args[1]["query"])
        request.return_value = {"resultList": {"result": [
            {"id": "100", "source": "MED", "title": "Reliable networks", "pubYear": "2025",
             "authorString": "Li S, Zhang J.", "journalTitle": "Journal"}]}}
        row, = providers.europepmc("networks", "title", 2025, 2025, "year", 50, 4)
        self.assertEqual(row["url"], "https://europepmc.org/article/MED/100")
        self.assertEqual(row["authors"], ["Li S", "Zhang J"])

    @patch("providers._request")
    def test_filter_partial_matches_and_unknown_dates(self, request):
        request.return_value = {"message": {"items": [
            {"title": ["TCP"], "abstract": "test study"},
            {"title": ["TCP test"], "author": [{"given": "Bob"}]},
            {"title": [], "published": {"date-parts": [[2024]]}}]}}
        rows = providers.crossref("tcp test", "title", None, None, "relevance", 40, 4)
        self.assertEqual([r["title"] for r in rows], ["TCP test"])
        self.assertFalse(providers.crossref("TCP", "all", 2023, None, "year", 40, 4))

    @patch("providers.urlopen")
    def test_gzip_limit_and_https(self, fetch):
        def setup(data):
            response = BytesIO(gzip.compress(data))
            response.headers = {"Content-Encoding": "gzip"}
            response.geturl = lambda: "https://example.org"
            fetch.return_value = response
        setup(json.dumps({"results": []}).encode())
        self.assertEqual(providers.openalex("TCP", "all", None, None, "relevance", 50, 3), [])
        setup(b"a" * 4096)
        with patch.object(providers, "MAX_BYTES", 100):
            with self.assertRaises(ValueError):
                providers._request("https://example.org", {})
        setup(b"{}")
        fetch.return_value.geturl = lambda: "http://example.org"
        with self.assertRaises(ValueError):
            providers._request("https://example.org", {})
