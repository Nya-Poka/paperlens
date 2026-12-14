# PaperLens

面向多学科的联网论文搜索引擎。提交检索词后，服务器并行查询学术索引，按 DOI 和规范化题名合并结果。可按题名、作者或摘要检索，筛选年份，查看文献来源和出版页面。收藏仅保存在当前浏览器中。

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

打开 [本机检索页](http://127.0.0.1:8080/)，搜索 “量子计算” 或 “CRISPR”。联网检索无需先导入任何数据。上面的导入命令用于准备离线演示样本。外部来源全部失败时，读者可选择仅查课程样本。系统不会将备用库的命中数当作联网结果。

## 在线查询范围

接口 `GET /api/search?q=quantum+computing&field=all&page=1` 查询 [Crossref](https://api.crossref.org/works)、[DataCite](https://api.datacite.org/dois)、[OpenAlex](https://openalex.org/)、[Europe PMC](https://europepmc.org/) 和 [DBLP](https://dblp.org/)。DBLP 不提供摘要，检索摘要时跳过。公开接口可能有网络、访问策略或配额限制。OpenAlex 可通过服务器环境变量 `OPENALEX_API_KEY` 指定密钥。

输入的主题词和筛选条件会发往学术服务。常用中文主题会映射到英文，未映射的内容按原文搜索。建议用原始题名或英文关键词扩大覆盖范围。单次每源最多取 40 条，返回的 total 是本次去重后的记录数。每页 10 条。外部检索不是对所有互联网网页或全文的索引。Google 学术、百度学术、Semantic Scholar 的链接供读者自行继续检索。

响应中 successes、failures、effectiveQuery、fetchedAt 和 cached 分别标明响应的来源、不可用的来源、实际检索词、检索时间和缓存状态。每项包含完整详情及 sources。部分失败时返回其余结果，全部失败返回 503。内存缓存最长 5 分钟，部分源失败时为 1 分钟。线上检索不写入 SQLite。

## 单台云服务器

按 [Ubuntu 部署说明](deploy/README.md) 安装 Nginx 和 systemd 服务。浏览器访问 `http://<公网IPv4>/`，用实际 IP 替换尖括号部分。演示版使用明文 HTTP，适用于公开检索词。Nginx 提供静态页面，并将同源 API 转给仅本机可访问的应用。部署脚本和测试指引均在 `deploy/`。

```mermaid
flowchart LR
    A[浏览器] -->|HTTP 80| B[Nginx]
    B -->|静态文件| C[网页]
    B -->|/api/| D[FastAPI 127.0.0.1:8080]
    D -->|并发 HTTPS 查询| H[外部学术索引]
    D -->|课程样本| E[(SQLite)]
    F[维护命令] -->|HTTPS| G[Crossref]
    F -->|批量导入| E
```

## 本地备选数据

维护者在服务器终端执行 `python manage.py update "TCP congestion control"` 获取最多 20 条期刊记录。默认数据库为 `data/papers.db`，用环境变量 `PAPER_DB` 指向其他文件。云部署时须指定 systemd 使用的同一文件。更新超时、限流或格式错误时保留原库。按 DOI 或来源编号去重，新增、更新、未变和跳过分别计数。

| GET 路径 | 用途 |
| --- | --- |
| `/api/stats` | 已收录记录数和最近导入时间 |
| `/api/library?sort=year&page=1` | 浏览文献，默认按年份降序，可选 oldest |
| `/api/papers?q=TCP&field=all&from=2010&to=2025&sort=relevance&page=1` | 仅查本地样本，筛选参数也适用于在线接口 |
| `/api/papers/1` | 单条详情 |

`q` 为 1 至 100 个字符。每个词都要命中。相同词只计一次，题名、作者、摘要命中分别计 3、2、1 分，每个词取最高分。相关度相同时按年份降序、ID 升序排列。字段可选 `all`、`title`、`authors`、`abstract`。年份上下界均包含端点，可单独使用。每页 10 条，页码从 1 开始。空结果返回 200，输入错误返回 400，文献不存在返回 404，写入请求返回 405，数据库暂时不可用返回 503。

## 验证

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

单元测试和接口测试使用隔离数据库，无需访问外网。按[样本说明](samples/README.md)创建独立的 1,000 条测试库后，可用 `python deploy/measure.py http://127.0.0.1:8080` 测量 5 个并发客户端的 100 次检索。公网验收时改用云服务器地址，并从另一网络运行。
