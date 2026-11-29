# gh-hosts-rewrite

GitHub 访问加速用的 **AdGuard Home DNS rewrite 规则**，由 GitHub Actions 每 6 小时自动刷新。

## 规则只管静态资源，不管主站

这是本项目最重要的设计决定，先说清楚：

| 域名 | 是否写规则 | 原因 |
| --- | --- | --- |
| `github.com` / `api.github.com` / `codeload` / `gist` | **不写** | 走 ADH 上游的官方解析，多个 IP 兜底 |
| `raw` / `objects` / `media` / `camo` / `avatars` | 写 | Fastly 那 4 个 IP 长期稳定，实测快 60ms+ |
| `alive` / `central` / `live` / `education` 等长尾 | 写 | hellogithub 维护的值，影响面小 |

**为什么不给主站写死 IP**：hellogithub 给的是 Azure 入口（`20.247.166.64`、`20.205.243.166`），
这类 IP 时通时断——实测同一时段内 8 次连接全部超时，而同一 /24 段的另一个地址却 8/8 正常。
写死之后一旦某个 IP 挂了，整个 `github.com` 就白屏，因为它没有第二个 IP 可用。

官方解析会给 4 个 `140.82.x`，慢 200ms 但挂了还有别的，网页不会白。

## 接入 ADH

ADH 后台 → **过滤器** → **DNS 黑名单 / 自定义过滤规则** → **添加** → 粘贴下面任一地址
→ 更新间隔填 **6 小时**。

| 来源 | 地址 | 耗时 | 缓存 |
| --- | --- | --- | --- |
| gh-proxy（推荐） | [all-rewrite.txt](https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt) | ~0.6s | 实时 |
| jsDelivr gcore | [all-rewrite.txt](https://gcore.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt) | ~0.9s | 约 12h |
| jsDelivr cdn | [all-rewrite.txt](https://cdn.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt) | ~0.9s | 约 12h |
| GitHub 原始 | [all-rewrite.txt](https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt) | 国内常超时 | 实时 |

复制用（gh-proxy 版）：

```
https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt
```

> `raw.githubusercontent.com` 国内经常拉不动，所以推荐 gh-proxy。
> jsDelivr 两个节点有约 12 小时缓存，要立刻生效可以刷一次：
> [purge.jsdelivr.net](https://purge.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt)

> 需要 **ADH v0.107+** 才支持 `$dnsrewrite` 修饰符。

## 产物

浏览器直接打开就能看内容，不用装任何东西：

| 文件 | 用途 | 预览 |
| --- | --- | --- |
| `all-rewrite.txt` | **ADH 拉这个**，19 条规则 | [查看](https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt) |
| `all-hosts.txt` | 同样内容，`/etc/hosts` 格式 | [查看](https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-hosts.txt) |
| `rewrites.json` | ADH API `/control/rewrite/add` 批量导入 | [查看](https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/rewrites.json) |
| `rules/github.txt` | hellogithub 转出的长尾子域 | [查看](https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/rules/github.txt) |
| `rules/github-cdn.txt` | Fastly 那 5 个 CDN 域名 | [查看](https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/rules/github-cdn.txt) |

## 出了白屏怎么查

```bash
# 1. 看解析出什么
nslookup github.com 127.0.0.1

# 2. 测那个 IP 通不通（不通就是它挂了）
python3 -c "import socket;s=socket.socket();s.settimeout(5);s.connect(('1.2.3.4',443));print('通')"

# 3. 清 ADH 缓存：设置 → DNS 设置 → 清除缓存
```

如果 `github.com` 解析出来是 `20.247.166.64` 之类，那说明 ADH 还在用旧规则或者上游给了坏 IP，
清缓存通常能解决。

## 已知坑

- 规则更新后客户端可能还走旧缓存，必须清 ADH 的 DNS 缓存
- 手机开着**私有 DNS / DoT** 会绕过 ADH，规则完全不生效
- 手机走**代理或 VPN** 时，rewrite 会让域名钉死直连、不进代理，反而破坏分流
- `objects.githubusercontent.com` 是 Release 下载用的 Fastly 节点，写死后偶发超时

## 本地测速（可选）

`probe.py` 按运行机器自己的网络出口测速，选出该线路最快的 IP。

```bash
python3 probe.py           # 打印报告，写 probe-report.md
python3 probe.py --json    # 只输出建议的 pins 片段
```

**必须在手机上跑**。GitHub Actions 的 runner 在美国，测出来的排名对国内没参考意义。

2025-11 广东电信直连实测（3 次中位）：

| 域名 | 最快 | 延迟 | hellogithub 给的 | 延迟 |
| --- | --- | --- | --- | --- |
| github.com | 20.205.243.166 | 105 ms | 20.247.166.64 | 111 ms |
| api.github.com | 20.247.166.64 | 102 ms | 20.205.243.168 | 103 ms |
| raw.githubusercontent.com | **185.199.111.133** | **195 ms** | 185.199.109.133 | 257 ms |

结论：主站两者差不多（差 6ms），不值得为它承担写死的风险；Fastly 那组差 62ms，值得固化。

## 加源

`sources.json` 支持三种类型：

```json
"mylist": { "type": "hosts", "url": "https://...", "keep": ["example.com"] },
"mysite": { "type": "dns",   "max_ip": 2, "domains": ["example.com"] },
"mypin":  { "type": "pins",  "pins": { "example.com": "1.2.3.4" } }
```

`"enabled": false` 停用某个源，`"exclude"` 排除某些域名。

CDN 类域名（Steam、微软、B 站）的 A 记录随时间轮换，写死没有意义，不建议加。

## 历史遗留

- `cloud/index.py`：早期用它部署阿里云函数做深圳出口测速，因公网流量计费且收益有限，已弃用。
  里面的 IP 值已经固化进 `sources.json` 的 `github-cdn` 源。
- `probe.py` 仍在，需要手动测速时用。

## 本地跑生成脚本

```bash
RESOLVER=udp:127.0.0.1 python3 gen_rewrites.py   # 走本机 ADH 解析
RESOLVER=doh python3 gen_rewrites.py            # 走 DoH
```