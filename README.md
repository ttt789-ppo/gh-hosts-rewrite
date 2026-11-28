# gh-hosts-rewrite

多源 **AdGuard Home DNS rewrite** 规则，每 6 小时由 GitHub Actions 自动刷新。
全部规则都是 `||域名^$dnsrewrite=IP`，丢进 ADH 的过滤器即可，不用脚本。

## 规则文件

| 文件 | 内容 | 建议 |
| --- | --- | --- |
| `rules/github.txt` | hellogithub hosts 转出的 GitHub 全套 | 必开 |
| `rules/github-cdn.txt` | raw / objects / avatars 等 Fastly CDN | 必开 |
| `rules/steam.txt` | Steam 商店、社区、Akamai 下载 CDN | 可选 |
| `rules/microsoft.txt` | 微软账号、OneDrive | 可选 |
| `rules/cloudflare.txt` | Cloudflare 控制台与文档 | 可选 |
| `rules/bilibili.txt` | B 站（默认关，见下） | 不建议 |
| `all-rewrite.txt` | 上面全部合并 | 懒人用这个 |

## ADH 接入

过滤器 → 自定义过滤规则 → 添加 URL，一个源一个 URL，方便单独关：

```
https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/rules/github.txt
https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/rules/github-cdn.txt
```

更新间隔填 6 小时。需要 **ADH v0.107+** 才认 `$dnsrewrite`。

## 加新源

编辑 `sources.json`：

```json
"mysite": {
  "type": "dns",
  "max_ip": 2,
  "domains": ["example.com", "api.example.com"]
}
```

- `type: hosts` → 拉第三方 hosts 文件，配 `keep` / `drop` 过滤后缀
- `type: dns` → 直接解析域名清单，取前 `max_ip` 个 A 记录
- `"enabled": false` → 停用该源

push 后 Actions 自动生成 `rules/mysite.txt`。

## 本地跑

```bash
RESOLVER=udp:127.0.0.1 python3 gen_rewrites.py   # 走本机 ADH
RESOLVER=doh python3 gen_rewrites.py            # 走 DoH
```

## 什么时候不该写死 IP

DNS rewrite 只是把域名钉到一个固定 IP，**不解决线路问题**：

- **多线 CDN**（B 站、YouTube、淘宝）：写死单一 IP 后跨省调度失效，可能更慢。
  脚本里 `bilibili` 默认 `enabled: false` 就是这个原因。
- **Anycast 服务**（Cloudflare）：钉死 IP 会失去就近回源，只在优选 IP 场景有价值。
- **TLS 依赖 SNI 的站点**：IP 对了也不代表能通。

适合写死的是：解析被污染但真实 IP 稳定、且没有按地域调度的服务 —— GitHub 是典型。
