import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import federated as f


def paper(title, year=2023, **extra):
    return dict(title=title, year=year, **extra)


class FederatedTests(unittest.TestCase):
    """Deterministic provider stubs cover ranking, outages and simultaneous callers."""

    def setUp(self):
        f._cache.clear()
        self.addCleanup(f._cache.clear)
        self.a = Mock(return_value=[])
        self.b = Mock(return_value=[])
        self.enterContext(patch.object(f.providers, "PROVIDERS", {"First": self.a}))
        self.enterContext(patch.object(f.dblp, "search", self.b))

    def test_combines_doi_title_and_preserves_distinct_works(self):
        self.a.return_value = [
            paper("A shared paper", doi="https://doi.org/10.100/a"),
            paper("A different result", doi="10.100/b"),
        ]
        self.b.return_value = [
            paper("A SHARED PAPER!", abstract="More detail"),
            paper("Title variant", doi="10.100/A", authors=["Jane Doe"]),
            paper("A different result", doi="10.100/c"),
        ]
        result = f.search({"q": "a shared paper"})
        self.assertEqual(result["total"], 3)
        first = result["items"][0]
        self.assertEqual(first["sources"], ["First", "DBLP"])
        self.assertEqual(first["abstract"], "More detail")
        self.assertEqual(first["authors"], ["Jane Doe"])
        self.assertEqual(first["url"], "https://doi.org/10.100/a")
        self.assertTrue(first["id"].startswith("web-"))
        first["sources"].clear()
        again = f.search({"q": "a shared paper"})
        self.assertEqual(again["items"][0]["sources"], ["First", "DBLP"])

    def test_query_expansion_page_cache_and_order(self):
        self.a.return_value = [paper(f"Study {n}", 2000 + n) for n in range(20)]
        params = {"q": "TCP拥塞控制", "sort": "oldest", "from": "2009"}
        one = f.search(params)
        two = f.search(dict(params, page="2"))
        self.assertEqual(one["effectiveQuery"], "TCP congestion control")
        self.assertEqual(one["total"], 11)
        self.assertEqual(one["items"][0]["year"], 2009)
        self.assertEqual(two["items"][0]["year"], 2019)
        self.assertEqual(two["fetchedAt"], one["fetchedAt"])
        self.assertTrue(two["cached"])
        self.assertEqual(self.a.call_count, 1)
        self.assertEqual(f.search(dict(params, page="3"))["items"], [])

    def test_diverse_titles_without_losing_independent_dois(self):
        self.a.return_value = [
            paper("Large language models", doi="10.100/example1"),
            paper("Large language models", doi="10.100/example2"),
            paper("Alignment of large language models", doi="10.100/example3"),
        ]
        data = f.search({"q": "大语言模型"})
        self.assertEqual(data["total"], 3)
        self.assertIn("Alignment", data["items"][1]["title"])

    def test_nonauthoritative_failure_and_abstract_scope(self):
        self.a.side_effect = TimeoutError()
        self.b.side_effect = OSError()
        failed = f.search({"q": "机器学习"})
        self.assertEqual(failed["successes"], [])
        self.assertEqual(failed["failures"], ["First", "DBLP"])
        self.a.side_effect = None
        self.a.return_value = [paper("machine learning")]
        restored = f.search({"q": "机器学习"})
        self.assertEqual(restored["failures"], ["DBLP"])
        self.assertEqual(restored["total"], 1)
        self.assertFalse(restored["cached"])
        limited = f.search({"q": "机器学习", "field": "abstract"})
        self.assertEqual(limited["failures"], [])
        self.assertEqual(self.b.call_count, 2)

    def test_deadline_does_not_drop_other_sources(self):
        release = threading.Event()
        self.addCleanup(release.set)
        self.a.side_effect = lambda *args: release.wait(2) and []
        self.b.return_value = [paper("network")]
        with patch.object(f, "DEADLINE", 0.12):
            result = f.search({"q": "network"})
        self.assertEqual(result["failures"], ["First"])
        self.assertEqual(result["total"], 1)

    def test_five_providers_and_per_source_limit(self):
        # Wait for every provider to start before any of them can finish.
        barrier = threading.Barrier(5, timeout=2)

        def origin(name):
            def fetch(query, field, start, end, sort, limit, timeout):
                barrier.wait()
                return [paper(f"{name} study {n}") for n in range(limit + 1)]
            return fetch

        sources = {name: origin(name) for name in ("A", "B", "C", "D")}
        with patch.object(f.providers, "PROVIDERS", sources):
            self.b.side_effect = origin("DBLP")
            result = f.search({"q": "study"})
        self.assertEqual(result["successes"], [*sources, "DBLP"])
        self.assertEqual(result["total"], 200)
        self.assertEqual(len(result["items"]), 10)

    def test_concurrent_calls_share_work(self):
        release = threading.Event()
        entered = threading.Event()
        def delayed(*args):
            entered.set()
            release.wait(2)
            return [paper("quantum computing")]
        self.a.side_effect = delayed
        with ThreadPoolExecutor(3) as pool:
            futures = [pool.submit(f.search, {"q": "量子计算"}) for _ in range(3)]
            self.assertTrue(entered.wait(1))
            release.set()
            results = [job.result() for job in futures]
        self.assertEqual([r["total"] for r in results], [1, 1, 1])
        self.assertEqual(self.a.call_count, 1)
        self.assertEqual(self.b.call_count, 1)

    def test_bad_query_never_reaches_providers(self):
        for params in [{}, {"q": "   "}, {"q": "x", "page": "0"}, {"q": "x", "sort": "asc"},
                       {"q": "x", "from": "2025", "to": "2023"}, {"q": "x", "field": "doi"}]:
            with self.subTest(params=params), self.assertRaises(ValueError):
                f.search(params)
        self.a.assert_not_called()
        self.b.assert_not_called()
