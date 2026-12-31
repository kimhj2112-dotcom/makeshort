"""쇼핑 쇼츠 · 주제 쇼츠 — 만들기 전 30초 덩어리 모션(애니매틱) + 예상 크레딧·가격 계산.

  python tools/shop_animatic.py <id>                 → shop/<id>/animatic.mp4 · plan.json 의 estimate 채움
  python tools/shop_animatic.py <id> --still 4       → shop/<id>/still.png (4초 장면 확인용)
  python tools/shop_animatic.py <id> --dir topic     → topic/<id>/ (주제 쇼츠 계획)

plan.json 의 storyboard.shots 를 회색 화면 위 색 덩어리(제품·손·사람·글자 자리)와 카메라 움직임으로 그린다.
주제 쇼츠의 실사 스토리: 장면에 `story_image`(계획 폴더 기준, 예: story/shot1.png)가 있으면 그 실사 이미지를 배경에 깔고
같은 카메라 움직임으로 움직인 뒤, 덩어리는 테두리만 그려 이미지 위 어디에 무엇이 오는지 보여 준다.
소리는 넣지 않는다 (내레이션 문장을 화면 아래에 글로 보여 준다). 540×960 · 12fps — 몇 초면 끝난다.

가격: Muse Video 2 공식 API 값 초당 $0.08 (Meta 발표 2026-12-16) 을 기준으로 계산한다.
muse.ai 화면에서 읽은 크레딧 값(estimate.screen.credits_per_second · free_seconds)이 있으면 함께 계산한다.
비교용으로 같은 Muse 장면을 구글 Flow(labs.google/flow)로 만들 때의 크레딧·원화도 계산한다 (estimate.flow).
Flow 단가는 makelong/tools/board.py 의 FLOW_CREDITS · FLOW_PRICES 와 같은 값 (2026-12-28 확인).
"""
import argparse
import math
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, ffmpeg_exe, read_json, write_json  # noqa: E402
from render import camera_crop, cover, font  # noqa: E402

PLAN_DIRS = {"shop": ROOT / "shop", "topic": ROOT / "topic"}
W, H, FPS = 540, 960, 12
USD_PER_SEC = 0.08  # Muse Video 2 API (입력·출력 영상 초당)
KRW_PER_USD = float(os.environ.get("MAKESHORT_KRW_PER_USD", "1450"))
# 구글 Flow — makelong/tools/board.py 와 같은 값. 공식 도움말 support.google.com/labs/answer/16526234 (2026-12-28 확인)
FLOW = {
    "daily_free": 50,                                   # 모든 계정 · 하루 50 크레딧 (안 쓰면 사라짐)
    "monthly": {"Plus": 200, "Pro": 1000, "Ultra": 10000},
    "plan_krw": {"Plus": 7500, "Pro": 29000, "Ultra": 119000},  # 한국 월 요금 (부가세 포함)
    "veo_lite_clip": 10, "veo_lite_max": 8,             # Veo 3.1 Lite · 4/6/8초 · 720p · 클립당 10
    "omni_per_sec": 3, "omni_max": 10,                  # Omni 1.2 Flash · 720p · 초당 3 (10초까지)
    "topup_usd_per_credit": 0.01,                       # 충전 2,500 크레딧 $25 (Pro · Ultra 만)
    "source": "support.google.com/labs/answer/16526234 · googleone/answer/17103110 · 2026-12-28 확인 (makelong 과 같은 값)",
}
KIND_COLOR = {"product": (255, 122, 69), "hand": (255, 214, 102), "person": (124, 92, 255), "text": (46, 230, 214),
              "bg": (70, 78, 96), "price": (255, 61, 110), "box": (180, 140, 90), "other": (150, 160, 175)}
ROLE_LABEL = {"hook": "훅", "problem": "문제", "demo": "시연", "proof": "증거", "detail": "디테일", "price": "가격",
              "compare": "비교", "cta": "엔딩·CTA", "ending": "엔딩",
              "context": "배경", "point": "핵심", "twist": "반전", "example": "예시"}


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def check(plan):
    """스토리보드 검사 — 오류 문구 목록."""
    shots = (plan.get("storyboard") or {}).get("shots") or []
    errs = []
    if not shots:
        return ["storyboard.shots 가 비어 있음"]
    t = 0.0
    for i, s in enumerate(shots):
        a, b = float(s.get("start", -1)), float(s.get("end", -1))
        if abs(a - t) > 0.05:
            errs.append(f"shot {i + 1}: 시작 {a}초 — 앞 장면 끝({t}초)과 이어지지 않음")
        if b <= a:
            errs.append(f"shot {i + 1}: 끝이 시작보다 빠름")
        if s.get("muse", True) and b - a > 30:
            errs.append(f"shot {i + 1}: Muse 클립은 30초까지")
        t = b
    total = float((plan.get("storyboard") or {}).get("duration") or t)
    if abs(total - t) > 0.05:
        errs.append(f"장면 끝({t}초)과 duration({total}초)이 다름")
    return errs


