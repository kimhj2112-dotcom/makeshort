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
MOTIFS = ["ring", "nodes", "bars", "chat", "wave"]
CX, CY = W // 2, 600


def motif_hook(d, lt, t, ctx, sc):
    k = ease_back(lt / 0.5)
    r = 230 * k
    pulse = 1 + 0.04 * math.sin(t * 8)
    for i, a in enumerate((70, 40, 20)):
        rr = r * pulse + i * 34
        d.ellipse((CX - rr, CY - rr, CX + rr, CY + rr), outline=ctx["accent"][:3] + (a + 60,), width=6)
    d.ellipse((CX - r, CY - r, CX + r, CY + r), fill=ctx["accent"][:3] + (235,))
    big = sc.get("big") or ctx["big"][0]
    if k > 0.2:
        f = font(170 if len(big) <= 3 else 120)
        w = f.getlength(big)
        d.text((CX - w / 2, CY - f.size * 0.68), big, font=f, fill=(255, 255, 255, 255))
    # 깜빡이는 배지
    if int(t * 3) % 2 == 0 or lt > 1.5:
        label = ctx.get("badge", "지금 뜨는 AI")
        f2 = font(42)
        bw = f2.getlength(label) + 56
        y = 186  # 상단 라벨 바로 아래 · 원 위 (큰 글자와 겹치지 않게)
        d.rounded_rectangle((CX - bw / 2, y, CX + bw / 2, y + 76), 38, fill=(255, 255, 255, 240))
        d.text((CX - bw / 2 + 28, y + 8), label, font=f2, fill=ctx["accent2"])


def motif_ring(d, lt, t, ctx, sc):
    p = ease_out(lt / 1.0)
    for i, (rad, w, col) in enumerate(((260, 26, ctx["accent"]), (205, 14, ctx["accent2"]), (160, 8, ctx["cyan"]))):
        start = -90 + t * (40 + i * 30) * (1 if i % 2 == 0 else -1)
        d.arc((CX - rad, CY - rad, CX + rad, CY + rad), start, start + 300 * p, fill=col, width=w)
    big = sc.get("big") or ctx["big"][min(len(ctx["big"]) - 1, sc["_i"])]
    f = font(130 if len(big) <= 4 else 90)
    wv = f.getlength(big)
    d.text((CX - wv / 2, CY - f.size * 0.7), big, font=f, fill=(255, 255, 255, int(255 * p)))


def motif_nodes(d, lt, t, ctx, sc):
    rng = np.random.default_rng(11 + sc["_i"])
    pts = []
    for k in range(13):
        ang = k / 13 * 2 * math.pi + rng.uniform(-0.2, 0.2)
        rad = rng.uniform(90, 300)
        x = CX + math.cos(ang + t * 0.15) * rad + math.sin(t * 1.3 + k) * 10
        y = CY + math.sin(ang + t * 0.15) * rad * 0.85 + math.cos(t * 1.1 + k) * 10
        pts.append((x, y))
    p = ease_out(lt / 1.2)
    n_links = int(p * 22)
    links = 0
    for a in range(len(pts)):
        for b in range(a + 1, len(pts)):
            if links >= n_links:
                break
            if math.dist(pts[a], pts[b]) < 230:
                d.line((*pts[a], *pts[b]), fill=ctx["cyan"][:3] + (120,), width=3)
                links += 1
    for k, (x, y) in enumerate(pts):
        r = (16 if k % 4 else 26) * ease_back((lt - k * 0.04) / 0.4)
        if r <= 0:
            continue
        col = ctx["accent"] if k % 4 == 0 else (255, 255, 255, 230)
        d.ellipse((x - r - 8, y - r - 8, x + r + 8, y + r + 8), fill=col[:3] + (50,))
        d.ellipse((x - r, y - r, x + r, y + r), fill=col)
    rr = 70 * ease_back(lt / 0.5)
    d.ellipse((CX - rr, CY - rr, CX + rr, CY + rr), fill=ctx["accent2"])
    if rr > 30:
        f = font(56)
        d.text((CX - f.getlength("AI") / 2, CY - 40), "AI", font=f, fill=(255, 255, 255, 255))


