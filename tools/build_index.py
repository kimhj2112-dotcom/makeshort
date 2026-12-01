"""shorts/*/short.json 검사 후 shorts/index.json 생성. 사용: python tools/build_index.py"""
import sys

from common import INDEX_FILE, SHORTS, read_json, write_json

REQUIRED = ["slug", "title", "date", "scenes", "hashtags"]


def labels(v):
    try:
        from variant import describe
        return describe(v) if v else None
    except Exception:
        return None

errors, items = [], []
for sj in sorted(SHORTS.glob("*/short.json")):
    folder = sj.parent
    s = read_json(sj, None)
    if s is None:
        errors.append(f"{sj}: JSON 읽기 실패")
        continue
    for k in REQUIRED:
        if not s.get(k):
            errors.append(f"{folder.name}: 필수 '{k}' 없음")
    if s.get("slug") and s["slug"] != folder.name:
        errors.append(f"{folder.name}: slug 가 폴더 이름과 다름")
    for i, sc in enumerate(s.get("scenes") or []):
        if not sc.get("narration"):
            errors.append(f"{folder.name}: scenes[{i}] narration 없음")
    chars = sum(len(sc.get("narration", "")) for sc in s.get("scenes") or [])
    items.append({
        "slug": folder.name,
        "title": s.get("title"),
        "topic": s.get("topic", ""),
        "date": s.get("date"),
        "category": s.get("category", ""),
        "accent": s.get("accent", ""),
        "hook": s.get("hook", ""),
        "hashtags": s.get("hashtags", []),
        "scenes": len(s.get("scenes") or []),
        "chars": chars,
        "duration": (s.get("render") or {}).get("duration"),
        "visual_mode": (s.get("render") or {}).get("visual_mode", ""),
        "video": f"shorts/{folder.name}/final.mp4" if (folder / "final.mp4").is_file() else "",
        "thumb": f"shorts/{folder.name}/thumb.jpg" if (folder / "thumb.jpg").is_file() else "",
        "uploads": s.get("uploads", {}),
        "variant": s.get("variant"),
        "variant_labels": labels(s.get("variant")),
    })
items.sort(key=lambda p: (p.get("date") or "", p["slug"]), reverse=True)
write_json(INDEX_FILE, {"shorts": items})
print(f"쇼츠 {len(items)}편 → {INDEX_FILE}")
if errors:
    print("\n오류:")
    for e in errors:
        print(" -", e)
    sys.exit(1)
