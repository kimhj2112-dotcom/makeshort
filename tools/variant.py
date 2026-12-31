"""생성 버전(variant) — 쇼츠마다 주제 형식 · 모션그래픽 · 배경음악 · 목소리 · AI 재료 경로를 바꾼다.

  python tools/variant.py            다음 버전 하나 뽑아서 출력 (최근 쇼츠와 겹치지 않게)
  python tools/variant.py --list     고를 수 있는 프리셋 목록

server.py 가 쇼츠 만들기를 누를 때마다 pick() 으로 뽑아 프롬프트에 넣고,
에이전트는 그 값을 short.json 의 "variant" 에 그대로 저장한다 → render.py 가 읽어서 그대로 렌더.
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import JOBS_FILE, SHORTS, read_json  # noqa: E402

# 주제 형식 — 같은 AI 뉴스라도 말하는 틀을 바꾼다
ANGLES = {
    "breaking": {"label": "속보 브리핑", "guide": "오늘 나온 소식 하나를 '무슨 일 → 왜 중요 → 나한테 영향' 순서로", "badge": "방금 뜬 AI 속보"},
    "versus": {"label": "A vs B 대결", "guide": "두 회사·모델·방식을 맞붙여 숫자로 비교하고 시청자에게 편을 고르게", "badge": "AI 맞대결"},
    "top3": {"label": "TOP 3 랭킹", "guide": "이번 주 AI 소식 3개를 3위→1위 카운트다운으로, 1위에 가장 의외인 것", "badge": "이번 주 TOP 3"},
    "myth": {"label": "오해 vs 사실", "guide": "퍼지고 있는 소문·오해 하나를 짚고 기사 원문으로 사실을 바로잡기", "badge": "팩트체크"},
    "howto": {"label": "30초 따라하기", "guide": "새로 나온 AI 기능 하나를 시청자가 바로 써 볼 수 있게 3단계로", "badge": "30초 AI 꿀팁"},
    "future": {"label": "미래 예측", "guide": "오늘 소식이 1년 뒤 일상을 어떻게 바꿀지 구체적 장면 3개로", "badge": "1년 뒤 AI"},
    "explainer": {"label": "1분 개념 설명", "guide": "요즘 자주 들리는 AI 용어 하나를 '한 줄 정의 → 쉬운 비유 → 오늘 뉴스 속 예시'로", "badge": "AI 용어 30초"},
    "numbers": {"label": "숫자로 보는 AI", "guide": "오늘 소식의 핵심 숫자 3개를 하나씩 크게 보여 주고 그 숫자가 뜻하는 것을 한 줄로", "badge": "숫자로 보는 AI"},
    "story": {"label": "비하인드 스토리", "guide": "소식 뒤의 사람·회사 이야기를 '처음 → 위기 → 지금' 짧은 이야기로", "badge": "AI 비하인드"},
    "quiz": {"label": "퀴즈 · 맞혀 보세요", "guide": "첫 장면에 질문을 던지고 보기 2~3개를 보여 준 뒤, 끝에서 정답과 이유를 공개", "badge": "AI 퀴즈"},
    "reaction": {"label": "반응 모음", "guide": "소식 하나에 대한 전문가·커뮤니티 반응을 찬성·반대로 나눠 3개 정리하고 시청자 의견 묻기", "badge": "다들 뭐래?"},
    "checklist": {"label": "체크리스트", "guide": "오늘 소식과 관련해 시청자가 지금 확인하거나 해 볼 일 3가지를 체크 표시로 하나씩", "badge": "지금 체크"},
}

# 모션그래픽 형식 — render.py 의 STYLE 과 짝을 이룬다
MOTIONS = {
    "neon": {"label": "네온 블롭", "desc": "보라 그라데이션 · 떠다니는 빛 · 대각선 와이프 · 팝 등장"},
    "glitch": {"label": "글리치 사이버", "desc": "검정 배경 · 스캔라인 · RGB 분리 · 글리치 컷 · 타자 등장"},
    "kinetic": {"label": "키네틱 타이포", "desc": "장면마다 바뀌는 색 블록 · 사선 줄무늬 · 줌 펀치 + 플래시"},
    "cinema": {"label": "시네마 필름", "desc": "레터박스 · 필름 그레인 · 따뜻한 톤 · 검정 디졸브 · 페이드업"},
    "blueprint": {"label": "블루프린트", "desc": "남색 모눈 · 선 그림 · 패널 슬라이드 · 왼쪽에서 밀려 등장"},
    "aurora": {"label": "오로라 그라데이션", "desc": "청록·보라 오로라 빛 · 은은한 그레인 · 부드러운 디졸브 · 페이드업"},
    "pop": {"label": "팝아트 컬러", "desc": "장면마다 바뀌는 쨍한 색 · 물방울 점 · 대각선 와이프 · 쾅 등장 + 색 박스 자막"},
    "terminal": {"label": "해커 터미널", "desc": "검정 화면 · 초록 모눈 · 스캔라인 · 글리치 컷 · 타자 등장"},
    "minimal": {"label": "미니멀 모노", "desc": "짙은 회색 단색 · 장식 없음 · 패널 슬라이드 · 깔끔한 자막"},
}

# 배경음악 — render.py 가 직접 합성 (저작권 없음). AI 음악 파일이 있으면 그걸 쓴다
MUSICS = {
    "lofi": {"label": "로파이 테크 100bpm", "desc": "Am-F-C-G 패드 · 아르페지오 · 부드러운 킥"},
    "synthwave": {"label": "신스웨이브 116bpm", "desc": "Dm-Bb-F-C 톱니 베이스 · 8비트 아르페지오 · 스네어"},
    "ambient": {"label": "앰비언트 72bpm", "desc": "Cmaj7-Am7-Fmaj7-G 긴 패드 · 드럼 없음 · 잔잔"},
    "house": {"label": "업비트 하우스 124bpm", "desc": "C-G-Am-F 4비트 킥 · 오프비트 하이햇 · 클랩"},
    "trap": {"label": "트랩 140bpm", "desc": "Fm-Db-Ab-Eb 808 서브 · 하이햇 롤 · 하프타임"},
}

# 목소리 — 일레븐랩스 우선 (ELEVENLABS_API_KEY 또는 ego 브라우저 로그인), 안 되면 edge-tts 로 대신
VOICES = {
    "bright_f": {"label": "밝은 20대 여성", "eleven": {"hint": "young bright female, energetic", "names": ["Yeonhee", "Jessica", "Laura"]},
                 "edge": {"name": "ko-KR-SunHiNeural", "pitch": "+3Hz"}, "speed": 1.08},
    "calm_m": {"label": "차분한 남성 내레이터", "eleven": {"hint": "calm deep male narrator", "names": ["Brian", "Daniel", "George"]},
               "edge": {"name": "ko-KR-InJoonNeural", "pitch": "-2Hz"}, "speed": 1.0},
    "news_m": {"label": "또렷한 뉴스 앵커(남)", "eleven": {"hint": "clear confident male news anchor", "names": ["Eric", "Chris", "Liam"]},
               "edge": {"name": "ko-KR-HyunsuMultilingualNeural", "pitch": "+0Hz"}, "speed": 1.05},
    "warm_f": {"label": "따뜻한 여성 진행자", "eleven": {"hint": "warm friendly female host", "names": ["Sarah", "Matilda", "Alice"]},
               "edge": {"name": "ko-KR-SunHiNeural", "pitch": "-3Hz"}, "speed": 1.0},
    "hype_m": {"label": "텐션 높은 유튜버(남)", "eleven": {"hint": "energetic hyped young male youtuber", "names": ["Will", "Charlie", "Callum"]},
               "edge": {"name": "ko-KR-InJoonNeural", "pitch": "+4Hz"}, "speed": 1.12},
}

# AI 영상 재료 경로 — ego 브라우저로 누가 무엇을 만드는지 (무료 범위만)
# retired: 새로 뽑지 않는다 (메타 약관이 자동 조작을 금지). 예전 쇼츠의 이름 표시용으로만 남긴다
ROUTES = {
    "meta_motion": {"retired": True, "label": "메타AI 움직이는 배경 + 제미나이 이미지",
                    "plan": "메타AI(meta.ai) Imagine 으로 장면 배경을 만들고 '움직이게(Animate)'로 짧은 영상 클립 → clips/; 제미나이 이미지는 후보로"},
    "gemini_motion": {"label": "제미나이 영상/이미지",
                      "plan": "제미나이에서 무료 범위 안의 짧은 영상(Veo) 또는 이미지 → clips/·images/"},
    "leonardo_image": {"label": "Leonardo AI 이미지 (하루 150 토큰 무료)",
                       "plan": "Leonardo AI 무료 플랜(하루 150 토큰, 매일 다시 채워짐)으로 세로 9:16 장면 이미지 → images/ (켄번스로 움직임)"},
    "dual_image": {"label": "제미나이 vs ChatGPT 이미지 2안",
                   "plan": "같은 프롬프트로 제미나이(A) · ChatGPT(B) 이미지 2안을 만들어 비교 후 고르기"},
    # 주제 쇼츠 계획 흐름 전용 (사이트가 직접 넣는다 — 자동으로는 뽑지 않으므로 retired 로 둔다)
    "muse_video": {"retired": True, "label": "Muse Video 2 장면 (승인한 만큼)",
                   "plan": "계획 때 고른 장면을 사용자가 승인한 범위 안에서 Muse Video 2 로 → clips/"},
    "dreamina": {"retired": True, "label": "Dreamina 무료 크레딧 영상",
                 "plan": "Dreamina 하루 무료 크레딧 안에서 실사 이미지를 시작 이미지로 장면 영상 → clips/"},
    "story_image": {"retired": True, "label": "실사 스토리 이미지 그대로 (무료)",
                    "plan": "계획 때 대본에 맞춰 만든 실사 이미지를 카메라 움직임으로 보여 주고 설명 자막 · 효과만 얹기 → images/"},
    "pure_motion": {"label": "자체 모션그래픽만",
                    "plan": "외부 이미지·영상 없이 render.py 모션그래픽만 (가장 빠름)"},
}

# 스타일마다 어울리는 강조색 쌍
PALETTES = {
    "neon": [("#ff3d6e", "#7c5cff"), ("#00c2ff", "#a64dff"), ("#ff5a36", "#7c5cff")],
    "glitch": [("#00ff9c", "#ff2bd6"), ("#39ff14", "#00e5ff"), ("#ff3b3b", "#00e5ff")],
    "kinetic": [("#ffd400", "#ff3d00"), ("#00e0b8", "#ff2e63"), ("#ff8a00", "#3a86ff")],
    "cinema": [("#ffb347", "#c0392b"), ("#e8c07d", "#8e44ad"), ("#f4a261", "#2a9d8f")],
    "blueprint": [("#4fc3f7", "#ffca28"), ("#80deea", "#ff7043"), ("#90caf9", "#ffee58")],
    "aurora": [("#3ef0c0", "#8b5cf6"), ("#22d3ee", "#c084fc"), ("#5eead4", "#6366f1")],
    "pop": [("#ff2e88", "#ffd400"), ("#00b4ff", "#ff5c00"), ("#7cff4f", "#ff2e88")],
    "terminal": [("#39ff14", "#00e5ff"), ("#00ff9c", "#ffd400"), ("#4ade80", "#22d3ee")],
    "minimal": [("#ff5a36", "#3b82f6"), ("#3b82f6", "#facc15"), ("#10b981", "#f43f5e")],
}

KINDS = {"angle": ANGLES, "motion": MOTIONS, "music": MUSICS, "voice": VOICES, "route": ROUTES}


def _history():
    """(시각, variant) — 완성된 쇼츠 + 실패하지 않은 제작 작업(아직 만드는 중인 것 포함)."""
    seen, out = set(), []
    for j in read_json(JOBS_FILE, []):
        v = j.get("variant")
        if j.get("kind", "make") == "make" and isinstance(v, dict) and j.get("status") != "failed":
            out.append((j.get("created", ""), v))
            seen.add(v.get("version"))
    for sj in SHORTS.glob("*/short.json"):
        s = read_json(sj, {}) or {}
        v = s.get("variant")
        if isinstance(v, dict) and v.get("version") not in seen:
            out.append((s.get("date", "") + "T99", v))
    return sorted(out, key=lambda x: x[0], reverse=True)


def recent(n=4):
    """최근 variant (최신 순)."""
    return [v for _, v in _history()[:n]]


def next_version():
    best = max([int(v.get("version") or 0) for _, v in _history()] or [0])
    return best + 1 if best else len(list(SHORTS.glob("*/short.json"))) + 1


def pick(overrides=None, seed=None):
    """최근 2~3편에 쓴 값은 피해서 하나씩 고른다. overrides 로 특정 값 고정 가능."""
    rng = random.Random(seed)
    prompt = " ".join(str((overrides or {}).get("motion_prompt") or "").split())[:300]
    overrides = {k: v for k, v in (overrides or {}).items() if k in KINDS and v in KINDS[k] and not KINDS[k][v].get("retired")}
    hist = recent()
    v = {"version": next_version()}
    avoid_n = {"angle": 3, "motion": 3, "music": 3, "voice": 2, "route": 1}
    for kind, table in KINDS.items():
        if kind in overrides:
            v[kind] = overrides[kind]
            continue
        used = {h.get(kind) for h in hist[:avoid_n[kind]]}
        live = [k for k in table if not table[k].get("retired")]
        pool = [k for k in live if k not in used] or live
        v[kind] = rng.choice(pool)
    acc, acc2 = rng.choice(PALETTES[v["motion"]])
    v["accent"], v["accent2"] = acc, acc2
    v["seed"] = rng.randint(1, 9999)
    if prompt:
        v["motion_prompt"] = prompt
    return v


def describe(v):
    """사람이 읽는 요약 (사이트 · 프롬프트용)."""
    return {
        "angle": ANGLES[v["angle"]]["label"], "motion": MOTIONS[v["motion"]]["label"],
        "music": MUSICS[v["music"]]["label"], "voice": f"{v['eleven']['name']} (일레븐랩스)" if v.get("eleven") else VOICES[v["voice"]]["label"], "route": ROUTES[v["route"]]["label"],
    }


def prompt_block(v):
    """make_short.md 의 {{VARIANT}} 자리에 들어갈 설명."""
    a, vo = ANGLES[v["angle"]], VOICES[v["voice"]]
    lines = [
        f"- 생성 버전: **v{v['version']}**",
        f"- 주제 형식 `{v['angle']}` — {a['label']}: {a['guide']} (첫 장면 배지 예: '{a['badge']}')",
        f"- 모션그래픽 `{v['motion']}` — {MOTIONS[v['motion']]['label']}: {MOTIONS[v['motion']]['desc']} · 강조색 {v['accent']} / {v['accent2']}",
        *([f"- 모션그래픽 프롬프트(사용자가 직접 씀): 「{v['motion_prompt']}」 — 2단계 「모션그래픽 프롬프트」 규칙대로 반영"]
          if v.get("motion_prompt") else []),
        f"- 배경음악 `{v['music']}` — {MUSICS[v['music']]['label']}: {MUSICS[v['music']]['desc']}",
        f"- 목소리 `{v['voice']}` — {vo['label']} · 일레븐랩스 후보 목소리 {', '.join(vo['eleven']['names'])} ({vo['eleven']['hint']}) · 대체 edge-tts {vo['edge']['name']}",
        *([f"- **사용자가 고른 일레븐랩스 목소리**: {v['eleven']['name']} (voice_id `{v['eleven']['voice_id']}` · 모델 `{v['eleven']['model']}`) — 위 후보보다 우선. 템플릿 말투로 `voice` 를 바꿔도 `eleven` 은 그대로 둔다"]
          if v.get("eleven") else []),
        f"- AI 재료 경로 `{v['route']}` — {ROUTES[v['route']]['plan']}",
        "",
        "short.json 에 아래 JSON 을 **그대로** `\"variant\"` 로 넣는다 (render.py 가 읽는다):",
        "```json",
        json.dumps(v, ensure_ascii=False),
        "```",
    ]
    return "\n".join(lines)


def catalog():
    return {k: {kk: {"label": vv["label"], **({"desc": vv["desc"]} if "desc" in vv else {})} for kk, vv in t.items() if not vv.get("retired")}
            for k, t in KINDS.items()}


if __name__ == "__main__":
    if "--list" in sys.argv:
        print(json.dumps(catalog(), ensure_ascii=False, indent=2))
    else:
        v = pick()
        print(json.dumps({**v, "labels": describe(v)}, ensure_ascii=False, indent=2))
