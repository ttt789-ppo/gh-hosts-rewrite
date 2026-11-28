#!/usr/bin/env python3
"""GitHub 入口 IP 测速（按运行机器所在的网络出口测）

用法：
  python3 probe.py           # 打印报告，写 probe-report.md
  python3 probe.py --json    # 只输出建议的 pins 片段

候选来源：
  1. 本地 DNS（127.0.0.1:53，即手机上的 ADH）—— 优先
  2. DoH（阿里 / DNSPod / Google）—— 拿不到本地时才用
  3. 内置已知入口 IP（Azure 边缘等，DoH 不一定返回）
  4. 当前 hellogithub hosts 里的值（对照）

测速：TCP 443 连接 3 次取中位数，不用 ICMP。

在手机上跑 = 你的运营商出口视角；在 GitHub Actions 跑 = 美国视角。
后者选出的 IP 对国内没有参考价值。
"""
import json
import pathlib
import random
import socket
import statistics
import struct
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
LOCAL_DNS = "127.0.0.1"
DOH = (
    "https://dns.alidns.com/resolve",
    "https://doh.pub/dns-query",
    "https://dns.google/resolve",
)

KNOWN = {
    "github.com": ["20.247.166.64", "20.205.243.166",
                   "140.82.112.3", "140.82.113.3", "140.82.114.3"],
    "api.github.com": ["20.205.243.168", "20.247.166.64",
                       "140.82.112.6", "140.82.113.6"],
    "codeload.github.com": ["20.247.166.65", "140.82.112.10", "140.82.113.10"],
    "gist.github.com": ["57.155.223.240", "20.247.166.64", "140.82.112.3"],
    "raw.githubusercontent.com": ["185.199.108.133", "185.199.109.133",
                                  "185.199.110.133", "185.199.111.133"],
}


def _skip(d, o):
    while True:
        n = d[o]
        if n == 0:
            return o + 1
        if n & 0xC0 == 0xC0:
            return o + 2
        o += n + 1


def udp_query(name, server=LOCAL_DNS, timeout=3):
    qid = random.randint(1, 65535)
    q = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + bytes([0])
    pkt = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0) + q + struct.pack(">HH", 1, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(pkt, (server, 53))
        d, _ = s.recvfrom(2048)
    except Exception:
        return []
    finally:
        s.close()
    if len(d) < 12 or (d[3] & 0x0F) != 0:
        return []
    qd, an = struct.unpack(">HH", d[4:8])
    o = 12
    for _ in range(qd):
        o = _skip(d, o) + 4
    ips = []
    for _ in range(an):
        o = _skip(d, o)
        if o + 10 > len(d):
            break
        t, _c, _t, rdl = struct.unpack(">HHIH", d[o:o + 10])
        o += 10
        if t == 1 and rdl == 4:
            ips.append(socket.inet_ntoa(d[o:o + 4]))
        o += rdl
    return ips


def doh_query(name, timeout=4):
    for base in DOH:
        try:
            req = urllib.request.Request(
                "%s?name=%s&type=A" % (base, name),
                headers={"Accept": "application/dns-json", "User-Agent": "probe/1"})
            with urllib.request.urlopen(req, timeout=timeout) as f:
                d = json.loads(f.read().decode("utf-8", "replace"))
            ips = [a["data"] for a in d.get("Answer", []) if a.get("type") == 1]
            if ips:
                return ips
        except Exception:
            continue
    return []


def resolve(name):
    ips = udp_query(name)
    src = "local"
    if not ips:
        ips = doh_query(name)
        src = "doh"
    return ips, src


def ping(ip, port=443, n=3, timeout=2.0):
    lat = []
    for _ in range(n):
        s = socket.socket()
        s.settimeout(timeout)
        st = time.time()
        try:
            s.connect((ip, port))
            lat.append((time.time() - st) * 1000)
        except Exception:
            lat.append(None)
        finally:
            s.close()
    ok = [x for x in lat if x is not None]
    return statistics.median(ok) if ok else None


def hosts_values():
    try:
        cfg = json.loads((ROOT / "sources.json").read_text())
        url = cfg["github"]["url"]
        req = urllib.request.Request(url, headers={"User-Agent": "probe/1"})
        with urllib.request.urlopen(req, timeout=20) as f:
            text = f.read().decode("utf-8", "replace")
    except Exception:
        return {}
    out = {}
    for line in text.splitlines():
        p = line.split("#")[0].split()
        if len(p) >= 2 and p[0].count(".") == 3:
            out.setdefault(p[1], p[0])
    return out


def main():
    ref = hosts_values()
    report = ["# GitHub 入口测速报告", "",
              "| 域名 | IP | 中位延迟 | 标记 |",
              "| --- | --- | --- | --- |"]
    pins = {}
    for domain, known in KNOWN.items():
        res, src = resolve(domain)
        cand = list(dict.fromkeys(res + known))
        if ref.get(domain):
            cand.append(ref[domain])
        cand = [c for c in dict.fromkeys(cand) if c.count(".") == 3]
        scored = [(ping(ip), ip) for ip in cand]
        scored.sort(key=lambda x: (x[0] is None, x[0] or 9e9))
        ok = [(ms, ip) for ms, ip in scored if ms is not None]
        best = ok[0][1] if ok else None
        if best:
            pins[domain] = best
        for ms, ip in scored[:5]:
            marks = []
            if ip == best:
                marks.append("**最快**")
            if ip == ref.get(domain):
                marks.append("hellogithub")
            report.append("| %s | %s | %s | %s |" % (
                domain, ip, "-" if ms is None else "%.0f ms" % ms,
                " ".join(marks)))

    if "--json" in sys.argv:
        print(json.dumps(pins, indent=2))
        return

    text = "\n".join(report) + "\n"
    print(text)
    (ROOT / "probe-report.md").write_text(text)
    print("建议 pins：")
    print(json.dumps(pins, indent=2))


if __name__ == "__main__":
    main()
