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
  POST /api/render   {"slug": "..."}                                → 이 PC에서 render.py 다시 실행 (대본 고친 뒤)
  GET  /api/settings  플랫폼별 내 업로드 주소
  POST /api/settings  {"upload_urls": {"youtube": "https://studio.youtube.com/channel/.../videos/upload", ...}}
  POST /api/upload   {"slug": "...", "platforms": ["youtube", ...], "privacy": "private"}
                     → Paseo로 업로드 에이전트 실행 (ego 브라우저, 로그인된 계정)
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
PLATFORMS = {"youtube", "tiktok", "instagram", "facebook"}
ACTIVE = {"queued", "topic", "scripting", "visuals", "voice", "rendering", "reviewing", "uploading"}
SLUG_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9-]+$")
SETTINGS_FILE = ROOT / "data" / "settings.json"
# 업로드 주소는 그 플랫폼 도메인만 받는다 (에이전트가 영상을 올리는 곳이므로)
PLATFORM_HOSTS = {
    "youtube": ("youtube.com", "youtu.be"),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com", "fb.com"),
}
lock = threading.Lock()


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


def launch(kind, prompt_file, replace, title, extra=None, force=False, meta=""):
    with lock:
        jobs = read_json(JOBS_FILE, [])
        st = agent_statuses()
        running = [j for j in jobs if j.get("kind", "make") == kind and j.get("status") in ACTIVE
                   and st.get(j.get("agent_id", ""), "running") == "running"]
        if running and not force:
            return 409, {"error": "이미 진행 중인 작업이 있습니다", "job": running[-1]}
        job_id = new_job_id()
        prompt = pick_browser((PROMPTS / prompt_file).read_text(encoding="utf-8")).replace("{{JOB_ID}}", job_id)
        for k, v in replace.items():
            prompt = prompt.replace("{{" + k + "}}", v)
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
        if path == "/api/settings":
            return self.send_json(200, get_settings())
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
        if path == "/api/make":
            topic = (b.get("topic") or "").strip()[:200]
            want = b.get("variant") if isinstance(b.get("variant"), dict) else {}
            v = variants.pick({k: x for k, x in want.items() if isinstance(x, str) and x != "auto"})
            labels = variants.describe(v)
            tpl, err = check_template(b.get("template"))
            if err:
                return self.send_json(400, {"error": err})
            code, data = launch("make", "make_short.md",
                                {"DATE": datetime.now().strftime("%Y-%m-%d"), "TOPIC_HINT": topic or "(없음)",
                                 "VARIANT": variants.prompt_block(v), "TEMPLATE": template_block(tpl)},
                                f"makeshort 쇼츠 v{v['version']} · {'템플릿 · ' if tpl else ''}{labels['motion']} · {topic or '자동 선정'}",
                                {"topic": topic, "variant": v, "variant_labels": labels,
                                 **({"template": tpl} if tpl else {})}, bool(b.get("force")),
                                str(b.get("meta") or "").strip()[:20000])
            return self.send_json(code, data)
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


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"makeshort → http://{'localhost' if HOST == '127.0.0.1' else HOST}:{PORT}")
    srv.serve_forever()
