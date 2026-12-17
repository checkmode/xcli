# dmit-la 的 main 专用 Reality 复用入口

当前版本只扩展已部署的 main 预览订阅。适用于 Clash Verge 内置 Mihomo。刷新 Clash 订阅后，手动在 PROXY 或独立分组中选择 `dmit-la-reality-mux`。保留原有默认项、自动选择、故障转移顺序和小火箭配置。可随时手动选回原节点。

## 行为

- TCP 21443 运行独立核心，复用原有 Reality 目标、服务器密钥和直连出口策略，复制全局 IP 阻断规则。单独生成客户端 UUID、short ID。入口仅一个用户。它依赖 /opt/xcli-main-preview/account 固定的用户 ID 与数据库里唯一启用的 main 同时匹配。删除、停用、到期限制、配额限制、仅外部代理限制会使入口停止。监督器约每秒检查状态，异常 8 秒后重试。用户 UUID 或订阅令牌发生变化后重新生成凭据。
- VLESS Reality 使用 gRPC，移除 Vision flow。Mihomo 的 [gRPC 传输参数](https://wiki.metacubex.one/en/config/proxies/transport/) 限制一条底层连接，ping-interval 为 20 秒。隐藏的单成员测速组关闭 lazy，每 120 秒向 https://www.gstatic.com/generate_204 发一次预热请求。加载配置后即使尚未选中该节点也会预热，产生少量后台流量。掉线期间仍可能冷启动。
- Nginx 仅修改既有 routes.inc 中 main 的精确 clash.yaml 匹配。新订阅服务只监听回环 18890，通过仅 xgateway 可读写的 Unix 套接字读取原 18889 预览服务。原订阅可用而新服务连接失败、超时、返回 502/503/504 时，Nginx 退回原预览。该机制只保护订阅刷新，已下载的配置需手动选回原节点或更新订阅。不会在代理连接中自动换 IP。
- 单元内存上限 192 MiB，CPU 配额为单核的 60%。与原预览一样，独立入口未接入面板的流量统计和当前连接列表。仅用于固定且无配额的账户。监控和回退都独立于原预览服务。不要输出带有订阅路径的 nginx -T、配置文件或身份文件。

## 安装和验收

依赖现有 main 预览以及其 /etc/xcli-main-preview/routes.inc、受信的 xray-streams、systemd-socket-proxyd、Python 3 与 PyYAML。首装将本目录的 py 文件安装到 /opt/xcli-reality-mux，由 root 管理。将原预览 xray-streams 独立复制为该目录的 xray，权限 0755。监督器要求其 SHA256 与 mux.py 内的固定摘要一致。将三个 unit 放到 /etc/systemd/system，执行 systemctl daemon-reload。无须调整防火墙或重启原预览。令牌轮换或主网关更新可能改变精确匹配路径，需要重新核对预览路由。

```sh
cd /opt/xcli-reality-mux
python3 -B -m unittest test_mux
python3 -B control.py stage
python3 -B verify.py stage
```

从 Mac 使用独立 Mihomo 复测，按实际物理接口传入 --iface。SSH 别名为 dmit-la，所有凭据只在子进程和临时目录中使用。

```sh
python3 -B mac_check.py --iface en16 --idle
python3 -B mac_check.py --iface en16 --rounds 6 --bulk 8388608
```

使用原预览 dmit-la-reality-pro 对照。通过 ChatGPT 公开端点检查出口 IPv4 和 HTTPS 首包。两组同时下载相同长度的 Cloudflare 测试文件，包含建连时间。每轮保留率为相同字节数下原节点耗时除以候选耗时。短下载结果不能外推为长时间峰值吞吐。

## 发布和回退

在服务器 /opt/xcli-reality-mux 中执行。发布前用 stage 验证。发布后在 Mac 上为 mac_check.py 增加 --public，验证新订阅的实际可用性。

```sh
python3 -B control.py on
python3 -B verify.py on
systemctl is-active xcli-reality-mux xcli-main-preview xray-gateway-core
```

快速回退会恢复原订阅路由并停止独立入口，使用新节点的连接会断开。重启后同一身份沿用原凭据。

```sh
cd /opt/xcli-reality-mux
python3 -B control.py off
python3 -B verify.py off
```

如路由文件已被其他维护操作修改，控制器会拒绝不完整的标记。此时可以先停止 xcli-reality-mux.service 让 Nginx 回到原预览，再检查精确匹配及具名回退位置。不要用旧备份覆盖其他服务的配置。完整撤销旧预览前先执行上述 off。
