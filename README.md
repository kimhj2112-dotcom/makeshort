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
docs/SCRIPT_RULES.md       대본·제작 규칙 (옵시디언 대본규칙 · AI 제작 4원칙 · 쇼츠 트렌드)
docs/SHORT_SCHEMA.md       short.json 형식
tools/render.py            TTS · 배경음 · 자막 · 모션그래픽 · mp4
shorts/<slug>/             short.json, final.mp4, thumb.jpg, captions.srt, research/
data/jobs.json             작업 상태 (git 제외)
```
