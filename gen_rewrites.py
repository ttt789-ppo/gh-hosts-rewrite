#!/usr/bin/env python3
"""拉取 raw.hellogithub.com/hosts -> 生成 AdGuard Home rewrite 规则

产物：
  github-rewrite.txt  ADH 过滤器语法（$dnsrewrite）
  rewrites.json       ADH API /control/rewrite/add 批量导入用
  hosts               原始快照留档
"""
import re
import json
import pathlib
import urllib.request

SRC = "https://raw.hellogithub.com/hosts"

# 只同步这些后缀
KEEP = (
    "github.com",
    "githubusercontent.com",
    "githubassets.com",
    "github.io",
    "ghcr.io",
    "github.dev",
    "githubapp.com",
)

# Fastly / Akamai 多 IP 域名，写死会时通时断，默认排除
# 需要 Release 下载加速时把 "objects" 从列表里删掉
DROP = ("avatars", "camo", "objects", "collector", "media", "user-images")


def fetch(url=SRC):
    req = urllib.request.Request(url, headers={"User-Agent": "adh-gh-rewrite/1.0"})
    with urllib.request.urlopen(req, timeout=30) as f:
        return f.read().decode("utf-8", "replace")


def parse(text):
    """hosts -> {domain: ip}，每域名只留第一个 IPv4"""
    m = {}
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        p = line.split()
        if len(p) < 2:
            continue
        ip, host = p[0], p[1].lower().rstrip(".")
        if not re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", ip):
            continue
        if any(d in host for d in DROP):
            continue
        if not any(host == k or host.endswith("." + k) for k in KEEP):
            continue
        m.setdefault(host, ip)
    return dict(sorted(m.items()))


def main():
    text = fetch()
    pathlib.Path("hosts").write_text(text)
    hosts = parse(text)
    if len(hosts) < 5:
        raise SystemExit("解析结果异常(%d 条)，拒绝覆盖旧文件" % len(hosts))

    txt = ["# generated from raw.hellogithub.com/hosts", "# ADH >= v0.107", ""]
    txt += ["||%s^$dnsrewrite=%s" % (h, ip) for h, ip in hosts.items()]
    pathlib.Path("github-rewrite.txt").write_text("\n".join(txt) + "\n")

    rw = [{"domain": h, "answer": ip} for h, ip in hosts.items()]
    pathlib.Path("rewrites.json").write_text(
        json.dumps(rw, indent=1, ensure_ascii=False) + "\n"
    )
    print("%d domains" % len(hosts))


if __name__ == "__main__":
    main()
