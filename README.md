# gh-hosts-rewrite

**只做一件事**：把 [raw.hellogithub.com/hosts](https://raw.hellogithub.com/hosts)
的 GitHub IP 转成 **AdGuard Home 的 DNS rewrite 规则**，每 6 小时由 GitHub Actions 刷新。

## 为什么是 rewrite 不是黑名单

黑名单的语义是**拦截**。把 hosts 文件塞进黑名单只会让 `github.com` 变成 NXDOMAIN
—— 域名直接解析失败，比不加速还糟。

正确做法是 DNS 重写：把域名解析到指定 IP。

## 接入 ADH

过滤器 → 自定义过滤规则 → 添加 URL：

```
https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt
```

更新间隔填 6 小时。需要 **ADH v0.107+** 才支持 `$dnsrewrite` 修饰符。

验证：

```bash
nslookup github.com 127.0.0.1
```

## 国内加速链接

raw.githubusercontent.com 国内经常拉不动，实测可用的替代：

| 链接 | 耗时 |
| --- | --- |
| `https://gh-proxy.com/<raw 完整地址>` | ~0.6s |
| `https://gcore.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt` | ~0.9s |
| `https://cdn.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt` | ~0.9s |

推荐 gh-proxy 版（实时反代、无缓存）：

```
https://gh-proxy.com/https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/all-rewrite.txt
```

jsDelivr 有约 12 小时缓存，要立刻生效就手动刷：

```
https://purge.jsdelivr.net/gh/ttt789-ppo/gh-hosts-rewrite@main/all-rewrite.txt
```

## 产物

| 文件 | 用途 |
| --- | --- |
| `all-rewrite.txt` | 全部规则合并，ADH 拉这个 |
| `all-hosts.txt` | 同样内容，`/etc/hosts` 格式 |
| `rewrites.json` | ADH API `/control/rewrite/add` 批量导入 |
| `rules/github.txt` | hellogithub hosts 转出的 GitHub 全套 |
| `rules/github-cdn.txt` | raw / objects / avatars 等 Fastly CDN |

## 两个源的分工

- **github**（hosts 源）：拉 hellogithub 维护的国内优化 IP，覆盖 `github.com`、
  `api.github.com`、`codeload.github.com`、`gist.github.com` 等
- **github-cdn**（dns 源）：Fastly 的 `185.199.108-111.133` 这一组，
  hellogithub 的 hosts 里被过滤掉了，单独补上，覆盖 raw / objects / avatars

## 已知坑

- `objects.githubusercontent.com` 是 Release 下载的 Fastly 节点，写死后偶发超时，
  介意就把 `github-cdn` 关掉
- 规则生效后客户端可能还走旧的 DNS 缓存，清一次 ADH 缓存：设置 → DNS 设置 → 清除缓存
- 手机开着**私有 DNS / DoT** 会绕过 ADH，规则不生效
- 手机走**代理**时，rewrite 会让域名钉死直连、不进代理，可能反而破坏分流

## 加源（可选）

`sources.json` 支持三种类型：

```json
"mylist": { "type": "hosts", "url": "https://...", "keep": ["example.com"] },
"mysite": { "type": "dns", "max_ip": 2, "domains": ["example.com"] },
"mypin":  { "type": "pins", "pins": { "example.com": "1.2.3.4" } }
```

`"enabled": false` 停用某个源。

CDN 类域名（Steam、微软、B 站）的 A 记录本身随时间轮换，写死意义不大，不建议加。

## 本地跑

```bash
RESOLVER=udp:127.0.0.1 python3 gen_rewrites.py   # 走本机 ADH 解析
RESOLVER=doh python3 gen_rewrites.py            # 走 DoH
```
