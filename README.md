# gh-hosts-rewrite

把 [raw.hellogithub.com/hosts](https://raw.hellogithub.com/hosts) 的 GitHub IP
自动转成 **AdGuard Home 的 DNS rewrite 规则**，每 6 小时由 GitHub Actions 刷新。

## 产物

| 文件 | 用途 |
| --- | --- |
| `github-rewrite.txt` | ADH 过滤器语法 `||domain^$dnsrewrite=ip` |
| `rewrites.json` | 走 ADH API 批量写入用 |
| `hosts` | 上游原始快照 |

## 用法 A：过滤器 URL（推荐，零脚本）

ADH 后台 → 过滤器 → DNS 黑名单 / 自定义过滤规则 → 添加：

```
https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/github-rewrite.txt
```

过滤器更新间隔设为 6 小时。需要 ADH v0.107+ 才支持 `$dnsrewrite`。

## 用法 B：API 推送（老版本 ADH）

```bash
ADH=http://127.0.0.1:3000
A="-u admin:你的密码"
J="https://raw.githubusercontent.com/ttt789-ppo/gh-hosts-rewrite/main/rewrites.json"

curl -s $A $ADH/control/rewrite/list | jq -c '.[]' |
while read -r o; do
  d=$(echo "$o" | jq -r .domain)
  ip=$(echo "$o" | jq -r .answer)
  curl -s $A -X POST -H 'Content-Type: application/json' \
    -d "{\"domain\":\"$d\",\"answer\":\"$ip\"}" \
    $ADH/control/rewrite/delete >/dev/null
done

curl -sL "$J" | jq -r '.[]|"\(.domain) \(.answer)"' |
while read -r d ip; do
  curl -s $A -X POST -H 'Content-Type: application/json' \
    -d "{\"domain\":\"$d\",\"answer\":\"$ip\"}" \
    $ADH/control/rewrite/add >/dev/null
done

curl -s $A -X POST $ADH/control/cache_clear
```

## 注意

- 黑名单语义是**拦截**，把 hosts 文件塞进黑名单只会让域名变成 NXDOMAIN。
  走 rewrite 才对。
- `raw.githubusercontent.com` / `objects.githubusercontent.com` 是 Fastly 多 IP，
  脚本默认跳过；要 Release 加速就改 `gen_rewrites.py` 里的 `DROP`。
- 手机里如果开了「私有 DNS(DoT)」会绕过 ADH，需要关掉。