def estimate(plan):
    shots = plan["storyboard"]["shots"]
    muse = [s for s in shots if s.get("muse", True)]
    secs = round(sum(float(s["end"]) - float(s["start"]) for s in muse), 2)
    est = plan.get("estimate") or {}
    scr = est.get("screen") or {}
    usd = round(secs * USD_PER_SEC, 2)
    out = {
        "muse_clips": len(muse), "muse_seconds": secs,
        "usd_per_second": USD_PER_SEC, "usd": usd, "krw": int(round(usd * KRW_PER_USD, -1)), "krw_per_usd": KRW_PER_USD,
        "price_basis": "Muse Video 2 공식 API 초당 $0.08 기준 (muse.ai 앱 크레딧 가격은 아래 화면 값)",
        "screen": scr,
    }
    cps = scr.get("credits_per_second")
    if isinstance(cps, (int, float)) and cps > 0:
        out["credits"] = round(secs * cps, 1)
    free = scr.get("free_seconds")
    if isinstance(free, (int, float)) and free >= 0:
        fs = sorted(muse, key=lambda s: (s.get("priority", 9), float(s["start"])))
        used, free_ids = 0.0, []
        for s in fs:  # 우선순위(훅 먼저) 순으로 무료 초 안에 들어가는 장면
            d = float(s["end"]) - float(s["start"])
            if used + d <= free + 1e-6:
                used += d
                free_ids.append(s["id"])
        out["free_seconds"] = free
        out["free_shot_ids"] = free_ids
        out["free_cover_seconds"] = round(used, 2)
        out["paid_seconds"] = round(max(0.0, secs - used), 2)
        out["paid_usd"] = round(out["paid_seconds"] * USD_PER_SEC, 2)
        out["paid_krw"] = int(round(out["paid_usd"] * KRW_PER_USD, -1))
    out["flow"] = flow_estimate(muse)
    # 영상 만들 앱 카드 — 앱마다 이 계획에 드는 크레딧 · 하루 무료로 되는지 (tools/apps.py)
    from apps import estimate as app_estimate
    out["apps"] = app_estimate(muse, flow=out["flow"], muse={"muse_seconds": secs, "free_seconds": free})
    return out


