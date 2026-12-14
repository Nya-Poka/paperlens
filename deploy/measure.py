"""Run the 100-request public acceptance measurement against the benchmark database."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from urllib.request import urlopen


def run(base):
    topics = ("TCP", "HTTP", "DNS", "QUIC", "BGP")
    start = Barrier(len(topics))

    def request(topic):
        before = perf_counter()
        with urlopen(f"{base}/api/papers?q={topic}", timeout=5) as response:
            data = response.read()
            ms = (perf_counter() - before) * 1000
            result = json.loads(data)
            if response.status != 200 or result.get("total") != 200 or len(result["items"]) != 10:
                raise ValueError("返回结果与独立 1000 条测试库不符")
        return ms

    def client(topic):
        timings = []
        errors = []
        start.wait()
        for _ in range(20):
            try:
                timings.append(request(topic))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append(f"{topic}: {exc}")
        return timings, errors

    for topic in topics:
        request(topic)
    with ThreadPoolExecutor(max_workers=len(topics)) as pool:
        results = list(pool.map(client, topics))
    times = sorted(t for durations, _ in results for t in durations)
    failed = [e for _, errors in results for e in errors]
    print(f"成功 {len(times)}/100，失败 {len(failed)}，不含预热请求。")
    if failed:
        print("首个失败原因", failed[0])
        return 1
    print(f"端到端 P95 {times[94]:.1f} ms，最大值 {times[-1]:.1f} ms。")
    return int(times[94] > 1000)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="http://<公网IPv4>")
    try:
        raise SystemExit(run(parser.parse_args().base.rstrip("/")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"预热失败，请核对地址、服务及测试库。{exc}\n")
