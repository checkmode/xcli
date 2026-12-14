# 新技术栈开发目录

本目录与现有实现并行开发，不是可替换现网的完整版本。目标架构、迁移状态及香港上线条件见 [重构计划](../docs/rust-refactor.md)。

`rust/` 当前包含独立节点流量账本、授权响应校验、HTTPS 通道、状态机、Xray 控制适配器、实验性节点进程，以及旧版密码、TOTP、加密数据与登录会话的兼容代码；管理认证 HTTP 接入、安装、升级、迁移和生产验收尚未完成，不能替换现有服务。`web/` 包含 Node.js / TypeScript 接入层与 Vue / TypeScript 健康检查预览，不包含登录、用户或其他管理功能；不能作为生产面板部署。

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

### Optional WebSocket early data for fixed Clash exits

Keep this feature disabled until the entire TLS path has been reviewed.
Both the upgrade request and response can contain authentication data in
the protocol header. Do not log either value. Start with a single pair.
The Rust panel accepts the optional boolean `clash_fixed_ws_early_data`
in its settings. It defaults to false. When true, newly rendered Clash
profiles add `max-early-data: 2048` and
`early-data-header-name: Sec-WebSocket-Protocol` only to the WebSocket
leg of fixed VLESS exits. The Hysteria2 preference, destination, node
names and user permissions stay unchanged. No changes are needed to the
Shadowrocket or generic subscription.

For a single fixed exit per test user, omit both the global and user-list
keys. Use the internal user ID and the exact managed exit tag. Example
with synthetic values only

```json
{
  "clash_fixed_ws_early_data_pairs": [
    {"user_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","tag":"residential-41"}
  ]
}
```

Up to 1,000 distinct pairs are accepted. The renderer checks both fields
on each authorized fixed WebSocket. Missing and dynamic exits have no effect.
Selection follows the tag, so remove stale entries before reassigning tags.
Clear the array, reload settings and refresh the affected subscriptions to
roll back. Existing connections retain their original transport. Compare
the same fixed HTTPS exit before and after refreshing, with an unchanged
control user. Record which transport actually carried the request, since
normal fallback still prefers HY2. Never log handshake header values.
Keep the global, per-user and pair settings mutually exclusive.

For a limited rollout, omit the global key entirely and set
`clash_fixed_ws_early_data_users` to an array of internal panel user IDs
(up to 1,000 distinct 32-character lowercase hexadecimal strings). Do not
use usernames, node UUIDs or subscription tokens. An empty list enables
nobody. The panel rejects mixed global and scoped settings, even when the
global flag is false. An older renderer ignoring the list retains its
disabled default. This setting changes all managed fixed WS legs for
the selected users only. It grants no additional nodes. Validate before
applying, then reload the panel settings and refresh affected subscriptions.
Rollback requires removing the list or clearing it, reloading settings
and refreshing the same clients. Cached subscriptions can outlive rollback.
Validate the complete TLS termination path before enabling this setting.
The WebSocket upgrade header can carry the first protocol bytes, including
authentication data. Use only with trusted intermediaries that forward this
header unchanged and exclude it from logs. Clients or intermediaries without
support can fail to connect. To roll back, remove the key or set it to false,
reload panel settings and refresh the client subscription. The test runner
uses synthetic profiles, temporary credentials and loopback only.
Run the following from the repository root with trusted local binaries.

```sh
(cd rewrite/rust && cargo build --locked -p xcli-panel-clash --example clash_driver)
python3 tests/rewrite/check_ws_canary.py rewrite/rust/target/debug/examples/clash_driver "$XRAY" "$MIHOMO"
```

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
