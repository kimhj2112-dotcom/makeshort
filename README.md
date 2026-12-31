# makeshort · 쇼츠 제작 작업실

**쇼츠 만들기** 버튼 한 번 → Paseo가 Claude 에이전트를 실행 → ego 브라우저로 **제미나이**에게 최신 AI 뉴스와 인기 상승 주제를 받고 → **제미나이**에게 30초 대본과 유튜브 쇼츠 최신 트렌드를 받아 → 기사 원문으로 사실 확인 → 영상 토큰(힉스필드·Veo)이 없으면 **자체 모션그래픽**으로 → 내레이션 · 자막 · 배경음까지 넣은 **30초 세로 영상(1080×1920)**. 완성된 영상은 상세 화면의 **올리기**로 유튜브 · 틱톡 · 인스타그램 · 페이스북에 올린다.

trendblog(버튼 → Paseo → Claude 흐름)와 skillallabout의 「쇼츠 영상 만들기」 레시피(조사 → 대본 → 영상 프롬프트 → TTS → 모션그래픽 → 게시)를 따랐다.

## 실행
`start.bat` 더블클릭 (또는 `python server.py`) → http://localhost:8771

필요한 것: Python 3.10+ (`pip install pillow numpy edge-tts imageio-ffmpeg`), Node + Paseo CLI(`npm i -g @getpaseo/cli`, 데몬 실행 중), ego 브라우저에 제미나이 · (ChatGPT) · 유튜브/틱톡/인스타/페이스북 로그인.

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `MAKESHORT_PORT` | 8771 | |
| `MAKESHORT_HOST` | 127.0.0.1 | `0.0.0.0` 이면 폰(Tailscale)에서 접속. 버튼이 에이전트를 실행하므로 신뢰하는 망에서만 |
| `MAKESHORT_PROVIDER` | claude | Paseo provider |
| `MAKESHORT_MODE` | (start.bat 에서 `auto`) | 비우면 에이전트가 명령마다 Paseo 앱에서 허가를 묻는다 |
| `MAKESHORT_SECONDS` | 30 | 영상 길이 |

## 메타AI로 인스타그램 · 페이스북 · 쓰레드 검색
주제를 고를 때 에이전트가 meta.ai 에 물어 인스타그램 · 페이스북 · 쓰레드에서 뜨는 AI 주제를 찾고 `research/meta_raw.md` 로 남긴다 (writebase 의 Meta AI 수집과 같은 방식).
- **리눅스 PC**: Claude in Chrome — 평소 쓰는 구글 크롬에 새 탭을 열어 묻는다. 크롬이 켜져 있고 Claude 확장 연결 · meta.ai 로그인이 돼 있어야 한다.
- **윈도우 노트북**: ego 브라우저 — 로그인된 ego 작업 공간에서 묻는다.
- `AGENT_BROWSER=ego|chrome` 으로 바꿀 수 있다. 첫 사용 화면(생년월일 · 약관)이나 로그인 창이 뜨면 에이전트는 건너뛰니, 그 브라우저에서 meta.ai 를 한 번 직접 열어 두면 된다.
- 「메타AI 의견도 넣기」에 답을 직접 붙여넣으면 자동 검색 대신 그 답을 쓴다.
- 메타 서비스 약관은 자동화된 접근을 제한한다. 내 계정으로 쓰는 것이니 계정 제재 위험은 사용자 몫이다.

## 숏폼 템플릿 링크로 만들기 (선택)
「🎞️ 숏폼 템플릿 링크로 만들기」에 유튜브 쇼츠 · 틱톡 · 인스타 릴스 · 캔바/캡컷 템플릿 링크를 넣고, 참고할 항목(훅·구성 / 컷 속도·길이 / 자막 스타일 / 색감·전환 / 음악 분위기 / 말투)과 강도(살짝 · 최대한 비슷하게)를 고른 뒤 쇼츠 만들기를 누른다.
에이전트가 브라우저(윈도우 ego · 리눅스 Claude in Chrome)로 영상을 먼저 보고 형식을 `research/template.md` 로 분석한 뒤 그 틀로 만든다. 고른 항목은 생성 버전보다 템플릿이 우선이고, 내용·문구·음원은 가져오지 않는다. `pace` 를 고르면 길이도 템플릿을 따른다(`short.json` 의 `target_seconds`, 15~60초).

## 📝 주제 쇼츠 — 실사 스토리 방식
첫 화면 「계획 세우기」 → `topic.html`. 순서: **주제 선정 → 대본 · 사실 확인 → 실사 스토리 이미지 → 덩어리 모션 → (고치기) → 동의 → 영상**.
1. 대본이 나오면 계획 에이전트(`prompts/topic_plan.md` B단계)가 장면마다 대본 내용에 맞는 **실사(사진 같은) 세로 이미지**를 만들어 스토리를 먼저 짠다 → `topic/<id>/story/shotN.png`.
   무료만 쓴다: 제미나이 웹(크롬 · 윈도우는 ego) → Leonardo AI 무료 토큰 → Pexels 사진 순. 제미나이 API 이미지 · Imagen · Muse · Flow 는 이 단계에서 쓰지 않는다.
