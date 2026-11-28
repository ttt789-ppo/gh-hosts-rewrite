# -*- coding: utf-8 -*-
"""阿里云函数计算：在华南1(深圳) 测速并写回 pins.json

部署要点：
  地域   华南1(深圳)   <- 关键，出口在广东
  运行环境  Python 3.10
  入口    index.handler
  超时    60 秒    内存 128MB
  定时触发  cron: 0 0 4 * * *   (每天 04:00)
  环境变量  GH_TOKEN = 有 repo 权限的 GitHub PAT
"""
import base64
import json
import os
import socket
import statistics
import time
import urllib.request

REPO = "ttt789-ppo/gh-hosts-rewrite"
FILE = "pins.json"
TOKEN = os.environ.get("GH_TOKEN", "")

# 要测的域名 + 必须包含的候选（DoH 不一定返回）
TARGETS = {
    # 只测 Fastly 这组：主站域名已从规则排除（Azure 入口时通时断），
    # 这里测的是图片/Release 下载用的 CDN，IP 固定 4 个，选中意义明确。
    "raw.githubusercontent.com": ["185.199.108.133", "185.199.109.133",
                                  "185.199.110.133", "185.199.111.133"],
    "objects.githubusercontent.com": ["185.199.108.133", "185.199.109.133",
                                      "185.199.110.133", "185.199.111.133"],
    "media.githubusercontent.com": ["185.199.108.133", "185.199.109.133",
                                    "185.199.110.133", "185.199.111.133"],
    "camo.githubusercontent.com": ["185.199.108.133", "185.199.109.133",
                                   "185.199.110.133", "185.199.111.133"],
    "avatars.githubusercontent.com": ["185.199.108.133", "185.199.109.133",
                                      "185.199.110.133", "185.199.111.133"],
}


def resolve(name):
    """函数计算环境 DNS 正常，直接解析"""
    try:
        return list(dict.fromkeys(socket.gethostbyname_ex(name)[2]))
    except Exception:
        return []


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
    if any(x is None for x in lat):
        return None          # 有一次失败就判为不稳定，宁可不用
    return statistics.median(lat)


def gh(path, method="GET", body=None):
    req = urllib.request.Request(
        "https://api.github.com" + path,
        method=method,
        headers={"Authorization": "Bearer " + TOKEN,
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "fc-probe",
                 "X-GitHub-Api-Version": "2022-11-28"})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=data, timeout=25) as f:
        return json.loads(f.read().decode() or "{}")


def handler(event, context):
    if not TOKEN:
        return {"ok": False, "error": "GH_TOKEN 未设置"}

    result, detail = {}, {}
    for domain, extra in TARGETS.items():
        cand = list(dict.fromkeys(resolve(domain) + extra))
        scores = [(ping(ip), ip) for ip in cand]
        scores.sort(key=lambda x: (x[0] is None, x[0] or 9e9))
        ok = [x for x in scores if x[0] is not None]
        if ok:
            # 只存前 2 名：第 3 名往往是 140.82.x 慢入口，混进去会被客户端轮询选中
            result[domain] = [ip for _ms, ip in ok[:2]]
            detail[domain] = [{"ip": ip, "ms": round(ms)} for ms, ip in ok[:4]]

    if not result:
        return {"ok": False, "error": "全部不可达"}

    payload = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    try:
        cur = gh("/repos/%s/contents/%s" % (REPO, FILE))
        sha = cur.get("sha")
    except Exception:
        sha = None

    body = {"message": "chore: fc probe %s" % time.strftime("%Y-%m-%d %H:%M"),
            "content": base64.b64encode(payload.encode()).decode()}
    if sha:
        body["sha"] = sha
    try:
        gh("/repos/%s/contents/%s" % (REPO, FILE), "PUT", body)
    except Exception as e:
        return {"ok": False, "error": "写入失败: %s" % e, "pins": result}

    return {"ok": True, "pins": result, "detail": detail}