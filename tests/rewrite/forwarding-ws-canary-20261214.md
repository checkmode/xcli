# 固定出口 WebSocket Early Data 按用户验证

2026-12-14。项目基线 7504db7。现有全局布尔开关保持原语义。
新增[按用户的独立设置](../../rewrite/client/README.md#optional-xray-websocket-early-data)，
默认关闭。服务端严格模式在加载设置时校验，直接调用渲染器也做相同检查。
只有已获授权的固定出口 WebSocket 节点增加两个握手字段。更改订阅后
需要客户端主动刷新。已建立的连接不切换。

## 只读核对

dmit-la 上 Xray 26.10.21 1b1647c 的配置有 13 个 WebSocket 入口。
12 个固定出口路径与 Nginx 配置中的对应 location、HTTP/1.1、Upgrade
及 Xray 回环端口逐一吻合。未发现显式修改握手协议头、关闭请求头透传、
自定义日志格式或 debug 错误日志。配置中 access_log 关闭。
未发现上述两个面板设置。检查只读取磁盘配置和运行版本，
未验证内存中加载的配置、其他中间层、运行中握手或错误日志脱敏。
未向线上端点发送请求。当前 Xray 对有效的 Early Data 会在升级响应中
回送该头，因此请求和响应两个方向都要避免记录其值。

## 可复跑验证

本机使用 Rust 1.94、Python 3.13、OpenSSL、Mihomo v1.19.33
和基于相同上游版本编译的原版 Xray。设置 XRAY 和 MIHOMO 指向本机
对应的可执行文件。以下命令在项目根目录执行，使用默认 Cargo 输出目录。

```sh
set -eu
(cd rewrite/rust && cargo test --locked -p xcli-panel-clash -p xcli-panel-shadowrocket -p xcli-panel-subscription && cargo build --locked -p xcli-panel-clash --example clash_driver)
python3 -B tests/rewrite/check_ws_canary.py rewrite/rust/target/debug/examples/clash_driver "$XRAY" "$MIHOMO"
```

测试从 Rust 输出提取固定节点对象，单独加入临时证书指纹和本地路由，
使用独立目录启动 Mihomo，经过 TLS 回环转发器、原版 Xray 和模拟 SOCKS5
回显出口。全程不读真实订阅。只记录请求头是否出现，不记录内容。
对照、选中、未选中、清空名单四组分别看到否、是、否、否。
每组 16 字节和 64 KiB 回显均逐字节通过。使用相同合成 UUID
以隔离面板内部 ID 的选择效果，未选中和回退的完整 YAML 与原始输出
逐字节相同。Rust 测试还比较了限制用户与普通用户的完整配置。
未测试整份 YAML 导入、真实供应商、生产 Nginx 或移动客户端。
首次联调时临时证书未受信，改为仅在临时客户端固定证书指纹。
原版直连出站拒绝回环目标，最终使用与固定代理同类的 SOCKS5 模拟出口。

macOS 三个客户端相关 crate 共 44 项通过。面板服务原有 disk_probe
权限位在 macOS 上存在 u32 与 u16 类型差异，未修改无关文件。
交叉编译至 aarch64-unknown-linux-musl 后在断网容器运行服务主程序的
8 项单元测试，全部通过。

## 生产决策

本次验证功能及范围。[此前的延迟测试](forwarding-results-20261212.md)
仅显示新建连接有收益，复用后没有显著改善，一组弱网 P99 恶化。
灰度前应核对完整 TLS 路径及日志，保留不变的对照用户，单独统计
固定 HTTPS 节点的新建连接、失败率和 P95/P99。出现连接失败、尾延迟
持续增加或握手头记录风险时，按客户端说明回退并验证订阅已刷新。
HY2、住宅出口 TFO 和 DNS 均不应与本次灰度同时改动。
