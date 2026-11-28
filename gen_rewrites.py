#!/usr/bin/env python3
"""多源 -> AdGuard Home dnsrewrite 规则

sources.json 每个条目生成 rules/<name>.txt
  type=hosts : 拉第三方 hosts 文件，按 keep/drop 过滤
  type=dns   : 解析域名清单，取前 max_ip 个 A 记录

解析后端用环境变量 RESOLVER 控制：
  RESOLVER=doh            默认，走 DoH（GitHub Actions 用）
  RESOLVER=udp:127.0.0.1  走本机 ADH 的 53（手机上跑用）
"""
import json
import os
import pathlib
import random
import re
import socket
import struct
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
RULES = ROOT / "rules"
DOH = ("https://dns.google/resolve", "https://cloudflare-dns.com/dns-query")
UA = {"User-Agent": "adh-gh-rewrite/2.0", "Accept": "application/json"}
RESOLVER = os.environ.get("RESOLVER", "doh")


def _skip(d, o):
    while True:
        n = d[o]
        if n == 0:
            return o + 1
        if n & 0xC0 == 0xC0:
            return o + 2
        o += n + 1


def udp_query(name, server, port=53, timeout=4):
    qid = random.randint(1, 65535)
    q = b"".join(bytes([len(p)]) + p.encode()
                 for p in name.split(".")) + bytes([0])
    pkt = struct.pack(">HHHHHH", qid, 0x0100, 1, 0, 0, 0) + q + struct.pack(">HH", 1, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(pkt, (server, port))
        d, _ = s.recvfrom(2048)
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
        t, _c, _ttl, rdl = struct.unpack(">HHIH", d[o:o + 10])
        o += 10
        if t == 1 and rdl == 4:
            ips.append(socket.inet_ntoa(d[o:o + 4]))
        o += rdl
    return ips


def doh_query(name, timeout=10):
    for base in DOH:
        try:
            req = urllib.request.Request(
                "%s?name=%s&type=A" % (base, name), headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as f:
                d = json.loads(f.read().decode("utf-8", "replace"))
            return [a["data"] for a in d.get("Answer", []) if a.get("type") == 1]
        except Exception:
            continue
    return []


ECS_BASE = "https://dns.alidns.com/resolve"
ECS_NETS = ("113.108.0.0/16", "120.86.0.0/16", "120.196.0.0/16")


def doh_ecs(name, ecs, timeout=8):
    """带 EDNS Client Subnet 的 DoH 查询，模拟指定地区出口"""
    try:
        req = urllib.request.Request(
            "%s?name=%s&type=A&edns_client_subnet=%s" % (ECS_BASE, name, ecs),
            headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as f:
            d = json.loads(f.read().decode("utf-8", "replace"))
        return [a["data"] for a in d.get("Answer", []) if a.get("type") == 1]
    except Exception:
        return []


def tcp_ok(ip, port=443, timeout=2.0):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect((ip, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def ecs_pick(name):
    """按广东电信/联通/移动的 ECS 解析，返回第一个 443 可达的 IP"""
    cand = []
    for net in ECS_NETS:
        for ip in doh_ecs(name, net):
            if ip not in cand:
                cand.append(ip)
    for ip in cand:
        if tcp_ok(ip):
            return ip
    return cand[0] if cand else None


def resolve(name, max_ip):
    if RESOLVER.startswith("udp:"):
        srv = RESOLVER.split(":", 1)[1]
        try:
            ips = udp_query(name, srv)
        except Exception:
            ips = []
    else:
        ips = doh_query(name)
    out = []
    for ip in ips:
        if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", ip) and ip not in out:
            out.append(ip)
    return out[:max_ip]


def get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as f:
        return f.read().decode("utf-8", "replace")


def from_hosts(src):
    text = get(src["url"])
    keep = tuple(src.get("keep", ()))
    exclude = set(src.get("exclude", ()))
    drop = tuple(src.get("drop", ()))
    out, seen = [], set()
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        p = line.split()
        if len(p) < 2:
            continue
        ip, host = p[0], p[1].lower().rstrip(".")
        if not re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", ip):
            continue
        if any(x in host for x in drop):
            continue
        if keep and not any(host == k or host.endswith("." + k) for k in keep):
            continue
        if host in exclude:
            continue
        if host in seen:
            continue
        seen.add(host)
        out.append((host, ip))
    return out


def from_dns(src):
    out = []
    for d in src["domains"]:
        ips = resolve(d, int(src.get("max_ip", 2)))
        if not ips:
            print("  ! %s 解析失败" % d)
            continue
        for ip in ips:
            out.append((d, ip))
    return out


def load_local_pins():
    """pins.json 由国内执行环境（阿里云函数等）写入，优先级最高"""
    p = ROOT / "pins.json"
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def from_pins(src):
    out = []
    for d, ips in src["pins"].items():
        if isinstance(ips, str):
            ips = [ips]
        for ip in ips:
            out.append((d, ip))
    return out


def main():
    RULES.mkdir(exist_ok=True)
    cfg = json.loads((ROOT / "sources.json").read_text())
    total, merged, hosts_lines = 0, [], []
    seen = set()
    for name, src in cfg.items():
        if name.startswith("_"):
            continue
        if not src.get("enabled", True):
            old = RULES / ("%s.txt" % name)
            if old.exists():
                old.unlink()
                print("%-12s 已停用，删除旧规则" % name)
            continue
        try:
            if src["type"] == "hosts":
                pairs = from_hosts(src)
                ecs_domains = cfg.get("_ecs", {}).get("domains", [])
                if ecs_domains:
                    fixed = {}
                    for d in ecs_domains:
                        ip = ecs_pick(d)
                        if ip:
                            fixed[d] = ip
                            print("  ECS %-24s -> %s" % (d, ip))
                    if fixed:
                        pairs = [(d, fixed.get(d, ip)) for d, ip in pairs]
                local = load_local_pins()
                if local:
                    expanded = []
                    for d, ip in pairs:
                        v = local.get(d)
                        if isinstance(v, str):
                            expanded.append((d, v))
                        elif isinstance(v, (list, tuple)) and v:
                            for x in v:
                                if isinstance(x, str):
                                    expanded.append((d, x))
                        else:
                            expanded.append((d, ip))
                    pairs = expanded
            elif src["type"] == "pins":
                pairs = from_pins(src)
            else:
                pairs = from_dns(src)
        except Exception as e:
            print("!! %s 失败: %s" % (name, e))
            continue
        if not pairs:
            print("!! %s 结果为空，跳过" % name)
            continue
        pairs = [(str(h), str(ip)) for h, ip in pairs if isinstance(h, str) and isinstance(ip, str)]
        if not pairs:
            print("!! %s 清洗后为空，跳过" % name)
            continue
        body = ["||%s^$dnsrewrite=%s" % (h, ip) for h, ip in pairs]
        (RULES / ("%s.txt" % name)).write_text(
            "# source: %s\n# AdGuard Home >= v0.107\n\n%s\n"
            % (name, "\n".join(body)))
        merged.append("# ------ %s (%d) ------" % (name, len(body)))
        for line, pair in zip(body, pairs):
            key = pair
            if key in seen:
                continue
            seen.add(key)
            merged.append(line)
            hosts_lines.append("%s %s" % (pair[1], pair[0]))
        total += len(pairs)
        print("%-12s %3d 条" % (name, len(pairs)))

    (ROOT / "all-rewrite.txt").write_text(
        "# 全部启用源合并 | AdGuard Home >= v0.107\n"
        "# 同名域多 IP 是正常的多 A 记录\n"
        + "\n".join(merged) + "\n")
    (ROOT / "all-hosts.txt").write_text(
        "# 全部启用源合并 | /etc/hosts 格式\n"
        + "\n".join(hosts_lines) + "\n")

    pure = [l for l in merged if l.startswith("||")]
    rw = [{"domain": l.split("^")[0][2:], "answer": l.split("=")[-1]}
          for l in pure]
    (ROOT / "rewrites.json").write_text(
        json.dumps(rw, indent=1, ensure_ascii=False) + "\n")
    print("合计 %d 条（去重后 %d 条）" % (total, len(pure)))


if __name__ == "__main__":
    main()