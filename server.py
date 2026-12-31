"""makeshort 로컬 서버 — 쇼츠 제작 작업실.

  python server.py            → http://localhost:8771
  환경변수 MAKESHORT_HOST=0.0.0.0  → 폰(Tailscale)에서도 접속 (버튼이 에이전트를 실행하므로 신뢰하는 망에서만)

API
  GET  /api/shorts   shorts/index.json
  GET  /api/jobs     작업 목록 (+ Paseo 에이전트 상태)
  GET  /api/health
  POST /api/make     {"topic": "주제 힌트" | null, "force": false, "variant": {"motion": "glitch", ...} | null, "meta": "붙여넣은 메타AI 답",
                      "template": {"url": "https://www.youtube.com/shorts/...", "aspects": ["structure", "pace", "captions", "look", "audio", "tone"],
                                   "strength": "close" | "light", "note": "특히 따라 할 점"} | null}
                     → 생성 버전(주제 형식·모션·음악·목소리·AI 재료)을 뽑아 Paseo로 Claude 쇼츠 제작 에이전트 실행
  GET  /api/variants  고를 수 있는 프리셋 + 다음 버전 미리보기 (?motion=glitch 처럼 고정 가능)
  GET  /api/eleven    일레븐랩스 목소리 목록 · 모델 · 요금제 가격 (키 값은 보내지 않음)
                     → 고른 것은 /api/make · /api/topic/plan · /api/shop/plan 의 "eleven": {"voice_id", "model"} 로 보낸다
  POST /api/render   {"slug": "..."}                                → 이 PC에서 render.py 다시 실행 (대본 고친 뒤)
  GET  /api/settings  플랫폼별 내 업로드 주소
  POST /api/settings  {"upload_urls": {"youtube": "https://studio.youtube.com/channel/.../videos/upload", ...}}
  POST /api/upload   {"slug": "...", "platforms": ["youtube", ...], "privacy": "private"}
                     → Paseo로 업로드 에이전트 실행 (ego 브라우저, 로그인된 계정)
  ── 🛒 쇼핑 쇼츠 (shop.html) ──
  POST /api/shop/plan     {"product": "상품 힌트 또는 쿠팡·네이버 URL", "ref_url": "참고 쇼츠 링크", "source": "both|coupang|naver"}
                          → 계획 에이전트: 제미나이로 인기 상품 → 비슷한 쇼핑쇼츠 1초 단위 분석 → 30초 계획
                            → shop/<id>/plan.json · animatic.mp4(덩어리 미리보기) · 예상 크레딧·가격 → 승인 기다림
  GET  /api/shop/list     계획 목록 · GET /api/shop?id=<id>  계획 하나 (plan.json + 작업)
  POST /api/shop/approve  {"id": "...", "mode": "free" | "budget", "engine"?: "muse" | "flow" | "leonardo", "model"?: "veo31" | "veo31_then_omni" | "omni12_flash"}
                            → 사용자가 동의한 범위로 Muse Video 2 · 구글 Flow · Leonardo AI(무료만, 하루 150 토큰) 제작 에이전트
  POST /api/shop/cancel   {"id": "..."}
  POST /api/shop/script   {"id": "...", "title": "...", "shots": [{"id": 1, "onscreen": "", "narration": "", "muse": true, "muse_prompt": ""}]}
                          → 사용자가 고친 대본으로 plan.json 갱신 + 덩어리 미리보기·예상 크레딧 다시 계산 (이 PC에서 바로, 에이전트 없음)
  POST /api/shop/revise   {"id": "...", "feedback": "고쳐 달라는 말"}  → Claude가 대본·계획을 다시 쓰고 미리보기를 다시 만든다
  ── 📝 주제 쇼츠 계획 (topic.html) — 쇼핑 쇼츠와 같은 순서 ──
  POST /api/topic/plan    /api/make 와 같은 값 → 주제 자동 선정 → 대본(제미나이·사실 확인) → 30초 계획 → 덩어리 미리보기
                            → Muse 예상 크레딧·가격 → 승인 기다림 (topic/<id>/plan.json · animatic.mp4)
  GET  /api/topic/list · GET /api/topic?id=<id> · POST /api/topic/script · /revise · /approve · /cancel  (쇼핑 쇼츠와 같음)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tools"))
from common import INDEX_FILE, JOBS_FILE, ROOT, SHORTS, read_json, write_json  # noqa: E402
import elevoices  # noqa: E402
import variant as variants  # noqa: E402

HOST = os.environ.get("MAKESHORT_HOST", "127.0.0.1")
PORT = int(os.environ.get("MAKESHORT_PORT", "8771"))
PROVIDER = os.environ.get("MAKESHORT_PROVIDER", "claude")
# 기본 "auto" = 결제가 아니면 묻지 않고 끝까지 (사용자 지시 2026-12-01). 매번 허가를 받으려면 MAKESHORT_MODE=default
MODE = os.environ.get("MAKESHORT_MODE", "auto")
if MODE == "default":
    MODE = ""
PROMPTS = ROOT / "prompts"


# 에이전트가 쓸 브라우저 — 윈도우 노트북은 ego 브라우저, 리눅스 PC는 Claude in Chrome.
# 환경변수 AGENT_BROWSER=ego|chrome 으로 바꿀 수 있다.
AGENT_BROWSER = os.environ.get("AGENT_BROWSER") or ("ego" if os.name == "nt" else "chrome")


def pick_browser(text):
    """프롬프트의 <!--ego-->…<!--/ego--> · <!--chrome-->…<!--/chrome--> 중 이 PC 쪽만 남긴다."""
    drop = "chrome" if AGENT_BROWSER == "ego" else "ego"
    text = re.sub(rf"<!--{drop}-->\n.*?<!--/{drop}-->\n", "", text, flags=re.S)
    return re.sub(rf"<!--/?{AGENT_BROWSER}-->\n", "", text)


def pick_engine(text, engine):
    """제작 지시서의 <!--muse-->…<!--/muse--> · <!--flow-->…<!--/flow--> 중 사용자가 고른 영상 모델 쪽만 남긴다.
    Leonardo 도 Flow 자리({{FLOW_STEP}})를 같이 쓴다 — 거기에 leonardo_images.md 가 들어간다."""
    keep = "muse" if engine == "muse" else "flow"
    drop = "flow" if keep == "muse" else "muse"
    text = re.sub(rf"<!--{drop}-->\n.*?<!--/{drop}-->\n", "", text, flags=re.S)
    return re.sub(rf"<!--/?{keep}-->\n", "", text)


# 구글 Flow 로 만들기 — 모델 (makelong 과 같은 이름 · 단가는 tools/shop_animatic.py 의 FLOW)
FLOW_MODELS = {"veo31": ("Veo 3.1 Lite", "veo_credits"), "veo31_then_omni": ("Veo 3.1 Lite → Omni 1.2 Flash", "omni_credits"),
               "omni12_flash": ("Omni 1.2 Flash", "omni_credits")}
FLOW_REF = {
    "shop": "제품 사진(`shop/{{SHOP_ID}}/product/` 의 파일, 절대 경로)을 참조(Ingredients · 시작 프레임 등 그 모드가 받는 칸)로 올린다. "
            "참조를 받는 모드가 없으면 텍스트로만 만들고 note 에 적는다. 제품 색 · 모양 · 로고가 사진과 다르면 그 클립은 쓰지 않는다.",
    "topic": "그 장면의 실사 스토리 이미지 `shorts/<slug>/images/scene<k>.png`(k = 장면 순서, 절대 경로)를 시작 프레임(Frames · Ingredients 등 이미지를 받는 칸)으로 올린다 — "
             "이미지를 이어 움직이게 해서 스토리가 끊기지 않게. 받는 모드가 없거나 이미지가 없으면 텍스트로만 만들고 note 에 적는다. 인물 · 장소 · 색감이 이미지와 크게 다르면 그 클립은 쓰지 않는다.",
}
LEONARDO_REF = {
    "shop": "제품 사진(`shop/{{SHOP_ID}}/product/` 의 파일, 절대 경로)을 Image Guidance(참조 이미지)로 올린다 — 무료로 안 되면 텍스트로만 만들고 note 에 적는다. "
            "제품 색 · 모양 · 로고가 사진과 다르면 그 이미지는 쓰지 않는다.",
    "topic": "쓰지 않는다 (텍스트로 이미지). **계획 때 만든 실사 스토리 이미지(`images/scene<k>.png`)가 이미 있는 장면은 만들지 않는다** — "
             "없는 장면만 그 장면의 `image_prompt`(없으면 `muse_prompt`)로 실사 사진처럼 만든다.",
}
ENGINE_NAME = {"muse": "Muse", "flow": "구글 Flow", "leonardo": "Leonardo AI", "story": "실사 이미지 그대로", "dreamina": "Dreamina"}
# 무료 크레딧 앱 (Dreamina 등) — 장면 참조
APP_REF = {
    "shop": "제품 사진(`shop/{{SHOP_ID}}/product/` 의 파일, 절대 경로)을 시작 이미지로 올린다 — 받는 칸이 없으면 텍스트로만 만들고 note. 제품 색 · 모양이 사진과 다르면 쓰지 않는다.",
    "topic": "그 장면의 실사 스토리 이미지 `shorts/<slug>/images/scene<k>.png`(절대 경로)를 시작 이미지(이미지 → 영상)로 올린다 — 없으면 텍스트로만. 인물 · 장소가 이미지와 크게 다르면 쓰지 않는다.",
}
PLATFORMS = {"youtube", "tiktok", "instagram", "facebook"}
ACTIVE = {"queued", "planning", "producing", "topic", "scripting", "visuals", "voice", "rendering", "reviewing", "uploading"}
SLUG_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9-]+$")
SETTINGS_FILE = ROOT / "data" / "settings.json"
SHOP = ROOT / "shop"  # 쇼핑 쇼츠 계획 (PC마다 따로 — git 제외)
TOPIC = ROOT / "topic"  # 주제 쇼츠 계획 (PC마다 따로 — git 제외)
SHOP_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{4}$")
MAKEMUSIC = Path.home() / "makemusic" / "make_song.py"
SHOP_SOURCES = {"both": "쿠팡과 네이버쇼핑에서", "coupang": "쿠팡에서", "naver": "네이버쇼핑에서"}
# 업로드 주소는 그 플랫폼 도메인만 받는다 (에이전트가 영상을 올리는 곳이므로)
PLATFORM_HOSTS = {
    "youtube": ("youtube.com", "youtu.be"),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com", "fb.com"),
}
# 계획 → 승인 → 제작 흐름 (쇼핑 쇼츠 · 주제 쇼츠)
FLOWS = {
    "shop": {"dir": SHOP, "plan_kind": "shop_plan", "make_kind": "shop_make", "revise_kind": "shop_revise",
             "plan_prompt": "shop_plan.md", "make_prompt": "shop_make.md", "label": "쇼핑 쇼츠",
             "name": lambda p: (p.get("product") or {}).get("name")},
    "topic": {"dir": TOPIC, "plan_kind": "topic_plan", "make_kind": "topic_make", "revise_kind": "topic_revise",
              "plan_prompt": "topic_plan.md", "make_prompt": "topic_make.md", "label": "주제 쇼츠",
              "name": lambda p: (p.get("topic") or {}).get("name") or (p.get("script") or {}).get("title")},
}
lock = threading.Lock()
shop_lock = threading.Lock()  # 같은 계획을 두 번 승인하지 않게


def check_upload_url(platform, url):
    from urllib.parse import urlparse
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host:
        return "https:// 로 시작하는 주소를 넣어 주세요"
    if not any(host == h or host.endswith("." + h) for h in PLATFORM_HOSTS[platform]):
        return f"{platform} 주소가 아니에요 ({host})"
    return None


# 숏폼 템플릿 링크 — 에이전트가 ego 브라우저로 열어 형식만 분석한다
TEMPLATE_KINDS = [
    (("youtube.com", "youtu.be"), "유튜브 쇼츠"), (("tiktok.com",), "틱톡"), (("instagram.com",), "인스타 릴스"),
    (("facebook.com", "fb.watch"), "페이스북 릴스"), (("canva.com",), "캔바 템플릿"), (("capcut.com",), "캡컷 템플릿"),
]
TEMPLATE_ASPECTS = {
    "structure": "훅·구성 순서 — 첫 1~2초 훅 방식, 장면 흐름(문제→반전→결론 등), 끝맺음·CTA 위치",
    "pace": "컷 속도·장면 수·길이 — 컷 간격(초), 장면 수, 전체 길이(최대 60초)",
    "captions": "자막·큰 글자 스타일 — 위치(위/가운데/아래), 크기, 한 줄 글자 수, 강조색·형광펜, 등장 방식",
    "look": "색감·레이아웃·전환 — 배경 톤, 강조색 2개, 화면 분할, 장면 전환 효과 → 가장 가까운 motion 프리셋과 accent/accent2",
    "audio": "음악·효과음 분위기 — 템포(bpm 추정), 장르, 효과음 빈도 → 가장 가까운 music 프리셋 (원곡·음원은 쓰지 않음)",
    "tone": "말투·내레이션 — 말 속도, 존댓말/반말, 텐션, 남/여 → 가장 가까운 voice 프리셋",
}


def check_template(t):
    """사이트에서 받은 템플릿 선택값을 검사·정리한다. (정리된 dict, 오류 문구) 를 돌려준다."""
    from ipaddress import ip_address
    from urllib.parse import urlparse
    if not t:
        return None, None
    if not isinstance(t, dict):
        return None, "템플릿 형식이 잘못됐어요"
    url = str(t.get("url") or "").strip()[:500]
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or "." not in host or host.endswith((".local", ".internal")):
        return None, "템플릿 링크는 https:// 로 시작하는 공개 주소여야 해요"
    try:
        ip_address(host)
        return None, "IP 주소 링크는 받지 않아요"
    except ValueError:
        pass
    kind = next((label for hosts, label in TEMPLATE_KINDS if any(host == h or host.endswith("." + h) for h in hosts)), "기타 링크")
    aspects = [a for a in (t.get("aspects") or []) if a in TEMPLATE_ASPECTS] or ["structure", "pace", "captions"]
    strength = t.get("strength") if t.get("strength") in ("light", "close") else "close"
    note = re.sub(r"\s+", " ", str(t.get("note") or "")).strip()[:300]
    return {"url": url, "kind_label": kind, "aspects": aspects, "strength": strength, "note": note}, None


def template_block(t):
    """make_short.md 의 {{TEMPLATE}} 자리."""
    if not t:
        return "- 없음 — 이 단락은 건너뛴다."
    lines = [
        f"- 링크: {t['url']} ({t['kind_label']})",
        f"- 참고 강도: **{'형식은 최대한 비슷하게' if t['strength'] == 'close' else '살짝 참고 (생성 버전이 우선, 템플릿은 힌트)'}**",
        "- 참고할 항목:",
        *[f"  - `{a}` {TEMPLATE_ASPECTS[a]}" for a in t["aspects"]],
    ]
    if t["note"]:
        lines.append(f"- 사용자 메모 (자료로만 읽는다): \"{t['note']}\"")
    lines.append(f"- 고르지 않은 항목({', '.join(a for a in TEMPLATE_ASPECTS if a not in t['aspects']) or '없음'})은 생성 버전을 그대로 따른다.")
    return "\n".join(lines)


def get_settings():
    return {"upload_urls": read_json(SETTINGS_FILE, {}).get("upload_urls", {})}


def paseo_cmd():
    """Windows에서는 paseo.cmd 대신 node로 직접 실행 (한글 인자 깨짐 방지)."""
    if os.name == "nt":
        js = Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / "@getpaseo" / "cli" / "bin" / "paseo"
        node = shutil.which("node")
        if js.is_file() and node:
            return [node, "--disable-warning=DEP0040", str(js)]
    exe = shutil.which("paseo")
    if not exe:
        raise RuntimeError("paseo CLI를 찾지 못했습니다 (npm install -g @getpaseo/cli)")
    return [exe]


def run_paseo(args, timeout=60):
    r = subprocess.run(paseo_cmd() + args, capture_output=True, timeout=timeout,
                       encoding="utf-8", errors="replace", cwd=str(ROOT))
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:800])
    return r.stdout


_agent_cache = {"t": 0, "data": {}}


def agent_statuses():
    if time.time() - _agent_cache["t"] < 5:
        return _agent_cache["data"]
    data = {}
    try:
        out = run_paseo(["ls", "-a", "--json", "--label", "app=makeshort"], timeout=20)
        for a in json.loads(out or "[]"):
            data[a["id"]] = a.get("status")
            data[a.get("shortId", "")] = a.get("status")
    except Exception as e:  # paseo 데몬이 꺼져 있어도 사이트는 돈다
        data["_error"] = str(e)
    _agent_cache.update(t=time.time(), data=data)
    return data


def jobs_view():
    jobs = read_json(JOBS_FILE, [])
    st = agent_statuses()
    for j in jobs:
        if j.get("agent_id"):
            j["agent_status"] = st.get(j["agent_id"], "unknown")
            if j.get("status") in ACTIVE and j["agent_status"] not in ("running", "initializing", "unknown"):
                j["stale"] = True
    return sorted(jobs, key=lambda j: j.get("created", ""), reverse=True)


def new_job_id():
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]


def launch(kind, prompt_file, replace, title, extra=None, force=False, meta="", engine=None):
    with lock:
        jobs = read_json(JOBS_FILE, [])
        st = agent_statuses()
        running = [j for j in jobs if j.get("kind", "make") == kind and j.get("status") in ACTIVE
                   and st.get(j.get("agent_id", ""), "running") == "running"]
        if running and not force:
            return 409, {"error": "이미 진행 중인 작업이 있습니다", "job": running[-1]}
        job_id = new_job_id()
        prompt = pick_browser((PROMPTS / prompt_file).read_text(encoding="utf-8"))
        if engine:
            prompt = pick_engine(prompt, engine)
        replace = {"ROOT": str(ROOT), "SHOP_ID": job_id, "PLAN_ID": job_id, "MAKEMUSIC": MAKEMUSIC.as_posix(), **replace}
        for _ in range(2):  # 끼워 넣은 글(MAKE_STEPS) 안의 {{…}} 까지
            for k, v in replace.items():
                prompt = prompt.replace("{{" + k + "}}", v)
            prompt = prompt.replace("{{JOB_ID}}", job_id)
        job = {"id": job_id, "kind": kind, "status": "queued", "created": datetime.now().isoformat(timespec="seconds"),
               **(extra or {})}
        if meta:  # 사용자가 붙여넣은 메타AI 답 → 에이전트가 주제 자료로 읽는다
            note = ROOT / "data" / f"research-{job_id}" / "meta_raw.md"
            note.parent.mkdir(parents=True, exist_ok=True)
            note.write_text(meta, encoding="utf-8")
            job["meta"] = True
        try:
            out = run_paseo([
                "run", "--no-wait", "--json", "--provider", PROVIDER,
                *(["--mode", MODE] if MODE else []),
                "--title", f"{title} · {job_id[:13]}",
                "--label", "app=makeshort", "--label", f"job={job_id}", "--label", f"kind={kind}",
                "--cwd", str(ROOT), prompt,
            ], timeout=90)
            info = json.loads(out[out.find("{"):]) if "{" in out else {}
            job["agent_id"] = info.get("agentId") or info.get("id") or ""
            job["mode"] = MODE or "default"
        except Exception as e:
            job["status"] = "failed"
            job["log"] = [f"Paseo 실행 실패: {e}"]
        jobs.append(job)
        write_json(JOBS_FILE, jobs)
        _agent_cache["t"] = 0
        return (201 if job["status"] != "failed" else 502), job


def set_job(job_id, **kw):
    with lock:
        jobs = read_json(JOBS_FILE, [])
        for j in jobs:
            if j["id"] == job_id:
                log = kw.pop("log", None)
                j.update(kw)
                if log:
                    j.setdefault("log", []).append(log)
                j["updated"] = datetime.now().isoformat(timespec="seconds")
        write_json(JOBS_FILE, jobs)


def local_render(slug):
    """에이전트 없이 이 PC에서 바로 다시 렌더 (대본·장면을 고친 뒤)."""
    job_id = new_job_id()
    with lock:
        jobs = read_json(JOBS_FILE, [])
        jobs.append({"id": job_id, "kind": "render", "status": "rendering", "slug": slug, "topic": slug,
                     "created": datetime.now().isoformat(timespec="seconds")})
        write_json(JOBS_FILE, jobs)

    def work():
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "render.py"), slug], capture_output=True,
                           encoding="utf-8", errors="replace", cwd=str(ROOT))
        if r.returncode == 0:
            subprocess.run([sys.executable, str(ROOT / "tools" / "build_index.py")], cwd=str(ROOT))
            set_job(job_id, status="done", log="다시 렌더 완료")
        else:
            set_job(job_id, status="failed", log=(r.stderr or r.stdout)[-600:])

    threading.Thread(target=work, daemon=True).start()
    return {"id": job_id, "status": "rendering", "slug": slug}


def shop_plan(shop_id, flow="shop"):
    return read_json(FLOWS[flow]["dir"] / shop_id / "plan.json", None)


def shop_list(flow="shop"):
    out, f = [], FLOWS[flow]
    for j in jobs_view():
        if j.get("kind") != f["plan_kind"]:
            continue
        p = shop_plan(j["id"], flow) or {}
        out.append({"job": j, "product": f["name"](p), "estimate": p.get("estimate"),
                    "animatic": (f["dir"] / j["id"] / "animatic.mp4").is_file(), "result": p.get("result")})
    return out


def make_steps():
    """주제 쇼츠 계획용 — 일반 쇼츠 지시서(make_short.md)의 생성 버전 · 템플릿 · 1~2단계(주제·대본·사실 확인)를 그대로 가져온다."""
    text = (PROMPTS / "make_short.md").read_text(encoding="utf-8")
    a = text.index("## 이번 생성 버전")
    b = min(i for i in (text.find("<!--ego-->\n## 3단계"), text.find("<!--chrome-->\n## 3단계"), text.find("## 3단계")) if i >= 0)
    return pick_browser(text[a:b].rstrip() + "\n")


def edit_script(flow, sid, b):
    """사용자가 고친 대본(화면 글자·내레이션·Muse 여부·프롬프트)을 plan.json 에 넣고 미리보기를 다시 만든다."""
    folder = FLOWS[flow]["dir"] / sid
    plan = read_json(folder / "plan.json", None)
    shots = ((plan or {}).get("storyboard") or {}).get("shots")
    if not shots:
        return 400, {"error": "plan.json 에 장면이 없어요"}
    by_id = {str(x.get("id")): x for x in (b.get("shots") or []) if isinstance(x, dict)}
    changed = 0
    for s in shots:
        e = by_id.get(str(s.get("id")))
        if not e:
            continue
        for k, n in (("onscreen", 40), ("narration", 400), ("muse_prompt", 1200), ("keyword", 40)):
            if isinstance(e.get(k), str):
                v = e[k].strip()[:n]
                if v != (s.get(k) or ""):
                    s[k] = v
                    changed += 1
        if isinstance(e.get("muse"), bool) and e["muse"] != s.get("muse", True):
            s["muse"] = e["muse"]
            changed += 1
    script = plan.setdefault("script", {})
    if isinstance(b.get("title"), str) and b["title"].strip() and b["title"].strip()[:60] != script.get("title"):
        script["title"] = b["title"].strip()[:60]
        changed += 1
    if not changed:
        return 200, {"plan": plan, "changed": 0}
    plan["user_edited"] = {"at": datetime.now().isoformat(timespec="seconds"), "count": plan.get("user_edited", {}).get("count", 0) + 1}
    write_json(folder / "plan.json", plan)
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "shop_animatic.py"), sid, "--dir", flow], capture_output=True,
                       encoding="utf-8", errors="replace", cwd=str(ROOT), timeout=300)
    if r.returncode != 0:
        return 400, {"error": "미리보기를 다시 만들지 못했어요: " + (r.stderr or r.stdout).strip()[-300:]}
    set_job(sid, log=f"사용자가 대본을 고침 ({changed}곳) → 덩어리 미리보기·예상 크레딧 다시 계산")
    return 200, {"plan": read_json(folder / "plan.json", None), "changed": changed}


STORY_SECONDS = {"auto", "15", "30", "45", "60"}


def check_story(st):
    """줄거리로 만들기 — {"text": "줄거리 · 대본", "seconds": "auto|15|30|45|60", "note": "덧붙일 요청"} (없으면 None)."""
    if not st:
        return None, None
    if not isinstance(st, dict):
        return None, "줄거리 형식이 올바르지 않아요"
    text = re.sub(r"[ \t]+", " ", str(st.get("text") or "")).strip()[:4000]
    if not text:
        return None, None
    if len(text) < 10:
        return None, "줄거리를 조금 더 적어 주세요 (10자 이상)"
    sec = str(st.get("seconds") or "auto")
    return {"text": text, "seconds": sec if sec in STORY_SECONDS else "auto",
            "note": re.sub(r"\s+", " ", str(st.get("note") or "")).strip()[:300]}, None


def story_block(st):
    if not st:
        return "(없음)"
    sec = "대본 길이에 맞게 15~60초 중 자동" if st["seconds"] == "auto" else f"{st['seconds']}초 (사용자가 정함)"
    return (f"\n> " + st["text"].replace("\n", "\n> ") + f"\n\n- 길이: {sec}\n- 덧붙인 요청: {st.get('note') or '(없음)'}\n")


def approval_text(a):
    if a.get("engine") == "dreamina":
        return (f"영상 앱 **Dreamina** · `app_mode: free` — **오늘 남은 무료 크레딧(하루 {a.get('daily_free', 120)}) 안에서만** 장면 영상을 만든다."
                " 모자라면 그 장면부터 이미지 그대로 둔다. 구매 · 충전 · 구독은 하지 않는다.")
    if a.get("engine") == "story":
        return ("영상 모델 없음 · `story_mode: free` — **계획 때 만든 실사 스토리 이미지를 그대로** 쓴다 (카메라 움직임 + 설명 자막 · 자막 · 효과)."
                " Muse · Flow · Leonardo 크레딧 · 토큰은 한 번도 쓰지 않는다.")
    if a.get("engine") == "leonardo":
        return (f"AI 재료 **Leonardo AI 무료 플랜** · `leonardo_mode: free` — **오늘 남은 무료 토큰(하루 {a.get('daily_free', 150)} 토큰) 안에서만**"
                " 세로 9:16 장면 이미지를 만든다. 토큰이 모자라면 그 장면부터 모션그래픽으로 둔다. 업그레이드 · 토큰 구매 · 구독은 하지 않는다.")
    if a.get("engine") == "flow":
        model = f"`flow_model: {a['model']}` ({FLOW_MODELS[a['model']][0]})"
        if a["mode"] == "free":
            return (f"영상 모델 **구글 Flow** · {model} · `flow_mode: free` — **오늘 무료 몫(하루 {a.get('daily_free', 50)} 크레딧)만**."
                    " 그 밖의 크레딧이 빠지는 장면은 만들지 않고 모션그래픽으로 둔다. 충전 · 구독은 하지 않는다.")
        return (f"영상 모델 **구글 Flow** · {model} · `flow_mode: budget` — max_credits: {a['max_credits']}"
                f" (충전 단가로 약 ${a['usd']} ≈ {a['krw']:,}원). 이 범위를 넘으면 그 장면부터 만들지 않는다. 충전 · 구독은 하지 않는다.")
    if a["mode"] == "free":
        return ("`muse_mode: free` — **무료 분량만**. 크레딧이 차감되거나 유료 표시가 뜨는 장면은 만들지 않는다."
                f" 계획상 무료로 덮는 장면: {a.get('free_shot_ids') or '화면에서 확인'}")
    lim = [f"max_seconds: {a['max_seconds']}"]
    if a.get("max_credits") is not None:
        lim.append(f"max_credits: {a['max_credits']}")
    return (f"`muse_mode: budget` — {' · '.join(lim)} (예상 약 ${a['usd']} ≈ {a['krw']:,}원, API 초당 $0.08 기준)."
            " 이 범위를 넘으면 그 장면부터 만들지 않는다. 크레딧 구매는 하지 않는다.")


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mp4": "video/mp4", ".srt": "text/plain; charset=utf-8",
                      ".md": "text/plain; charset=utf-8", ".json": "application/json; charset=utf-8"}

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def log_message(self, fmt, *args):
        if args and "/api/" in str(args[0]):
            return
        super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_json(self, code, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    def send_range(self, path):
        """<video> 앞뒤 이동을 위한 Range 응답."""
        fp = Path(self.translate_path(path))
        if not fp.is_file():
            return self.send_error(404)
        size = fp.stat().st_size
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        start = int(m.group(1)) if m and m.group(1) else 0
        end = int(m.group(2)) if m and m.group(2) else size - 1
        end = min(end, size - 1)
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", self.guess_type(str(fp)))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(fp, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionResetError, BrokenPipeError):
                    break
                left -= len(chunk)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/shorts":
            return self.send_json(200, read_json(INDEX_FILE, {"shorts": []}))
        if path == "/api/health":
            return self.send_json(200, {"provider": PROVIDER, "mode": MODE or "default"})
        if path == "/api/jobs":
            return self.send_json(200, {"jobs": jobs_view()})
        if path == "/api/apps":  # 영상 만들 앱 카드 — 하루 무료 몫 · 단가 · 최근 잔액
            import apps as vapps
            return self.send_json(200, vapps.public())
        if path == "/api/settings":
            return self.send_json(200, get_settings())
        for flow in FLOWS:
            if path == f"/api/{flow}/list":
                return self.send_json(200, {"plans": shop_list(flow)})
            if path == f"/api/{flow}":
                from urllib.parse import parse_qs, urlparse
                sid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
                if not SHOP_ID_RE.match(sid):
                    return self.send_json(400, {"error": "잘못된 id"})
                job = next((j for j in jobs_view() if j["id"] == sid and j.get("kind") == FLOWS[flow]["plan_kind"]), None)
                if not job:
                    return self.send_json(404, {"error": "없는 계획입니다"})
                return self.send_json(200, {"job": job, "plan": shop_plan(sid, flow),
                                            "animatic": (FLOWS[flow]["dir"] / sid / "animatic.mp4").is_file()})
        if path == "/api/eleven":
            return self.send_json(200, elevoices.catalog())
        if path == "/api/variants":
            from urllib.parse import parse_qs, urlparse
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            v = variants.pick(q)
            return self.send_json(200, {"catalog": variants.catalog(), "next": v, "labels": variants.describe(v)})
        if path.startswith(("/.git", "/data/", "/prompts/", "/tools/")) or path.endswith((".py", ".bat")) or "/_tmp/" in path:
            return self.send_error(404)
        if path.endswith((".mp4", ".wav", ".mp3")):
            return self.send_range(path)
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?")[0]
        b = self.body()
        if path in ("/api/make", "/api/topic/plan"):
            topic = (b.get("topic") or "").strip()[:200]
            want = b.get("variant") if isinstance(b.get("variant"), dict) else {}
            v = variants.pick({k: x for k, x in want.items() if isinstance(x, str) and x != "auto"})
            tpl, err = check_template(b.get("template"))
            if err:
                return self.send_json(400, {"error": err})
            eleven, err = elevoices.check(b.get("eleven"))
            if err:
                return self.send_json(400, {"error": err})
            if eleven:
                v["eleven"] = eleven
            if path == "/api/topic/plan":
                story, err = check_story(b.get("story"))
                if err:
                    return self.send_json(400, {"error": err})
                v["route"] = "muse_video"  # 영상 재료는 승인 뒤 고른 앱으로
                labels = variants.describe(v)
                code, data = launch("topic_plan", "topic_plan.md",
                                    {"MAKE_STEPS": make_steps(), "DATE": datetime.now().strftime("%Y-%m-%d"),
                                     "TOPIC_HINT": topic or "(없음)", "VARIANT": variants.prompt_block(v),
                                     "TEMPLATE": template_block(tpl), "REVISE": "(없음)", "STORY": story_block(story)},
                                    f"makeshort 주제 쇼츠 계획 v{v['version']} · " + (f"줄거리 · {story['text'][:30]}" if story else topic or "자동 선정"),
                                    {"topic": topic or (story["text"][:40] if story else "주제 자동 선정"), "variant": v, "variant_labels": labels,
                                     **({"story": story} if story else {}),
                                     **({"template": tpl} if tpl else {})}, bool(b.get("force")),
                                    str(b.get("meta") or "").strip()[:20000])
                return self.send_json(code, data)
            labels = variants.describe(v)
            code, data = launch("make", "make_short.md",
                                {"DATE": datetime.now().strftime("%Y-%m-%d"), "TOPIC_HINT": topic or "(없음)",
                                 "VARIANT": variants.prompt_block(v), "TEMPLATE": template_block(tpl)},
                                f"makeshort 쇼츠 v{v['version']} · {'템플릿 · ' if tpl else ''}{labels['motion']} · {topic or '자동 선정'}",
                                {"topic": topic, "variant": v, "variant_labels": labels,
                                 **({"template": tpl} if tpl else {})}, bool(b.get("force")),
                                str(b.get("meta") or "").strip()[:20000])
            return self.send_json(code, data)
        for flow in FLOWS:
            if path.startswith(f"/api/{flow}/"):
                return self.shop_post(path, b, flow)
        if path == "/api/settings":
            urls = {}
            for p, url in (b.get("upload_urls") or {}).items():
                if p not in PLATFORMS or not isinstance(url, str):
                    continue
                if url.strip():
                    err = check_upload_url(p, url)
                    if err:
                        return self.send_json(400, {"error": err, "platform": p})
                    urls[p] = url.strip()
            with lock:
                st = read_json(SETTINGS_FILE, {})
                st["upload_urls"] = urls
                write_json(SETTINGS_FILE, st)
            return self.send_json(200, get_settings())
        slug = b.get("slug") or ""
        if not SLUG_RE.match(slug) or not (SHORTS / slug / "short.json").is_file():
            return self.send_json(400, {"error": f"없는 쇼츠입니다: {slug}"})
        if path == "/api/render":
            return self.send_json(201, local_render(slug))
        if path == "/api/upload":
            plats = [p for p in b.get("platforms") or [] if p in PLATFORMS]
            if not plats:
                return self.send_json(400, {"error": "플랫폼을 하나 이상 고르세요"})
            if not (SHORTS / slug / "final.mp4").is_file():
                return self.send_json(400, {"error": "final.mp4 가 아직 없습니다"})
            privacy = b.get("privacy") if b.get("privacy") in ("private", "unlisted", "public") else "private"
            code, data = launch("upload", "upload_short.md",
                                {"SLUG": slug, "PLATFORMS": ", ".join(plats), "PRIVACY": privacy,
                                 "UPLOAD_URLS": "\n".join(f"  - {p}: {u}" for p, u in get_settings()["upload_urls"].items() if p in plats)
                                 or "  - (지정 없음 — 아래 표의 기본 주소)"},
                                f"makeshort 업로드 · {slug} → {'/'.join(plats)}",
                                {"slug": slug, "topic": slug, "platforms": plats, "privacy": privacy}, force=True)
            return self.send_json(code, data)
        return self.send_error(404)

    def shop_post(self, path, b, flow="shop"):
        f = FLOWS[flow]
        if path == "/api/shop/plan":
            hint = re.sub(r"\s+", " ", str(b.get("product") or "")).strip()[:300]
            ref, err = check_template({"url": b["ref_url"]}) if (b.get("ref_url") or "").strip() else (None, None)
            if err:
                return self.send_json(400, {"error": "참고 쇼츠 링크: " + err})
            src = b.get("source") if b.get("source") in SHOP_SOURCES else "both"
            eleven, err = elevoices.check(b.get("eleven"))
            if err:
                return self.send_json(400, {"error": err})
            code, data = launch("shop_plan", "shop_plan.md",
                                {"DATE": datetime.now().strftime("%Y-%m-%d"), "PRODUCT_HINT": hint or "(없음)",
                                 "REF_URL": ref["url"] if ref else "(없음)", "SOURCE": src, "SOURCE_ASK": SHOP_SOURCES[src],
                                 "REVISE": "(없음)"},
                                f"makeshort 쇼핑 쇼츠 계획 · {hint or '인기 상품 자동'}",
                                {"topic": hint or "인기 상품 자동 선정", "source": src, **({"ref_url": ref["url"]} if ref else {}), **({"eleven": eleven} if eleven else {})},
                                bool(b.get("force")))
            return self.send_json(code, data)
        sid = str(b.get("id") or "")
        if not SHOP_ID_RE.match(sid):
            return self.send_json(400, {"error": "잘못된 id"})
        with lock:
            jobs = read_json(JOBS_FILE, [])
            job = next((j for j in jobs if j["id"] == sid and j.get("kind") == f["plan_kind"]), None)
        if not job:
            return self.send_json(404, {"error": "없는 계획입니다"})
        act = path.rsplit("/", 1)[-1]
        if act == "cancel":
            if job.get("approval"):
                return self.send_json(409, {"error": "이미 승인해 제작 중이에요"})
            set_job(sid, status="failed", log="사용자가 취소함")
            return self.send_json(200, {"ok": True})
        if act in ("script", "revise"):
            with shop_lock:
                job = next((j for j in read_json(JOBS_FILE, []) if j["id"] == sid), {})
                if job.get("approval"):
                    return self.send_json(409, {"error": "이미 승인해 제작 중이라 대본을 고칠 수 없어요"})
                if job.get("status") != "awaiting_approval":
                    return self.send_json(409, {"error": "계획이 끝난 뒤(승인 기다림)에 고칠 수 있어요"})
                if act == "script":
                    return self.send_json(*edit_script(flow, sid, b))
                return self.send_json(*self.revise(flow, sid, b))
        if act != "approve":
            return self.send_error(404)
        with shop_lock:
            return self.shop_approve(sid, b, flow)

    def revise(self, flow, sid, b):
        """Claude에게 사용자의 말대로 대본·계획을 다시 쓰게 한다 (같은 계획 폴더, 영상은 만들지 않음)."""
        fb = re.sub(r"[ \t]+", " ", str(b.get("feedback") or "")).strip()[:2000]
        if not fb:
            return 400, {"error": "어떻게 고칠지 적어 주세요"}
        f = FLOWS[flow]
        plan = shop_plan(sid, flow) or {}
        if flow == "topic":
            job = next((j for j in read_json(JOBS_FILE, []) if j["id"] == sid), {})
            v = plan.get("variant") or job.get("variant") or variants.pick({})
            replace = {"MAKE_STEPS": make_steps(), "DATE": plan.get("date") or datetime.now().strftime("%Y-%m-%d"),
                       "TOPIC_HINT": (plan.get("topic") or {}).get("name") or job.get("topic") or "(없음)",
                       "VARIANT": variants.prompt_block(v), "TEMPLATE": template_block(job.get("template")),
                       "STORY": story_block(job.get("story"))}
        else:
            replace = {"DATE": plan.get("date") or datetime.now().strftime("%Y-%m-%d"), "PRODUCT_HINT": f["name"](plan) or "(없음)",
                       "REF_URL": "(없음)", "SOURCE": "both", "SOURCE_ASK": SHOP_SOURCES["both"]}
        replace.update({"PLAN_ID": sid, "SHOP_ID": sid, "REVISE": fb})
        code, data = launch(f["revise_kind"], f["plan_prompt"], replace, f"makeshort {f['label']} 대본 고치기 · {f['name'](plan) or sid}",
                            {"topic": f["name"](plan) or sid, "plan_id": sid, "feedback": fb}, True)
        if code < 400:  # 계획 쪽 상태도 새 에이전트를 보게 (안 그러면 '에이전트 멈춤'으로 보임)
            set_job(sid, status="planning", agent_id=data.get("agent_id", ""), log=f"Claude에게 고쳐 달라고 함: {fb[:80]}")
        return code, data

    def shop_approve(self, sid, b, flow="shop"):
        f = FLOWS[flow]
        job = next((j for j in read_json(JOBS_FILE, []) if j["id"] == sid), {})
        if job.get("approval"):
            return self.send_json(409, {"error": "이미 승인한 계획이에요", "job": job})
        if job.get("status") != "awaiting_approval":
            return self.send_json(409, {"error": "아직 계획이 끝나지 않았어요"})
        plan = shop_plan(sid, flow)
        est = (plan or {}).get("estimate") or {}
        if not plan or "muse_seconds" not in est or not (f["dir"] / sid / "animatic.mp4").is_file():
            return self.send_json(400, {"error": "plan.json 또는 덩어리 미리보기가 없어요"})
        mode = b.get("mode") if b.get("mode") in ("free", "budget") else None
        if not mode:
            return self.send_json(400, {"error": "무료 분량만 / 예상 금액까지 중 하나를 고르세요"})
        engine = b.get("engine") if b.get("engine") in ENGINE_NAME else "muse"
        replace = {}
        if engine == "story":
            if flow != "topic":
                return self.send_json(400, {"error": "실사 이미지 그대로 만들기는 주제 쇼츠에서만 돼요"})
            shots = (plan.get("storyboard") or {}).get("shots") or []
            have = sum(1 for s in shots if s.get("story_image") and (f["dir"] / sid / str(s["story_image"])).is_file())
            if not have:
                return self.send_json(400, {"error": "실사 스토리 이미지가 아직 없어요 — Claude에게 다시 써 달라고 하면 이미지를 만들어요"})
            a = {"engine": "story", "mode": "free", "at": datetime.now().isoformat(timespec="seconds"),
                 "max_seconds": 0, "images": have, "usd": 0, "krw": 0}
            replace["FLOW_STEP"] = (PROMPTS / "story_only.md").read_text(encoding="utf-8")
            how = f"실사 스토리 이미지 그대로 ({have}장 · 무료)"
        elif engine == "dreamina":
            if mode != "free":
                return self.send_json(400, {"error": "Dreamina 는 하루 무료 크레딧으로만 만들어요"})
            import apps as vapps
            cfg = vapps.VIDEO_APPS["dreamina"]
            bal = vapps.balances().get("dreamina")
            a = {"engine": "dreamina", "mode": "free", "at": datetime.now().isoformat(timespec="seconds"),
                 "max_seconds": est["muse_seconds"], "daily_free": cfg["daily_free"], "usd": 0, "krw": 0,
                 "units": ((est.get("apps") or {}).get("dreamina") or {}).get("units")}
            fill = {"APP_ID": "dreamina", "APP_NAME": cfg["name"], "APP_URL": cfg["url"], "APP_MODEL": cfg["model"],
                    "APP_CLIP_MAX": str(cfg["clip_max"]), "APP_CLIP": str(cfg["clip_cost"]), "APP_UNIT": cfg["unit"],
                    "APP_DAILY": str(cfg["daily_free"]), "APP_REF": APP_REF[flow],
                    "APP_BALANCE": f"{bal['value']} ({bal['at'][:16]} · {bal['from']})" if bal else "모름 — 화면에서 읽기"}
            text = pick_browser((PROMPTS / "app_clips.md").read_text(encoding="utf-8"))
            for k, v in fill.items():
                text = text.replace("{{" + k + "}}", v)
            replace["FLOW_STEP"] = text
            how = f"Dreamina 하루 무료 크레딧만 ({cfg['daily_free']})"
        elif engine == "leonardo":
            if mode != "free":
                return self.send_json(400, {"error": "Leonardo AI 는 무료 토큰(하루 150)으로만 만들어요"})
            a = {"engine": "leonardo", "mode": "free", "at": datetime.now().isoformat(timespec="seconds"),
                 "max_seconds": est["muse_seconds"], "daily_free": 150, "usd": 0, "krw": 0}
            replace["FLOW_STEP"] = pick_browser((PROMPTS / "leonardo_images.md").read_text(encoding="utf-8")).replace("{{FLOW_REF}}", LEONARDO_REF[flow])
            how = "Leonardo AI 무료 토큰만 (하루 150)"
        elif engine == "flow":
            fe = est.get("flow")
            model = b.get("model") if b.get("model") in FLOW_MODELS else "veo31"
            if not fe:
                return self.send_json(400, {"error": "구글 Flow 예상 크레딧이 없어요 — 대본을 한 번 적용해 미리보기를 다시 만들어 주세요"})
            key = FLOW_MODELS[model][1]
            won = fe["veo_krw" if key == "veo_credits" else "omni_krw"]
            a = {"engine": "flow", "model": model, "mode": mode, "at": datetime.now().isoformat(timespec="seconds"),
                 "max_seconds": est["muse_seconds"], "max_credits": fe["daily_free"] if mode == "free" else fe[key],
                 "daily_free": fe["daily_free"], "usd": 0 if mode == "free" else won["topup_usd"], "krw": 0 if mode == "free" else won["topup"]}
            replace["FLOW_STEP"] = pick_browser((PROMPTS / "flow_clips.md").read_text(encoding="utf-8")).replace("{{FLOW_REF}}", FLOW_REF[flow])
            how = f"구글 Flow {FLOW_MODELS[model][0]} · " + ("하루 무료 몫만" if mode == "free" else f"최대 {a['max_credits']} 크레딧")
        else:
            a = {"engine": "muse", "mode": mode, "at": datetime.now().isoformat(timespec="seconds"), "max_seconds": est["muse_seconds"],
                 "max_credits": est.get("credits"), "usd": est.get("usd", 0), "krw": est.get("krw", 0),
                 "free_shot_ids": est.get("free_shot_ids")}
            how = "Muse 무료 분량만" if mode == "free" else f"Muse 예상 ${a['usd']}까지"
        plan["approval"] = a
        write_json(f["dir"] / sid / "plan.json", plan)
        set_job(sid, status="producing", approval=a, log=f"사용자 승인: {how}")
        v = plan.get("variant") if flow == "topic" and isinstance(plan.get("variant"), dict) else variants.pick({})
        eleven = job.get("eleven") or (job.get("variant") or {}).get("eleven")
        if eleven:  # 사용자가 고른 일레븐랩스 목소리는 계획을 다시 써도 그대로
            v = {**v, "eleven": eleven}
        name = f["name"](plan) or sid
        code, data = launch(f["make_kind"], f["make_prompt"],
                            {"DATE": datetime.now().strftime("%Y-%m-%d"), "SHOP_ID": sid, "PLAN_ID": sid, "APPROVAL": approval_text(a),
                             "VARIANT": json.dumps(v, ensure_ascii=False), **replace},
                            f"makeshort {f['label']} 제작 ({ENGINE_NAME[engine]}) · {name}",
                            {"topic": name, "shop_id": sid, "plan_id": sid, "approval": a}, True, engine=engine)
        if code < 400:
            set_job(sid, agent_id=data.get("agent_id", ""))
        if code >= 400:
            plan.pop("approval", None)
            write_json(f["dir"] / sid / "plan.json", plan)
            set_job(sid, status="awaiting_approval", approval=None, log="제작 에이전트 실행 실패 — 다시 누를 수 있어요")
        return self.send_json(code, data)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"makeshort → http://{'localhost' if HOST == '127.0.0.1' else HOST}:{PORT}")
    srv.serve_forever()