def flow_estimate(muse):
    """같은 Muse 장면을 구글 Flow 로 만들 때 — Veo 3.1 Lite(8초까지 클립당 10) · Omni 1.2 Flash(초당 3)."""
    f = FLOW
    durs = [float(s["end"]) - float(s["start"]) for s in muse]
    veo = sum(max(1, math.ceil(d / f["veo_lite_max"] - 1e-9)) * f["veo_lite_clip"] for d in durs)
    omni = sum(math.ceil(d * f["omni_per_sec"]) for d in durs)

    def won(cr, ultra=None):  # ultra: Ultra 요금제에서 달라지는 크레딧 (Veo 3.1 Lite 는 Ultra 클립당 5)
        plan = {k: int(round((ultra if k == "Ultra" and ultra is not None else cr) * f["plan_krw"][k] / f["monthly"][k], -1))
                for k in f["monthly"]}
        return {"plan": plan, "topup": int(round(cr * f["topup_usd_per_credit"] * KRW_PER_USD, -1)),
                "topup_usd": round(cr * f["topup_usd_per_credit"], 2)}

    return {"veo_credits": veo, "omni_credits": omni, "daily_free": f["daily_free"],
            "veo_free_today": veo <= f["daily_free"], "omni_free_today": omni <= f["daily_free"],
            "veo_days_free": math.ceil(veo / f["daily_free"]) if veo else 0,
            "veo_krw": won(veo, veo // 2), "omni_krw": won(omni), "source": f["source"]}


def wrap(text, fnt, max_w):
    """띄어쓰기에서 줄을 바꾼다 (한 단어가 너무 길면 글자 단위)."""
    lines, cur = [], ""
    for w in str(text or "").split():
        trial = f"{cur} {w}".strip()
        if fnt.getlength(trial) <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in w:
            if fnt.getlength(cur + ch) > max_w and cur:
                lines.append(cur)
                cur = ""
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def transform(motion, p, lt):
    """카메라 움직임 → (배율, dx, dy). p = 장면 진행 0~1."""
    e = ease(p)
    return {
        "zoom_in": (1 + 0.35 * e, 0, 0), "push_in": (1 + 0.5 * e, 0, 0), "zoom_out": (1.35 - 0.35 * e, 0, 0),
        "pan_left": (1.1, 80 - 160 * e, 0), "pan_right": (1.1, -80 + 160 * e, 0),
        "tilt_up": (1.1, 0, 90 - 180 * e), "tilt_down": (1.1, 0, -90 + 180 * e),
        "orbit": (1.05, 70 * math.sin(p * math.pi * 2), 0), "shake": (1.05, 6 * math.sin(lt * 40), 5 * math.cos(lt * 33)),
        "pop": (0.6 + 0.4 * ease(p * 3) + 0.08 * math.sin(min(1, p * 3) * math.pi), 0, 0),
        "slide_in": (1.0, -W * (1 - ease(p * 2.5)), 0),
    }.get(motion, (1.0, 0, 0))


def load_story(plan, folder):
    """장면별 실사 스토리 이미지 (없으면 None). 파일이 없다고 적힌 장면은 오류 목록으로."""
    imgs, missing = [], []
    for s in plan["storyboard"]["shots"]:
        rel = s.get("story_image")
        img = None
        if rel:
            path = (folder / rel).resolve()
            if folder.resolve() in path.parents and path.is_file():
                img = cover(Image.open(path), W, H)
            else:
                missing.append(f"shot {s.get('id')}: story_image {rel} 없음")
        imgs.append(img)
    return imgs, missing


def frame(plan, t, fonts, imgs=None):
    shots = plan["storyboard"]["shots"]
    total = float(plan["storyboard"].get("duration") or shots[-1]["end"])
    i = next((k for k, s in enumerate(shots) if float(s["start"]) <= t < float(s["end"])), len(shots) - 1)
    s = shots[i]
    a, b = float(s["start"]), float(s["end"])
    lt, p = t - a, (t - a) / max(0.1, b - a)
    story = imgs[i] if imgs else None
    if story is not None:  # 실사 스토리 이미지를 카메라대로 움직여 배경에
        img = camera_crop(story, s.get("motion", "static"), p, lt, W, H)
        d = ImageDraw.Draw(img, "RGBA")
    else:
        img = Image.new("RGB", (W, H), (26, 28, 36))
        d = ImageDraw.Draw(img, "RGBA")
        for y in range(0, H, 48):  # 바닥 격자 — 움직임이 보이게
            d.line((0, y, W, y), fill=(255, 255, 255, 10))
    sc, dx, dy = transform(s.get("motion", "static"), p, lt)
    cx, cy = W / 2, H / 2
    for blk in s.get("blocks") or [{"label": "장면", "kind": "other", "x": .5, "y": .5, "w": .5, "h": .32}]:
        bw, bh = float(blk.get("w", .4)) * W * sc, float(blk.get("h", .3)) * H * sc
        bx = cx + (float(blk.get("x", .5)) * W - cx) * sc + dx
        by = cy + (float(blk.get("y", .5)) * H - cy) * sc + dy
        col = KIND_COLOR.get(blk.get("kind"), KIND_COLOR["other"])
        if story is not None:  # 그림이 보이게 테두리 + 옅은 색만
            d.rounded_rectangle((bx - bw / 2, by - bh / 2, bx + bw / 2, by + bh / 2), 18, fill=col + (40,),
                                outline=col + (230,), width=3)
        else:
            d.rounded_rectangle((bx - bw / 2, by - bh / 2, bx + bw / 2, by + bh / 2), 18, fill=col + (200,),
                                outline=(255, 255, 255, 120), width=2)
        lab = str(blk.get("label") or "")[:12]
        if lab:
            f = fonts["m"]
            if story is not None:
                lw = f.getlength(lab)
                d.rounded_rectangle((bx - lw / 2 - 8, by - bh / 2 + 6, bx + lw / 2 + 8, by - bh / 2 + 40), 8, fill=(0, 0, 0, 170))
                d.text((bx - lw / 2, by - bh / 2 + 8), lab, font=f, fill=col + (255,))
            else:
                d.text((bx - f.getlength(lab) / 2, by - 14), lab, font=f, fill=(15, 15, 20, 255))
    # 화면 큰 글자
    on = s.get("onscreen") or ""
    if on:
        y = 150
        for ln in wrap(on, fonts["xl"], W - 60)[:2]:
            d.rounded_rectangle((24, y - 6, W - 24, y + 52), 10, fill=(0, 0, 0, 150))
            d.text((W / 2 - fonts["xl"].getlength(ln) / 2, y), ln, font=fonts["xl"], fill=(255, 230, 90, 255))
            y += 60
    # 위: 진행 막대 · 장면 정보
    d.rectangle((0, 0, W, 8), fill=(255, 255, 255, 40))
    d.rectangle((0, 0, W * t / total, 8), fill=(255, 122, 69, 255))
    role = ROLE_LABEL.get(s.get("role"), s.get("role") or "")
    make = "MUSE" if s.get("muse", True) else ("실사 이미지" if story is not None else "모션그래픽")
    tag = f"SHOT {i + 1}/{len(shots)} · {role} · {make}" + (" · 실사 스토리" if story is not None else "")
    d.rectangle((0, 12, W, 84), fill=(0, 0, 0, 120 if story is not None else 0))
    d.text((16, 22), tag, font=fonts["s"], fill=(255, 255, 255, 220))
    d.text((16, 52), f"{a:g}–{b:g}초 · {s.get('motion', 'static')}" + (f" · 원본 {s['ref_seconds']}초" if s.get("ref_seconds") else ""),
           font=fonts["s"], fill=(255, 255, 255, 150))
    # 아래: 내레이션 · 시간
    if story is not None:
        d.rectangle((0, H - 230, W, H), fill=(0, 0, 0, 150))
    y = H - 210
    for ln in wrap(s.get("narration") or "", fonts["m"], W - 40)[:3]:
        d.text((20, y), ln, font=fonts["m"], fill=(255, 255, 255, 235))
        y += 36
    tc = f"{t:04.1f}s"
    d.text((W - 20 - fonts["l"].getlength(tc), H - 70), tc, font=fonts["l"], fill=(255, 255, 255, 200))
    d.text((20, H - 60), "덩어리 미리보기 · 실제 영상 아님", font=fonts["s"], fill=(255, 255, 255, 110))
    if lt < 0.12 and i > 0:  # 컷 표시
        d.rectangle((0, 0, W, H), fill=(255, 255, 255, 60))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("shop_id")
    ap.add_argument("--still", type=float)
    ap.add_argument("--dir", choices=sorted(PLAN_DIRS), default="shop")
    a = ap.parse_args()
    folder = PLAN_DIRS[a.dir] / a.shop_id
    plan = read_json(folder / "plan.json", None)
    if not plan:
        raise SystemExit(f"{folder / 'plan.json'} 없음")
    errs = check(plan)
    if errs:
        raise SystemExit("스토리보드 오류:\n- " + "\n- ".join(errs))
    plan["estimate"] = estimate(plan)
    write_json(folder / "plan.json", plan)
    imgs, missing = load_story(plan, folder)
    if missing:
        raise SystemExit("실사 스토리 이미지 오류:\n- " + "\n- ".join(missing))
    fonts = {"s": font(20, False), "m": font(26), "l": font(40), "xl": font(42)}
    if a.still is not None:
        frame(plan, a.still, fonts, imgs).save(folder / "still.png")
        print(f"still → {folder / 'still.png'}")
        return
    total = float(plan["storyboard"].get("duration") or plan["storyboard"]["shots"][-1]["end"])
    out = folder / "animatic.mp4"
    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(int(total * FPS)):
        proc.stdin.write(frame(plan, k / FPS, fonts, imgs).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise SystemExit("ffmpeg 인코딩 실패")
    e = plan["estimate"]
    print(f"animatic → {out}" + (f" · 실사 스토리 이미지 {sum(x is not None for x in imgs)}/{len(imgs)}장" if any(imgs) else ""))
    print(f"Muse 클립 {e['muse_clips']}개 · {e['muse_seconds']}초 · 약 ${e['usd']} (≈{e['krw']:,}원)"
          + (f" · 무료로 {e['free_cover_seconds']}초" if "free_cover_seconds" in e else ""))


if __name__ == "__main__":
    main()
