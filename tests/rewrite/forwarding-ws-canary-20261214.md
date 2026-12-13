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

## 完整配置解析与本地 Nginx 回环补测

使用上述 Rust 驱动生成四份完整合成订阅。每份先原样执行 Mihomo
配置检查。回显时仅对临时副本固定自签证书指纹、添加回环目标直达指定
HTTPS 节点的优先规则、将自动探测的 fallback 组换为手动选择组。
保留其余节点、规则和 DNS 配置。原样检查验证解析，回显验证握手和转发。
本次没有验证原始分组选择、外部 DNS、移动端、真实出口或客户端热更新。

在断网 Linux ARM64 临时容器中使用 Python 3.13、OpenSSL、Nginx
1.22.1、原版 Xray 1b1647c ARM64 和经 Rosetta 执行的 Mihomo
1.19.33 AMD64。Nginx 只写状态码和请求、上游响应头的存在标记。
每次回显校验 16 字节及 64 KiB，检查 SOCKS 出口请求及 HTTP 101。
每组启动独立客户端和服务端，每轮重建 Nginx 和证书。三轮均通过。

组别 | 完整配置检查 | 连接成功 | 请求及上游响应均有协议头
---|---|---|---
原始 | 3/3 | 96/96 | 0
选中 | 3/3 | 96/96 | 96
未选中 | 3/3 | 96/96 | 0
清空名单 | 3/3 | 96/96 | 0

调试中曾将 SOCKS 返回的绑定地址误当成目标地址，已纠正。
仅将探测改为 lazy 时 8 次回显出现 9 次握手，故隔离自动探测。
首次手动组测试在回退组读到连接重置，原条件重跑一次通过。
正式三轮在监听可连接后等待 300 ms 才发业务请求，没有失败重试。
重置原因未定位，不能据此证明冷启动可靠性或公网延迟收益。

复现时在新目录放置 Mihomo 和 Xray 可执行文件，分别命名为
mihomo 和 xray，另放 Country.mmdb、geoip.dat、geosite.dat。
准备步骤在项目根目录执行。将该目录只读挂载到断网临时 Linux
环境的 /lab，确保其中 Nginx 可用、临时目录可写且测试端口空闲。

```sh
python3 -B tests/rewrite/check_ws_nginx.py "$lab" --prepare "$driver"
cp tests/rewrite/check_ws_canary.py tests/rewrite/check_ws_nginx.py "$lab/"
# 以下在断网测试环境执行
set -e
for i in 1 2 3
do
    python3 -B /lab/check_ws_nginx.py /lab
done
```

本次使用的二进制 SHA-256

- Xray 0263bd5bac2329ba421e59a04f989fedaf2937a66531626c7b7d7ada7120890c
- Mihomo 09c2cb429cf45fb56884ceb91a0e5b17cc8b2c866c07811bcf75dfb59fef7662

## 冷启动首请求对照与转发就绪检查

2026-12-14，沿用上节断网容器和合成订阅。诊断时不运行配置预检，
每次新建客户端目录和 Xray、Mihomo 进程。Nginx 每个系列共用。
每毫秒尝试连接混合端口，首次 TCP 建连成功后用该连接立即发送 SOCKS
握手、等待 30 ms 再发送，或先用该连接测试本机 DIRECT 回显。
最后一种只重试本机 127.0.0.2 随机 16 字节回显，成功后另开连接。
业务请求不重试。每轮按等待方式、关和开顺序执行，奇数轮反转顺序。
两个系列及部分回归在独立容器中共享宿主机。第一系列在加入回显分支
之前运行，第二系列同时重复原两组。未测真实网络、客户端热加载或移动端。

系列 | 首次连接后的处理 | 关闭成功 | 开启成功
---|---|---|---
30 轮 | 立即发送 | 0/30 | 0/30
30 轮 | 等待 30 ms | 30/30 | 30/30
12 轮 | 立即发送 | 0/12 | 0/12
12 轮 | 等待 30 ms | 12/12 | 12/12
12 轮 | 本地回显成功 | 12/12 | 12/12

84 次失败均已收到 SOCKS 成功回复，在读首个 16 字节回显时失败。
对应的 Nginx 访问记录和模拟出口 CONNECT 均为零。说明端口可连接和
SOCKS 成功回复都不足以证明启动期间转发可用。两种配置都能稳定复现，
没有证据把故障归因于 Early Data 或回退设置。没有定位内部代码行，
也不能确定此前单次重置的原因。30 ms 组未见失败。回显组从 TCP 建连
到发送业务握手的中位耗时两组均约 25.31 ms，最大 39.015 ms，包含
探测本身和新建连接的时间，不能用来推断最低安全等待时间。

日常回归改用本地回显确认，取消固定 300 ms 等待。三轮四组共 384
次转发、12 次原样配置检查均通过，只有选中组 96 次带协议头。
此改动仅适用于测试夹具，不改变普通订阅或用户客户端启动行为。
回退测试工具可使用 64ccaa4。运行方式沿用上节，额外复制
check_ws_startup.py 到 /lab。检查器验证样本完整性，输出成功数，
即使存在已分类的失败也可正常退出。small_ms 指本地 SOCKS 握手开始至
完整读回 16 字节，bind_ms 从客户端进程启动后首次轮询开始计算。

```sh
set -e
python3 -B /lab/check_ws_nginx.py /lab --cold-rounds 30 > cold.jsonl
python3 -B /lab/check_ws_startup.py cold.jsonl 30
python3 -B /lab/check_ws_nginx.py /lab --cold-rounds 12 --probe > probe.jsonl
python3 -B /lab/check_ws_startup.py probe.jsonl 12 --probe
```

## 按用户和固定出口同时选择

在 79b0e7a 后追加。使用上面的命令和相同版本的原版客户端、服务端，
Rust 三个 crate 共 46 项通过。回环握手检查扩展到八组，原四组结果
不变。新增精确匹配、更换用户、更换出口、清空组合四组，只有精确
匹配时收到 Early Data。各组 65552 字节回显均通过。Rust 另以同一份
配置的两个固定出口、一个动态出口和三个用户检查完整输出，覆盖普通及
受限用户。没有改变协议选择顺序。此次未重测生产服务或吞吐。

从 79b0e7a 导出 rewrite/rust 并用独立 Cargo target 目录重建旧版
clash_driver。复用同一个构建目录时 Cargo 曾复用同一二进制，已舍弃
该次对照。使用相同临时账号比较完整 YAML 和节点对象。旧版收到新键
仍保持关闭。新版精确匹配与旧版单出口按用户开启的输出相同，未选中
或清空与旧版关闭时相同。省略配置、全局开关、原用户名单行为不变。
这只验证渲染器回退，客户端仍需刷新。标签复用前须先移除旧名单项。
