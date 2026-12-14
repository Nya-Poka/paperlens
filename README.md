# PaperLens

面向计算机网络课程的中英文文献检索网站。支持多词检索、按题名 / 作者 / 摘要查找、年份筛选、相关度排序、分页、原文跳转与浏览器本地收藏。读者无需注册。

![文献检索页面](preview.png)

## 本机运行

需要 Python 3.11 或更高版本，已在 Python 3.13 上测试。从仓库根目录执行以下命令。

```sh
python -m venv .venv
```

Windows PowerShell 中运行 `.\.venv\Scripts\Activate.ps1`，Linux 或 macOS 中运行 `source .venv/bin/activate`。激活后执行：

```sh
python -m pip install -r requirements.txt
python manage.py import samples/papers.json
python -m uvicorn app:app --host 127.0.0.1 --port 8080 --no-access-log
```

打开 [本机检索页](http://127.0.0.1:8080/)，用空格分开词项，例如 `TCP 拥塞`。初始库含 43 篇论文和 37 份 RFC，该查询应返回 14 条。点击题名查看详情，点击书签保存到当前浏览器。样本文献附项目编写的中文导读，引用内容请核对原文。[样本来源与复现步骤](samples/README.md)

## 单台云服务器

按 [Ubuntu 部署说明](deploy/README.md) 安装 Nginx 和 systemd 服务。浏览器访问 `http://<公网IPv4>/`，用实际 IP 替换尖括号部分。演示版使用明文 HTTP，适用于公开检索词。Nginx 提供静态页面，并将同源 API 转给仅本机可访问的应用。部署脚本和测试指引均在 `deploy/`。

```mermaid
flowchart LR
    A[浏览器] -->|HTTP 80| B[Nginx]
    B -->|静态文件| C[网页]
    B -->|/api/| D[FastAPI 127.0.0.1:8080]
    D -->|只读检索| E[(SQLite)]
    F[维护命令] -->|HTTPS| G[Crossref]
    F -->|批量导入| E
```

## 更新和检索

维护者在服务器终端执行 `python manage.py update "TCP congestion control"` 获取最多 20 条期刊记录。默认数据库为 `data/papers.db`，用环境变量 `PAPER_DB` 指向其他文件。云部署时须指定 systemd 使用的同一文件。更新超时、限流或格式错误时保留原库。按 DOI 或来源编号去重，新增、更新、未变和跳过分别计数。

| GET 路径 | 用途 |
| --- | --- |
| `/api/stats` | 已收录记录数和最近导入时间 |
| `/api/library?sort=year&page=1` | 浏览文献，默认按年份降序，可选 oldest |
| `/api/papers?q=TCP&field=all&from=2010&to=2025&sort=relevance&page=1` | 按关键词、字段和年份检索 |
| `/api/papers/1` | 单条详情 |

`q` 为 1 至 100 个字符。每个词都要命中。相同词只计一次，题名、作者、摘要命中分别计 3、2、1 分，每个词取最高分。相关度相同时按年份降序、ID 升序排列。字段可选 `all`、`title`、`authors`、`abstract`。年份上下界均包含端点，可单独使用。每页 10 条，页码从 1 开始。空结果返回 200，输入错误返回 400，文献不存在返回 404，写入请求返回 405，数据库暂时不可用返回 503。

## 验证

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

单元测试和接口测试使用隔离数据库，无需访问外网。按[样本说明](samples/README.md)创建独立的 1,000 条测试库后，可用 `python deploy/measure.py http://127.0.0.1:8080` 测量 5 个并发客户端的 100 次检索。公网验收时改用云服务器地址，并从另一网络运行。
