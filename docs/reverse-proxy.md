# 外部反向代理、WebDAV 与指纹收敛

如果你的服务器前面已经有 Nginx、OpenResty 或 FRP 统一管理 HTTPS 证书，推荐走这条链路：

```text
浏览器 ──HTTPS──▶ 外层 Nginx / OpenResty ──(可选 FRP)──▶ 内层 HTTP Caddy ──▶ Seafile 及扩展服务
```

部署时设置 `EXTERNAL_REVERSE_PROXY=1`、`SEAFILE_SERVER_PROTOCOL=https`，`SEAFILE_SERVER_HOSTNAME` 填最终用户访问的公网域名，同时把 `CADDY_TRUSTED_PROXIES` 设为内层 Caddy 实际看到的代理来源 IP/CIDR。

## 外层 Nginx 参考配置

下面示例假设内层 Caddy 暴露在 `127.0.0.1:28080`（走 FRP 时换成 FRP 的本地转发端口）：

```nginx
# 放在 http {} 块中
server_tokens off;

map $http_upgrade $seafile_connection_upgrade {
    default upgrade;
    ''      close;
}

# 建议加一个默认站点，直接拒绝按 IP 扫描或未匹配域名的探测请求
server {
    listen 80 default_server;
    listen 443 ssl default_server;
    server_name _;
    ssl_reject_handshake on;
    return 444;
}

server {
    listen 443 ssl;
    server_name files.example.com;

    ssl_certificate     /path/to/fullchain.pem;
    ssl_certificate_key /path/to/privkey.pem;

    client_max_body_size 0;

    location / {
        proxy_pass http://127.0.0.1:28080;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Host $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $seafile_connection_upgrade;
        proxy_read_timeout 1200s;
        proxy_send_timeout 1200s;
        proxy_request_buffering off;

        # 隐藏上游服务端指纹头
        proxy_hide_header Server;
        proxy_hide_header X-Powered-By;
        proxy_hide_header Via;
    }
}
```

## 内层 Caddy 路由表

CE 和 Pro 共用同一套静态 `Caddyfile`（只读挂载进容器，无需挂载 `docker.sock`）。外层反代只需透传 `/` 即可，**不要在外层额外改写这些子路径**：

| 路径 | 上游服务 | 路径处理 |
| --- | --- | --- |
| `/`、`/seafhttp/` | `seafile:80` | 原样转发 |
| `/seafdav`、`/seafdav/*` | `seafile:8080` | 保留前缀，直连 SeafDAV 并传递主协议 |
| `/sdoc-server/*` | `seadoc:80` | 剥离 `/sdoc-server` |
| `/socket.io/*` | `seadoc:80` | 保留 `/socket.io` |
| `/onlyofficeds/*` | `onlyoffice:80` | 剥离 `/onlyofficeds`，传递子路径与主协议 |
| `/notification*` | `notification-server:8083` | 剥离 `/notification` |
| `/thumbnail/ping` | `thumbnail-server:80` | 重写为 `/ping` |
| `/thumbnail/*` | `thumbnail-server:80` | 保留前缀 |

### 为什么 WebDAV 直连 8080

外部终结 HTTPS 后，内层请求到达容器时已经是 HTTP。如果 `/seafdav` 再绕一层容器内置 Nginx，协议头容易被覆盖成 `http`，导致客户端发出的 `MOVE`（携带 `Destination: https://...`）因源/目标协议不一致而失败。

在 `Caddyfile` 中通过 `@seafdav path /seafdav /seafdav/*` 直接转发到 `seafile:8080` 并固定传递 `X-Forwarded-Proto`，即可彻底规避这个问题，同时 8080 端口不暴露给宿主机。

## 服务端指纹收敛与防扫描建议

生成的 `Caddyfile` 默认会做基础的指纹清理：

- 剥离 `Server`、`Via`、`X-Powered-By`、`X-AspNet-Version`、`X-AspNetMvc-Version`、`X-Runtime`、`X-Version`、`X-Generator` 等响应头，不暴露 `Caddy` 或 `nginx` 版本信息；
- 拦截非业务必需的探测路径（如 `/onlyofficeds/info/*`），直接返回 `404`；
- 附加 `X-Content-Type-Options: nosniff` 和 `Referrer-Policy: same-origin`。

需要注意，HTTP 头清理可以挡住常规服务端软件/版本识别，但 Seafile、ONLYOFFICE、SeaDoc 本身的页面 HTML、前端静态资源路径和 Cookie 名称仍带有应用层特征。如果需要防止被公网资产测绘引擎（如 FOFA / Shodan）发现，建议配合以下措施：

1. 外层 Nginx 配置 `default_server` + `ssl_reject_handshake on` / `return 444`，禁止通过 IP 直接访问；
2. 内层 Caddy 仅监听 `127.0.0.1`（同机反代时设置 `CADDY_BIND_ADDRESS=127.0.0.1`）或仅对内网开放；
3. 如有条件，前置 VPN / WireGuard / Tailscale 或 Cloudflare Access 做一层访问控制。

## 内外网访问提示

- 每个实例只有一个主地址（canonical URL），文件上传下载、ONLYOFFICE 回调和 SeaDoc 都会生成指向它的链接。
- 内网访问建议通过局域网 DNS（Split DNS）解析到同一域名，避免多地址带来的 Cookie/CSRF 或编辑器回调问题。
- 宿主机能打开网页不代表容器内也能回连主地址（尤其是走公网域名 + NAT 回流受限时）；`verify.sh` 会同时从容器内和宿主机两侧验证主地址连通性。
