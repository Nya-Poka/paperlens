# 在 Ubuntu 云主机上运行 PaperLens

部署目标是一台有固定公网 IPv4 的 Ubuntu 24.04 主机。以下步骤假定使用独立主机、默认的 Ubuntu Nginx 目录结构和有 sudo 权限的账号。读者在浏览器访问 `http://<公网IPv4>/`，由 Nginx 返回页面、样式、脚本和图标。只有 `/api/` 下的请求会转发到本机 Uvicorn，完整保留路径和查询条件。

| 连接 | 放行范围 |
| --- | --- |
| 网页及 API | 云安全组与主机防火墙放行公网入站 TCP 80。演示版使用明文 HTTP，只输入公开检索词。 |
| 维护 | 使用云控制台或仅允许自己的管理地址通过 SSH 密钥登录。 |
| 应用与数据库 | 8080 仅绑定 127.0.0.1。SQLite 使用本机文件。两者均不向公网开放。 |
| 联网检索 | 允许域名解析及出站 HTTPS，访问 Crossref、OpenAlex、DataCite、Europe PMC 和 DBLP。 |

如果主机启用了 UFW，可用 `sudo ufw allow 80/tcp` 放行页面端口。启用 HTTPS 时应配置覆盖实际公网 IP 的受信证书，并放行入站 TCP 443。

## 安装应用

将仓库复制到服务器，进入含 `app.py` 的项目根目录。安装程序文件的目录由 root 管理，运行账号只能写入单独的数据目录。确认 `/var/lib/paperlens` 所在磁盘可持久化。

```bash
sudo apt-get update
sudo apt-get install -y python3-venv nginx curl rsync
id paperlens >/dev/null 2>&1 || sudo useradd --system --user-group --home-dir /var/lib/paperlens --shell /usr/sbin/nologin paperlens
sudo install -d -m 755 /opt/paperlens
sudo install -d -o paperlens -g paperlens -m 750 /var/lib/paperlens
sudo rsync -r --chmod=D755,F644 --chown=root:root ./*.py requirements.txt static samples deploy /opt/paperlens/
cd /opt/paperlens
sudo python3 -m venv .venv
sudo .venv/bin/python -m pip install -r requirements.txt
sudo -u paperlens env PAPER_DB=/var/lib/paperlens/papers.db .venv/bin/python manage.py import samples/papers.json
sudo install -m 644 deploy/paperlens.service /etc/systemd/system/paperlens.service
sudo systemctl daemon-reload
sudo systemctl enable paperlens
sudo systemctl restart paperlens
sudo systemctl status paperlens --no-pager
curl -fsS --retry 5 --retry-connrefused 'http://127.0.0.1:8080/api/papers?q=TCP'
```

若系统已有网站，请先核对 `sudo nginx -T` 中的默认站点。以下配置仅在全新服务器上停用 Ubuntu 预置的默认链接，不删除站点源文件。自有网站正在使用默认入口时应先安排独立地址。

```bash
cd /opt/paperlens
sudo install -m 644 deploy/paperlens.nginx /etc/nginx/sites-available/paperlens
if [ "$(readlink -f /etc/nginx/sites-enabled/default)" = /etc/nginx/sites-available/default ]; then
    sudo unlink /etc/nginx/sites-enabled/default
fi
sudo ln -sfn /etc/nginx/sites-available/paperlens /etc/nginx/sites-enabled/paperlens
sudo nginx -t && sudo systemctl enable --now nginx && sudo systemctl reload nginx
curl -fsSI http://127.0.0.1/
curl -fsS 'http://127.0.0.1/api/papers?q=TCP'
sudo ss -ltnp
```

监听列表中应能看到 `0.0.0.0:80` 和 `127.0.0.1:8080`。若 Uvicorn 暂不可用，Nginx 对 API 返回 JSON 格式的 503。页面和样式仍可打开。Nginx 访问日志只写入时间、路径、状态码和耗时。站点关闭了可能包含完整请求行的 Nginx 错误日志，可用下面的命令定位故障。

```bash
sudo journalctl -u paperlens -n 30 --no-pager
sudo tail -n 20 /var/log/nginx/paperlens.access.log
```

## 更新和重启

联网搜索随请求实时执行。以下命令仅用于补充本地备用库。外部接口都不可用时，读者仍能手动切换到本地样本。

```bash
cd /opt/paperlens
sudo -u paperlens env PAPER_DB=/var/lib/paperlens/papers.db .venv/bin/python manage.py update "TCP"
```

发布新版本时，从新版项目根目录重新执行上述 rsync、依赖安装、服务文件安装与重启步骤。无需重复导入样本。代理配置有变化时先执行 `sudo nginx -t` 再加载。系统启动时 systemd 会拉起应用和 Nginx，重启主机后用原地址复查论文数量与一篇已知论文的详情。

## 公网验收

1. 电脑使用校园网，手机关闭 Wi-Fi 后使用移动网络。两端均通过公网 IP 搜索量子计算，查看 `/api/search` 的来源列表、实际检索词、检索时间及缓存状态。检查翻页、详情和外链。联网耗时受各来源影响，下面的 1 秒指标只用于隔离的本地样本接口。
2. 浏览器切至离线并发起查询，恢复网络后重试。查无结果时应显示空列表。年份范围颠倒时直接请求接口应返回 400，不存在的正整数 ID 应返回 404，对列表发送 POST 应返回 405。
3. 在**独立测试主机**上按下列步骤准备 1,000 条测试数据。使用临时 systemd 覆盖文件切换数据库，业务库保持独立。确保测试库首次导入前为空。

```bash
cd /opt/paperlens
sudo -u paperlens .venv/bin/python samples/make_benchmark.py /var/lib/paperlens/bench.json
sudo -u paperlens env PAPER_DB=/var/lib/paperlens/bench.db .venv/bin/python manage.py import /var/lib/paperlens/bench.json
sudo install -d /run/systemd/system/paperlens.service.d
printf '%s\n' '[Service]' 'Environment=PAPER_DB=/var/lib/paperlens/bench.db' | sudo tee /run/systemd/system/paperlens.service.d/benchmark.conf
sudo systemctl daemon-reload
sudo systemctl restart paperlens
```

在服务器外的电脑上，从项目根目录执行 `python deploy/measure.py http://<公网IPv4>`。替换实际 IP，去掉尖括号。脚本先预热，再并发启动 5 个客户端，各查 20 次。每次从发送请求计时到收完响应体，要求 100 次响应均为 200、命中总数正确且第 95 个升序耗时不超过 1 秒。退出码 0 表示通过。记录测试网络和实际结果。

测试后恢复原库，并用浏览器复查。

```bash
sudo unlink /run/systemd/system/paperlens.service.d/benchmark.conf
sudo systemctl daemon-reload
sudo systemctl restart paperlens
```

配置参考 [Nginx 请求转发](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass)、[Nginx 日志格式](https://nginx.org/en/docs/http/ngx_http_log_module.html#log_format)和 [Uvicorn 运行参数](https://www.uvicorn.org/settings/)。
