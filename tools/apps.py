"""영상 만들 앱 — 무료 크레딧 카드 (주제 쇼츠 · 쇼핑 쇼츠의 「영상 제작」 아이콘).

  python tools/apps.py list                 앱 목록 · 하루 무료 몫 · 최근 잔액
  python tools/apps.py balance <앱> <남은 값>  에이전트가 앱 화면에서 읽은 잔액 기록 (myfolder 대시보드에도)

단가 · 하루 무료 몫은 makelong/tools/board.py 의 VIDEO_APPS 와 같은 값 (2027-01-01 확인).
Dreamina · Leonardo 는 한 편 단가가 공식 표에 없어 추정값으로 시작하고, 에이전트가 생성 버튼에서 읽은 값을 note 에 남긴다.
잔액은 ① makeshort 작업 기록(note 의 「남은 크레딧 N」) ② myfolder `my-app/credit-checks.json`(직접 확인한 값) 중 가장 최근 것.
"""
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import JOBS_FILE, read_json, write_json  # noqa: E402

# kind: video(장면 영상) · image(장면 이미지 → 켄번스) · none(크레딧 안 씀)
VIDEO_APPS = {
    "story": {"icon": "🖼️", "name": "실사 이미지 그대로", "kind": "none", "unit": "", "daily_free": None, "clip_cost": 0, "clip_max": None,
              "topic_only": True, "ready": True, "url": "",
              "note": "계획 때 만든 실사 스토리 이미지를 카메라 움직임으로 — 크레딧을 쓰지 않아요"},
    "flow": {"icon": "🎬", "name": "구글 Flow", "model": "Veo 3.1 Lite", "kind": "video", "unit": "크레딧", "daily_free": 50, "clip_cost": 10,
             "clip_max": 8, "checked": True, "ready": True, "url": "https://labs.google/fx/tools/flow",
             "note": "모든 계정 하루 무료 50 (안 쓰면 사라짐) · 8초까지 클립당 10 · 공식 도움말"},
    "dreamina": {"icon": "🎞️", "name": "Dreamina", "model": "무료 계정에 열린 영상 모델 (Seedance 계열)", "kind": "video", "unit": "크레딧",
                 "daily_free": 120, "clip_cost": 40, "clip_max": 5, "checked": False, "ready": True,
                 "url": "https://dreamina.capcut.com/ai-tool/home",
                 "note": "하루 무료 120 (Dreamina 안내) · 영상 한 편 크레딧은 공식 표가 없어 추정 40 — 생성 버튼의 값을 기록해요"},
    "leonardo": {"icon": "🎨", "name": "Leonardo AI", "model": "무료 기본 이미지 모델", "kind": "image", "unit": "토큰", "daily_free": 150,
                 "clip_cost": 8, "clip_max": None, "checked": False, "ready": True, "url": "https://app.leonardo.ai/",
                 "note": "하루 무료 150 토큰 · 세로 이미지 1장 약 8 토큰(추정) → 천천히 확대·이동 · 무료 계정은 결과물이 공개돼요"},
    "muse": {"icon": "🎥", "name": "Muse Video 2", "model": "Muse Video 2", "kind": "video", "unit": "초", "daily_free": None, "clip_cost": None,
             "clip_max": 10, "checked": False, "ready": True, "url": "https://muse.ai/",
             "note": "무료 분량은 메타가 공개하지 않아 muse.ai 화면에서 읽은 값만 써요 · 유료는 초당 $0.08"},
}
BAL_RE = re.compile(r"(?:남은 크레딧|남은 토큰|잔액)\s*(?:약\s*)?([\d,]*\d)(?:\s*(?:→|->)\s*([\d,]*\d))?")


def units(app, shots):
    """이 계획의 AI 장면(shots: muse=true)을 그 앱으로 만들 때 드는 단위 수 (모르면 None)."""
    cfg = VIDEO_APPS[app]
    if cfg["kind"] == "none":
        return 0
    if cfg["clip_cost"] is None:
        return None
    if cfg["kind"] == "image":
        return len(shots) * cfg["clip_cost"]
    return sum(max(1, math.ceil((float(s["end"]) - float(s["start"])) / cfg["clip_max"] - 1e-9)) * cfg["clip_cost"] for s in shots)


