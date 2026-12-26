"""P5 提速评测：提交一单到本地/线上后端，打印排队、总耗时与各节点耗时。

依赖后端已带 timings 字段（P5 加的观测量）。会真实消耗 LLM / 博查 / 腾讯额度，
手动运行，不放进 pytest。

用法：
    python scripts/eval_latency.py --base http://127.0.0.1:8000 \
        --message "12月30日去杭州玩两天，预算3000，一个人" --label baseline
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


def call(base: str, method: str, path: str, body=None, timeout: int = 30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"User-Agent": UA, "Content-Type": "application/json",
                                          "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:200]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--message", default="12月30日去杭州玩两天，预算3000，一个人")
    ap.add_argument("--label", default="run")
    ap.add_argument("--thread-id", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--timeout", type=float, default=290.0)
    args = ap.parse_args()
    base = args.base.rstrip("/")
    tid = args.thread_id or f"eval-{args.label}-{uuid.uuid4().hex[:8]}"
    cid = f"eval-{uuid.uuid4().hex[:10]}"

    t0 = time.time()
    st, r = call(base, "POST", f"/api/threads/{tid}/messages",
                 {"message": args.message, "client_msg_id": cid})
    print(f"[{args.label}] submit {st} {str(r)[:100]}", flush=True)
    if st != 202:
        return
    jid = r["job_id"]
    view = None
    while time.time() - t0 < args.timeout:
        st, v = call(base, "GET", f"/api/jobs/{jid}")
        if st != 200:
            print("poll err", st, str(v)[:120]); return
        if v.get("status") not in ("pending", "running"):
            view = v
            break
        time.sleep(1.5)
    if view is None:
        print("TIMEOUT waiting result"); return

    wall = round(time.time() - t0, 1)
    created, started, finished = view["created_at"], view.get("started_at"), view.get("finished_at")
    queue_s = round(started - created, 1) if started else None
    run_s = round(finished - started, 1) if started and finished else None
    timings = view.get("timings") or {}
    total_stage = round(sum(timings.values()), 1)
    res = view.get("result") or {}
    print(f"[{args.label}] status={view['status']} stage={view.get('stage')} "
          f"wall={wall}s queue={queue_s}s run={run_s}s stage_sum={total_stage}s", flush=True)
    for name, sec in sorted(timings.items(), key=lambda kv: -kv[1]):
        print(f"  {name:14} {sec:6.1f}s")
    print("  reply:", (res.get("reply") or "")[:80])
    print("  job:", view["job_id"], "thread:", tid)
    if args.out:
        row = {"label": args.label, "message": args.message, "status": view["status"],
               "wall": wall, "queue": queue_s, "run": run_s, "stage_sum": total_stage,
               "timings": timings, "job_id": view["job_id"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        p = Path(args.out)
        old = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        old.append(row)
        p.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
        print("written:", args.out)


if __name__ == "__main__":
    main()
