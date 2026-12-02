# Seafile 13 一键初始化脚本（CE / Pro）

把对应版本的**单个脚本**复制到服务器就能完成整套 Seafile 13 的首次部署：自动生成配置与随机密钥、拉起全部容器并跑完业务验收，不需要额外下载模板，也不依赖宿主机 Python。

- **社区版**：[init-seafile13ce.sh](init-seafile13ce.sh)
- **专业版**：[init-seafile13pro.sh](init-seafile13pro.sh)（含 SeaSearch 全文检索；授权遵循 Seafile Pro 规则）

两个脚本由仓库内的 `src/` 模板通过 `python3 build.py` 统一生成，平时直接拿根目录下的脚本去部署即可。

> **定位说明**：只负责**全新空目录的首次部署**，不接管旧实例，也不做版本升级或数据迁移。所有持久化数据都放在部署目录的 `data/` 下，不依赖隐藏的 Docker 命名卷，方便整体备份或清理。

## 包含的能力

| 能力 | CE | Pro |
| --- | :-: | :-: |
| Seafile 13 网盘、同步与分享 | ✓ | ✓ |
| MariaDB 10.11 + Redis 7（密码认证 + AOF 持久化） | ✓ | ✓ |
| SeaDoc 2 在线协同文档 & Wiki | ✓ | ✓ |
| ONLYOFFICE 预览与编辑（JWT 鉴权、同域反代） | ✓ | ✓ |
| Metadata 扩展属性 & Notification 实时通知 | ✓ | ✓ |
| 独立 Thumbnail 缩略图服务（含视频缩略图） | ✓ | ✓ |
| WebDAV 读写与重命名（`/seafdav/`） | ✓ | ✓ |
| SeaSearch 正文全文检索 | — | ✓ |
| 官方 Caddy 静态 `Caddyfile` 入口（不挂载 `docker.sock`、剥离服务端响应头指纹） | ✓ | ✓ |

## 环境要求

- Linux 主机或虚拟机（本地文件系统，需支持 Linux UID/GID 权限；不要直接部署在 OrbStack/Docker Desktop 的 macOS 共享目录里，否则 ONLYOFFICE 内置 PostgreSQL 会因属主问题启动失败）
- Bash 3.2+、OpenSSL、curl、Docker 及 Compose v2.20+（自动兼容普通 `docker` 和懒猫微服 `pg-docker`）

## 快速开始

### 1. 局域网 / HTTP 直出

最简单的方式是直接通过环境变量传入访问地址和管理员邮箱（也可以直接编辑脚本顶部的配置区）：

```bash
SEAFILE_SERVER_HOSTNAME=192.168.1.100 \
INIT_SEAFILE_ADMIN_EMAIL=admin@example.com \
bash init-seafile13ce.sh ./deployments/seafile13-ce
```

专业版只需换成 `init-seafile13pro.sh` 和目标目录。默认端口为 `28080`，宿主机和容器内部都必须能访问你填的地址（不要填 `127.0.0.1`）。

部署完成后，随机生成的初始管理员密码、数据库密码和 JWT 密钥都保存在部署目录的 `.env` 中（权限 `600`，不会打印到终端日志），**首次登录后建议尽快修改管理员密码**。

如果想先看生成的配置再手动启动，加一个 `GENERATE_ONLY=1`：

```bash
GENERATE_ONLY=1 SEAFILE_SERVER_HOSTNAME=192.168.1.100 bash init-seafile13ce.sh ./deployments/seafile13-ce
cd ./deployments/seafile13-ce && ./deploy.sh
```

### 2. HTTPS 访问

**方式 A：Caddy 自动签发证书**（域名已解析到本机且开放 80/443）：

```bash
SEAFILE_SERVER_HOSTNAME=files.example.com \
SEAFILE_SERVER_PROTOCOL=https \
INIT_SEAFILE_ADMIN_EMAIL=admin@example.com \
bash init-seafile13ce.sh ./deployments/seafile13-ce
```