def estimate(shots, flow=None, muse=None):
    """앱마다 {units, free_today, days} — shop_animatic.py 가 plan.estimate.apps 로 넣는다."""
    out = {}
    for app, cfg in VIDEO_APPS.items():
        u = units(app, shots)
        if app == "flow" and flow:
            u = flow.get("veo_credits", u)
        if app == "muse" and muse:
            u = muse.get("muse_seconds")
        daily = cfg["daily_free"]
        if app == "muse" and muse and isinstance(muse.get("free_seconds"), (int, float)):
            daily = muse["free_seconds"]
        e = {"units": u, "daily_free": daily}
        if isinstance(u, (int, float)) and daily:
            e["free_today"] = u <= daily
            e["days"] = max(1, math.ceil(u / daily)) if u else 0
        elif u == 0:
            e["free_today"], e["days"] = True, 0
        out[app] = e
    return out


def myfolder_checks():
    """myfolder 대시보드가 화면에서 확인한 잔액 파일 (PC 마다 따로 · GitHub 제외)."""
    home = Path.home()
    for d in (os.environ.get("MYFOLDER_DIR"), home / "github" / "myfolder", home / "myfolder"):
        if d and (Path(d) / "my-app" / "credit-checks.json").exists():
            return Path(d) / "my-app" / "credit-checks.json"
    return None


def balances():
    """앱마다 가장 최근에 읽은 잔액 {app: {"value", "at", "from"}}."""
    recs = {a: [] for a in VIDEO_APPS}
    for j in read_json(JOBS_FILE, []) or []:
        app = (j.get("approval") or {}).get("engine") or j.get("app")
        if app not in recs:
            continue
        for line in (j.get("log") or []):
            text = line.get("text") if isinstance(line, dict) else line
            for a, z in BAL_RE.findall(str(text or "")):
                at = (line.get("at") if isinstance(line, dict) else None) or j.get("updated") or j.get("created") or ""
                recs[app].append({"value": int((z or a).replace(",", "")), "at": str(at), "from": "makeshort"})
    cf = myfolder_checks()
    for app, v in ((read_json(cf, {}) or {}) if cf else {}).items():
        if app in recs and isinstance(v, dict) and isinstance(v.get("value"), (int, float)):
            recs[app].append({"value": v["value"], "at": str(v.get("at") or ""), "from": "myfolder 직접 확인"})
    out = {}
    for app, rs in recs.items():
        rs = sorted(rs, key=lambda r: r["at"][:19])
        if rs:
            out[app] = rs[-1]
    return out


def record_balance(app, value):
    """에이전트가 앱 화면에서 읽은 잔액을 myfolder 대시보드 파일에도 남긴다 (그 파일이 있을 때만)."""
    if app not in VIDEO_APPS:
        raise SystemExit(f"모르는 앱: {app} ({', '.join(VIDEO_APPS)})")
    cf = myfolder_checks()
    if not cf:
        return None
    d = read_json(cf, {}) or {}
    d[app] = {"value": int(value), "at": datetime.now().astimezone().isoformat(timespec="seconds")}
    write_json(cf, d)
    return d[app]


def public():
    """사이트로 보내는 목록 + 잔액."""
    return {"apps": VIDEO_APPS, "balances": balances()}


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["balance"] and len(a) == 3:
        r = record_balance(a[1], int(str(a[2]).replace(",", "")))
        print(f"{a[1]} 남은 값 {a[2]} 기록" + ("" if r else " (myfolder 파일이 없어 이 PC 작업 기록에만)"))
    elif a[:1] == ["list"] or not a:
        bal = balances()
        for k, c in VIDEO_APPS.items():
            b = bal.get(k)
            print(f"{c['icon']} {k:9} {c['name']:12} 하루 무료 {c['daily_free'] or '–'} {c['unit']} · 단가 {c['clip_cost']}"
                  + (f" · 남은 {b['value']} ({b['at'][:16]} · {b['from']})" if b else ""))
    else:
        raise SystemExit(__doc__)
