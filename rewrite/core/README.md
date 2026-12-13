# XCLI Hysteria2 服务端候选内核

仅用于隔离评估。默认沿用上游发送策略。客户端、订阅、用户权限、出口和 DNS 配置均保持原样。包内不含服务配置、安装器、实验用出口预连接或 QUIC 接收窗口改动。

## 构建与复核

在本目录或解压目录运行，使用 Go 1.27.5、Python 3.10 以上和本机竞态检测所需的 C 编译器。先核对 go 和 gofmt 来自同一个工具链。输出路径必须尚不存在。

```sh
set -eu
export GOTOOLCHAIN=local GOWORK=off
module=github.com/xtls/xray-core@v1.260327.1-0.20261021115930-1b1647cd9ddf
src=$(go mod download -json "$module" | python3 -c 'import json,sys; print(json.load(sys.stdin)["Dir"])')
python3 -B build.py "$src"
python3 -B build.py "$src" ./xray-rebuilt
python3 -B package.py "$src" ./candidate.zip
```

构建器校验完整模块目录指纹，遇到模块缓存路径时复制到临时目录并再次核对指纹，在真实路径上应用 Go overlay。竞态测试会检查选择器和控制器测试是否实际执行。解压后可运行 `sha256sum -c SHA256SUMS` 和 `cmp xray xray-rebuilt`。本次 Linux amd64 测试件 SHA-256 为 `ddb4b747058210eb28d204a93622005a9eb59311fb8683283ba7bcf2840f3f35`。overlay 目录保留修改后的源码和测试，许可证见 LICENSE。

## 启用范围与回退

在隔离环境中，给单独的测试入口分配唯一的本地 UDP 端口。例如 `XCLI_HY2_PACING=bounded-port:19443` 只选择监听端口 19443。匹配使用 Xray 监听配置中的端口，外部端口映射、入口标签、用户和出口都不参与选择。不同地址共用同一端口时会一起命中。只有一个 HY2 入口时，这个选择会影响入口上的所有用户，无法按用户灰度。

**共享带宽时暂缓混合灰度。** 两个端口若共用同一条拥塞链路，原版发送策略可能抢占大部分下载带宽。按端口选择只能隔离策略，不能隔离带宽。验证时应先区分两端共用的实际瓶颈，检查每个用户在同时下载期间的有效吞吐、首字节尾延迟和最大停顿。只看两人合计吞吐可能掩盖单个用户长时间收不到数据的情况。实验用的在途数据下限调整未加入此内核。

端口必须是 1 到 65535 的十进制整数，不接受前导零、空格和列表。原有实验值 `XCLI_HY2_PACING=bounded` 仍会选择所有符合条件的入口。每个 force-brutal 监听器首次认证成功并设置发送策略后输出一次 info 日志，例如 `XCLI HY2 sender=bounded port=19443`。标记只包含策略和本地端口，不包含用户或来源地址。没有日志不能证明策略未启用。无需为此在生产环境开启详细日志。

只有 Hysteria 入站 force-brutal、开启丢包补偿且速率在支持范围内的连接使用新逻辑。其他值、未设置、协商模式、客户端发包均沿用原策略。每条连接分别估计交付速率，以 80 ms 和两倍最小 RTT 的较大值作为观测间隔。排队增长时降低速率，在途数据按最小 RTT 限制。恢复时可短暂使用积累的发送额度，瞬时目标最高为配置速率的 125%，不适合要求瞬时硬限速的场景。

隔离环境回退时移除变量后重新启动测试进程，或换回预留的上游二进制。已建立的连接不会动态切换。未验证公网效果、长期公平性或生产升级流程。


## 双入口回环验证

在 Linux amd64 隔离环境准备上面校验过的模块、Go、Python 和 OpenSSL。解压包中运行以下命令，使用同一源码构建未修改的原版客户端和回退内核。

```sh
set -eu
out="$PWD"
(cd "$src" && CGO_ENABLED=0 GOOS=linux GOARCH=amd64 GOAMD64=v1 go build -mod=readonly -trimpath -buildvcs=false -ldflags='-s -w' -o "$out/stock" ./main)
python3 -B check_hy2_scope.py ./stock ./xray
```

脚本只使用本地临时证书、随机测试账号和回环 SOCKS 回显服务，不连接实际供应商。同一服务进程中两个入口分别被选中，然后验证无效值、全局模式、关闭和回退原版。每组重新建立两轮客户端连接，校验四次 64 KiB 回显和每入口的日志计数。测试覆盖进程重建后的转发和策略选择，未验证在途连接无损迁移。

2026-12-13 在 macOS arm64、断网 Linux arm64 容器和使用 Rosetta 的断网 Linux amd64 测试中，每个平台 24 次回显全部通过。amd64 测试使用上述候选件。结果只验证功能，之前的 30 分钟性能数据来自旧版测试件，仍需针对本版本独立复测。