**方式 B：前面已有 Nginx / OpenResty / FRP 终结 HTTPS**：

```bash
SEAFILE_SERVER_HOSTNAME=files.example.com \
SEAFILE_SERVER_PROTOCOL=https \
EXTERNAL_REVERSE_PROXY=1 \
CADDY_HOST_PORT=28080 \
CADDY_TRUSTED_PROXIES='192.168.1.20/32' \
bash init-seafile13ce.sh ./deployments/seafile13-ce
```

外层反代配置示例与安全防扫描建议见 [反向代理说明](docs/reverse-proxy.md)。

## 常用环境变量

| 变量 | 说明 |
| --- | --- |
| `IMAGE_PREFIX` | 镜像加速代理，不带协议（如 `hubproxy.linkzen.cc`）。会自动给官方镜像补 `library/`，并跳过已自带 registry 域名的自定义镜像 |
| `CONTAINER_PREFIX` | 多实例隔离前缀，配合不同的部署目录和端口即可同机多开 |
| `CADDY_BIND_ADDRESS` | 本机监听地址，默认 `0.0.0.0`；仅同机反代可改为 `127.0.0.1` 或 `::1` |
| `CADDY_TRUSTED_PROXIES` | 外部反代场景下 Caddy 实际看到的代理来源 IP/CIDR（支持 IPv4/IPv6，空格分隔） |
| `SEASEARCH_ARCH` | 仅 Pro：`GENERATE_ONLY=1` 跨架构生成时可指定 `amd64` 或 `arm64` |
| `DEPLOY_TIMEOUT` / `VERIFY_TIMEOUT` | 默认 `600` / `300` 秒，低配或慢网机器可适当调大 |

脚本默认使用 `13.0-latest` 等通道标签；若生产环境需要完全可复现的版本，可在脚本配置区将镜像锁定为已验证的具体版本号（如 `13.0.28`）。

## 日常管理与重来

进入部署目录后，所有操作都通过自带的辅助脚本完成：

```bash
cd deployments/seafile13-ce
./compose.sh ps                  # 查看服务状态
./compose.sh logs --tail=100 seafile
./verify.sh                      # 随时重跑业务验收
./compose.sh stop                # 停止服务
./compose.sh down                # 停止并移除容器和网络（保留 data/ 数据）
```

- **数据位置**：全部在部署目录的 `data/` 下（`mysql`、`seafile`、`redis`、`seadoc`、`caddy*`、`onlyoffice`，Pro 还有 `seasearch`）。备份前先 `./compose.sh stop`，再打包整个部署目录即可。
- **日志轮转**：所有容器默认开启 `json-file` 轮转（单文件 10MB，保留 3 份），避免长期运行打满磁盘。
- **失败后重来**：先执行 `./compose.sh down` 停掉容器，再手动删除部署目录重新运行初始化脚本。脚本永远不会替你删数据。

## 开发与测试

```bash
python3 build.py          # 从 src/ 重新生成两个单脚本
bash tests/run.sh         # 离线回归 + 单源一致性检查 + 语法校验
```

真实环境集成测试与验收边界见 [测试说明](docs/testing.md)。

## 参考文档

- [Seafile 13 官方 Docker 部署](https://manual.seafile.com/13.0/setup/setup_ce_by_docker/)
- [SeaDoc](https://manual.seafile.com/13.0/extension/setup_seadoc/) · [ONLYOFFICE](https://manual.seafile.com/13.0/extension/only_office/) · [Metadata](https://manual.seafile.com/13.0/extension/metadata-server/) · [Notification](https://manual.seafile.com/13.0/extension/notification-server/) · [Thumbnail](https://manual.seafile.com/13.0/extension/thumbnail-server/) · [WebDAV](https://manual.seafile.com/13.0/extension/webdav/)
