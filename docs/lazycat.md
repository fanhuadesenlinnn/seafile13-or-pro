# LazyCat MicroServer 私有应用适配（Pro）

本仓库通过 `src/baseline.py` 维护 CE/Pro 单脚本与 LazyCat 原生私有应用的**单一事实源（SSOT）**，`src/lazycat/` 为参数化适配层，不包含任何个人 `package` ID、域名或凭据。

## 架构分工

- **公共基线（`src/baseline.py` → `src/lazycat/content/baseline.json`）**：10 个 Pro 服务镜像通道、默认限制参数、`seahub_settings` 开关、`seafdav.conf`、`seasearch` 参数、Caddy 响应头指纹剥离与屏蔽路径。
- **懒猫适配层（`src/lazycat/`）**：
  - `content/bootstrap.py` & `content/entrypoint.sh`：`/lzcapp/var` 持久化与防凭据误重置、`TZ` 只读时区兼容、OnlyOffice 内置 PostgreSQL TLS 自愈（`/var/lib/postgresql/lazycat-tls`）、网页 `FAVICON_PATH` 自动同步、跨小版本原地升级时的 `seafile-pro-server-*` 软链兼容，以及可选 `/lzcapp/var/config/extra-origins.json` 多入口 `CSRF_TRUSTED_ORIGINS` 合并。
  - `content/component_access.py` & `content/Caddyfile.template`：组件统一认证（`forward_auth` 校验 Seafile 会话/Token，覆盖 `/onlyofficeds`、`/sdoc-server`、`/socket.io`、`/notification`、`/thumbnail`）+ 指纹响应头清理。

## 私有 Profile 目录结构

在仓库外部建立私有 profile 目录（不提交至公开仓库），至少包含：

- `package.yml`（自定义 `package`、`version`、`name` 等元信息）
- `lzc-build.yml`
- `icon.png`（建议 `512×512` PNG）
- `images.lock.json`（锁定源摘要与懒猫私有镜像引用）

## 标准升级流程

```bash
# 1. 更新公共基线（如修改了 src/baseline.py）
python3 build.py

# 2. 按基线解析最新 amd64 digest（默认锁定 onlyoffice/db/redis，可按需调整 --pin）
python3 src/lazycat/scripts/resolve-images.py \
  --profile /path/to/private-profile \
  --seafile-version 13.0.31 --apply

# 3. 10 秒级 Hook 兼容性预检（拉取新镜像后核验 start.py / seahub / caddy / thumbnail）
python3 src/lazycat/scripts/check-hooks.py --profile /path/to/private-profile

# 4. 仅增量转存 source_digest 发生变化的镜像至懒猫仓库（不发布官方商店）
LZC_CLI_ROOT=/path/to/@lazycatcloud/lzc-cli \
  node src/lazycat/scripts/mirror-images.mjs --profile /path/to/private-profile --apply

# 5. 构建私有 LPK 并通过 lzc-cli lpk lint 校验
LZC_CLI_ROOT=/path/to/@lazycatcloud/lzc-cli \
  python3 src/lazycat/scripts/build.py --profile /path/to/private-profile
```

## 多入口访问（可选）

如需同时支持懒猫原生域名、公网反代域名和局域网 `IP:端口` 登录，可在应用数据目录创建 `/lzcapp/var/config/extra-origins.json`：

```json
{
  "csrf_trusted_origins": [
    "https://files.example.com",
    "http://192.168.1.100:18080"
  ]
}
```
