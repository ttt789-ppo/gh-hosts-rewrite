# gh-hosts-rewrite

多源 **AdGuard Home DNS rewrite** 规则，每 6 小时由 GitHub Actions 自动刷新。
所有规则都是 `||域名^$dnsrewrite=IP`，丢进 ADH 的过滤器即可。

## 国内加速链接

raw.githubusercontent.com 在国内经常拉不动。实测（本机直连，2025-11）可用的替代：

| 链接 | 耗时 | 缓存 |
| --- | --- | --- |
| `https://gh-proxy.com/<raw 完整地址>` | ~0.7s | 实时 |
| `https://cdn.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt` | ~1.4s | **约 12 小时** |
| `https://gcore.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt` | ~1.3s | 约 12 小时 |
| `https://fastly.jsdelivr.net/gh/...` | ~3.4s | 约 12 小时 |

不可用：`ghproxy.net`（HTTP 错误）、`ghfast.top`（超时）、`ghproxy.cc`（连接失败）。

推荐 gh-proxy 版，实时反代、不缓存：

```
https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt
```

用 jsDelivr 的话注意缓存：Actions 更新后旧内容还会挂一阵，
需要立刻生效就手动刷：

```
https://purge.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt
```

## 只想加一个文件

```
https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt
```

这是全部启用源合并后的结果（59 条），带 `# ------ 源名 ------ ` 分节注释，
想单独关掉某个源就改用 `rules/<源>.txt` 分别添加。

## 规则文件

| 文件 | 内容 |
| --- | --- |
| `all-rewrite.txt` | 全部启用源合并（ADH 过滤器语法） |
| `all-hosts.txt` | 同样的内容，/etc/hosts 格式 |
| `rules/github.txt` | hellogithub hosts 转出的 GitHub 全套 |
| `rules/github-cdn.txt` | raw / objects / avatars 等 Fastly CDN |
| `rules/steam.txt` | Steam 商店、社区、Akamai 下载 CDN |
| `rules/microsoft.txt` | 微软账号、OneDrive |
| `rules/cloudflare.txt` | Cloudflare 控制台与文档 |
| `rules/docker.txt` | Docker Hub registry |
| `rules/google-fonts.txt` | Google Fonts / gstatic / dl.google.com |
| `rules/google-fcm.txt` | FCM 的 mtalk 节点（5228） |

默认关闭：`epic`、`telegram`、`bilibili`。

## 三种源类型

```json
"github":   { "type": "hosts", "url": "...", "keep": ["github.com"], "drop": ["avatars"] },
"mysite":   { "type": "dns",   "max_ip": 2, "domains": ["example.com"] },
"google-fonts": { "type": "pins", "pins": { "fonts.googleapis.com": "58.254.149.161" } }
```

- **hosts**：拉第三方 hosts 文件，按后缀过滤
- **dns**：直接解析域名，取前 `max_ip` 个 A 记录。**在 GitHub Actions 上跑**，
  解析结果是美国视角的 IP
- **pins**：手工写死实测可通的 IP。Google 这类国内可达 IP 必须用这个，
  否则 Actions 解析出的是境外 IP，写进去反而不通

`"enabled": false` 停用某个源。

## Google 源说明

实测（2025-11，本机直连）：

| 域名 | 端口 | 结果 |
| --- | --- | --- |
| fonts.googleapis.com | 443 | 通 58.254.149.161 |
| fonts.gstatic.com | 443 | 通 58.254.149.226 |
| www.gstatic.com | 443 | 通 |
| dl.google.com | 443 | 通 |
| mtalk.google.com | 5228 | 通 74.125.142.188 |
| alt1~3-mtalk.google.com | 5228 | 通 |
| fcm.googleapis.com | 443 | **不通** |
| firebaseinstallations.googleapis.com | 443 | **不通** |
| ajax.googleapis.com | 443 | **不通** |

所以只写死了前两组。`fcm.googleapis.com` 这类不通的如果也写死，只会让
原本靠代理能用的连接变差。

**走代理的话要小心**：rewrite 会把域名钉到固定 IP，客户端直连而不再进代理，
可能导致代理的域名分流失效。要么保持 ADH 直连，要么不启用这些源。

## 本地跑

```bash
RESOLVER=udp:127.0.0.1 python3 gen_rewrites.py   # 走本机 ADH 解析
RESOLVER=doh python3 gen_rewrites.py            # 走 DoH
```

## 什么时候不该写死 IP

DNS rewrite 只把域名钉到固定 IP，**不解决线路问题**：

- 多线 CDN（B 站、YouTube、淘宝）：钉死后跨省调度失效，可能更慢
- Anycast 服务（Cloudflare）：钉死后失去就近回源
- IP 层被封的境外服务：钉到境外 IP 一样不通

适合写死的：解析被污染但真实 IP 稳定、且不做地理调度的服务。