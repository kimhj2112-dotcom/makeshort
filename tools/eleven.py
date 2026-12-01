"""일레븐랩스로 내레이션 만들기 → shorts/<slug>/narration_override.mp3

  python tools/eleven.py <slug>              short.json variant.voice 에 맞는 목소리로
  python tools/eleven.py <slug> --voice Brian
  python tools/eleven.py --list               내 계정에서 쓸 수 있는 목소리 목록

API 키는 환경변수 ELEVENLABS_API_KEY 에서만 읽는다 (코드·파일·노트에 적지 않는다).
키가 없으면 종료 코드 2 → 에이전트는 ego 브라우저(elevenlabs.io, 로그인된 계정)로 만들거나 edge-tts 로 넘어간다.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import SHORTS, read_json, write_json  # noqa: E402
from variant import VOICES  # noqa: E402

API = "https://api.elevenlabs.io/v1"
MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")


def call(path, key, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body else None,
                                 headers={"xi-api-key": key, "Content-Type": "application/json"},
                                 method="POST" if body else "GET")
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def api_key():
    """환경변수 → 없으면 Windows 사용자 환경변수(레지스트리)에서 바로 읽는다.
    setx 로 등록한 직후에도 서버·Paseo 를 다시 켜지 않아도 되게."""
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                key = str(winreg.QueryValueEx(k, "ELEVENLABS_API_KEY")[0]).strip()
        except OSError:
            key = ""
    return key


def candidates(voices, want_names, version):
    """원하는 이름 순서대로, 그다음 계정 기본(premade) 목소리를 버전 번호로 돌려 가며."""
    by_name = {v["name"].split()[0].lower(): v for v in voices}
    out = [by_name[n.lower()] for n in want_names if n.lower() in by_name]
    base = [v for v in voices if v.get("category") == "premade"] or voices
    if base:
        k = version % len(base)
        out += [v for v in base[k:] + base[:k] if v not in out]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--voice", help="목소리 이름 (계정의 목소리 목록 기준)")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    key = api_key()
    if not key:
        print("ELEVENLABS_API_KEY 없음 → ego 브라우저(elevenlabs.io) 또는 edge-tts 로 대신하세요")
        sys.exit(2)
    try:
        voices = json.loads(call("/voices", key)).get("voices", [])
    except urllib.error.HTTPError as e:
        print(f"목소리 목록 실패: HTTP {e.code}")
        sys.exit(3)
    if a.list or not a.slug:
        for v in voices:
            print(f"{v['name']:<28} {v.get('labels', {})}")
        return
    folder = SHORTS / a.slug
    short = read_json(folder / "short.json", None)
    if not short:
        sys.exit(f"{folder / 'short.json'} 없음")
    var = short.get("variant") or {}
    preset = VOICES.get(var.get("voice"), VOICES["bright_f"])
    want = [a.voice] if a.voice else preset["eleven"]["names"]
    cands = candidates(voices, want, int(var.get("version") or 0))
    if not cands:
        sys.exit("쓸 수 있는 목소리가 없습니다")
    text = " ".join(sc["narration"].strip() for sc in short["scenes"])
    body = {"text": text, "model_id": MODEL,
            "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.35,
                               "use_speaker_boost": True, "speed": preset.get("speed", 1.0)}}
    mp3, skipped = None, []
    for voice in cands[:6]:
        try:
            mp3 = call(f"/text-to-speech/{voice['voice_id']}?output_format=mp3_44100_128", key, body)
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:300]
            if e.code in (402, 403) and "quota" not in msg.lower():
                # 무료 계정은 라이브러리 목소리(예: Yeonhee)를 API로 못 쓴다 → 다음 후보
                skipped.append(f"{voice['name'].split()[0]}({e.code})")
                continue
            print(f"음성 생성 실패: HTTP {e.code} {msg}")  # 크레딧 부족(quota) 등 → edge-tts 로 넘어간다
            sys.exit(4)
    if mp3 is None:
        print(f"음성 생성 실패: 후보 목소리 모두 사용 불가 {skipped}")
        sys.exit(4)
    (folder / "narration_override.mp3").write_bytes(mp3)
    var["voice_used"] = {"engine": "elevenlabs", "name": voice["name"], "model": MODEL, **({"skipped": skipped} if skipped else {})}
    short["variant"] = var
    write_json(folder / "short.json", short)
    print(f"일레븐랩스 {voice['name']} → {folder / 'narration_override.mp3'} ({len(text)}자)" + (f" · 건너뜀 {skipped}" if skipped else ""))


if __name__ == "__main__":
    main()