def motif_bars(d, lt, t, ctx, sc):
    rng = np.random.default_rng(5 + sc["_i"])
    down = sc.get("trend") == "down"  # 마지막 막대만 뚝 떨어지는 모양 (감소)
    hs = sorted(rng.uniform(0.55, 0.95, 5)) if down else sorted(rng.uniform(0.3, 0.75, 5))
    hs[-1] = 0.22 if down else 1.0
    bw, gapx, base = 120, 44, CY + 260
    x0 = CX - (5 * bw + 4 * gapx) / 2
    d.line((x0 - 30, base, x0 + 5 * bw + 4 * gapx + 30, base), fill=(255, 255, 255, 120), width=4)
    for k, hgt in enumerate(hs):
        p = ease_back((lt - 0.1 * k) / 0.6)
        h = 460 * hgt * max(0, p)
        x = x0 + k * (bw + gapx)
        col = ctx["accent"] if k == 4 else (255, 255, 255, 70 + k * 30)
        if h > 4:
            d.rounded_rectangle((x, base - h, x + bw, base), 18, fill=col)
    if lt > 0.8:
        a = int(255 * ease_out((lt - 0.8) / 0.3))
        x = x0 + 4 * (bw + gapx) + bw / 2
        f = font(60)
        lab = sc.get("big") or ("DOWN" if down else "UP")
        d.text((x - f.getlength(lab) / 2, base - 460 * hs[-1] - 90), lab, font=f, fill=ctx["accent"][:3] + (a,))


def motif_chat(d, lt, t, ctx, sc):
    pw, ph = 520, 620
    x0, y0 = CX - pw / 2, CY - ph / 2 + 30 * (1 - ease_out(lt / 0.5))
    d.rounded_rectangle((x0, y0, x0 + pw, y0 + ph), 60, fill=(16, 18, 34, 235), outline=(255, 255, 255, 90), width=4)
    d.rounded_rectangle((CX - 60, y0 + 22, CX + 60, y0 + 40), 9, fill=(255, 255, 255, 60))
    bubbles = [(0, 300, 0.25), (1, 360, 0.8), (0, 240, 1.4), (1, 320, 2.0)]
    y = y0 + 90
    for side, bwid, at in bubbles:
        p = ease_back((lt - at) / 0.35)
        if p <= 0:
            break
        bh = 96
        if side == 0:
            bx = x0 + 36
            col = (255, 255, 255, 230)
        else:
            bx = x0 + pw - 36 - bwid
            col = ctx["accent2"]
        w = bwid * p
        d.rounded_rectangle((bx if side == 0 else bx + bwid - w, y, (bx + w) if side == 0 else bx + bwid, y + bh), 34, fill=col)
        if p > 0.9:
            lc = (60, 60, 80, 200) if side == 0 else (255, 255, 255, 200)
            d.rounded_rectangle((bx + 30, y + 28, bx + bwid - 60, y + 42), 7, fill=lc)
            d.rounded_rectangle((bx + 30, y + 56, bx + bwid * 0.55, y + 70), 7, fill=lc)
        y += bh + 28
    # 입력 중 점 세 개
    for k in range(3):
        a = 0.5 + 0.5 * math.sin(t * 7 - k * 0.8)
        cx = x0 + 70 + k * 34
        d.ellipse((cx - 10, y0 + ph - 70 - 10, cx + 10, y0 + ph - 70 + 10), fill=(255, 255, 255, int(80 + 150 * a)))


