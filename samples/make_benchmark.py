"""Write a deterministic, synthetic set of 1,000 papers. Run in a test database."""
import argparse
import json
from pathlib import Path


def records():
    topics = ("TCP 拥塞控制", "HTTP 缓存", "DNS 解析", "QUIC 多路复用", "BGP 路由")
    links = ("校园网", "移动网络", "数据中心", "长距离专线")
    for i in range(1000):
        topic = topics[i % len(topics)]
        link = links[(i // len(topics)) % len(links)]
        yield {
            "source": "benchmark",
            "sourceId": str(i + 1),
            "title": f"{link}中的 {topic} 性能测试 #{i + 1:04}",
            "authors": [f"测试作者{i % 37:02}"],
            "year": 2001 + (i // len(topics)) % 25,
            "venue": "虚构数据，仅用于性能测试",
            "abstract": f"在{link}环境中比较{topic}的响应时间、吞吐量和丢包率。模拟往返时延为 {10 + i % 140} 毫秒。",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path,
                        default=Path(__file__).with_name("benchmark.json"))
    path = parser.parse_args().output
    path.write_text(json.dumps(list(records()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"1000 records -> {path}")
