"""short.json → 내레이션 · 배경음 · 자막(srt) · 모션그래픽 · final.mp4 (1080×1920 · 30fps · 30초)

사용:
  python tools/render.py <slug>                  전체 렌더
  python tools/render.py <slug> --still 3.2      3.2초 장면을 still.png 로 (확인용)
  python tools/render.py <slug> --voice ko-KR-InJoonNeural

- 내레이션: edge-tts (무료 · 키 필요 없음). shorts/<slug>/narration_override.mp3 가 있으면 그 파일을 쓴다
  (예: 일레븐랩스 Yeonhee로 직접 만든 음성). API 키는 코드·파일에 적지 않는다.
- 영상 클립 토큰(힉스필드·Veo)이 없을 때를 위한 **자체 모션그래픽**이 기본이다.
  장면 배경 이미지가 있으면(`scenes[i].image` 또는 images/scene{i+1}.png) 켄번스로 깔고 그 위에 그래픽을 얹는다.
- `"overlay": "captions"` (주제 쇼츠 · 실사 스토리): 실사 이미지·영상을 장면 `camera` 대로 움직여 그대로 보여 주고,
  위에는 설명 자막(onscreen) · 자막 · 효과(줌 펀치 · 컷 섬광 · 전환 · 그레인)만 얹는다 — 모션그래픽 도형은 그리지 않는다.
- 배경음은 코드로 직접 합성한다 → 저작권 걱정 없음.
"""
import argparse
import asyncio
import math
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).parent))
from common import FPS, H, SHORTS, TARGET_SEC, W, ffmpeg_exe, read_json, write_json  # noqa: E402

SR = 44100
DEFAULT_VOICE = "ko-KR-SunHiNeural"
# (경로, ttc 안 번호) — 윈도우는 맑은 고딕/본고딕, 리눅스는 Noto Sans CJK (ttc 1번 = KR)
if os.name == "nt":
    FONT_FILES = {
        True: [("C:/Windows/Fonts/NotoSansKR-Bold.ttf", 0), ("C:/Windows/Fonts/malgunbd.ttf", 0)],
        False: [("C:/Windows/Fonts/NotoSansKR-Medium.ttf", 0), ("C:/Windows/Fonts/malgun.ttf", 0)],
    }
else:
    _N = "/usr/share/fonts/opentype/noto/NotoSansCJK-"
    FONT_FILES = {
        True: [(_N + "Bold.ttc", 1), ("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", 0)],
        False: [(_N + "Medium.ttc", 1), (_N + "Regular.ttc", 1), ("/usr/share/fonts/truetype/nanum/NanumGothic.ttf", 0)],
    }
_fonts = {}


def font(size, bold=True):
    key = (size, bold)
    if key not in _fonts:
        for f, idx in FONT_FILES[bold]:
            if Path(f).is_file():
                _fonts[key] = ImageFont.truetype(f, size, index=idx)
                break
        else:
            _fonts[key] = ImageFont.load_default(size)
    return _fonts[key]


def hex2rgb(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_back(x):
    x = clamp(x)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


# ───────────────────────── 오디오 ─────────────────────────
def decode(path):
    r = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1",
                        "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


async def _tts(text, voice, rate, mp3, pitch="+0Hz"):
    import edge_tts
    com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    audio, words = bytearray(), []
    async for ch in com.stream():
        if ch["type"] == "audio":
            audio += ch["data"]
        elif ch["type"] == "WordBoundary":
            words.append([ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7, ch["text"]])
    mp3.write_bytes(bytes(audio))
    return words


def trim(sig, words, thr=0.012):
    idx = np.where(np.abs(sig) > thr)[0]
    if not len(idx):
        return sig, words
    a, b = max(0, idx[0] - int(0.03 * SR)), min(len(sig), idx[-1] + int(0.08 * SR))
    off = a / SR
    return sig[a:b], [[max(0, s - off), max(0, e - off), w] for s, e, w in words]


def restore_punct(words, text):
    """edge-tts 단어 경계에는 문장 부호가 빠져 있다 → 원문에서 찾아 붙인다 (자막 끊는 자리용)."""
    pos = 0
    for w in words:
        k = text.find(w[2], pos)
        if k < 0:
            continue
        pos = k + len(w[2])
        m = re.match(r"[.,?!…~]+", text[pos:])
        if m:
            w[2] += m.group(0)
            pos += len(m.group(0))
    return words


def tts_scenes(scenes, voice, rate_pct, tmp, pitch="+0Hz"):
    out = []
    for i, sc in enumerate(scenes):
        mp3 = tmp / f"s{i + 1}.mp3"
        words = asyncio.run(_tts(sc["narration"], voice, f"{rate_pct:+d}%", mp3, pitch))
        sig, words = trim(decode(mp3), restore_punct(words, sc["narration"]))
        out.append((sig, words))
    return out


MUSIC = {  # variant.py MUSICS 와 짝 — 직접 합성하므로 저작권 없음
    "lofi": {"bpm": 100, "chords": [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]], "pad": "sine",
             "arp": [0, 1, 2, 1], "kick": "four", "hat": "8th", "snare": False, "bass": None},
    "synthwave": {"bpm": 116, "chords": [[50, 53, 57], [46, 50, 53], [53, 57, 60], [48, 52, 55]], "pad": "saw",
                  "arp": [0, 1, 2, 1, 0, 2, 1, 2], "kick": "four", "hat": "8th", "snare": True, "bass": "saw8"},
    "ambient": {"bpm": 72, "chords": [[48, 52, 55, 59], [45, 48, 52, 55], [41, 45, 48, 52], [43, 47, 50, 53]],
                "pad": "soft", "arp": [0, 2, 3, 1], "kick": None, "hat": None, "snare": False, "bass": None},
    "house": {"bpm": 124, "chords": [[48, 52, 55], [43, 47, 50], [45, 48, 52], [41, 45, 48]], "pad": "stab",
              "arp": None, "kick": "four", "hat": "off", "snare": True, "bass": "off"},
    "trap": {"bpm": 140, "chords": [[53, 56, 60], [49, 53, 56], [56, 60, 63], [51, 55, 58]], "pad": "sine",
             "arp": [2, 1, 0, 1], "kick": "trap", "hat": "roll", "snare": "half", "bass": "808"},
}


def _osc(kind, f, tt):
    ph = 2 * np.pi * f * tt
    if kind == "saw":  # 배음 몇 개로 만든 부드러운 톱니
        return sum(np.sin(ph * k) / k for k in range(1, 7)) * 0.6
    if kind == "soft":
        return np.sin(ph) + 0.25 * np.sin(ph * 2.001)
    return np.sin(ph) + 0.5 * np.sin(2 * np.pi * f * 1.003 * tt)


def synth_bgm(total, preset="lofi", seed=7):
    """프리셋별 배경음: 패드 + 아르페지오 + 베이스 + 드럼 (직접 합성)."""
    P = MUSIC.get(preset, MUSIC["lofi"])
    rng = np.random.default_rng(seed)
    n = int(total * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    beat = 60 / P["bpm"]
    bar = beat * 4
    midi = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
    shift = int(rng.integers(-2, 3))  # 같은 프리셋도 버전마다 조성이 조금 다르게

    def add(a0, seg):
        a1 = min(n, a0 + len(seg))
        if 0 <= a0 < n:
            out[a0:a1] += seg[: a1 - a0]

    for ci in range(int(total / bar) + 1):
        ch = [m + shift for m in P["chords"][ci % len(P["chords"])]]
        s0, s1 = int(ci * bar * SR), min(n, int((ci + 1) * bar * SR))
        if s0 >= n:
            break
        tt = t[s0:s1] - ci * bar
        if P["pad"] == "stab":  # 하우스 코드 스탭 (오프비트)
            for k in range(4):
                a0 = s0 + int((k + 0.5) * beat * SR)
                ta = np.arange(int(0.22 * SR)) / SR
                add(a0, 0.05 * np.exp(-ta * 10) * sum(_osc("saw", midi(m + 12), ta) for m in ch))
        else:
            atk = 1.2 if P["pad"] == "soft" else 0.6
            env = np.minimum(1, tt / atk) * np.minimum(1, (bar - tt) / 0.5 + 0.2)
            for m in ch:
                out[s0:s1] += (0.035 if P["pad"] == "saw" else 0.06) * env * _osc(P["pad"], midi(m), tt)
        if P["arp"]:
            div = beat / 2 if P["bpm"] < 130 else beat / 4
            for k in range(int(bar / div)):
                note = ch[P["arp"][k % len(P["arp"])] % len(ch)] + 12
                ta = np.arange(int(0.35 * SR)) / SR
                add(s0 + int(k * div * SR), 0.045 * np.exp(-ta * (5 if P["pad"] == "soft" else 9))
                    * (np.sin(2 * np.pi * midi(note) * ta) + 0.3 * np.sin(4 * np.pi * midi(note) * ta)))
        if P["bass"]:
            root = ch[0] - 12
            if P["bass"] == "808":
                for k in (0, 2.5):
                    ta = np.arange(int(beat * 1.4 * SR)) / SR
                    f = midi(root - 12) * (1 + 0.5 * np.exp(-ta * 40))
                    add(s0 + int(k * beat * SR), 0.28 * np.exp(-ta * 1.6) * np.tanh(2.5 * np.sin(2 * np.pi * np.cumsum(f) / SR)))
            else:
                offs = [k + 0.5 for k in range(4)] if P["bass"] == "off" else [k / 2 for k in range(8)]
                for k in offs:
                    ta = np.arange(int(beat * 0.45 * SR)) / SR
                    add(s0 + int(k * beat * SR), 0.09 * np.exp(-ta * 6) * _osc("saw", midi(root), ta))
    nb = int(total / beat) + 1
    for b in range(nb):
        k0 = int(b * beat * SR)
        if k0 >= n:
            break
        kick = P["kick"]
        if kick == "four" or (kick == "trap" and (b % 4 == 0 or b % 8 == 3)):
            tk = np.arange(int(0.18 * SR)) / SR
            add(k0, 0.32 * np.exp(-tk * 22) * np.sin(2 * np.pi * (48 + 90 * np.exp(-tk * 30)) * tk))
        snare_on = (P["snare"] is True and b % 2 == 1) or (P["snare"] == "half" and b % 4 == 2)
        if snare_on:
            m = int(0.16 * SR)
            nz = rng.standard_normal(m).astype(np.float32)
            add(k0, 0.12 * nz * np.exp(-np.arange(m) / SR * 25))
        hat = P["hat"]
        hits = {"8th": [0.5], "off": [0.5], "roll": [0, 0.25, 0.5, 0.75] if b % 4 == 3 else [0, 0.5]}.get(hat, [])
        for h in hits:
            h0 = k0 + int(h * beat * SR)
            m = int(0.04 * SR)
            if h0 < n:
                noise = np.diff(rng.standard_normal(m).astype(np.float32), prepend=0)
                add(h0, (0.04 if hat == "off" else 0.03) * noise * np.exp(-np.arange(m) / SR * 90))
    return out


def synth_bgm_legacy(total, bpm=100, seed=7):
    """예전 로파이 배경음 (호환용)."""
    rng = np.random.default_rng(seed)
    n = int(total * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    beat = 60 / bpm
    bar = beat * 4
    midi = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
    chords = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]  # Am F C G
    for ci in range(int(total / bar) + 1):
        ch = chords[ci % 4]
        s0, s1 = int(ci * bar * SR), min(n, int((ci + 1) * bar * SR))
        if s0 >= n:
            break
        tt = t[s0:s1] - ci * bar
        env = np.minimum(1, tt / 0.6) * np.minimum(1, (bar - tt) / 0.5 + 0.2)
        for m in ch:
            f = midi(m)
            out[s0:s1] += 0.06 * env * (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 1.003 * tt))
        # 아르페지오 (8분음표)
        arp = [ch[0] + 12, ch[1] + 12, ch[2] + 12, ch[1] + 12]
        for k in range(8):
            a0 = s0 + int(k * beat / 2 * SR)
            a1 = min(n, a0 + int(0.35 * SR))
            if a0 >= n:
                break
            ta = t[a0:a1] - t[a0]
            f = midi(arp[k % 4])
            out[a0:a1] += 0.05 * np.exp(-ta * 9) * (np.sin(2 * np.pi * f * ta) + 0.3 * np.sin(4 * np.pi * f * ta))
    for b in range(int(total / beat) + 1):
        k0 = int(b * beat * SR)
        if k0 >= n:
            break
        k1 = min(n, k0 + int(0.18 * SR))
        tk = t[k0:k1] - t[k0]
        out[k0:k1] += 0.32 * np.exp(-tk * 22) * np.sin(2 * np.pi * (48 + 90 * np.exp(-tk * 30)) * tk)
        h0 = k0 + int(beat / 2 * SR)
        h1 = min(n, h0 + int(0.04 * SR))
        if h0 < n:
            noise = rng.standard_normal(h1 - h0).astype(np.float32)
            noise = np.diff(noise, prepend=0)
            out[h0:h1] += 0.03 * noise * np.exp(-np.arange(h1 - h0) / SR * 90)
    return out


