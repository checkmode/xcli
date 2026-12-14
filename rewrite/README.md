# 新技术栈开发目录

本目录与现有实现并行开发，不是可替换现网的完整版本。目标架构、迁移状态及香港上线条件见 [重构计划](../docs/rust-refactor.md)。

`rust/` 当前包含独立节点流量账本、授权响应校验、HTTPS 通道、状态机、Xray 控制适配器、实验性节点进程，以及旧版密码、TOTP、加密数据与登录会话的兼容代码；管理认证 HTTP 接入、安装、升级、迁移和生产验收尚未完成，不能替换现有服务。`web/` 包含 Node.js / TypeScript 接入层与 Vue / TypeScript 健康检查预览，不包含登录、用户或其他管理功能；不能作为生产面板部署。

[Hysteria2 服务端候选内核](core/README.md) 可单独构建和验证，默认关闭优化。

以下命令在仓库根目录执行。账本测试需要 Rust stable、C 编译器和 Python 3；测试使用临时 SQLite 数据库。不得将测试驱动指向现有节点账本。

```sh
cargo test --locked --manifest-path rewrite/rust/Cargo.toml
cargo build --locked --manifest-path rewrite/rust/Cargo.toml --examples --bin xcli-node-service
XCLI_LEDGER_DRIVER="$PWD/rewrite/rust/target/debug/examples/ledger_driver" \
XCLI_PROTOCOL_DRIVER="$PWD/rewrite/rust/target/debug/examples/protocol_driver" \
  python3 -m unittest discover -s tests/rewrite -v
```

真实 Xray 适配器测试默认跳过。要在受控 Linux 环境运行，提供官方 Xray 的绝对路径；该测试新建临时配置、用户和环回监听，不应指向现有节点配置或管理端口：

```sh
XCLI_TEST_XRAY=/absolute/path/to/xray \
XCLI_XRAY_DRIVER="$PWD/rewrite/rust/target/debug/examples/xray_driver" \
  python3 -m unittest discover -s tests/rewrite -p test_xray_integration.py -v

XCLI_TEST_XRAY=/absolute/path/to/xray \
XCLI_NODE_SERVICE="$PWD/rewrite/rust/target/debug/xcli-node-service" \
  python3 -m unittest discover -s tests/rewrite -p test_node_service_integration.py -v
```

如需对照旧版 C++ 管理认证，还需 Python `cryptography` 和旧版面板二进制；测试自行生成临时数据库、密钥和凭据：

```sh
XCLI_LEGACY_PANEL=/absolute/path/to/xray-gateway-panel \
XCLI_AUTH_DRIVER="$PWD/rewrite/rust/target/debug/examples/auth_driver" \
  python3 -m unittest discover -s tests/rewrite -p test_panel_auth_compat.py -v
```

Web 工程需要 Node.js 24 或 26；Vue 的构建同时执行 TypeScript 类型检查。

```sh
cd rewrite/web
npm ci
npm run build
npm test
```

接入层默认监听 `127.0.0.1:18081`，将 API 和订阅请求转发到固定的 `127.0.0.1:18080`；端口可由 `XCLI_WEB_PORT` 和 `XCLI_CORE_PORT` 指定。运行 `npm start` 可检查预览；当前目录没有可供生产使用的 Rust 面板服务。请勿将测试服务接入生产 Nginx 或使用真实用户数据。

## 固定 SOCKS5 出口的 TCP Fast Open

管理端、导入服务和前端需一起更新。新导入的代理默认关闭 TFO。只有已启用、代理池与内核地址和端口一致、没有其他传输设置的固定 SOCKS5 出口才显示开关。手工配置的 streamSettings、链式代理和多路复用策略不由此开关管理。

先在隔离环境确认上游和网络路径支持 TFO。在「固定代理」选择该出口的「开启 TFO」，核对预览后确认。应用会走现有配置校验和服务切换流程，可能短暂中断其他连接。面板显示「TFO 已配置」仅代表配置已写入。开关本身不会探测上游，也不能证明握手成功使用了 TFO。

修改备注或凭据、停用后重新启用均保留选择。修改地址、端口或协议，或移入回收站时清除选择。若建连失败或尾延迟增加，在同一出口选择「关闭 TFO」并确认。回退管理端版本前也应先关闭。关闭操作会移除该开关写入的套接字配置和代理池标记。

[隔离对照结果和限制](../tests/rewrite/forwarding-mihomo-tfo-20261213.md)记录了支持与不支持 TFO 的两种测试路径。
另见[握手静默丢包试验](../tests/rewrite/forwarding-tfo-guard-20261214.md)。即使首次访问成功，缓存握手 Cookie 后的新连接也可能持续多等约一秒。对比同一出口开关前后多次新建连接的首字节 P95、P99 和超过一秒的比例，同时观察长连接。只测首次连接或既有心跳会漏掉这个问题。实验中的自动回退未集成到面板或生产内核。

### 核对固定出口可管理范围

在有权读取三份配置的主机上运行以下命令，参数依次是核心配置、面板设置和代理池。

```sh
python3 -B rewrite/deploy/fast_open.py core.json --managed-summary settings.json imported-proxies.json
```

该模式只读本地 JSON，按代理池 SOCKS 记录计数，不输出标识或地址，不连接供应商。
`inactive` 为禁用或已删除的记录，`ready_off` 为入口与出口匹配且未设置传输策略的记录，
`configured_on` 为代理池与内核的开关状态均匹配的记录。
`excluded` 包含重复、配置不一致、动态或手工传输策略等不适合自动切换的记录。
原 `--summary` 仅统计核心配置，无法识别代理池状态。此检查不会验证供应商能力、
服务运行时版本或三份文件在并发变更期间的一致性。实际应用以面板重新校验和预览为准。

### Offline HY2 sender planning

For a snapshot of an existing unified TLS Hysteria 2 listener, check both
files together with Python 3.11 or later. From the repository root:

```sh
python3 rewrite/deploy/plan_hy2_bbr.py snapshot/settings.json snapshot/core.json
python3 rewrite/deploy/plan_hy2_bbr.py snapshot/settings.json snapshot/core.json --output candidate
python3 rewrite/deploy/plan_hy2_bbr.py candidate/settings.json candidate/core.json --rollback --output restored
```

The default check writes nothing. Output requires a new directory in a
trusted private location. Both files contain secrets. Keep them out of Git.
Only the primary sender flags and QUIC congestion selection change. The
previous brutalUp field remains for reversal. BBR does not enforce that
fixed sending target. This changes all users of the listener together.
Do not use this procedure for a single-user trial on a shared port.

The check covers the listener shape only. Validate full candidate files
with the matching Xray and panel builds in isolation before considering
deployment. The panel must understand hysteria2_primary_bbr before switching
the two files together. The marker preserves historical outbound aliases
and disables editing the inactive Brutal rate. Never mix snapshots during
an import or a concurrent rate edit. Keep the original matched pair for
byte-exact rollback. Reverse conversion preserves JSON values and may
change formatting. Restore the pair before downgrading the panel. Verify
old and new subscriptions, fixed exits and restricted users on rollback.
No service updates or reloads are performed by the planner.
