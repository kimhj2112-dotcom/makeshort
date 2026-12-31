# short.json 형식

`shorts/<slug>/short.json` (UTF-8). 렌더러가 `render` · `files` · `tts_rate` 를 채운다.

```json
{
  "slug": "2026-11-30-ai-song-zero-royalty",
  "date": "2026-11-30",
  "topic": "주제 한 줄",
  "category": "AI 뉴스",
  "accent": "#ff3d6e",            // 강조색 (없으면 #ff5a36)
  "accent2": "#7c5cff",           // 보조색
  "badge": "오늘의 AI 뉴스",       // 첫 장면 깜빡이는 배지
  "channel_label": "AI 뉴스 30초", // 왼쪽 위 라벨
  "why_selected": "고른 이유 2문장",
  "title": "유튜브 제목 40자 이내",
  "hook": "첫 문장",
  "scenes": [
    {
      "narration": "읽을 문장 (30~40자)",
      "onscreen": "화면 큰 글자 12자 안팎",
      "visual": "장면 설명",
      "keyword": "강조 단어 (onscreen 안에 있으면 형광펜, 자막 안에 있으면 노란색)",
      "motif": "hook | ring | stamp | typing | quote | bars | hbars | line | counter | progress | timeline | checklist | versus | map | nodes | dotwave | grid3d | confetti | wave | chat | subscribe (비우면 내용으로 자동)",
      "items": ["짧은 말 2~4개 (checklist · hbars · timeline · map · chat · typing · stamp · nodes)"],
      "who": "quote · wave 의 말한 사람 (선택)",
      "stamp": "stamp 도장 글 (선택 · 없으면 big)",
      "big": "그래픽 가운데 큰 글자 (4자 이내, 선택)",
      "image": "images/scene1.png (선택 · 있으면 켄번스 배경)",
      "source_label": "화면 아래 작은 출처 (선택)"
    }
  ],
  "cta": "마지막 문장",
  "description": "설명문 2~3줄",
  "hashtags": ["#shorts", "#AI뉴스"],
  "sources": [{ "title": "", "url": "" }],
  "platform_copy": { "tiktok": "선택: 플랫폼별 문구를 직접 지정" },
  "research": { "topic_from": ["gemini", "meta_ai"], "script_from": "gemini", "shorts_trends": [] },
  "candidates": { "A": "images/candA.png", "B": "images/candB.png", "chosen": "A | B | motion", "reason": "한 줄" },
  "review": [{ "item": "훅", "score": 4, "why": "" }],
  "uploads": { "youtube": { "status": "uploaded", "url": "", "at": "", "privacy": "private" } },
  "notes": []
}
```

## 생성 버전 (variant) — 매번 다르게

```json
"variant": { "version": 4, "angle": "versus", "motion": "glitch", "music": "synthwave", "voice": "news_m",
             "route": "meta_motion", "accent": "#00ff9c", "accent2": "#ff2bd6", "seed": 693,
             "music_file": "music/bgm.mp3 (선택 · AI로 만든 음악)", "voice_used": {"engine": "elevenlabs", "name": "Eric"} }
```

- 사이트(`tools/variant.py`)가 최근 쇼츠와 겹치지 않게 뽑아 프롬프트로 준다. 목록: `python tools/variant.py --list`
- `motion`: neon · glitch · kinetic · cinema · blueprint → 배경·장식·장면 전환·글자 등장·자막 상자가 바뀐다
- `music`: lofi · synthwave · ambient · house · trap → 직접 합성. `music_file` / `music/bgm.mp3` 가 있으면 그 파일
- `eleven` (선택): 사용자가 사이트에서 고른 일레븐랩스 목소리 `{"voice_id", "name", "gender", "model", "paid_plan"}` — `voice` 보다 우선. 못 만들면 edge-tts
- `voice`: 일레븐랩스(`tools/eleven.py`, 키는 환경변수 `ELEVENLABS_API_KEY`) → 없으면 edge-tts 목소리·음높이
- 장면 배경 영상: `scenes[i].clip` 또는 `clips/scene{i+1}.mp4` (메타AI·제미나이 클립) — 이미지보다 우선
- `"overlay": "captions"` (주제 쇼츠 · 실사 스토리) — 실사 이미지(`images/sceneN.png`)·영상 클립을 그대로 보여 주고, 위에는 **설명 자막**(`onscreen`, 화면 위쪽) · 자막 · 효과(컷 직후 줌 펀치 · 컷 섬광 · 스타일 전환 · 그레인 · 위아래 그림자)만 얹는다. 모션그래픽 도형 · 가운데 큰 글자 · 채널 라벨은 그리지 않는다.
  장면 `"camera"`: static · zoom_in · push_in · zoom_out · pan_left · pan_right · tilt_up · tilt_down · orbit · shake · pop · slide_in — 실사 이미지를 이 움직임으로 (계획의 덩어리 미리보기와 같은 움직임)
- `"clip_style": "product"` (쇼핑 쇼츠) — 클립을 거의 어둡게 하지 않고, 장면 모션을 그리지 않고, 큰 글자를 화면 위쪽(420px)에 둔다
- 장면 그래픽 21종은 위쪽 무대(y 220~900)에만 그린다 — 큰 글자 · 자막을 가리지 않고, 배경 이미지 · 영상이 있으면 왼쪽 위 카드로 줄어든다. 장면마다 배경 루프(보케 · 오로라 · 빛줄기)와 전환(스타일 전환 · 블라인드 · 라이트 릭)이 번갈아 들어간다
- `counter`(슬롯머신 숫자), `versus`(좌우 패널, 장면에 `"vs": ["A", "B"]`)
- `bars` 장면에 `"trend": "down"` 을 주면 마지막(강조) 막대만 뚝 떨어진다 (감소를 말할 때)

내레이션을 직접 녹음했거나 일레븐랩스(Yeonhee)로 만들었으면 `narration_override.mp3` 로 넣는다 — 장면 길이는 글자 수 비율로 나눈다.

## 숏폼 템플릿 참고 (선택)

사이트의 「🎞️ 숏폼 템플릿 링크로 만들기」에 링크를 넣으면 에이전트가 그 영상의 형식만 분석해 따른다 (내용·문구·음원은 새로).

```json
"template": { "url": "https://www.youtube.com/shorts/...", "aspects": ["structure", "pace", "captions"], "summary": "분석 요약 2줄" },
"target_seconds": 20,                       // 선택 · 15~60초 · 없으면 MAKESHORT_SECONDS(30)
"variant": { "...": "...", "template_overrides": { "motion": "kinetic", "accent": "#ffd400" } }
```
- `aspects`: structure(훅·구성) · pace(컷 속도·장면 수·길이) · captions(자막 스타일) · look(색감·전환 → motion·accent) · audio(음악 → music) · tone(말투 → voice)