def whoosh(dur=0.4, seed=3):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    x = rng.standard_normal(n).astype(np.float32)
    # 점점 밝아지는 노이즈 (간단한 1차 필터 계수 변화)
    y = np.zeros(n, dtype=np.float32)
    acc = 0.0
    for i in range(n):
        a = 0.05 + 0.6 * (i / n)
        acc += a * (x[i] - acc)
        y[i] = acc
    env = np.sin(np.pi * np.arange(n) / n) ** 2
    return y * env * 0.25


def write_wav(path, stereo):
    pcm = (np.clip(stereo, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ───────────────────────── 타임라인 ─────────────────────────
def chunk_words(words, text, start, end, max_chars=11):
    """단어 경계 → 자막 덩어리 [(시작, 끝, 글)]."""
    if not words:
        toks = text.split()
        chunks, cur = [], ""
        for tk in toks:
            if cur and len((cur + tk).replace(" ", "")) > max_chars:
                chunks.append(cur)
                cur = tk
            else:
                cur = (cur + " " + tk).strip()
        if cur:
            chunks.append(cur)
        tot = sum(len(c) for c in chunks) or 1
        res, t0 = [], start
        for c in chunks:
            d = (end - start) * len(c) / tot
            res.append([t0, t0 + d, c])
            t0 += d
        return res
    # 문장 부호로 먼저 묶고, 긴 묶음은 글자 수가 고르게 몇 덩어리로 나눈다
    groups, cur = [], []
    for wd in words:
        cur.append(wd)
        if re.search(r"[.?!,…]$", wd[2]):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    res = []
    for g in groups:
        remaining = sum(len(w[2]) for w in g)
        parts = max(1, math.ceil(remaining / (max_chars + 3)))
        piece, acc = [], 0
        for k, wd in enumerate(g):
            piece.append(wd)
            acc += len(wd[2])
            if parts > 1 and k < len(g) - 1 and acc >= remaining / parts - 1:
                res.append([start + piece[0][0], start + piece[-1][1], " ".join(w[2] for w in piece)])
                remaining -= acc
                parts -= 1
                piece, acc = [], 0
        if piece:
            res.append([start + piece[0][0], start + piece[-1][1], " ".join(w[2] for w in piece)])
    for i in range(len(res) - 1):  # 틈 없이 다음 자막까지 유지
        res[i][1] = res[i + 1][0]
    return res


def clean_caption(s):
    return re.sub(r"[.,]+$", "", s.strip()).replace(", ", " ")


def srt_time(x):
    ms = int(round(x * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def fit_tempo(sig, target_sec, max_speed=1.25):
    """일레븐랩스 등 통째 내레이션이 길면 음높이 그대로 빠르게 (ffmpeg atempo)."""
    cur = len(sig) / SR
    if cur <= target_sec:
        return sig, 1.0
    speed = min(max_speed, cur / target_sec)
    r = subprocess.run([ffmpeg_exe(), "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                        "-filter:a", f"atempo={speed:.4f}", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-"],
                       input=sig.astype(np.float32).tobytes(), capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32).copy(), speed


def music_track(short, folder, total):
    """AI로 만든 음악 파일이 있으면 그걸, 없으면 프리셋 합성. 반환: (신호, 설명)."""
    v = short.get("variant") or {}
    cands = [v.get("music_file"), "music/bgm.mp3", "music/bgm.wav", "music/bgm.m4a"]
    for c in cands:
        if c and (folder / c).is_file():
            sig = decode(folder / c)
            if len(sig) < SR:
                continue
            need = int(total * SR)
            reps = int(math.ceil(need / len(sig)))
            return np.tile(sig, reps)[:need].astype(np.float32), f"file:{c}"
    preset = v.get("music", "lofi")
    return synth_bgm(total, preset, seed=int(v.get("seed", 7))), f"synth:{preset}"


def build_audio(short, folder, voice, pitch="+0Hz"):
    tmp = folder / "_tmp"
    tmp.mkdir(exist_ok=True)
    scenes = short["scenes"]
    total = TARGET_SEC
    lead, gap, outro_min = 0.2, 0.22, 1.6
    override = folder / "narration_override.mp3"
    if override.is_file():
        sig = trim(decode(override), [])[0]
        sig, speed = fit_tempo(sig, total - outro_min - lead)
        short["override_speed"] = round(speed, 3)
        text_len = [max(1, len(s["narration"].replace(" ", ""))) for s in scenes]
        cuts = np.cumsum([0] + text_len) / sum(text_len) * len(sig)
        clips = [(sig[int(cuts[i]):int(cuts[i + 1])], []) for i in range(len(scenes))]
        gap = 0.0
    else:
        rate = int(short.get("tts_rate", 6))
        for _ in range(4):
            clips = tts_scenes(scenes, voice, rate, tmp, pitch)
            speech = sum(len(c[0]) for c in clips) / SR + lead + gap * (len(clips) - 1)
            if speech <= total - outro_min or rate >= 40:
                break
            rate = min(40, rate + int(math.ceil((speech / (total - outro_min) - 1) * 100)) + 2)
        short["tts_rate"] = rate
    speech = sum(len(c[0]) for c in clips) / SR + lead + gap * (len(clips) - 1)
    spare = total - outro_min - speech
    if spare > 0 and len(clips) > 1:  # 여유 시간은 장면 사이 숨 고르기로 (최대 0.35초)
        gap += min(0.35, spare / (len(clips) - 1))

    narr = np.zeros(int(total * SR), dtype=np.float32)
    timeline, captions, t = [], [], lead
    for i, (sig, words) in enumerate(clips):
        s0 = int(t * SR)
        seg = sig[: max(0, len(narr) - s0)]
        narr[s0:s0 + len(seg)] += seg
        dur = len(sig) / SR
        timeline.append({"speech_start": round(t, 3), "speech_end": round(t + dur, 3)})
        for c in chunk_words(words, scenes[i]["narration"], t, t + dur):
            captions.append({"start": round(c[0], 3), "end": round(c[1], 3), "text": clean_caption(c[2]), "scene": i})
        t += dur + gap
    # 장면 창: 말 시작 직전 ~ 다음 장면 직전
    for i, sc in enumerate(timeline):
        sc["start"] = 0.0 if i == 0 else round(sc["speech_start"] - gap / 2, 3)
    for i, sc in enumerate(timeline):
        sc["end"] = timeline[i + 1]["start"] if i + 1 < len(timeline) else total
    if captions:
        captions[-1]["end"] = min(total, captions[-1]["end"] + 0.6)

    peak = float(np.max(np.abs(narr))) or 1.0
    narr = narr / peak * 0.92
    bgm, short["_music"] = music_track(short, folder, total)
    bgm = bgm / (float(np.max(np.abs(bgm))) or 1) * 0.92 * 10 ** (-17 / 20)
    # 말할 때 배경음을 살짝 낮춘다 (사이드체인)
    env = np.convolve(np.abs(narr), np.ones(2205) / 2205, mode="same")
    duck = 1 - 0.45 * np.clip(env / 0.08, 0, 1)
    bgm *= duck
    n = len(bgm)
    fade = np.ones(n, dtype=np.float32)
    fade[: int(0.4 * SR)] = np.linspace(0, 1, int(0.4 * SR))
    fade[-int(1.5 * SR):] = np.linspace(1, 0, int(1.5 * SR))
    bgm *= fade
    sfx = np.zeros(n, dtype=np.float32)
    wh = whoosh()
    for sc in timeline[1:]:
        a = int(max(0, sc["start"] - 0.2) * SR)
        sfx[a:a + len(wh)] += wh[: max(0, n - a)]
    mix = narr + bgm + sfx
    stereo = np.stack([mix, mix * 0.98 + np.roll(bgm, 220) * 0.02], axis=1)
    stereo /= max(1.0, float(np.max(np.abs(stereo))) / 0.97)
    write_wav(folder / "audio.wav", stereo)
    write_wav(folder / "narration.wav", np.stack([narr, narr], axis=1))
    # 프레임별 음량 (파형 모션용)
    hop = SR // FPS
    frames = int(total * FPS)
    rms = np.array([float(np.sqrt(np.mean(narr[k * hop:(k + 1) * hop] ** 2) + 1e-9)) for k in range(frames)])
    rms = rms / (rms.max() or 1)
    with open(folder / "captions.srt", "w", encoding="utf-8") as f:
        for k, c in enumerate(captions, 1):
            f.write(f"{k}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n\n")
    return timeline, captions, rms


# ───────────────────────── 그림 재료 ─────────────────────────
def wrap(text, fnt, max_w, max_lines=3):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if fnt.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines if len(lines) <= max_lines else None


def rich_line(draw, x, y, line, kw, fnt, fill, kw_fill, stroke=0, stroke_fill=(0, 0, 0, 255)):
    """키워드만 색을 바꿔 한 줄을 그리고 키워드 사각형을 돌려준다."""
    rects, parts = [], re.split(f"({re.escape(kw)})", line) if kw else [line]
    for p in parts:
        if not p:
            continue
        is_kw = bool(kw) and p == kw
        w = fnt.getlength(p)
        draw.text((x, y), p, font=fnt, fill=kw_fill if is_kw else fill, stroke_width=stroke, stroke_fill=stroke_fill)
        if is_kw:
            rects.append((x, y, x + w))
        x += w
    return rects


def text_layer(text, kw, max_w, sizes, fill, kw_fill, stroke=0, line_gap=1.18, max_lines=2):
    for size in sizes:
        fnt = font(size)
        lines = wrap(text, fnt, max_w, max_lines)
        if lines:
            break
    else:
        fnt = font(sizes[-1])
        lines = wrap(text, fnt, max_w, 4) or [text]
    lh = int(size * line_gap)
    lw = max(fnt.getlength(ln) for ln in lines)
    pad = stroke + 20
    img = Image.new("RGBA", (int(lw) + pad * 2, lh * len(lines) + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    kw_rects = []
    for i, ln in enumerate(lines):
        x = pad + (lw - fnt.getlength(ln)) / 2
        y = pad + i * lh
        for (x0, yy, x1) in rich_line(d, x, y, ln, kw, fnt, fill, kw_fill, stroke):
            kw_rects.append((x0, yy + size * 0.62, x1, yy + size * 1.12))
    return img, kw_rects


def blob_sprite(color, size=760):
    small = Image.new("RGBA", (size // 4, size // 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(small)
    m = size // 16
    d.ellipse((m, m, size // 4 - m, size // 4 - m), fill=color[:3] + (150,))
    small = small.filter(ImageFilter.GaussianBlur(size // 28))
    return small.resize((size, size), Image.BICUBIC)


def gradient(top, bottom):
    a = np.linspace(0, 1, H)[:, None, None]
    arr = (np.array(top)[None, None, :3] * (1 - a) + np.array(bottom)[None, None, :3] * a).astype(np.uint8)
    arr = np.repeat(arr, W, axis=1)
    img = Image.fromarray(arr, "RGB").convert("RGBA")
    # 비네트
    yy, xx = np.mgrid[0:H:8, 0:W:8]
    r = np.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H / 2) / (H * 0.62)) ** 2)
    v = (np.clip(r - 0.55, 0, 1) * 200).astype(np.uint8)
    vig = Image.fromarray(v, "L").resize((W, H), Image.BILINEAR)
    black = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    black.putalpha(vig)
    img.alpha_composite(black)
    return img.convert("RGB")


def dot_grid(step=72):
    img = Image.new("RGBA", (W, H + step), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for y in range(0, H + step, step):
        for x in range(step // 2, W, step):
            d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(255, 255, 255, 34))
    return img, step


def fade_layer(layer, alpha):
    if alpha >= 0.999:
        return layer
    out = layer.copy()
    out.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    return out


def scaled(layer, s):
    if abs(s - 1) < 0.004:
        return layer
    return layer.resize((max(1, int(layer.width * s)), max(1, int(layer.height * s))), Image.BICUBIC)


def paste_center(frame, layer, cx, cy, alpha=1.0, scale=1.0):
    lay = fade_layer(scaled(layer, scale), alpha)
    x, y = int(cx - lay.width / 2), int(cy - lay.height / 2)
    # 화면 밖으로 나가는 부분 자르기
    sx, sy = max(0, -x), max(0, -y)
    ex, ey = min(lay.width, W - x), min(lay.height, H - y)
    if ex <= sx or ey <= sy:
        return
    if sx or sy or ex < lay.width or ey < lay.height:
        lay = lay.crop((sx, sy, ex, ey))
    frame.paste(lay, (x + sx, y + sy), lay)


# ───────────────────────── 실사 스토리 이미지 카메라 (render · 덩어리 미리보기 공용) ─────────────────────────
CAM_MARGIN = 1.3  # 이미지를 화면보다 30% 크게 깔아 둬야 이동(pan·tilt)할 여유가 생긴다
CAMERAS = ["static", "zoom_in", "push_in", "zoom_out", "pan_left", "pan_right", "tilt_up", "tilt_down",
           "orbit", "shake", "pop", "slide_in"]


def cover(src, w, h, margin=CAM_MARGIN):
    """화면(w×h)의 margin 배를 꽉 채우게 키운 이미지."""
    s = max(w * margin / src.width, h * margin / src.height)
    return src.convert("RGB").resize((max(1, int(src.width * s)), max(1, int(src.height * s))), Image.LANCZOS)


def camera(motion, p, lt=0.0):
    """카메라 움직임 → (z, ox, oy). z=1 이면 깔아 둔 이미지 전체, 클수록 확대. ox·oy 는 남는 여백 안에서 -1~1."""
    e = ease_out(p)
    return {
        "static": (1.08 + 0.04 * p, 0, 0), "zoom_in": (1.0 + 0.18 * e, 0, 0), "push_in": (1.0 + 0.3 * e, 0, 0),
        "zoom_out": (1.25 - 0.25 * e, 0, 0), "pan_left": (1.12, 0.9 - 1.8 * e, 0), "pan_right": (1.12, -0.9 + 1.8 * e, 0),
        "tilt_up": (1.12, 0, 0.9 - 1.8 * e), "tilt_down": (1.12, 0, -0.9 + 1.8 * e),
        "orbit": (1.14, 0.8 * math.sin(p * math.pi * 2), 0.2 * math.cos(p * math.pi * 2)),
        "shake": (1.12, 0.12 * math.sin(lt * 40), 0.09 * math.cos(lt * 33)),
        "pop": (1.22 - 0.14 * ease_back(min(1.0, p * 3)), 0, 0), "slide_in": (1.12, -0.9 + 0.9 * ease_out(min(1.0, p * 2.5)), 0),
    }.get(motion, (1.08 + 0.04 * p, 0, 0))


def camera_crop(img, motion, p, lt, w, h, punch=1.0):
    """cover() 로 깐 이미지를 카메라대로 잘라 w×h 로. punch>1 이면 그만큼 더 당긴다 (컷 직후 줌 펀치)."""
    z, ox, oy = camera(motion, clamp(p), lt)
    z = max(1.0, z * punch)
    cw, ch = min(img.width, w * CAM_MARGIN / z), min(img.height, h * CAM_MARGIN / z)
    cx = img.width / 2 + ox * (img.width - cw) / 2
    cy = img.height / 2 + oy * (img.height - ch) / 2
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return img.resize((w, h), Image.BILINEAR, box=box)


# ───────────────────────── 모션 (장면별 그래픽) ─────────────────────────
# motionzip(~/motionzip, AI 모션그래픽 프롬프트 모음)의 카테고리를 코드로 옮겼다:
#   타이포그래피(키네틱 · 타이핑+노란 바 · 고무도장) · 인포그래픽(막대 · 선 그래프 · 슬롯 숫자 · 진행 바 · 지도 경로 · 타임라인)
#   파티클(플렉서스 · 컨페티) · 배경 루프(점 격자 물결 · 신스웨이브 바닥) · 타이틀(로워서드 · 브래킷 리빌)
# 화면을 가리지 않게 — 모든 장면 그래픽은 위쪽 **무대(y 220~900)** 안에서만 그린다.
#   큰 글자(y≈1060) · 자막(y≈1420) · 유튜브 버튼 자리는 비워 두고, 화면 가운데 큰 원 같은 덩어리는 쓰지 않는다.
#   배경에 이미지 · 영상이 있으면 무대 그림을 작은 카드(왼쪽 위)로 줄여 그림을 가리지 않는다.
MOTIFS = ["line", "nodes", "checklist", "typing", "map"]
CX, CY = W // 2, 600
ST_Y, SH = 220, 680           # 무대: 화면 y 220 ~ 900
SX, SY = W // 2, SH // 2       # 무대 안 가운데 (모션 함수는 무대 좌표로 그린다)


def _c(col, a):
    return tuple(col[:3]) + (int(max(0, min(255, a))),)


def _ctext(d, x, y, s, size, fill, stroke=0, bold=True, anchor="mm"):
    f = font(size, bold)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=(10, 10, 18, 255))
    return f.getlength(s)


def _fit(s, max_w, sizes):
    for z in sizes:
        if font(z).getlength(s) <= max_w:
            return z
    return sizes[-1]


def _big(sc, ctx):
    return str(sc.get("big") or ctx["big"][min(len(ctx["big"]) - 1, sc.get("_i", 0))])


def _items(sc, n=4):
    """장면의 목록 — items 가 있으면 그것, 없으면 화면 글자를 · , / 로 나눈 것."""
    it = [str(x).strip()[:14] for x in (sc.get("items") or []) if str(x).strip()]
    if not it:
        parts = [p.strip() for p in re.split(r"[·,/|]| 그리고 ", sc.get("onscreen") or "") if p.strip()]
        it = parts if len(parts) >= 2 else []
    return it[:n]


def _number(s):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s or "")
    if not m:
        return None
    raw = m.group(0)
    return {"raw": raw, "val": float(raw.replace(",", "")), "dec": len(raw.split(".")[1]) if "." in raw else 0,
            "pre": s[:m.start()], "post": s[m.end():], "comma": "," in raw}


def _fmt(n, v):
    return f"{v:,.{n['dec']}f}" if n["comma"] else f"{v:.{n['dec']}f}"


def _brackets(d, x0, y0, x1, y1, col, k=1.0, L=60, w=8):
    """네 모서리 브래킷 (가운데는 비운다). k<1 이면 바깥에서 날아든다."""
    o = 140 * (1 - k)
    for sx, sy, x, y in ((1, 1, x0 - o, y0 - o), (-1, 1, x1 + o, y0 - o), (1, -1, x0 - o, y1 + o), (-1, -1, x1 + o, y1 + o)):
        d.line((x, y, x + sx * L, y), fill=col, width=w)
        d.line((x, y, x, y + sy * L), fill=col, width=w)


def _pill(d, x, y, s, size, bg, fg, anchor="l"):
    f = font(size)
    w = f.getlength(s) + size * 1.2
    h = size * 1.7
    x0 = x if anchor == "l" else x - w / 2 if anchor == "m" else x - w
    d.rounded_rectangle((x0, y, x0 + w, y + h), h / 2, fill=bg)
    d.text((x0 + size * 0.6, y + h / 2), s, font=f, fill=fg, anchor="lm")
    return x0, x0 + w


# ── 타이틀 · 타이포그래피 ──
def motif_hook(d, lt, t, ctx, sc):
    """첫 장면 — 큰 숫자/단어가 쾅 꽂히고(비트 훅 타이포) 모서리 브래킷이 닫히며 옆으로 속도선이 흐른다."""
    big = _big(sc, ctx)
    k = ease_out(lt / 0.22)
    rng = np.random.default_rng(3)
    for j in range(16):  # 속도선 (좌우 가장자리 쪽이 진하게)
        y = 70 + j * 36
        ln = rng.uniform(140, 380)
        x = (t * 1100 * rng.uniform(0.6, 1.5) + rng.uniform(0, W)) % (W + 500) - 250
        edge = min(1.0, abs(x + ln / 2 - SX) / 420)
        d.line((x, y, x + ln, y), fill=_c(ctx["accent"] if j % 3 else ctx["cyan"], 40 + 110 * edge), width=5)
    size = _fit(big, 900, [210, 180, 150, 120, 96])
    s = int(size * (1 + 0.6 * (1 - k)))
    _ctext(d, SX + 8, SY + 40 + 8, big, s, (0, 0, 0, int(140 * k)))
    tw = _ctext(d, SX, SY + 40, big, s, (255, 255, 255, int(255 * k)), stroke=6)
    hw, hh = max(260, tw / 2 + 50), size * 0.62
    _brackets(d, SX - hw, SY + 40 - hh, SX + hw, SY + 40 + hh, _c(ctx["accent"], 255), ease_back(lt / 0.45))
    if lt > 0.3:  # 아래 강조 바 (타이핑 + 노란 바)
        q = ease_out((lt - 0.3) / 0.4)
        d.rounded_rectangle((SX - hw, SY + 40 + hh + 26, SX - hw + 2 * hw * q, SY + 40 + hh + 40), 7, fill=(255, 216, 77, 255))
    if int(t * 3) % 2 == 0 or lt > 1.5:  # 깜빡이는 배지 (무대 맨 위)
        _pill(d, SX, 0, ctx.get("badge", "지금 뜨는 AI"), 40, (255, 255, 255, 240), ctx["accent2"], anchor="m")


def motif_ring(d, lt, t, ctx, sc):
    """핵심 단어 하나 — 브래킷 리빌 + 빛 스윕 (빛 스윕 로고 리빌 · 모서리 프레임)."""
    big = _big(sc, ctx)
    size = _fit(big, 860, [170, 140, 120, 96, 80])
    p = ease_out(lt / 0.6)
    tw = _ctext(d, SX, SY, big, size, (255, 255, 255, int(255 * p)), stroke=4)
    hw, hh = max(220, tw / 2 + 60), size * 0.7
    _brackets(d, SX - hw, SY - hh, SX + hw, SY + hh, _c(ctx["accent"], 230), ease_back(lt / 0.5), L=70)
    sw = (lt * 900) % (2 * hw + 600) - 300  # 빛 스윕 — 글자 위를 지나가는 사선 띠
    x = SX - hw + sw
    d.polygon([(x, SY - hh), (x + 70, SY - hh), (x + 10, SY + hh), (x - 60, SY + hh)], fill=(255, 255, 255, 50))
    for k in range(21):  # 아래 눈금자
        xx = SX - 400 + k * 40
        hgt = 26 if k % 5 == 0 else 12
        on = k / 20 <= p
        d.line((xx, SY + hh + 60, xx, SY + hh + 60 + hgt), fill=_c(ctx["accent2"] if on else (255, 255, 255), 220 if on else 60), width=4)


def motif_stamp(d, lt, t, ctx, sc):
    """고무도장 쾅 — 오른쪽 위에 비스듬한 도장이 찍히고 잉크가 튄다 (고무도장 · 배지 팝)."""
    lab = str(sc.get("stamp") or sc.get("big") or "팩트체크")[:8]
    q = clamp(lt / 0.2)
    s = 2.2 - 1.2 * ease_out(q)
    shake = 10 * math.sin(lt * 60) * (1 - clamp((lt - 0.2) / 0.3)) if lt > 0.2 else 0
    cx, cy = SX + 170 + shake, SY - 40
    f = font(int(86 * s))
    w, h = f.getlength(lab) + 70 * s, 140 * s
    a = int(235 * q)
    ang = math.radians(-12)
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    rot = [(cx + x * math.cos(ang) - y * math.sin(ang), cy + x * math.sin(ang) + y * math.cos(ang)) for x, y in pts]
    d.polygon(rot, outline=_c(ctx["accent"], a), width=max(2, int(10 * s)))
    inner = [(cx + (x * 0.9) * math.cos(ang) - (y * 0.82) * math.sin(ang), cy + (x * 0.9) * math.sin(ang) + (y * 0.82) * math.cos(ang)) for x, y in pts]
    d.polygon(inner, outline=_c(ctx["accent"], a * 0.6), width=max(1, int(4 * s)))
    d.text((cx, cy), lab, font=f, fill=_c(ctx["accent"], a), anchor="mm")
    if lt > 0.2:  # 잉크 튐
        rng = np.random.default_rng(9)
        for _ in range(26):
            r = rng.uniform(w * 0.4, w * 0.75)
            th = rng.uniform(0, 2 * math.pi)
            rr = rng.uniform(3, 9)
            x, y = cx + math.cos(th) * r, cy + math.sin(th) * r * 0.55
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=_c(ctx["accent"], 160 * (1 - clamp((lt - 1.5) / 1.0)) + 60))
    for k, it in enumerate(_items(sc, 3)):  # 왼쪽 아래에 근거 칩
        qq = ease_back((lt - 0.5 - 0.15 * k) / 0.35)
        if qq > 0:
            _pill(d, 70 - 200 * (1 - clamp(qq)), SY + 130 + k * 92, "✓ " + it, 38, (255, 255, 255, int(225 * clamp(qq))), (20, 20, 30, 255))


def motif_typing(d, lt, t, ctx, sc):
    """검색창에 키워드가 한 글자씩 쳐지고 노란 바가 자라며 결과 칩이 뜬다 (타이핑 + 노란 바 · 홀로그램 스캔)."""
    kw = str(sc.get("keyword") or sc.get("big") or sc.get("onscreen") or "AI")[:16]
    n = int(clamp(lt / 0.9) * len(kw) + 0.999)
    y = SY - 150
    d.rounded_rectangle((90, y, W - 90, y + 130), 65, fill=(255, 255, 255, 235))
    d.ellipse((130, y + 38, 184, y + 92), outline=ctx["accent2"], width=8)
    d.line((176, y + 86, 200, y + 110), fill=ctx["accent2"], width=10)
    f = font(62)
    shown = kw[:n]
    d.text((230, y + 65), shown, font=f, fill=(20, 20, 30, 255), anchor="lm")
    if int(t * 2.5) % 2 == 0 or n < len(kw):
        cx = 230 + f.getlength(shown) + 8
        d.rectangle((cx, y + 30, cx + 6, y + 100), fill=ctx["accent"])
    if lt > 1.0:
        q = ease_out((lt - 1.0) / 0.4)
        d.rounded_rectangle((230, y + 112, 230 + (f.getlength(kw) + 10) * q, y + 124), 6, fill=(255, 216, 77, 255))
    its = _items(sc, 3) or [f"{kw} 뜻", f"{kw} 최신", f"{kw} 반응"]
    for k, it in enumerate(its):  # 검색 결과 줄
        q = ease_out((lt - 1.2 - 0.18 * k) / 0.35)
        if q <= 0:
            continue
        yy = y + 180 + k * 104
        d.rounded_rectangle((110, yy, W - 110, yy + 84), 22, fill=(255, 255, 255, int(40 * q)), outline=_c(ctx["cyan"], 120 * q), width=2)
        d.text((150 + 40 * (1 - q), yy + 42), f"{k + 1}  {it}", font=font(42, False), fill=(255, 255, 255, int(230 * q)), anchor="lm")


def motif_quote(d, lt, t, ctx, sc):
    """인용 — 큰 따옴표가 왼쪽 위에, 말한 사람 로워서드 바가 무대 아래에서 밀려 들어온다 (에디토리얼 로워서드)."""
    p = ease_out(lt / 0.4)
    _ctext(d, 120, 110 + 30 * (1 - p), "“", 300, _c(ctx["accent"], 230 * p), anchor="lm")
    _ctext(d, W - 120, SH - 250 - 30 * (1 - p), "”", 300, _c(ctx["accent2"], 160 * p), anchor="rm")
    who = str(sc.get("who") or sc.get("source_label") or sc.get("keyword") or "")[:22]
    if who:
        q = ease_out((lt - 0.35) / 0.45)
        x = 70 - 700 * (1 - q)
        y = SH - 150
        f = font(46)
        w = f.getlength(who) + 90
        d.rectangle((x, y, x + 16, y + 100), fill=ctx["accent"])
        d.rectangle((x + 16, y, x + 16 + w, y + 100), fill=(10, 10, 18, 220))
        d.text((x + 50, y + 50), who, font=f, fill=(255, 255, 255, 255), anchor="lm")
    for k in range(3):  # 말하는 점
        a = 0.5 + 0.5 * math.sin(t * 6 - k)
        d.ellipse((SX - 60 + k * 50, SY - 12, SX - 36 + k * 50, SY + 12), fill=(255, 255, 255, int(60 + 150 * a)))


# ── 인포그래픽 ──
def motif_bars(d, lt, t, ctx, sc):
    """세로 막대가 하나씩 자라고 위로 빛나는 화살표가 오른다 (성장 그래프). trend: down 이면 마지막만 뚝."""
    rng = np.random.default_rng(5 + sc.get("_i", 0))
    down = sc.get("trend") == "down"
    hs = sorted(rng.uniform(0.55, 0.95, 5)) if down else sorted(rng.uniform(0.25, 0.7, 5))
    hs[-1] = 0.2 if down else 1.0
    bw, gap, base, top = 118, 46, SH - 40, 420
    x0 = SX - (5 * bw + 4 * gap) / 2
    d.line((x0 - 30, base, x0 + 5 * bw + 4 * gap + 30, base), fill=(255, 255, 255, 120), width=4)
    tips = []
    for k, hgt in enumerate(hs):
        p = ease_back((lt - 0.1 * k) / 0.6)
        h = top * hgt * max(0, p)
        x = x0 + k * (bw + gap)
        col = ctx["accent"] if k == 4 else (255, 255, 255, 60 + k * 30)
        if h > 4:
            d.rounded_rectangle((x, base - h, x + bw, base), 16, fill=col)
        tips.append((x + bw / 2, base - h - 30))
    q = clamp((lt - 0.5) / 0.6)
    if q > 0:  # 화살표 선
        m = max(2, int(q * len(tips)))
        d.line([p_ for p_ in tips[:m]], fill=_c(ctx["cyan"], 230), width=7, joint="curve")
        ex, ey = tips[m - 1]
        d.polygon([(ex, ey - 26), (ex - 22, ey + 10), (ex + 22, ey + 10)], fill=ctx["cyan"])
    if lt > 0.9:
        lab = sc.get("big") or ("DOWN" if down else "UP")
        _ctext(d, tips[-1][0], tips[-1][1] - 60, str(lab), 58, _c(ctx["accent"], 255 * ease_out((lt - 0.9) / 0.3)))


def motif_hbars(d, lt, t, ctx, sc):
    """가로 순위 막대 — 왼쪽 정렬로 한 줄씩 자란다. items 가 이름표, 1위는 강조색."""
    its = _items(sc, 4) or ["1위", "2위", "3위", "4위"]
    rng = np.random.default_rng(21 + sc.get("_i", 0))
    vals = sorted(rng.uniform(0.35, 0.85, len(its)), reverse=True)
    vals[0] = 1.0
    rh, gap = 96, 44
    y0 = SY - (len(its) * rh + (len(its) - 1) * gap) / 2
    for k, (it, v) in enumerate(zip(its, vals)):
        p = ease_out((lt - 0.12 * k) / 0.7)
        y = y0 + k * (rh + gap)
        d.text((80, y - 6), it, font=font(38), fill=(255, 255, 255, int(220 * clamp(p * 2))), anchor="ls")
        full = (W - 260) * v
        d.rounded_rectangle((80, y, 80 + full, y + rh - 30), 16, fill=(255, 255, 255, 26))
        if p > 0:
            d.rounded_rectangle((80, y, 80 + max(20, full * p), y + rh - 30), 16, fill=ctx["accent"] if k == 0 else _c(ctx["accent2"], 200))
        if k == 0 and lt > 0.8:
            lab = str(sc.get("big") or "1위")
            _ctext(d, 80 + full + 20, y + (rh - 30) / 2, lab, 52, (255, 216, 77, 255), anchor="lm")


def motif_line(d, lt, t, ctx, sc):
    """선 그래프가 왼쪽에서 오른쪽으로 그려지고 끝점이 깜빡이며 값이 뜬다."""
    down = sc.get("trend") == "down"
    rng = np.random.default_rng(7 + sc.get("_i", 0))
    n = 9
    ys = np.cumsum(rng.uniform(-0.25, 1.0, n))
    ys = (ys - ys.min()) / max(1e-6, ys.max() - ys.min())
    if down:
        ys = ys[::-1]
    x0, x1, yb, yt = 80, W - 120, SH - 70, 90
    for k in range(5):  # 옅은 격자
        yy = yt + k * (yb - yt) / 4
        d.line((x0, yy, x1, yy), fill=(255, 255, 255, 24), width=2)
    pts = [(x0 + k * (x1 - x0) / (n - 1), yb - y * (yb - yt)) for k, y in enumerate(ys)]
    p = clamp(lt / 1.2)
    m = p * (n - 1)
    seg = pts[:int(m) + 1]
    if int(m) < n - 1:
        a, b = pts[int(m)], pts[int(m) + 1]
        f_ = m - int(m)
        seg = seg + [(a[0] + (b[0] - a[0]) * f_, a[1] + (b[1] - a[1]) * f_)]
    if len(seg) >= 2:
        d.polygon(seg + [(seg[-1][0], yb), (x0, yb)], fill=_c(ctx["accent"], 40))
        d.line(seg, fill=_c(ctx["accent"], 90), width=22, joint="curve")
        d.line(seg, fill=_c(ctx["accent"], 255), width=8, joint="curve")
    ex, ey = seg[-1]
    r = 16 + 6 * math.sin(t * 8)
    d.ellipse((ex - r, ey - r, ex + r, ey + r), fill=(255, 255, 255, 255))
    if p >= 1:
        lab = str(sc.get("big") or ("▼" if down else "▲"))
        _pill(d, min(ex - 20, W - 340), max(0, ey - 110), lab, 44, ctx["accent2"], (255, 255, 255, 255))


def motif_counter(d, lt, t, ctx, sc):
    """슬롯머신 숫자 — 자리마다 타일이 돌다가 왼쪽부터 차례로 멈춘다."""
    src = _big(sc, ctx)
    n = _number(src)
    digits = n["raw"] if n else src[:4]
    pre, post = (n["pre"], n["post"]) if n else ("", "")
    tw, th, gap = 120, 180, 14
    cells = list(digits)
    total = len(cells) * (tw + gap) - gap
    fw = font(80)
    x = SX - (total + fw.getlength(pre) + fw.getlength(post)) / 2
    if pre:
        d.text((x, SY), pre, font=fw, fill=(255, 255, 255, 230), anchor="lm")
        x += fw.getlength(pre) + 10
    f = font(130)
    for k, ch in enumerate(cells):
        stop = 0.35 + 0.22 * k
        d.rounded_rectangle((x, SY - th / 2, x + tw, SY + th / 2), 20, fill=(255, 255, 255, 30), outline=_c(ctx["accent"], 200), width=4)
        if ch.isdigit() and lt < stop:
            roll = (lt * 28 + k * 3) % 10
            off = (roll - int(roll)) * th
            for dd in (0, 1):
                v = (int(roll) + dd) % 10
                d.text((x + tw / 2, SY + dd * th - off), str(v), font=f, fill=(255, 255, 255, 160), anchor="mm")
        else:
            bounce = 12 * math.sin(clamp((lt - stop) / 0.2) * math.pi) if ch.isdigit() else 0
            d.text((x + tw / 2, SY - bounce), ch, font=f, fill=(255, 255, 255, 255), anchor="mm")
        x += tw + gap
    if post:
        d.text((x + 6, SY), post, font=fw, fill=(255, 216, 77, 255), anchor="lm")
    d.rectangle((60, SY - th / 2 - 2, W - 60, SY - th / 2 + 2), fill=(255, 255, 255, 20))
    d.rectangle((60, SY + th / 2 - 2, W - 60, SY + th / 2 + 2), fill=(255, 255, 255, 20))


def motif_progress(d, lt, t, ctx, sc):
    """진행 바 — 마디로 된 막대가 목표 퍼센트까지 차오르고 숫자가 따라 오른다."""
    n = _number(sc.get("big") or sc.get("onscreen") or "")
    goal = clamp((n["val"] / 100) if n and n["val"] <= 100 else 0.72)
    p = ease_out(lt / 1.3) * goal
    x0, x1, y = 80, W - 80, SY + 20
    segs = 20
    sw = (x1 - x0) / segs
    for k in range(segs):
        on = (k + 1) / segs <= p + 1e-6
        d.rounded_rectangle((x0 + k * sw + 4, y, x0 + (k + 1) * sw - 4, y + 90), 10,
                            fill=ctx["accent"] if on else (255, 255, 255, 34))
    cur = (n["val"] if n else goal * 100) * (p / goal if goal else 0)
    txt = (_fmt(n, cur) if n else f"{cur:.0f}") + "%"
    hx = x0 + (x1 - x0) * p
    _ctext(d, hx, y - 80, txt, 92, (255, 255, 255, 255), stroke=4)
    d.polygon([(hx - 18, y - 22), (hx + 18, y - 22), (hx, y - 2)], fill=(255, 216, 77, 255))
    for v, lab in ((0, "0"), (0.5, "50"), (1, "100")):
        _ctext(d, x0 + (x1 - x0) * v, y + 140, lab, 34, (255, 255, 255, 140), bold=False)


def motif_timeline(d, lt, t, ctx, sc):
    """타임라인 — 가로 선 위로 마디가 차례로 튀어나오고 표시가 앞으로 간다 (연도 · 단계)."""
    its = _items(sc, 4)
    if not its:
        yrs = sorted(set(re.findall(r"(?:19|20)\d\d", (sc.get("narration") or "") + (sc.get("onscreen") or ""))))
        its = yrs[:4] if len(yrs) >= 2 else ["지금", "1년 뒤", "3년 뒤"]
    n = len(its)
    x0, x1, y = 110, W - 110, SY
    p = ease_out(lt / 1.4)
    d.line((x0, y, x1, y), fill=(255, 255, 255, 60), width=6)
    d.line((x0, y, x0 + (x1 - x0) * p, y), fill=ctx["accent"], width=8)
    for k, it in enumerate(its):
        x = x0 + (x1 - x0) * (k / max(1, n - 1))
        q = ease_back((lt - 0.2 - 0.3 * k) / 0.35)
        if q <= 0:
            continue
        r = 22 * clamp(q, 0, 1.2)
        last = k == n - 1
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 216, 77, 255) if last else (255, 255, 255, 240))
        up = k % 2 == 0
        d.line((x, y + (-30 if up else 30), x, y + (-80 if up else 80)), fill=(255, 255, 255, 120), width=3)
        _ctext(d, x, y + (-130 if up else 130), it, _fit(it, 230, [48, 40, 34]), _c((255, 255, 255), 255 * clamp(q)))
    mx = x0 + (x1 - x0) * p
    d.polygon([(mx, y - 46), (mx - 16, y - 70), (mx + 16, y - 70)], fill=ctx["accent2"])


def motif_checklist(d, lt, t, ctx, sc):
    """체크리스트 — 줄마다 상자에 체크가 들어간다 (마지막 줄 강조)."""
    its = _items(sc, 4) or [str(sc.get("keyword") or "핵심"), str(sc.get("big") or "근거"), "결론"]
    rh = 120
    y0 = SY - len(its) * rh / 2
    for k, it in enumerate(its):
        q = ease_out((lt - 0.25 * k) / 0.35)
        if q <= 0:
            continue
        y = y0 + k * rh
        x = 90 - 60 * (1 - q)
        last = k == len(its) - 1
        d.rounded_rectangle((x, y, x + 76, y + 76), 16, outline=ctx["accent"] if last else (255, 255, 255, 200), width=6)
        c = clamp((lt - 0.25 * k - 0.25) / 0.25)
        if c > 0:
            pts = [(x + 16, y + 40), (x + 32, y + 58), (x + 62, y + 18)]
            if c < 0.5:
                pts = [pts[0], (pts[0][0] + (pts[1][0] - pts[0][0]) * c * 2, pts[0][1] + (pts[1][1] - pts[0][1]) * c * 2)]
            d.line(pts, fill=(255, 216, 77, 255) if last else (255, 255, 255, 255), width=10, joint="curve")
        d.text((x + 110, y + 38), it, font=font(_fit(it, 760, [56, 48, 40])), fill=(255, 255, 255, int(255 * q)), anchor="lm")
        if last and c >= 1:
            d.rounded_rectangle((x + 110, y + 74, x + 110 + font(48).getlength(it) * ease_out((lt - 0.25 * k - 0.5) / 0.3), y + 84), 5,
                                fill=(255, 216, 77, 220))


def motif_versus(d, lt, t, ctx, sc):
    """A vs B — 왼쪽 · 오른쪽 반투명 패널이 가장자리에서 밀려 들어오고 가운데 번개 VS (원 없이)."""
    vs = sc.get("vs") or [x.strip() for x in re.split(r"\s*(?:vs|VS|대)\s*", sc.get("big", "")) if x.strip()][:2]
    if len(vs) < 2:
        vs = ["A", "B"]
    p = ease_out(lt / 0.45)
    pw, ph = 440, 470
    for k, (lab, col) in enumerate(zip(vs[:2], (ctx["accent"], ctx["accent2"]))):
        side = -1 if k == 0 else 1
        x = (40 if k == 0 else W - 40 - pw) + side * 520 * (1 - p)
        y = SY - ph / 2 + (k * 40 - 20)
        d.rounded_rectangle((x, y, x + pw, y + ph), 30, fill=_c(col, 70), outline=_c(col, 240), width=6)
        d.rectangle((x + 30, y + 30, x + 30 + 90, y + 40), fill=_c(col, 255))
        _ctext(d, x + pw / 2, y + ph / 2, str(lab)[:8], _fit(str(lab), pw - 60, [96, 80, 64, 52, 42]), (255, 255, 255, 255), stroke=3)
    if lt > 0.4:
        q = ease_back((lt - 0.4) / 0.35)
        a = int(230 * clamp(q))
        d.polygon([(SX - 14, SY - 260), (SX + 34, SY - 30), (SX - 6, SY - 14), (SX + 16, SY + 260), (SX - 40, SY + 20), (SX, SY)],
                  fill=(255, 216, 77, a))
        size = int(96 * clamp(q, 0, 1.3))
        if size > 10:
            _ctext(d, SX, SY, "VS", size, (255, 255, 255, 255), stroke=6)


def motif_map(d, lt, t, ctx, sc):
    """지도 경로 — 점으로 된 대륙 위에 핀이 떨어지고 점선 경로가 이어진다."""
    rng = np.random.default_rng(31)
    for _ in range(520):  # 점 대륙 (덩어리 몇 개)
        cxs = [(250, 260, 190, 120), (620, 230, 230, 140), (820, 470, 150, 110), (380, 500, 140, 90)]
        cx_, cy_, rx, ry = cxs[_ % 4]
        a, r = rng.uniform(0, 2 * math.pi), math.sqrt(rng.uniform(0, 1))
        x, y = cx_ + math.cos(a) * rx * r, cy_ + math.sin(a) * ry * r
        x, y = round(x / 22) * 22, round(y / 22) * 22
        d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(255, 255, 255, 50))
    pins = [(250, 250), (640, 220), (830, 480)]
    its = _items(sc, 3) or ["", "", ""]
    p = clamp(lt / 1.4)
    for k in range(len(pins) - 1):  # 점선 경로
        (ax, ay), (bx, by) = pins[k], pins[k + 1]
        segp = clamp(p * (len(pins) - 1) - k)
        steps = 24
        for s in range(int(steps * segp)):
            u = s / steps
            mx, my = ax + (bx - ax) * u, ay + (by - ay) * u - math.sin(u * math.pi) * 120
            if s % 2 == 0:
                d.ellipse((mx - 6, my - 6, mx + 6, my + 6), fill=ctx["cyan"])
    for k, ((x, y), it) in enumerate(zip(pins, its)):
        q = ease_back((lt - 0.45 * k) / 0.35)
        if q <= 0:
            continue
        yy = y - 60 * (1 - clamp(q))
        d.ellipse((x - 26, yy - 70, x + 26, yy - 18), fill=ctx["accent"])
        d.polygon([(x - 18, yy - 34), (x + 18, yy - 34), (x, yy)], fill=ctx["accent"])
        d.ellipse((x - 9, yy - 53, x + 9, yy - 35), fill=(255, 255, 255, 255))
        if it:
            _pill(d, x, yy + 14, it, 34, (10, 10, 18, 210), (255, 255, 255, 255), anchor="m")


# ── 파티클 · 배경 루프 ──
def motif_nodes(d, lt, t, ctx, sc):
    """플렉서스 네트워크 — 무대 전체에 흩어진 점이 천천히 떠다니며 가까운 것끼리 선으로 이어진다 (가운데를 막지 않음)."""
    rng = np.random.default_rng(11 + sc.get("_i", 0))
    pts = []
    for k in range(26):
        bx, by = rng.uniform(40, W - 40), rng.uniform(30, SH - 30)
        pts.append((bx + 30 * math.sin(t * 0.6 + k), by + 24 * math.cos(t * 0.5 + k * 1.7)))
    p = ease_out(lt / 1.2)
    for a in range(len(pts)):
        for b in range(a + 1, len(pts)):
            dist = math.dist(pts[a], pts[b])
            if dist < 260:
                d.line((*pts[a], *pts[b]), fill=_c(ctx["cyan"], 110 * p * (1 - dist / 260)), width=3)
    its = _items(sc, 3)
    for k, (x, y) in enumerate(pts):
        r = (8 if k % 5 else 15) * ease_back((lt - k * 0.03) / 0.4)
        if r <= 0:
            continue
        col = ctx["accent"] if k % 5 == 0 else (255, 255, 255, 220)
        d.ellipse((x - r - 8, y - r - 8, x + r + 8, y + r + 8), fill=_c(col, 45))
        d.ellipse((x - r, y - r, x + r, y + r), fill=col)
        if k % 5 == 0 and its and k // 5 < len(its) and lt > 0.6:
            _pill(d, x + 24, y - 26, its[k // 5], 32, (10, 10, 18, 200), (255, 255, 255, 255))


def motif_dotwave(d, lt, t, ctx, sc):
    """점 격자 물결 — 무대 전체 점들이 파도처럼 오르내리고 키워드 칩이 왼쪽 위에 뜬다 (차분한 설명 장면)."""
    p = ease_out(lt / 0.6)
    for j in range(13):
        for i in range(19):
            x = 60 + i * 53
            ph = i * 0.45 + j * 0.3 - t * 3
            y = 60 + j * 46 + 16 * math.sin(ph)
            r = 4 + 4 * (0.5 + 0.5 * math.sin(ph))
            hot = math.sin(ph) > 0.85
            col = ctx["accent"] if hot else (255, 255, 255)
            d.ellipse((x - r, y - r, x + r, y + r), fill=_c(col, (90 + 140 * (0.5 + 0.5 * math.sin(ph))) * p))
    kw = str(sc.get("keyword") or sc.get("big") or "")
    if kw:
        _pill(d, 70, SH - 110, "# " + kw, 44, _c(ctx["accent2"], 235 * p), (255, 255, 255, 255))


def motif_grid3d(d, lt, t, ctx, sc):
    """신스웨이브 바닥 — 무대 아래쪽에 원근 격자가 앞으로 흐르고 지평선이 빛난다 (네온 그리드 터널)."""
    hy = SH * 0.42
    p = ease_out(lt / 0.5)
    d.rectangle((0, hy - 3, W, hy + 3), fill=_c(ctx["accent"], 230 * p))
    for k in range(6):
        d.rectangle((0, hy - 3 - k * 6, W, hy - k * 6), fill=_c(ctx["accent"], 50 * p * (1 - k / 6)))
    for k in range(-12, 13):  # 소실점으로 모이는 세로 선
        d.line((SX + k * 30, hy, SX + k * 190, SH), fill=_c(ctx["cyan"], 120 * p), width=2)
    off = (t * 1.2) % 1
    for k in range(10):  # 다가오는 가로 선
        z = (k + off) / 10
        y = hy + (SH - hy) * z ** 2
        d.line((0, y, W, y), fill=_c(ctx["cyan"], 160 * p * z), width=2 + int(3 * z))
    big = str(sc.get("big") or "")
    if big:
        _ctext(d, SX, hy - 120, big, _fit(big, 800, [130, 110, 90, 70]), (255, 255, 255, int(255 * p)), stroke=5)


def motif_confetti(d, lt, t, ctx, sc):
    """컨페티 — 위에서 색종이가 쏟아지고 가운데 아래에 결과 칩이 튀어 오른다 (반전 · 결과 장면)."""
    rng = np.random.default_rng(13 + sc.get("_i", 0))
    cols = [ctx["accent"], ctx["accent2"], ctx["cyan"], (255, 216, 77, 255), (255, 255, 255, 255)]
    for k in range(70):
        x0, v, sp, ph = rng.uniform(0, W), rng.uniform(260, 520), rng.uniform(2, 7), rng.uniform(0, 6)
        y = -40 + (lt - rng.uniform(0, 0.6)) * v
        if y < -40 or y > SH + 40:
            continue
        x = x0 + 40 * math.sin(lt * 2 + ph)
        w, h = 22, 12 * abs(math.sin(lt * sp + ph)) + 3
        d.rectangle((x - w / 2, y - h / 2, x + w / 2, y + h / 2), fill=cols[k % len(cols)])
    big = str(sc.get("big") or sc.get("keyword") or "")
    if big:
        q = ease_back((lt - 0.2) / 0.4)
        if q > 0:
            s = int(70 * clamp(q, 0, 1.2))
            if s > 8:
                _pill(d, SX, SY + 120, big, s, ctx["accent"], (255, 255, 255, 255), anchor="m")


def motif_wave(d, lt, t, ctx, sc):
    """목소리 파형 — 무대 아래쪽 가로 띠로 (가운데를 비운다) + 마이크 칩."""
    rms = ctx["rms"]
    fi = int(t * FPS)
    n, bw, gx = 46, 14, 8
    x0 = SX - (n * bw + (n - 1) * gx) / 2
    yc = SH - 150
    p = ease_out(lt / 0.5)
    for k in range(n):
        idx = min(len(rms) - 1, max(0, fi - abs(k - n // 2)))
        amp = rms[idx] * (1 - abs(k - n // 2) / (n * 0.8))
        h = (14 + 260 * amp) * p
        x = x0 + k * (bw + gx)
        d.rounded_rectangle((x, yc - h / 2, x + bw, yc + h / 2), 7, fill=ctx["accent"] if abs(k - n // 2) < 4 else _c(ctx["cyan"], 200))
    label = ("● " if int(t * 2) % 2 else "○ ") + str(sc.get("who") or "지금 말하는 중")[:16]
    _pill(d, 70, 40, label, 40, (10, 10, 18, int(200 * p)), (255, 255, 255, int(255 * p)))


def motif_chat(d, lt, t, ctx, sc):
    """대화 — 말풍선이 왼쪽 · 오른쪽 가장자리에 번갈아 쌓인다 (폰 화면 없이). items 가 말풍선 글."""
    its = _items(sc, 4)
    bubbles = its or ["", "", "", ""]
    y = 30
    for k, txt in enumerate(bubbles):
        at = 0.2 + 0.5 * k
        p = ease_back((lt - at) / 0.35)
        if p <= 0:
            break
        f = font(40)
        bw = min(640, (f.getlength(txt) + 80) if txt else 300 + 60 * (k % 2))
        bh = 104
        left = k % 2 == 0
        x = 60 if left else W - 60 - bw
        w = bw * clamp(p)
        col = (255, 255, 255, 230) if left else ctx["accent2"]
        d.rounded_rectangle((x if left else x + bw - w, y, (x + w) if left else x + bw, y + bh), 36, fill=col)
        if p > 0.9:
            tc = (20, 20, 30, 255) if left else (255, 255, 255, 255)
            if txt:
                d.text((x + 40, y + bh / 2), txt, font=f, fill=tc, anchor="lm")
            else:
                d.rounded_rectangle((x + 34, y + 34, x + bw - 60, y + 48), 7, fill=_c(tc, 160))
                d.rounded_rectangle((x + 34, y + 62, x + bw * 0.55, y + 74), 6, fill=_c(tc, 160))
        y += bh + 30
    for k in range(3):
        a = 0.5 + 0.5 * math.sin(t * 7 - k * 0.8)
        d.ellipse((80 + k * 34 - 10, y + 10, 80 + k * 34 + 10, y + 30), fill=(255, 255, 255, int(80 + 150 * a)))


def motif_subscribe(d, lt, t, ctx, sc):
    """마지막 — 구독 버튼을 손가락이 누르고 좋아요 · 알림 칩이 뜬다 (무대 아래쪽)."""
    cy = SY + 80
    p = ease_back(lt / 0.5)
    bw, bh = 560 * p, 150 * p
    clicked = lt > 1.6
    col = (90, 90, 100, 255) if clicked else (255, 0, 51, 255)
    if bw > 20:
        d.rounded_rectangle((SX - bw / 2, cy - bh / 2, SX + bw / 2, cy + bh / 2), int(bh / 2), fill=col)
    if p > 0.8:
        lab = "구독중" if clicked else "구독"
        _ctext(d, SX + (40 if clicked else 0), cy, lab, 76, (255, 255, 255, 255))
        if clicked:
            d.line((SX - 200, cy, SX - 170, cy + 30, SX - 120, cy - 30), fill=(255, 255, 255, 255), width=12)
    if 1.0 < lt < 2.4:
        q = clamp((lt - 1.0) / 0.6)
        hx, hy = SX + 160 - 60 * ease_out(q), cy + 200 - 150 * ease_out(q)
        d.ellipse((hx - 34, hy - 34, hx + 34, hy + 34), fill=(255, 255, 255, 230))
        if lt > 1.6:
            rr = 40 + (lt - 1.6) * 260
            d.ellipse((hx - rr, hy - rr, hx + rr, hy + rr), outline=(255, 255, 255, int(200 * (1 - (lt - 1.6) / 0.8))), width=6)
    if lt > 2.0:
        q = ease_back((lt - 2.0) / 0.4)
        for k, lab in enumerate(("좋아요", "알림 설정")):
            _pill(d, SX + (-1 if k == 0 else 1) * 160, cy - 240 + 20 * (1 - q), lab, 50, (255, 255, 255, int(220 * clamp(q))), (20, 20, 30, 255), anchor="m")


MOTIF_FN = {"hook": motif_hook, "ring": motif_ring, "stamp": motif_stamp, "typing": motif_typing, "quote": motif_quote,
            "bars": motif_bars, "hbars": motif_hbars, "line": motif_line, "counter": motif_counter, "progress": motif_progress,
            "timeline": motif_timeline, "checklist": motif_checklist, "versus": motif_versus, "map": motif_map,
            "nodes": motif_nodes, "dotwave": motif_dotwave, "grid3d": motif_grid3d, "confetti": motif_confetti,
            "wave": motif_wave, "chat": motif_chat, "subscribe": motif_subscribe}
MOTIF_ALIAS = {"slot": "counter", "split": "versus", "plexus": "nodes", "focus": "ring", "rank": "hbars"}


def pick_motifs(scenes, order):
    """장면 내용으로 모션을 고른다 — 지정한 motif 가 있으면 그대로, 없으면 내용(숫자 · % · vs · 연도 · 목록 · 인용)에 맞는 것 중
    앞 장면과 다르고 덜 쓴 것. 첫 장면 hook, 마지막 subscribe."""
    n, out, used = len(scenes), [], {}
    for i, sc in enumerate(scenes):
        m = MOTIF_ALIAS.get(sc.get("motif"), sc.get("motif"))
        m = m if m in MOTIF_FN else None
        text = f"{sc.get('big', '')} {sc.get('onscreen', '')}"
        if m == "versus" and not sc.get("vs") and not re.search(r"vs|VS|대", sc.get("big", "")):
            m = None  # 맞붙일 이름이 없으면 다시 고른다
        if m is None:
            if i == 0:
                m = "hook"
            elif i == n - 1:
                m = "subscribe"
            else:
                cands = []
                if sc.get("vs") or re.search(r"\bvs\b|VS", text):
                    cands = ["versus"]
                elif "%" in text:
                    cands = ["progress", "line", "counter"]
                elif len(set(re.findall(r"(?:19|20)\d\d", (sc.get("narration") or "") + text))) >= 2:
                    cands = ["timeline"]
                elif sc.get("items"):
                    cands = ["checklist", "hbars", "timeline", "map", "chat"]
                elif re.search(r"\d", text):
                    cands = ["counter", "line", "bars", "hbars"]
                elif re.search(r"[\"“”]|라고|말했|밝혔", sc.get("narration") or ""):
                    cands = ["quote", "chat", "wave"]
                cands += [x for x in order if x not in cands]
                prev = out[-1] if out else None
                m = min((x for x in cands if x != prev and x in MOTIF_FN), key=lambda x: (used.get(x, 0), cands.index(x)))
        used[m] = used.get(m, 0) + 1
        out.append(m)
    return out


# ───────────────────────── 모션 형식 (variant.motion) ─────────────────────────
STYLES = {
    "neon": {"bg": ((12, 12, 30), (30, 10, 46)), "deco": ["blobs", "dots"], "trans": "wipe", "enter": "pop",
             "caption": "stroke", "motifs": ["line", "nodes", "checklist", "typing", "map", "confetti"]},
    "glitch": {"bg": ((3, 4, 8), (10, 6, 20)), "deco": ["lines", "scan"], "trans": "glitch", "enter": "type",
               "caption": "box", "motifs": ["typing", "nodes", "counter", "stamp", "wave", "grid3d"]},
    "kinetic": {"bg": "scene", "deco": ["stripes"], "trans": "zoom", "enter": "slam",
                "caption": "accentbox", "motifs": ["counter", "hbars", "versus", "stamp", "progress", "confetti"]},
    "cinema": {"bg": ((26, 16, 12), (6, 5, 6)), "deco": ["blobs", "grain", "letterbox"], "trans": "fade", "enter": "fadeup",
               "caption": "plain", "motifs": ["quote", "timeline", "dotwave", "line", "map", "ring"]},
    "blueprint": {"bg": ((12, 34, 78), (5, 16, 44)), "deco": ["blueprint"], "trans": "slide", "enter": "slide",
                  "caption": "box", "motifs": ["timeline", "line", "map", "checklist", "nodes", "progress"]},
    "aurora": {"bg": ((6, 28, 34), (20, 8, 40)), "deco": ["blobs", "grain"], "trans": "fade", "enter": "fadeup",
               "caption": "stroke", "motifs": ["dotwave", "nodes", "quote", "timeline", "wave", "line"]},
    "pop": {"bg": "scene", "deco": ["dots"], "trans": "wipe", "enter": "slam",
            "caption": "accentbox", "motifs": ["confetti", "counter", "versus", "stamp", "hbars", "chat"]},
    "terminal": {"bg": ((0, 6, 2), (2, 14, 6)), "deco": ["lines", "scan"], "trans": "glitch", "enter": "type",
                 "caption": "box", "motifs": ["typing", "counter", "nodes", "checklist", "grid3d", "progress"]},
    "minimal": {"bg": ((26, 26, 30), (14, 14, 17)), "deco": [], "trans": "slide", "enter": "slide",
                "caption": "plain", "motifs": ["hbars", "line", "checklist", "timeline", "progress", "ring"]},
}


def line_grid(step, col, major=0, major_col=None, extra=1):
    img = Image.new("RGBA", (W, H + step * extra), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, y in enumerate(range(0, img.height, step)):
        mj = major and i % major == 0
        d.line((0, y, W, y), fill=major_col if mj else col, width=2 if mj else 1)
    for i, x in enumerate(range(0, W, step)):
        mj = major and i % major == 0
        d.line((x, 0, x, img.height), fill=major_col if mj else col, width=2 if mj else 1)
    return img


def scanlines():
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for y in range(0, H, 4):
        d.line((0, y, W, y), fill=(0, 0, 0, 70))
    return img


def stripes(col):
    s = 120
    img = Image.new("RGBA", (W + 2 * s, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for x in range(-H, W + 2 * s, s):
        d.polygon([(x, 0), (x + s // 2, 0), (x + s // 2 + H * 0.5, H), (x + H * 0.5, H)], fill=col[:3] + (26,))
    return img, s


def grain_frames(k=4, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(k):
        a = (np.abs(rng.standard_normal((H // 2, W // 2))) * 22).clip(0, 255).astype(np.uint8)
        g = Image.fromarray(a, "L").resize((W, H), Image.NEAREST)
        lay = Image.new("RGBA", (W, H), (200, 190, 170, 0))
        lay.putalpha(g)
        out.append(lay)
    return out


class ClipReader:
    """AI 영상 클립(메타AI·제미나이)을 장면 배경으로 — 프레임을 순서대로 흘려 읽는다 (짧으면 반복)."""

    def __init__(self, path):
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}"
        self.p = subprocess.Popen([ffmpeg_exe(), "-v", "error", "-stream_loop", "-1", "-i", str(path), "-vf", vf,
                                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-an", "-"], stdout=subprocess.PIPE)
        self.last = None

    def next(self):
        buf = self.p.stdout.read(W * H * 3)
        if len(buf) == W * H * 3:
            self.last = Image.frombuffer("RGB", (W, H), buf, "raw", "RGB", 0, 1).copy()
        return self.last

    def close(self):
        try:
            self.p.kill()
        except Exception:
            pass


# ───────────────────────── 프레임 합성 ─────────────────────────
class Renderer:
    def __init__(self, short, folder, timeline, captions, rms):
        self.s, self.folder, self.tl, self.caps = short, folder, timeline, captions
        vv = short.get("variant") or {}
        accent = hex2rgb(short.get("accent") or vv.get("accent") or "#ff5a36")
        accent2 = hex2rgb(short.get("accent2") or vv.get("accent2") or "#7c5cff")
        cyan = hex2rgb("#2ee6d6")
        bigs = [m.group(0) for sc in short["scenes"] for m in [re.search(r"\d[\d,.]*\s?[%배억만조개명초분년]?", sc.get("onscreen", "") + sc["narration"])] if m]
        self.ctx = {"accent": accent, "accent2": accent2, "cyan": cyan, "rms": rms,
                    "big": bigs or ["AI"], "badge": short.get("badge", "지금 뜨는 AI")}
        self.variant = short.get("variant") or {}
        self.style_name = self.variant.get("motion") if self.variant.get("motion") in STYLES else "neon"
        st = self.st = STYLES[self.style_name]
        n = len(short["scenes"])
        if st["bg"] == "scene":  # 키네틱 · 팝: 장면마다 다른 색 블록
            def mix(c, k):
                return tuple(int(v * k) for v in c[:3])
            self.bgs = [gradient(mix(accent if i % 2 == 0 else accent2, 0.42), mix(accent2 if i % 2 == 0 else accent, 0.16)) for i in range(n)]
        else:
            self.bgs = [gradient(*st["bg"])] * n
        self.bg = self.bgs[0]
        deco = st["deco"]
        self.blobs = [blob_sprite(accent), blob_sprite(accent2), blob_sprite(cyan, 640)] if "blobs" in deco else []
        self.grid, self.gstep = dot_grid() if "dots" in deco else (None, 72)
        if "lines" in deco:
            self.grid, self.gstep = line_grid(90, accent[:3] + (28,)), 90
        if "blueprint" in deco:
            self.grid, self.gstep = line_grid(40, (255, 255, 255, 18), major=5, major_col=(255, 255, 255, 46), extra=5), 200
        self.scan = scanlines() if "scan" in deco else None
        self.stripes = stripes(accent2 if self.style_name == "kinetic" else accent) if "stripes" in deco else None
        self.grain = grain_frames() if "grain" in deco else None
        self.letterbox = "letterbox" in deco
        self.clips, self.clip_reader = [], (None, None)
        self.main, self.kwrects, self.images, self.motifs = [], [], [], []
        for i, sc in enumerate(short["scenes"]):
            sc["_i"] = i
            lay, rects = text_layer(sc.get("onscreen") or sc["narration"][:14], sc.get("keyword", ""), 960,
                                    [132, 120, 108, 96, 84], (255, 255, 255, 255), (255, 216, 77, 255), stroke=0)
            self.main.append(lay)
            self.kwrects.append(rects)
            clip = None
            for c in [sc.get("clip"), f"clips/scene{i + 1}.mp4", f"clips/scene{i + 1}.webm"]:
                if c and (folder / c).is_file():
                    clip = folder / c
                    break
            self.clips.append(clip)
            img = None
            cand = [sc.get("image"), f"images/scene{i + 1}.png", f"images/scene{i + 1}.jpg"]
            for c in cand:
                if c and (folder / c).is_file():
                    src = Image.open(folder / c).convert("RGB")
                    sc_ = max(W * 1.12 / src.width, H * 1.12 / src.height)
                    img = src.resize((int(src.width * sc_), int(src.height * sc_)), Image.LANCZOS)
                    break
            self.images.append(img)
        self.motifs = pick_motifs(short["scenes"], st["motifs"])
        # 배경 루프 (motionzip 「배경 루프」 — 보케 · 오로라 · 빛줄기): 장면마다 번갈아, 옅게
        loops = ["bokeh", "aurora", "rays", "none"]
        seed = int((self.variant.get("seed") or 0)) % len(loops)
        self.bgfx = [loops[(seed + k) % len(loops)] for k in range(n)]
        self.bokeh = [blob_sprite(c, 220) for c in (accent, accent2, cyan)]
        self.cap_layers = {}
        self.head = self._head()
        # 실사 스토리 (주제 쇼츠): 실사 이미지·영상을 그대로 보여 주고 위에는 설명 자막 · 효과만
        self.story = short.get("overlay") == "captions"
        if self.story:
            self.story_imgs = []
            for i, sc in enumerate(short["scenes"]):
                src = None
                for c in [sc.get("image"), f"images/scene{i + 1}.png", f"images/scene{i + 1}.jpg"]:
                    if c and (folder / c).is_file():
                        src = cover(Image.open(folder / c), W, H)
                        break
                self.story_imgs.append(src)
            self.titles = [self._title(sc) for sc in short["scenes"]]
            self.shade = self._shade()
            self.grain = self.grain or grain_frames(seed=5)

    def _shade(self):
        """글자가 잘 보이게 — 위(설명 자막)·아래(자막)만 살짝 어둡게, 가운데 그림은 그대로."""
        a = np.zeros((H, 1), np.float32)
        y = np.arange(H)[:, None] / H
        a += np.clip((0.30 - y) / 0.30, 0, 1) * 150           # 위 30%
        a += np.clip((y - 0.58) / 0.42, 0, 1) ** 1.3 * 190    # 아래 42%
        yy, xx = np.mgrid[0:H:8, 0:W:8]
        r = np.sqrt(((xx - W / 2) / (W * 0.8)) ** 2 + ((yy - H / 2) / (H * 0.7)) ** 2)
        vig = np.clip(r - 0.6, 0, 1) * 160
        vig = np.array(Image.fromarray(vig.astype(np.uint8), "L").resize((W, H), Image.BILINEAR), np.float32)
        alpha = np.clip(np.repeat(a, W, axis=1) + vig, 0, 230).astype(np.uint8)
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        lay.putalpha(Image.fromarray(alpha, "L"))
        return lay

    def _title(self, sc):
        """설명 자막 — 화면 위쪽의 짧은 설명 (onscreen). 강조 단어는 노란색, 왼쪽에 강조색 막대."""
        text = (sc.get("onscreen") or "").strip()
        if not text:
            return None
        kw = sc.get("keyword", "")
        lay = text_layer(text, kw if kw in text else "", 880, [84, 76, 68, 60], (255, 255, 255, 255), (255, 216, 77, 255),
                         stroke=4, max_lines=2)[0]
        pad = 30
        box = Image.new("RGBA", (lay.width + pad * 2, lay.height + pad), (0, 0, 0, 0))
        d = ImageDraw.Draw(box)
        d.rounded_rectangle((0, 0, box.width - 1, box.height - 1), 22, fill=(6, 6, 12, 150))
        d.rounded_rectangle((0, 0, 12, box.height - 1), 6, fill=self.ctx["accent"])
        box.paste(lay, (pad, pad // 2), lay)
        return box

    def story_frame(self, t):
        """실사 스토리 한 프레임: 배경(Muse·Flow 클립 > 실사 이미지 > 색) + 설명 자막 + 자막 + 효과(줌 펀치·컷 섬광·전환·그레인)."""
        i = self.scene_at(t)
        sc, win = self.s["scenes"][i], self.tl[i]
        lt, dur = t - win["start"], max(0.1, win["end"] - win["start"])
        punch = 1 + 0.06 * (1 - ease_out(lt / 0.35)) if i > 0 else 1.0  # 컷 직후 살짝 당겼다 풀기
        clip = self.clip_frame(i)
        if clip is not None:
            f = clip if punch <= 1.001 else clip.resize((int(W * punch), int(H * punch)), Image.BILINEAR).crop(
                (int(W * (punch - 1) / 2), int(H * (punch - 1) / 2), int(W * (punch - 1) / 2) + W, int(H * (punch - 1) / 2) + H))
        elif self.story_imgs[i] is not None:
            f = camera_crop(self.story_imgs[i], sc.get("camera") or "static", lt / dur, lt, W, H, punch)
        else:
            f = self.bgs[i].copy()
        f = f.convert("RGB")
        f.paste(self.shade, (0, 0), self.shade)
        d = ImageDraw.Draw(f, "RGBA")
        if 0 < i and lt < 0.09 and self.st["trans"] != "fade":  # 컷 섬광
            d.rectangle((0, 0, W, H), fill=(255, 255, 255, int(120 * (1 - lt / 0.09))))

        # 설명 자막 (위쪽): 위에서 내려오며 나타나고, 장면 끝에 사라진다
        title = self.titles[i]
        if title is not None:
            a_in = ease_out(lt / 0.35)
            a_out = 1 - clamp((lt - (dur - 0.25)) / 0.25) if i < len(self.tl) - 1 else 1
            paste_center(f, title, CX, 330 - 40 * (1 - ease_out(lt / 0.45)), alpha=a_in * a_out)

        # 자막 (아래 1/3)
        for k, c in enumerate(self.caps):
            if c["start"] <= t < c["end"]:
                ct = t - c["start"]
                paste_center(f, self.cap_layer(k), CX, 1420, alpha=ease_out(ct / 0.08), scale=1 + 0.10 * (1 - ease_out(ct / 0.14)))
                break
        src = sc.get("source_label")
        if src:
            d.text((60, 1600), f"출처: {src}", font=font(30, False), fill=(255, 255, 255, 150))

        f = self.transition(f, d, t)
        gr = self.grain[int(t * 12) % len(self.grain)]
        f.paste(gr, (0, 0), gr)
        if t < 0.25:
            f = Image.blend(f, Image.new("RGB", (W, H), (0, 0, 0)), 1 - t / 0.25)
        return f

    def _head(self):
        lay = Image.new("RGBA", (W, 200), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        f = font(40)
        label = self.s.get("channel_label", "AI 뉴스 30초")
        w = f.getlength(label) + 56
        d.rounded_rectangle((60, 96, 60 + w, 160), 32, fill=self.ctx["accent"])
        d.text((88, 101), label, font=f, fill=(255, 255, 255, 255))
        date = self.s.get("date", "")[5:].replace("-", ".")
        if date:
            f2 = font(38, False)
            d.text((60 + w + 24, 104), date, font=f2, fill=(255, 255, 255, 170))
        return lay

    def cap_layer(self, k):
        if k not in self.cap_layers:
            c = self.caps[k]
            kw = self.s["scenes"][c["scene"]].get("keyword", "")
            kw = kw if kw and kw in c["text"] else ""
            mode = self.st["caption"]
            stroke = {"stroke": 9, "plain": 5}.get(mode, 0)
            lay = text_layer(c["text"], kw, 900, [74, 66, 58], (255, 255, 255, 255),
                             (255, 216, 77, 255), stroke=stroke, max_lines=2)[0]
            if mode in ("box", "accentbox"):
                pad = 34
                box = Image.new("RGBA", (lay.width + pad * 2, lay.height + pad), (0, 0, 0, 0))
                bd = ImageDraw.Draw(box)
                col = (8, 8, 14, 215) if mode == "box" else self.ctx["accent2"][:3] + (235,)
                bd.rounded_rectangle((0, 0, box.width - 1, box.height - 1), 26 if mode == "box" else 8, fill=col)
                if self.style_name == "glitch":
                    bd.rectangle((0, 0, 10, box.height), fill=self.ctx["accent"])
                box.paste(lay, (pad, pad // 2), lay)
                lay = box
            self.cap_layers[k] = lay
        return self.cap_layers[k]

    def clip_frame(self, i):
        if self.clips[i] is None:
            return None
        if self.clip_reader[0] != i:
            if self.clip_reader[1]:
                self.clip_reader[1].close()
            self.clip_reader = (i, ClipReader(self.clips[i]))
        return self.clip_reader[1].next()

    def transition(self, f, d, t):
        """장면 전환 — 스타일 전환(wipe · slide · fade · zoom · glitch)과 블라인드 · 라이트 릭을 경계마다 번갈아."""
        base = self.st["trans"]
        kinds = [base, "blinds", base, "leak"]  # 장면 경계마다 번갈아 (motionzip 「전환」 — 블라인드 · 라이트 릭)
        for bi, nxt in enumerate(self.tl[1:]):
            b = nxt["start"]
            if not (b - 0.25 <= t < b + 0.25):
                continue
            kind = kinds[bi % len(kinds)]
            p = (t - (b - 0.25)) / 0.5
            if kind == "blinds" and b - 0.2 <= t < b + 0.2:
                p = (t - (b - 0.2)) / 0.4
                cov = 1 - abs(p * 2 - 1)  # 0 → 1 → 0
                for k in range(8):
                    y0 = k * H / 8
                    d.rectangle((0, y0, W, y0 + H / 8 * cov), fill=(self.ctx["accent"] if k % 2 else self.ctx["accent2"])[:3] + (235,))
            elif kind == "leak":
                a = 1 - abs(t - b) / 0.25
                x = -W * 0.3 + (t - (b - 0.25)) / 0.5 * W * 1.6
                for k, r in enumerate((700, 480, 300)):
                    d.ellipse((x - r, H * 0.35 - r, x + r, H * 0.35 + r), fill=(255, 150 - 30 * k, 60, int(60 * a)))
                f = Image.blend(f, Image.new("RGB", (W, H), (255, 236, 210)), clamp(a) * 0.35)
            elif kind == "wipe" and b - 0.2 <= t < b + 0.2:
                p = (t - (b - 0.2)) / 0.4
                x = -W * 0.7 + p * W * 2.4
                d.polygon([(x, 0), (x + W * 0.55, 0), (x + W * 0.25, H), (x - W * 0.3, H)], fill=self.ctx["accent"][:3] + (235,))
                d.polygon([(x - 90, 0), (x - 40, 0), (x - W * 0.3 - 40, H), (x - W * 0.3 - 90, H)], fill=self.ctx["accent2"][:3] + (220,))
            elif kind == "slide":
                x = -W + p * 2 * W
                d.rectangle((x, 0, x + W, H), fill=self.ctx["accent2"][:3] + (255,))
                d.rectangle((x + W - 26, 0, x + W, H), fill=self.ctx["accent"])
            elif kind == "fade":
                a = 1 - abs(t - b) / 0.25
                f = Image.blend(f, Image.new("RGB", (W, H), (0, 0, 0)), clamp(a) * 0.95)
            elif kind == "zoom":
                if t < b:
                    z = 1 + 0.12 * ease_out((t - (b - 0.25)) / 0.25)
                else:
                    z = 1 + 0.18 * (1 - ease_out((t - b) / 0.25))
                iw, ih = int(W * z), int(H * z)
                f = f.resize((iw, ih), Image.BILINEAR).crop(((iw - W) // 2, (ih - H) // 2, (iw - W) // 2 + W, (ih - H) // 2 + H))
                if t >= b:
                    f = Image.blend(f, Image.new("RGB", (W, H), (255, 255, 255)), 0.75 * (1 - clamp((t - b) / 0.16)))
            elif kind == "glitch" and abs(t - b) < 0.16:
                arr = np.array(f)
                rng = np.random.default_rng(int(t * 1000))
                for _ in range(9):
                    y0 = int(rng.integers(0, H - 60))
                    hh = int(rng.integers(20, 160))
                    arr[y0:y0 + hh] = np.roll(arr[y0:y0 + hh], int(rng.integers(-140, 140)), axis=1)
                arr[..., 0] = np.roll(arr[..., 0], 16, axis=1)
                arr[..., 2] = np.roll(arr[..., 2], -16, axis=1)
                f = Image.fromarray(arr)
            d = ImageDraw.Draw(f, "RGBA")
        return f

    def bg_loop(self, f, i, t):
        kind = self.bgfx[i]
        if kind == "bokeh":
            for k in range(12):
                b = self.bokeh[k % 3]
                x = (k * 97 + 40 * math.sin(t * 0.5 + k)) % W
                y = H - ((t * (30 + 6 * k) + k * 173) % (H + 300)) + 150
                paste_center(f, b, x, y, alpha=0.35, scale=0.5 + 0.12 * (k % 4))
        elif kind == "aurora":
            d = ImageDraw.Draw(f, "RGBA")
            for k, col in enumerate((self.ctx["cyan"], self.ctx["accent2"], self.ctx["accent"])):
                top = [(x, 260 + k * 110 + 70 * math.sin(x / 210 + t * (0.6 + 0.2 * k) + k)) for x in range(0, W + 60, 60)]
                d.polygon(top + [(W, top[-1][1] + 180), (0, top[0][1] + 180)], fill=col[:3] + (22,))
        elif kind == "rays":
            d = ImageDraw.Draw(f, "RGBA")
            for k in range(7):
                a = -0.4 + k * 0.22 + 0.06 * math.sin(t * 0.4 + k)
                x1, x2 = W * 0.85 + math.tan(a) * H, W * 0.85 + math.tan(a + 0.07) * H
                d.polygon([(W * 0.85, -40), (x1, H), (x2, H)], fill=(255, 255, 255, 12))

    def draw_motif(self, f, i, lt, t, sc, media=False):
        """장면 그래픽을 무대(y 220~900) 층에 그려 얹는다. 배경에 이미지 · 영상이 있으면 왼쪽 위 작은 카드로 줄여 그림을 가리지 않는다."""
        lay = Image.new("RGBA", (W, SH), (0, 0, 0, 0))
        MOTIF_FN[self.motifs[i]](ImageDraw.Draw(lay), lt, t, self.ctx, sc)
        if not media:
            f.paste(lay, (0, ST_Y), lay)
            return
        cw, ch = 500, int(500 * SH / W)
        card = Image.new("RGBA", (cw + 24, ch + 24), (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle((0, 0, cw + 23, ch + 23), 26, fill=(8, 8, 16, 150), outline=self.ctx["accent"][:3] + (140,), width=3)
        small = lay.resize((cw, ch), Image.BILINEAR)
        card.paste(small, (12, 12), small)
        a = ease_out(lt / 0.3)
        paste_center(f, card, 60 + card.width / 2, ST_Y + 10 + card.height / 2 - 20 * (1 - a), alpha=a)

    def scene_at(self, t):
        for i, sc in enumerate(self.tl):
            if sc["start"] <= t < sc["end"]:
                return i
        return len(self.tl) - 1

    def frame(self, t):
        if self.story:
            return self.story_frame(t)
        i = self.scene_at(t)
        sc, win = self.s["scenes"][i], self.tl[i]
        lt = t - win["start"]
        f = self.bgs[i].copy()
        img = self.images[i]
        clip = self.clip_frame(i)
        product = clip is not None and self.s.get("clip_style") == "product"  # 쇼핑 쇼츠: 제품 영상을 밝게
        if clip is not None:  # AI 영상 클립 배경
            f = Image.blend(clip, Image.new("RGB", (W, H), (8, 8, 20)), 0.12 if product else 0.5)
            img = None
        if img is not None:  # 켄번스 배경
            z = 1 + 0.06 * clamp(lt / max(0.1, win["end"] - win["start"]))
            iw, ih = int(img.width / 1.12 * z), int(img.height / 1.12 * z)
            crop = img.resize((iw, ih), Image.BILINEAR).crop(((iw - W) // 2, (ih - H) // 2, (iw - W) // 2 + W, (ih - H) // 2 + H))
            f = Image.blend(crop, Image.new("RGB", (W, H), (8, 8, 20)), 0.58)
        for k, b in enumerate(self.blobs):
            x = W * (0.5 + 0.38 * math.sin(t * (0.31 + 0.07 * k) + k * 2.1)) - b.width / 2
            y = H * (0.2 + 0.3 * k + 0.08 * math.cos(t * (0.27 + 0.05 * k) + k)) - b.height / 2
            paste_center(f, b, x + b.width / 2, y + b.height / 2)
        if self.grid is not None:
            off = int(t * 36) % self.gstep
            g = self.grid.crop((0, off, W, off + H))
            f.paste(g, (0, 0), g)
        if self.stripes is not None:
            img_s, ss = self.stripes
            o = int(t * 60) % ss
            g = img_s.crop((o, 0, o + W, H))
            f.paste(g, (0, 0), g)
        if clip is None and img is None:
            self.bg_loop(f, i, t)
        d = ImageDraw.Draw(f, "RGBA")
        if self.letterbox:
            d.rectangle((0, 0, W, 190), fill=(0, 0, 0, 255))
            d.rectangle((0, H - 170, W, H), fill=(0, 0, 0, 255))

        # 상단: 진행 막대 + 채널 라벨 + 장면 번호
        d.rounded_rectangle((60, 56, W - 60, 66), 5, fill=(255, 255, 255, 50))
        d.rounded_rectangle((60, 56, 60 + (W - 120) * clamp(t / TARGET_SEC), 66), 5, fill=self.ctx["accent"])
        f.paste(self.head, (0, 0), self.head)
        cnt = f"{i + 1:02d} / {len(self.tl):02d}"
        fc = font(38, False)
        d.text((W - 60 - fc.getlength(cnt), 104), cnt, font=fc, fill=(255, 255, 255, 170))

        # 장면 모션 (제품 영상 위에는 그리지 않는다 — 제품이 가려지지 않게)
        if not product:
            self.draw_motif(f, i, lt, t, sc, media=clip is not None or self.images[i] is not None)

        # 큰 글자 (등장: 아래에서 튀어 오름 · 퇴장: 페이드)
        dur = win["end"] - win["start"]
        a_out = 1 - clamp((lt - (dur - 0.22)) / 0.22) if i < len(self.tl) - 1 else 1
        enter = self.st["enter"]
        main = self.main[i]
        x_off = 0
        if enter == "type":  # 타자처럼 왼쪽부터 한 글자씩
            a_in, s_in, y_off = 1.0, 1.0, 0
            steps = max(4, len(sc.get("onscreen") or "") or 8)
            q = math.floor(clamp(lt / 0.6) * steps) / steps
            if q < 1:
                cw = max(1, int(main.width * q))
                cut = Image.new("RGBA", main.size, (0, 0, 0, 0))
                cut.paste(main.crop((0, 0, cw, main.height)), (0, 0))
                ImageDraw.Draw(cut).rectangle((cw, main.height * 0.15, cw + 18, main.height * 0.85), fill=self.ctx["accent"])
                main = cut
        elif enter == "slam":
            a_in = ease_out(lt / 0.12)
            s_in = 1 + 0.6 * (1 - ease_out(lt / 0.22))
            y_off = 0
        elif enter == "fadeup":
            a_in = ease_out(lt / 0.7)
            s_in = 1.0
            y_off = 46 * (1 - ease_out(lt / 0.8))
        elif enter == "slide":
            a_in = ease_out(lt / 0.25)
            s_in = 1.0
            y_off = 0
            x_off = -W * 0.7 * (1 - ease_out(lt / 0.45))
        else:  # pop
            a_in = ease_out(lt / 0.35)
            s_in = 0.86 + 0.14 * ease_back(lt / 0.45)
            y_off = 70 * (1 - ease_out(lt / 0.45))
        cy = (420 if product else 1060) + y_off
        if lt > 0.35 and self.kwrects[i]:  # 키워드 형광펜 (왼쪽 → 오른쪽)
            hp = ease_out((lt - 0.35) / 0.45)
            mx, my = CX + x_off - main.width / 2, cy - main.height / 2
            for (x0, y0, x1, y1) in self.kwrects[i]:
                d.rounded_rectangle((mx + x0 - 8, my + y0, mx + x0 - 8 + (x1 - x0 + 16) * hp, my + y1), 10,
                                    fill=self.ctx["accent2"][:3] + (int(170 * a_out),))
        paste_center(f, main, CX + x_off, cy, alpha=a_in * a_out, scale=s_in)

        # 자막 (아래 1/3, 유튜브 버튼에 안 가리게 가운데 정렬)
        for k, c in enumerate(self.caps):
            if c["start"] <= t < c["end"]:
                lay = self.cap_layer(k)
                ct = t - c["start"]
                pop = 1 + 0.10 * (1 - ease_out(ct / 0.14))
                paste_center(f, lay, CX, 1420, alpha=ease_out(ct / 0.08), scale=pop)
                break

        # 출처 한 줄 (있으면)
        src = sc.get("source_label")
        if src:
            fs = font(30, False)
            d.text((60, 1600), f"출처: {src}", font=fs, fill=(255, 255, 255, 140))

        f = self.transition(f, d, t)
        if self.scan is not None:
            f.paste(self.scan, (0, 0), self.scan)
            band = int((t * 420) % (H + 300)) - 150
            ImageDraw.Draw(f, "RGBA").rectangle((0, band, W, band + 90), fill=(255, 255, 255, 14))
        if self.grain is not None:
            gr = self.grain[int(t * 12) % len(self.grain)]
            f.paste(gr, (0, 0), gr)
        # 첫 프레임 페이드 인
        if t < 0.25:
            f = Image.blend(f, Image.new("RGB", (W, H), (0, 0, 0)), 1 - t / 0.25)
        return f


def variant_voice(short):
    """variant.voice → edge-tts (이름, 음높이). 일레븐랩스 파일(narration_override.mp3)이 있으면 그게 우선."""
    v = short.get("variant") or {}
    try:
        from variant import VOICES
        e = VOICES[v["voice"]]["edge"]
        return e["name"], e.get("pitch", "+0Hz")
    except Exception:
        return DEFAULT_VOICE, "+0Hz"


def render(slug, voice=None, still=None):
    folder = SHORTS / slug
    short = read_json(folder / "short.json", None)
    if not short:
        raise SystemExit(f"{folder / 'short.json'} 없음")
    if not short.get("scenes"):
        raise SystemExit("scenes 가 비어 있음")
    global TARGET_SEC
    if isinstance(short.get("target_seconds"), (int, float)):  # 템플릿 길이를 따를 때 (15~60초)
        TARGET_SEC = float(min(60, max(15, short["target_seconds"])))
    pitch = "+0Hz"
    if not voice:
        voice, pitch = variant_voice(short)
    v = short.get("variant") or {}
    override = (folder / "narration_override.mp3").is_file()
    who = "일레븐랩스 파일" if override else f"{voice} {pitch}"
    print(f"[1/3] 내레이션 · 배경음 ({who} · 음악 {v.get('music', 'lofi')} · 모션 {v.get('motion', 'neon')})")
    timeline, captions, rms = build_audio(short, folder, voice, pitch)
    r = Renderer(short, folder, timeline, captions, rms)
    if still is not None:
        out = folder / "still.png"
        r.frame(float(still)).save(out)
        print(f"still → {out}")
        return
    frames = int(TARGET_SEC * FPS)
    print(f"[2/3] 모션그래픽 {frames}프레임 렌더 + 인코딩")
    out = folder / "final.mp4"
    cmd = [ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", str(folder / "audio.wav"),
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    thumb_at = int(min(1.4, timeline[0]["end"] - 0.3) * FPS)
    for k in range(frames):
        fr = r.frame(k / FPS)
        if k == thumb_at:
            fr.save(folder / "thumb.jpg", quality=88)
        proc.stdin.write(fr.tobytes())
        if k % 90 == 0:
            print(f"   {k / FPS:4.1f}s / {TARGET_SEC:.0f}s", flush=True)
    proc.stdin.close()
    if r.clip_reader[1]:
        r.clip_reader[1].close()
    if proc.wait() != 0:
        raise SystemExit("ffmpeg 인코딩 실패")
    for sc in short["scenes"]:
        sc.pop("_i", None)
    short["render"] = {
        "duration": TARGET_SEC, "fps": FPS, "size": f"{W}x{H}",
        "voice": "elevenlabs:narration_override.mp3" if override else f"{voice} {pitch}",
        "music": short.pop("_music", ""), "motion_style": r.style_name,
        "clips": [c.relative_to(folder).as_posix() if c else None for c in r.clips],
        "timeline": timeline, "captions": captions,
        "motifs": [] if r.story else r.motifs,
        "visual_mode": ("story:clips+images" if any(r.clips) else "story:images") if r.story else "clips+motion" if any(r.clips) else "images+motion" if any(im is not None for im in r.images) else "motion",
    }
    short["files"] = {"video": "final.mp4", "thumb": "thumb.jpg", "srt": "captions.srt", "audio": "audio.wav"}
    write_json(folder / "short.json", short)
    print(f"[3/3] 완료 → {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--voice", default=None, help="비우면 short.json variant.voice 를 따른다")
    ap.add_argument("--still", type=float)
    a = ap.parse_args()
    render(a.slug, a.voice, a.still)