2. 덩어리 모션(`tools/shop_animatic.py`)은 그 실사 이미지를 장면 카메라(`motion`)대로 움직이고 그 위에 덩어리 테두리를 그린다. 표에 장면별 이미지 썸네일이 나온다.
3. 동의 방법: **🖼️ 실사 이미지 그대로 (무료)** · Muse Video 2 · 구글 Flow(실사 이미지를 시작 프레임으로 움직이는 영상) · Leonardo(이미지가 없는 장면만).
4. 최종 영상은 `short.json` 의 `"overlay": "captions"` — 실사 이미지/영상 위에 **설명 자막 · 자막 · 효과만** 얹는다 (모션그래픽 도형 없음).

### 📖 줄거리로 만들기 · 🎬 무료 크레딧 앱 고르기 (makelong 의 새 보드 · 영상 앱 고르기와 같은 방식)
- 첫 화면 「📖 줄거리로 만들기」에 줄거리(또는 한 줄에 한 장면인 대본) · 길이(자동/15~60초) · 덧붙일 요청을 넣고 **계획 세우기** → 주제 찾기를 건너뛰고 Claude가 그 줄거리로 대본 → 실사 스토리 이미지 → 계획 → **덩어리 모션**까지 만든다 (크레딧 안 씀 · `prompts/topic_plan.md` 「줄거리로 만들기」).
- 계획 화면 「🎬 영상 제작 — 무료 크레딧 앱 고르기」: 🖼️ 실사 이미지 그대로 · 🎬 구글 Flow(하루 50) · 🎞️ Dreamina(하루 120) · 🎨 Leonardo(하루 150 토큰) · 🎥 Muse 카드에 하루 무료 몫 · 이 계획에 드는 크레딧 · 「오늘 무료로 다 돼요 / 무료로 N일」 · 최근 잔액(makeshort 작업 기록 + myfolder `my-app/credit-checks.json`)이 나온다. 카드를 고르고 🆓 버튼을 누르면 그 앱의 **무료 몫 안에서만** 만든다 — 구매 · 충전 · 구독은 누르지 않는다.
- 앱 목록 · 단가: `tools/apps.py` (`python tools/apps.py list`). Dreamina 지시서는 `prompts/app_clips.md`. 에이전트가 읽은 잔액은 `python tools/apps.py balance <앱> <값>` 으로 myfolder 대시보드에도 남는다.

## 🛒 쇼핑 쇼츠 (쿠팡 · 네이버 인기 상품 → Muse Video 2)
상단 메뉴 「🛒 쇼핑 쇼츠」(`shop.html`). 두 번에 나눠 실행해 **동의하기 전에는 크레딧을 쓰지 않는다.**
1. **🔍 분석하고 계획 세우기** → 계획 에이전트(`prompts/shop_plan.md`)가 브라우저의 제미나이 웹(무료)으로 쿠팡·네이버 인기 상품을 고르고, 비슷한 인기 쇼핑쇼츠를 찾아 **1초 단위**로 화면·자막·말·소리·컷을 적고 훅·엔딩 구조를 정리한다 → 같은 구조·타이밍으로 30초 계획 → muse.ai 화면에서 무료 분량·크레딧을 **읽기만** 한다 → `tools/shop_animatic.py` 가 **30초 덩어리 미리보기**(`shop/<id>/animatic.mp4`)와 예상 크레딧·가격을 만든다.
2. 화면에서 미리보기 · 예상 가격(공식 API 초당 $0.08 기준, 원화는 `MAKESHORT_KRW_PER_USD`, 기본 1450) · 크레딧 · **무료로 만들 수 있는 분량**을 보고 **🆓 무료 분량만** 또는 **💳 동의하고 만들기**를 누른다 → 제작 에이전트(`prompts/shop_make.md`)가 https://muse.ai/ 에서 Muse Video 2로 승인한 범위 안의 장면만 만들고, 내레이션·음악·자막을 넣어 `render.py`(`clip_style: product`)로 `final.mp4` 를 만든다.
- 기준 영상은 **구조·타이밍·컷 리듬만** 따른다. 화면·문구·음원은 새로 만든다 (저작권). 제품 모습은 상품 페이지 사진 그대로 두고 과장하지 않는다. 제휴 링크를 쓰면 설명에 대가성 문구, AI 장면이 있으면 「AI로 만든 장면 포함」을 넣는다.
- Muse Video 2 는 메타가 공식 MCP를 내지 않아 브라우저(윈도우 ego · 리눅스 Claude in Chrome)로 쓴다. 무료 한도도 공개되지 않아 에이전트가 화면에서 읽은 값만 보여 준다.
- **🆓 Leonardo AI 이미지로**: Muse · 구글 Flow 대신 Leonardo AI 무료 플랜(하루 150 토큰, 24시간마다 다시 채워짐 · 이월 없음)으로 장면을 세로 9:16 **정지 이미지**(`images/sceneN.png`)로 만든다 → render.py 가 켄번스로 깐다. 무료 토큰 안에서만 만들고 업그레이드·구매는 하지 않는다 (`prompts/leonardo_images.md`). 무료 계정은 결과물·프롬프트가 커뮤니티에 공개되니 얼굴·개인정보·미공개 기획은 넣지 않는다. 첫 화면 「AI 재료」에서도 `Leonardo AI 이미지`를 고를 수 있다.
- `shop/` 은 PC마다 따로 (git 제외).