def motif_wave(d, lt, t, ctx, sc):
    rms = ctx["rms"]
    fi = int(t * FPS)
    n = 29
    bw, gx = 22, 12
    x0 = CX - (n * bw + (n - 1) * gx) / 2
    p = ease_out(lt / 0.5)
    for k in range(n):
        idx = min(len(rms) - 1, max(0, fi - abs(k - n // 2)))
        amp = rms[idx] * (1 - abs(k - n // 2) / (n * 0.75))
        h = (24 + 380 * amp) * p
        x = x0 + k * (bw + gx)
        col = ctx["accent"] if abs(k - n // 2) < 3 else ctx["cyan"]
        d.rounded_rectangle((x, CY - h / 2, x + bw, CY + h / 2), 11, fill=col)
    f = font(44)
    label = "● 지금 말하는 중" if int(t * 2) % 2 else "○ 지금 말하는 중"
    d.text((CX - f.getlength(label) / 2, CY + 260), label, font=f, fill=(255, 255, 255, int(180 * p)))


def motif_subscribe(d, lt, t, ctx, sc):
    p = ease_back(lt / 0.5)
    bw, bh = 560 * p, 150 * p
    clicked = lt > 1.6
    col = (90, 90, 100, 255) if clicked else (255, 0, 51, 255)
    if bw > 20:
        d.rounded_rectangle((CX - bw / 2, CY - bh / 2, CX + bw / 2, CY + bh / 2), int(bh / 2), fill=col)
    if p > 0.8:
        f = font(76)
        lab = "구독중 ✓" if clicked else "구독"
        lab = lab.replace(" ✓", "") if clicked else lab
        d.text((CX - f.getlength(lab) / 2 + (40 if clicked else 0), CY - 56), lab, font=f, fill=(255, 255, 255, 255))
        if clicked:  # 체크 표시
            d.line((CX - 200, CY, CX - 170, CY + 30, CX - 120, CY - 30), fill=(255, 255, 255, 255), width=12)
    # 손가락 탭 → 물결
    if 1.0 < lt < 2.4:
        q = clamp((lt - 1.0) / 0.6)
        hx, hy = CX + 160 - 60 * ease_out(q), CY + 200 - 150 * ease_out(q)
        d.ellipse((hx - 34, hy - 34, hx + 34, hy + 34), fill=(255, 255, 255, 230))
        if lt > 1.6:
            rr = 40 + (lt - 1.6) * 260
            d.ellipse((hx - rr, hy - rr, hx + rr, hy + rr), outline=(255, 255, 255, int(200 * (1 - (lt - 1.6) / 0.8))), width=6)
    # 종 + 좋아요
    if lt > 2.0:
        q = ease_back((lt - 2.0) / 0.4)
        f = font(54)
        for k, lab in enumerate(("좋아요", "알림 설정")):
            x = CX + (-1 if k == 0 else 1) * 150
            y = CY + 170 + 20 * (1 - q)
            w = f.getlength(lab) + 50
            d.rounded_rectangle((x - w / 2, y, x + w / 2, y + 86), 43, fill=(255, 255, 255, int(220 * clamp(q))))
            d.text((x - w / 2 + 25, y + 6), lab, font=f, fill=(20, 20, 30, 255))


def motif_counter(d, lt, t, ctx, sc):
    """큰 숫자가 0에서 목표까지 올라간다 (big 또는 대본 속 첫 숫자)."""
    src = sc.get("big") or ctx["big"][min(len(ctx["big"]) - 1, sc["_i"])]
    m = re.search(r"\d[\d,]*(?:\.\d+)?", src)
    p = ease_out(lt / 1.1)
    if m:
        raw = m.group(0)
        val = float(raw.replace(",", ""))
        dec = len(raw.split(".")[1]) if "." in raw else 0
        cur = val * p
        num = f"{cur:,.{dec}f}" if "," in raw else f"{cur:.{dec}f}"
        txt = src[:m.start()] + num + src[m.end():]
    else:
        txt = src
    for k in range(48):  # 눈금 원
        if k / 48 > p:
            break
        ang = -math.pi / 2 + k / 48 * 2 * math.pi
        r0, r1 = 250, 250 + (34 if k % 4 == 0 else 18)
        col = ctx["accent"] if k % 4 == 0 else (255, 255, 255, 150)
        d.line((CX + math.cos(ang) * r0, CY + math.sin(ang) * r0, CX + math.cos(ang) * r1, CY + math.sin(ang) * r1), fill=col, width=6)
    size = 150 if len(txt) <= 4 else 110 if len(txt) <= 6 else 80
    s_ = 1 + 0.08 * math.sin(clamp((lt - 1.1) / 0.3) * math.pi)
    fb = font(int(size * s_))
    w = fb.getlength(txt)
    d.text((CX - w / 2, CY - fb.size * 0.68), txt, font=fb, fill=(255, 255, 255, 255))


def motif_versus(d, lt, t, ctx, sc):
    """A vs B — 왼쪽·오른쪽 원이 밀려 들어오고 가운데 VS 가 터진다."""
    vs = sc.get("vs") or [x.strip() for x in re.split(r"\s*(?:vs|VS|대)\s*", sc.get("big", "")) if x.strip()][:2]
    if len(vs) < 2:
        vs = ["A", "B"]
    p = ease_back(lt / 0.5)
    for k, (lab, col) in enumerate(zip(vs[:2], (ctx["accent"], ctx["accent2"]))):
        side = -1 if k == 0 else 1
        x = CX + side * (230 + 400 * (1 - clamp(p)))
        r = 175
        d.ellipse((x - r - 14, CY - r - 14, x + r + 14, CY + r + 14), fill=col[:3] + (70,))
        d.ellipse((x - r, CY - r, x + r, CY + r), fill=col)
        f = font(84 if len(lab) <= 3 else 60 if len(lab) <= 5 else 44)
        d.text((x - f.getlength(lab) / 2, CY - f.size * 0.68), lab, font=f, fill=(255, 255, 255, 255))
    if lt > 0.45:
        q = ease_back((lt - 0.45) / 0.35)
        d.polygon([(CX - 20, CY - 210), (CX + 40, CY - 30), (CX - 10, CY - 10), (CX + 20, CY + 210), (CX - 50, CY + 20), (CX, CY)],
                  fill=(255, 216, 77, int(220 * clamp(q))))
        size = int(120 * clamp(q, 0, 1.3))
        if size > 10:
            f = font(size)
            d.text((CX - f.getlength("VS") / 2, CY - f.size * 0.7), "VS", font=f, fill=(255, 255, 255, 255),
                   stroke_width=6, stroke_fill=(20, 20, 30, 255))


MOTIF_FN = {"hook": motif_hook, "ring": motif_ring, "nodes": motif_nodes, "bars": motif_bars,
            "chat": motif_chat, "wave": motif_wave, "subscribe": motif_subscribe,
            "counter": motif_counter, "versus": motif_versus}

# ───────────────────────── 모션 형식 (variant.motion) ─────────────────────────
STYLES = {
    "neon": {"bg": ((12, 12, 30), (30, 10, 46)), "deco": ["blobs", "dots"], "trans": "wipe", "enter": "pop",
             "caption": "stroke", "motifs": ["ring", "nodes", "bars", "chat", "wave"]},
    "glitch": {"bg": ((3, 4, 8), (10, 6, 20)), "deco": ["lines", "scan"], "trans": "glitch", "enter": "type",
               "caption": "box", "motifs": ["wave", "nodes", "counter", "chat", "bars"]},
    "kinetic": {"bg": "scene", "deco": ["stripes"], "trans": "zoom", "enter": "slam",
                "caption": "accentbox", "motifs": ["counter", "bars", "versus", "ring", "wave"]},
    "cinema": {"bg": ((26, 16, 12), (6, 5, 6)), "deco": ["blobs", "grain", "letterbox"], "trans": "fade", "enter": "fadeup",
               "caption": "plain", "motifs": ["ring", "wave", "versus", "nodes", "chat"]},
    "blueprint": {"bg": ((12, 34, 78), (5, 16, 44)), "deco": ["blueprint"], "trans": "slide", "enter": "slide",
                  "caption": "box", "motifs": ["nodes", "bars", "versus", "counter", "ring"]},
    "aurora": {"bg": ((6, 28, 34), (20, 8, 40)), "deco": ["blobs", "grain"], "trans": "fade", "enter": "fadeup",
               "caption": "stroke", "motifs": ["wave", "ring", "nodes", "chat", "bars"]},
    "pop": {"bg": "scene", "deco": ["dots"], "trans": "wipe", "enter": "slam",
            "caption": "accentbox", "motifs": ["counter", "versus", "bars", "chat", "ring"]},
    "terminal": {"bg": ((0, 6, 2), (2, 14, 6)), "deco": ["lines", "scan"], "trans": "glitch", "enter": "type",
                 "caption": "box", "motifs": ["counter", "nodes", "wave", "bars", "chat"]},
    "minimal": {"bg": ((26, 26, 30), (14, 14, 17)), "deco": [], "trans": "slide", "enter": "slide",
                "caption": "plain", "motifs": ["bars", "counter", "ring", "versus", "nodes"]},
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
            order = st["motifs"]
            mot = sc.get("motif") if sc.get("motif") in MOTIF_FN else None
            if 0 < i < n - 1 and (mot or order[(i - 1) % len(order)]) == "versus" and not sc.get("vs") and not re.search(r"vs|VS|대", sc.get("big", "")):
                mot = "counter" if re.search(r"\d", sc.get("big", "") + sc.get("onscreen", "")) else "ring"  # 맞붙일 이름이 없으면
            self.motifs.append(mot or ("hook" if i == 0 else "subscribe" if i == n - 1 else order[(i - 1) % len(order)]))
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
        """장면 전환 — 스타일마다 다르게 (wipe · slide · fade · zoom · glitch)."""
        kind = self.st["trans"]
        for nxt in self.tl[1:]:
            b = nxt["start"]
            if not (b - 0.25 <= t < b + 0.25):
                continue
            p = (t - (b - 0.25)) / 0.5
            if kind == "wipe" and b - 0.2 <= t < b + 0.2:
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
            MOTIF_FN[self.motifs[i]](d, lt, t, self.ctx, sc)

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
