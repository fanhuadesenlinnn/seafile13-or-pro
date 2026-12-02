# 测试与验收说明

## 离线回归测试

不需要拉取镜像或启动容器，几秒钟就能跑完：

```bash
bash tests/run.sh
```

会依次执行：
1. `python3 build.py --check`：校验 `src/` 模板与两个分发脚本完全同步，防止手改产物导致漂移；
2. CE 与 Pro 对称的离线回归用例（使用 Python 标准库，有 Docker CLI 时会额外校验 Compose 渲染结果）：覆盖服务拓扑、静态 `Caddyfile` 路由与指纹头清理、日志轮转、挂载目录约束、拒绝覆盖已有部署、IPv4/IPv6/CIDR/端口严格校验、`IMAGE_PREFIX` 规范化、并发锁、配置幂等写入等；
3. `bash -n` 语法检查与 ShellCheck（若已安装）。

## 真实端到端部署测试

会在被 Git 忽略的 `deployments/` 下创建独立的临时目录和 Compose 项目，执行完整初始化与自动业务验收，结束后自动 `compose.sh down` 清理容器与网络（保留数据目录便于排查）：

```bash
TEST_EDITION=ce  TEST_HOSTNAME=192.168.1.100 TEST_PORT=28913 bash tests/integration.sh
TEST_EDITION=pro TEST_HOSTNAME=192.168.1.100 TEST_PORT=28914 bash tests/integration.sh
```

如果需要走镜像代理，直接在前面加 `IMAGE_PREFIX=hubproxy.linkzen.cc`。`TEST_HOSTNAME` 必须是宿主机和容器都能访问的 IPv4 或域名（不要用 `127.0.0.1`）。

> 在 macOS + OrbStack 上测试时，由于 macOS 共享目录不支持保留 PostgreSQL 属主，可以改用 `tests/linux-filesystem.sh`，它会在 Docker 主机的 Linux 原生目录 `/var/lib/seafile13-linux-test-*` 中运行同一套脚本。

## 自动业务验收内容

每次部署完成（或手动运行 `./verify.sh`）都会跑一遍真实业务链路，并在结束后自动删除本次创建的临时资料库和 Wiki：

- 宿主机与容器内双向访问 `/api2/ping/`
- SeaDoc 路由与 Socket.IO 握手、Wiki 与页面创建、SeaDoc 访问令牌签发
- ONLYOFFICE 健康检查与编辑器脚本加载
- Notification 与独立 Thumbnail 服务健康检查
- 管理员登录、创建临时资料库、文件上传、下载与内容逐字节校验
- WebDAV 认证、`PROPFIND`、读取、写入（`PUT`）、重命名（`MOVE`）与删除（`DELETE`）
- 上传真实 PNG 图片并验证独立 Thumbnail 服务返回的缩略图格式与尺寸
- Metadata 启用、初始索引及新增文件后的增量更新
- **仅 Pro**：上传含随机标记的文本文件，调用全文检索 API 验证 SeaSearch 正文索引结果

## 人工补充验证项

自动化验收主要覆盖服务连通性与 API 链路，上线前仍建议在浏览器里简单点一遍：

- ONLYOFFICE 在线编辑并保存回调
- SeaDoc 多人实时协作与刷新持久化
- 实时通知推送与桌面/移动端客户端同步
- 实际公网 HTTPS 证书签发、外部反代/FRP 链路以及备份恢复演练
