// Incrementally mirror locked runtime images to the LazyCat registry.
// Never publishes an official store application.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const argv = process.argv.slice(2);
let profileDir = process.env.SEAFILE_LAZYCAT_PROFILE || '';
let apply = false;
let refresh = false;
const onlyServices = new Set();

for (let i = 0; i < argv.length; i += 1) {
  const arg = argv[i];
  if (arg === '--apply') apply = true;
  else if (arg === '--refresh') refresh = true;
  else if (arg === '--profile') {
    profileDir = argv[++i] || '';
  } else if (arg === '--service') {
    const svc = argv[++i] || '';
    if (!svc) throw new Error('--service 需要指定服务名');
    onlyServices.add(svc);
  } else {
    throw new Error(`不支持的参数: ${arg}`);
  }
}

const root = profileDir ? path.resolve(profileDir) : path.resolve(scriptDir, '..');
const lockPath = path.join(root, 'images.lock.json');
const lock = JSON.parse(fs.readFileSync(lockPath, 'utf8'));
const lazyRef = /^registry\.lazycat\.cloud\/[a-zA-Z0-9._/:-]+$/;
const sourceRef = /^[a-z0-9][a-z0-9._/-]*@sha256:[a-f0-9]{64}$/;
const entries = Object.entries(lock.services || {});
if (entries.length === 0) throw new Error('images.lock.json 中没有服务');

for (const [name, service] of entries) {
  if (!sourceRef.test(service.source_digest) || service.architecture !== 'amd64') {
    throw new Error(`源镜像摘要或平台无效：${name}`);
  }
  if (service.lazycat_image && !lazyRef.test(service.lazycat_image)) {
    throw new Error(`已记录的懒猫引用无效：${name}`);
  }
}

function needsMirror(service) {
  if (refresh) return true;
  if (!service.lazycat_image) return true;
  const mirroredSource = service.mirrored_source_digest || service.mirror_verification?.source_digest;
  return mirroredSource !== service.source_digest;
}

if (!apply) {
  for (const [name, service] of entries) {
    if (onlyServices.size && !onlyServices.has(name)) continue;
    const status = needsMirror(service) ? '待转存' : `已匹配 (${service.lazycat_image})`;
    console.log(`${name}: ${service.source_digest} -> ${status}`);
  }
  console.log('仅展示计划；未登录、未发起网络请求、未修改镜像锁文件。');
  process.exit(0);
}

if (!process.env.LZC_CLI_ROOT) throw new Error('请设置 LZC_CLI_ROOT 指向官方 CLI 目录');
const cliRoot = path.resolve(process.env.LZC_CLI_ROOT);
const pkg = JSON.parse(fs.readFileSync(path.join(cliRoot, 'package.json'), 'utf8'));
if (pkg.name !== '@lazycatcloud/lzc-cli') {
  throw new Error('LZC_CLI_ROOT 必须指向 @lazycatcloud/lzc-cli');
}

for (const [name, service] of entries) {
  if (onlyServices.size && !onlyServices.has(name)) continue;
  if (!needsMirror(service)) {
    console.log(`${name}: source_digest 未变化，跳过 (${service.lazycat_image})`);
    continue;
  }
  console.log(`${name}: 正在转存 ${service.source_digest} ...`);
  const result = spawnSync(process.execPath, [
    path.join(cliRoot, 'scripts/cli.js'), 'appstore', 'copy-image',
    service.source_digest, '--arch', 'amd64', '--trace-level', 'quiet',
  ], {
    cwd: root, env: process.env, encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'], timeout: 20 * 60 * 1000,
    maxBuffer: 2 * 1024 * 1024,
  });
  if (result.error || result.status !== 0) {
    const errHint = (result.stderr || '').split(/\r?\n/).filter(Boolean).slice(-3).join(' | ');
    throw new Error(`${name}: 转存未完成 (${result.status ?? 'err'}) ${errHint}`);
  }
  const refs = [...new Set((result.stdout || '').split(/\r?\n/).map(s => s.trim()).filter(s => lazyRef.test(s)))];
  if (refs.length !== 1) throw new Error(`${name}: 未取得唯一懒猫镜像引用，停止处理`);
  service.lazycat_image = refs[0];
  service.mirrored_source_digest = service.source_digest;
  delete service.mirror_verification;
  service.mirrored_at = new Date().toISOString();
  const temporary = `${lockPath}.tmp`;
  fs.writeFileSync(temporary, JSON.stringify(lock, null, 2) + '\n');
  fs.renameSync(temporary, lockPath);
  console.log(`${name}: ${service.lazycat_image}`);
}
console.log('镜像转存完成；仍需验证镜像内容、构建和测试应用包。未发布商店应用。');
