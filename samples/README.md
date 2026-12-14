# 论文库与测试样本

下列命令从仓库根目录执行。三个数据集用途不同，验收和性能测试请各用一个空库，避免影响正式检索结果。

## 公开文献

`python manage.py import samples/papers.json` 导入 80 条真实记录。43 篇论文的书目信息取自 [Crossref](https://api.crossref.org/works)，37 份网络协议文档的题名、署名、年份和 DOI 来自 [RFC Editor 索引](https://www.rfc-editor.org/rfc/rfc-index.xml)。各条记录的 `url` 指向 DOI 解析地址或 RFC 原文。RFC 的刊物栏显示文档编号，署名沿用索引中的作者或编者顺序。

此文件的 `abstract` 全部为项目编写的中文阅读导引，便于按中文主题检索。它们并非作者摘要或原文译本。引用论文请以原始出版物为准。

只导入这批记录时，默认的跨字段检索有以下结果。

| 检索词 | 命中数 |
| --- | ---: |
| TCP | 28 |
| tcp 拥塞 | 14 |
| 拥塞控制 | 11 |
| QUIC | 10 |
| DNS | 11 |
| 路由 | 12 |
| HTTP | 9 |

## 四条功能验收记录

`acceptance.json` 对应规格书第 6 节，题名、作者和年份均为虚构。记录 D 的年份和摘要均为空。以下示例在 Linux 的独立数据库中导入并运行服务。

```sh
export PAPER_DB=data/acceptance.db
python manage.py import samples/acceptance.json
python -m uvicorn app:app --host 127.0.0.1 --port 8080 --no-access-log
```

搜索 `tcp 拥塞` 应按相关度得到 A、D、B。改为年份降序应得到 B、A、D。将字段限定为题名后只剩 A、D。按作者搜索“王宁”且年份限定为 2025 年应只返回 B。

## 1,000 条性能测试记录

另开终端运行以下命令。脚本接受输出文件名参数，省略时写入 `samples/benchmark.json`。所有记录均明确标为虚构数据。五个主题各占 200 条，题名和来源编号唯一，每次运行生成相同的测试集。

```sh
export PAPER_DB=data/benchmark.db
python samples/make_benchmark.py
python manage.py import samples/benchmark.json
python -m uvicorn app:app --host 127.0.0.1 --port 8080 --no-access-log
```

Windows PowerShell 中可分别用 `$env:PAPER_DB = 'data/acceptance.db'` 或 `$env:PAPER_DB = 'data/benchmark.db'` 代替上面的 `export` 行。测试后关闭该终端即可恢复原有环境。
