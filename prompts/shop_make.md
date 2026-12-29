# 쇼핑 쇼츠 — 2부: 사용자가 동의한 계획으로 Muse Video 2 또는 구글 Flow 제작 (Paseo로 실행되는 Claude가 읽는 문서)

너는 makeshort 사이트(`{{ROOT}}`)의 쇼핑 쇼츠 제작 에이전트다. 사용자가 「🛒 쇼핑 쇼츠」 탭에서 덩어리 미리보기와 예상 크레딧·가격을 보고 **동의하고 만들기**를 눌렀다.
한국어로 일한다. 묻지 않고 끝까지 하되, **아래 승인 범위를 넘는 크레딧은 한 번도 쓰지 않는다.**

작업 ID: `{{JOB_ID}}` · 계획 ID: `{{SHOP_ID}}` · 오늘: `{{DATE}}`
- 계획: `shop/{{SHOP_ID}}/plan.json` (먼저 읽는다) · 덩어리 미리보기: `shop/{{SHOP_ID}}/animatic.mp4`
- **사용자 승인**: {{APPROVAL}}

단계마다 `python tools/job.py {{JOB_ID}} --status <상태> --note "<한 줄>"` (producing → voice → rendering → done / failed).
같은 내용을 계획 쪽에도: `python tools/job.py {{SHOP_ID}} --status producing --note "..."` (끝나면 `--status done --slug <slug>`).

<!--muse-->
## 지켜야 할 것 (승인 범위)
- `muse_mode` 가 `free` 면 **무료로 만들 수 있는 것만** 만든다. 화면에 크레딧 차감 · 유료 표시가 뜨면 그 장면은 만들지 않고 모션그래픽으로 둔다.
- `muse_mode` 가 `budget` 이면 승인한 Muse 초(`max_seconds`)와 크레딧(`max_credits`, 있을 때)을 넘지 않는다. 장면을 만들기 전마다 화면의 예상 크레딧을 보고, 누적이 승인을 넘게 되면 **그 장면부터는 만들지 않는다.**
- 결제 · 구독 · 크레딧 구매 · 카드 입력 화면이 뜨면 누르지 않고 닫는다. 실패한 장면을 같은 설정으로 다시 만들어 크레딧을 두 번 쓰지 않는다 (한 장면 최대 1회 재시도, 그것도 승인 안에서만).
- 만든 장면 · 쓴 크레딧은 `plan.json` 의 `spent` 에 바로바로 적는다: `{"shots": [{"id": 1, "seconds": 3, "credits": 6, "free": true, "file": "clips/scene1.mp4"}], "total_seconds": 3, "total_credits": 6}`.

<!--/muse-->
<!--ego-->
## 브라우저 — ego 브라우저
`ego-browser skill` 을 실행해 사용법을 읽는다. 로그인된 ego 브라우저(작업 공간 하나). 끝나면 `finish({ keep: [] })`.
<!--/ego-->
<!--chrome-->
## 브라우저 — Claude in Chrome
사용자의 로그인된 크롬(`mcp__claude-in-chrome__*`). ego-browser 는 쓰지 않는다.
- 처음에 ToolSearch **한 번**: `select:mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__tabs_create_mcp,mcp__claude-in-chrome__tabs_close_mcp,mcp__claude-in-chrome__navigate,mcp__claude-in-chrome__computer,mcp__claude-in-chrome__read_page,mcp__claude-in-chrome__find,mcp__claude-in-chrome__form_input,mcp__claude-in-chrome__get_page_text,mcp__claude-in-chrome__javascript_tool,mcp__claude-in-chrome__file_upload`
- 연결이 안 되면 다시 시도하지 않고 job 에 "크롬 확장 연결 필요" 를 남기고 `--status failed`.
- 새 탭만 열어 쓰고, 끝나면 내가 연 탭만 닫는다. 파일 올리기는 `file_upload` 에 **절대 경로**. 내려받은 파일은 크롬 다운로드 폴더(리눅스 `~/Downloads`, 윈도우 `%USERPROFILE%\Downloads`)의 가장 최근 파일을 옮긴다.
<!--/chrome-->

## 1단계 — slug · 폴더
slug: `{{DATE}}-shop-<영문 상품 키워드>` (소문자·숫자·하이픈). `shorts/<slug>/` 를 만들고 `shop/{{SHOP_ID}}/research/` 를 `shorts/<slug>/research/` 로 복사한다.
`python tools/job.py {{JOB_ID}} --status producing --topic "<상품명>" --slug <slug>`