## 업로드 주소 정하기
상세 화면 「📎 업로드 주소 붙여넣기」에 내 채널·페이지의 업로드 주소를 붙여넣으면 플랫폼을 알아서 판별해 `data/settings.json` 에 저장한다 (https · 그 플랫폼 도메인만 받는다).
- **⚡ 올리기 준비**: 문구 복사 + mp4 내려받기 + 내 업로드 주소 새 탭 열기를 한 번에 → 영상을 끌어다 놓고 문구를 붙여넣으면 끝.
- **🚀 올리기 (에이전트)**: 저장한 주소가 업로드 에이전트 지시서에 들어가 그 주소로 올린다.

## 손으로 렌더만 하기
```
python tools/render.py <slug> --still 3.2   # 3.2초 장면 확인용 PNG
python tools/render.py <slug>               # final.mp4 · captions.srt · thumb.jpg
python tools/build_index.py
```
- 내레이션: edge-tts `ko-KR-SunHiNeural` (무료). 일레븐랩스 Yeonhee 음성을 쓰려면 직접 만든 mp3를 `narration_override.mp3` 로 넣는다 (API 키는 코드에 적지 않는다).
- 배경음은 코드로 합성 → 저작권 확인이 필요 없다. 장면 전환에 휙 소리.
- 30초보다 길면 말 속도를 자동으로 올린다(최대 +40%).

## 구조
```
index.html / short.html    메인(쇼츠 만들기·진행 상황·목록) / 상세(영상·장면·플랫폼별 문구·올리기)
assets/                    style.css, common.js, app.js, short.js
server.py                  정적 서버(+영상 Range) + API (/api/make · /api/render · /api/upload → paseo run)
prompts/make_short.md      제작 에이전트 지시서 ← 흐름을 바꾸려면 여기를 고친다
prompts/upload_short.md    업로드 에이전트 지시서
prompts/shop_plan.md · shop_make.md   쇼핑 쇼츠 계획 · 제작(승인 뒤) 지시서
shop.html · assets/shop.js · tools/shop_animatic.py   쇼핑 쇼츠 탭 · 덩어리 미리보기
docs/SCRIPT_RULES.md       대본·제작 규칙 (옵시디언 대본규칙 · AI 제작 4원칙 · 쇼츠 트렌드)
docs/SHORT_SCHEMA.md       short.json 형식
tools/render.py            TTS · 배경음 · 자막 · 모션그래픽 · mp4
shorts/<slug>/             short.json, final.mp4, thumb.jpg, captions.srt, research/
data/jobs.json             작업 상태 (git 제외)
```

## 일레븐랩스 목소리 고르기
첫 화면의 「🎙️ 일레븐랩스 목소리 고르기」에서 미리듣기 · 가격(크레딧 · 달러 · 원)을 보고 고른다. 안 고르면 예전처럼 자동.
- 목록은 `tools/eleven_voices.json`(저장본). API 키가 있으면 실시간 목록 · 목소리별 요금 배율 · 남은 크레딧이 나온다.
- 키: 윈도우 `setx ELEVENLABS_API_KEY "키"` / 리눅스 `~/.config/environment.d/elevenlabs.conf` 에 `ELEVENLABS_API_KEY=키` 한 줄 (`chmod 600`). 키는 PC에만 둔다.
- 라이브러리 목소리는 유료 플랜(Starter 이상)에서만 API 로 쓸 수 있다. 실패하면 다른 유료 목소리로 바꾸지 않고 edge-tts(무료)로 만든다.
- `tools/elevoices.py` · `tools/eleven_voices.json` · `assets/voicepick.*` 는 makeshort 와 makelong 이 같은 파일이다 — 고치면 양쪽에 복사.
