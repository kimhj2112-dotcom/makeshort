"""일레븐랩스 목소리 목록 · 가격 · 음성 만들기. makeshort 와 makelong 이 같은 파일을 쓴다 (고치면 양쪽에 복사).

목록: tools/eleven_voices.json (2026-12-31 에 받아 둔 한국어 라이브러리 + 기본 목소리).
      API 키가 있으면 지금 목록 · 목소리별 요금 배율 · 남은 크레딧을 받아 덮어쓴다 (1시간 기억).
키:   환경변수 ELEVENLABS_API_KEY → 윈도우는 사용자 환경변수(레지스트리), 리눅스는 ~/.config/environment.d/elevenlabs.conf
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.elevenlabs.io/v1"
DATA = Path(__file__).with_name("eleven_voices.json")
KEY_FILE = Path.home() / ".config" / "environment.d" / "elevenlabs.conf"
ID_RE = re.compile(r"^[A-Za-z0-9]{16,40}$")
DEFAULT_MODEL = "eleven_multilingual_v2"
# 가격 — https://elevenlabs.io/pricing · /pricing/api (2026-12-31 확인). credits = 글자당 크레딧
MODELS = {
    "eleven_multilingual_v2": {"label": "Multilingual v2 (기본)", "credits": 1.0, "usd_per_1k": 0.08},
    "eleven_v4": {"label": "v4 (최신)", "credits": 1.0, "usd_per_1k": 0.08},
    "eleven_flash_v2_5": {"label": "Flash v2.5 (반값)", "credits": 0.5, "usd_per_1k": 0.04},
}
PLANS = [
    {"id": "free", "label": "무료", "usd": 0, "credits": 10000}, {"id": "starter", "label": "Starter", "usd": 6, "credits": 30000},
    {"id": "creator", "label": "Creator", "usd": 22, "credits": 121000}, {"id": "pro", "label": "Pro", "usd": 99, "credits": 600000},
]
KRW_PER_USD = 1450
_lock = threading.Lock()
_cache = {"t": 0.0, "key": None, "data": None}


class VoiceError(RuntimeError):
    """일레븐랩스가 거절함 — code: HTTP 상태."""

    def __init__(self, msg, code=0):
        super().__init__(msg)
        self.code = code


def api_key():
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if key:
        return key
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                return str(winreg.QueryValueEx(k, "ELEVENLABS_API_KEY")[0]).strip()
        except OSError:
            return ""
    try:
        m = re.search(r"^ELEVENLABS_API_KEY=(.*)$", KEY_FILE.read_text(encoding="utf-8"), re.M)
        return m[1].strip().strip("\"'") if m else ""
    except OSError:
        return ""


def call(path, key, body=None, timeout=180):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"xi-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _static():
    return json.loads(DATA.read_text(encoding="utf-8"))


def _row(v, free):
    lab = {k.lower(): x for k, x in (v.get("labels") or {}).items()}
    get = lambda k: v.get(k) or lab.get(k) or ""
    return {"id": v["voice_id"], "name": " ".join(v["name"].split()), "gender": get("gender"), "age": get("age"), "use_case": get("use_case"),
            "lang": get("language"), "desc": " ".join((v.get("description") or "").split())[:200], "preview": v.get("preview_url") or "",
            "free": free, "rate": v.get("rate"), "fiat_rate": v.get("fiat_rate"), "owner": v.get("public_owner_id") or ""}


def _live(key):
    """내 계정 목소리 + 한국어 라이브러리 (최대 500개)."""
    out = {}
    for page in range(5):
        d = json.loads(call(f"/shared-voices?page_size=100&page={page}&language=ko&include_custom_rates=true&sort=usage_character_count_1y", key, timeout=20))
        for v in d.get("voices", []):
            out[v["voice_id"]] = _row(v, False)
        if not d.get("has_more"):
            break
    for v in json.loads(call("/voices", key, timeout=20)).get("voices", []):
        mine = v.get("category") != "professional"  # 기본(premade) · 내가 만든 목소리는 무료 플랜에서도 API 로 쓴다
        out[v["voice_id"]] = {**_row(v, mine), **{k: x for k, x in out.get(v["voice_id"], {}).items() if x not in (None, "")}}
    return list(out.values())


def catalog(refresh=False):
    """사이트에 보낼 목록 — 키 값은 넣지 않는다."""
    key = api_key()
    with _lock:
        if _cache["data"] and _cache["key"] == key and not refresh and time.time() - _cache["t"] < (3600 if _cache["data"]["live"] else 60):
            return _cache["data"]
        st = _static()
        data = {"voices": st["voices"], "date": st["date"], "live": False, "key": bool(key), "account": None, "error": "",
                "models": MODELS, "default_model": DEFAULT_MODEL, "plans": PLANS, "krw_per_usd": KRW_PER_USD}
        if key:
            try:
                live = _live(key)
                ids = {v["id"] for v in live}
                data.update(voices=live + [v for v in st["voices"] if v["id"] not in ids], live=True, date=time.strftime("%Y-%m-%d"))
            except (OSError, ValueError, KeyError) as e:
                data["error"] = f"지금 목록을 받지 못해 저장해 둔 목록을 보여 드려요 ({getattr(e, 'code', '') or type(e).__name__})"
            try:
                s = json.loads(call("/user/subscription", key, timeout=20))
                data["account"] = {"tier": s.get("tier", ""), "used": s.get("character_count", 0), "limit": s.get("character_limit", 0)}
            except (OSError, ValueError):
                pass  # 키에 사용량 읽기 권한이 없을 수 있다
        _cache.update(t=time.time(), key=key, data=data)
        return data


def check(choice):
    """사이트에서 고른 {voice_id, model} 검사 → (저장할 값 | None, 오류). 이름은 목록에서 가져온다 (에이전트 지시문에 들어가므로)."""
    if not choice:
        return None, None
    if not isinstance(choice, dict) or not ID_RE.match(str(choice.get("voice_id") or "")):
        return None, "일레븐랩스 목소리 선택이 잘못됐어요"
    v = next((x for x in catalog()["voices"] if x["id"] == choice["voice_id"]), None)
    if not v:
        return None, "목록에 없는 일레븐랩스 목소리예요. 새로고침한 뒤 다시 골라 주세요"
    name = re.sub(r"[^\w\s.,()&'–—-]", "", v["name"]).strip()[:60] or v["id"]
    model = choice.get("model") if choice.get("model") in MODELS else DEFAULT_MODEL
    return {"voice_id": v["id"], "name": name, "gender": v["gender"], "model": model, "paid_plan": not v["free"]}, None


def _message(e):
    raw = e.read().decode("utf-8", "replace")
    try:
        d = json.loads(raw).get("detail")
        return (d.get("status") or d.get("code") or "", d.get("message") or raw) if isinstance(d, dict) else ("", str(d))
    except (ValueError, AttributeError):
        return "", raw


def _add_from_library(voice_id, name, key):
    """라이브러리 목소리를 내 목소리에 담는다 (담아야 API 로 쓸 수 있는 경우). 담긴 id 를 돌려준다."""
    v = next((x for x in catalog()["voices"] if x["id"] == voice_id), {})
    if not v.get("owner"):
        return None
    return json.loads(call(f"/voices/add/{v['owner']}/{voice_id}", key, {"new_name": name[:60]}))["voice_id"]


def synth(text, choice, speed=1.0, settings=None):
    """고른 목소리 그대로 mp3 를 만든다. 안 되면 VoiceError — 다른 유료 목소리로 몰래 바꾸지 않는다."""
    key = api_key()
    if not key:
        raise VoiceError("ELEVENLABS_API_KEY 가 이 PC에 없습니다", 401)
    model, vid, added = choice.get("model") or DEFAULT_MODEL, choice["voice_id"], False
    body = {"text": text, "model_id": model}
    if model != "eleven_v4":  # v4 는 설정값 체계가 달라 기본값으로 둔다
        body["voice_settings"] = {**(settings or {}), "speed": speed}
    while True:
        try:
            return call(f"/text-to-speech/{urllib.parse.quote(vid)}?output_format=mp3_44100_128", key, body)
        except urllib.error.HTTPError as e:
            status, msg = _message(e)
            if not added and (e.code == 404 or "voice_not_found" in status):
                added = True
                try:
                    new = _add_from_library(vid, choice.get("name") or vid, key)
                except urllib.error.HTTPError as e2:
                    raise VoiceError(f"목소리를 내 계정에 담지 못했습니다: {_message(e2)[1][:200]}", e2.code) from e2
                if new:
                    vid = new
                    continue
            hint = " (라이브러리 목소리는 유료 플랜 Starter 이상에서만 API 로 쓸 수 있습니다)" if e.code in (402, 403) and choice.get("paid_plan") else ""
            raise VoiceError(f"HTTP {e.code} {msg[:200]}{hint}", e.code) from e