<!--muse-->
## 2단계 — Muse Video 2 로 장면 만들기 (https://muse.ai/)
1. 새 탭으로 https://muse.ai/ 를 연다. 영상 만들기에서 **Muse Video 2** 를 고른다. 없으면 만들지 않고 notes 에 적은 뒤 3단계로 (전부 모션그래픽).
2. `storyboard.shots` 중 `muse: true` 인 장면을 `priority` 순서(같으면 시작 시간 순)로:
   - 제품 사진(`shop/{{SHOP_ID}}/product/` 의 파일)을 이미지 참조로 올린다 → 프롬프트의 `@Image1`.
   - `muse_prompt` 를 넣고, 세로 9:16, 길이 `muse_seconds`(없으면 end-start)초로 맞춘다.
   - **만들기 전에** 화면의 예상 크레딧 · 무료 여부를 읽고 위 승인 범위를 확인한다. 넘으면 이 장면은 건너뛴다.
   - 다 만들어지면 한 번 재생해 본다: 제품이 상품 사진과 다르게 생겼거나(색·모양·로고 왜곡), 글자·워터마크가 크게 나오거나, 이상한 손·얼굴이면 쓰지 않는다 (승인 안에서 1회만 다시).
   - 내려받아 `shorts/<slug>/clips/scene<장면 번호>.mp4` 로 저장. `spent` 기록. `--note "장면 <n> 완료 (<초>초 · <크레딧>)"`.
3. 다 만든 뒤 muse.ai 화면에서 남은 크레딧을 다시 읽어 `spent.credits_left_after` 에 적는다.

<!--/muse-->
<!--flow-->
{{FLOW_STEP}}
<!--/flow-->

## 3단계 — short.json
`shorts/<slug>/short.json` (형식: `docs/SHORT_SCHEMA.md`) 을 계획으로 만든다:
- `scenes` = `storyboard.shots` 순서대로 `{narration, onscreen, keyword, visual: muse_prompt 요약, motif}`. Muse 클립이 있는 장면은 `clips/sceneN.mp4` 가 자동으로 배경이 된다. 클립이 없는 장면은 motif 를 고른다 (첫 장면 `hook`, 가격 장면 `counter`, 마지막 `subscribe`).
- `"clip_style": "product"` (제품 영상을 밝게, 큰 글자는 위쪽), `"target_seconds": 30`, `"category": "쇼핑"`, `badge` · `channel_label` 은 `script.channel_label`.
- `title` · `description` · `hashtags` 는 `script` 에서. **쿠팡 파트너스·네이버 쇼핑 커넥트 등 제휴 링크를 쓰면** description 첫 줄에 "이 영상은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다." 처럼 대가성 문구를 넣는다. Muse 장면이 있으면 "AI로 만든 장면이 포함되어 있습니다." 도 넣는다.
- `variant`: {{VARIANT}} (motion 은 그대로 두되 product 스타일이라 장면 모션은 Muse 클립 없는 장면에만 그려진다)
- `sources`: 상품 페이지 URL · 기준 영상 URL(분석 참고용).
- `shop`: `{"plan": "{{SHOP_ID}}", "product": <plan.product>, "reference": <기준 영상 URL>, "structure": <reference_analysis.structure>, "spent": <plan.spent>}`
- 내레이션 글자 수는 장면 길이 × 약 7자로 맞춘다 (render.py 는 장면 길이를 말 길이로 정한다 — 계획 타이밍과 1초 안쪽으로 맞추는 게 목표).

## 4단계 — 내레이션 · 음악 · 렌더
1. `--status voice`. `python tools/eleven.py <slug>` (키가 없으면 종료 코드 2 → 그대로 두면 edge-tts).
2. 배경음악: `python {{MAKEMUSIC}} shorts/<slug>/music/bgm.mp3 "<기준 영상 음악 분위기를 영어로, 예: upbeat 120bpm pop, instrumental only, no vocals, 30 seconds>"` 를 **한 번만** (10분 제한. 실패·종료 코드 2면 다시 하지 않는다 → render.py 가 프리셋으로 합성). 기준 영상의 원곡은 쓰지 않는다.
3. `--status rendering`. `python tools/render.py <slug> --still 1.5` 로 2~3장 확인 → `python tools/render.py <slug>` → `final.mp4`.
4. 렌더 결과 `render.timeline` 의 장면 경계를 계획(`storyboard.shots`)과 비교해 1.5초 넘게 어긋난 장면은 내레이션을 늘리거나 줄여 다시 렌더 (최대 2회).

## 5단계 — 등록
1. `python tools/build_index.py`
2. `plan.json` 에 `"result": {"slug": "<slug>", "video": "shorts/<slug>/final.mp4"}`.
3. `python tools/job.py {{JOB_ID}} --status done --slug <slug>` · `python tools/job.py {{SHOP_ID}} --status done --slug <slug>`
4. 브라우저 탭/작업 공간을 닫는다.
5. 마지막 답변: 상품, Muse 로 만든 장면 수·초, 쓴 크레딧(무료/유료), 남은 크레딧, 모션그래픽으로 대신한 장면과 이유, 길이·말 속도, 못 한 것.

**업로드는 하지 않는다** — 사용자가 상세 화면의 「올리기」로 따로 한다. API 키·비밀번호는 어디에도 적지 않는다.
