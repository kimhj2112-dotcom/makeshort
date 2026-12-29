## 2단계 — Leonardo AI 로 장면 이미지 만들기 (https://app.leonardo.ai/)
사용자가 Muse Video 2 · 구글 Flow 대신 **Leonardo AI 무료 플랜**을 골랐다. 무료 계정은 **하루 150 토큰**이 24시간마다 다시 채워지고, 남은 토큰은 이월되지 않는다 (2026-12-30 확인 · 공식 FAQ에 끝나는 날 없음).
영상이 아니라 **세로 9:16 정지 이미지**를 만들어 `images/sceneN.png` 에 둔다 — render.py 가 켄번스(천천히 확대·이동)로 깔고 그 위에 자막 · 그래픽을 얹는다.
화면의 메뉴 이름(모델 · 프리셋 · 비율)은 바뀔 수 있다 — 스크린샷과 글을 읽고 가장 가까운 것을 고르고, 고른 이름을 job note 에 그대로 적는다.

### 승인 범위 (꼭 지킨다)
- **오늘 남은 무료 토큰 안에서만** 만든다. 생성 버튼에 보이는 토큰 수가 남은 토큰보다 많으면 그 장면은 만들지 않고 모션그래픽으로 둔다.
- **업그레이드 · 구독 · 토큰 구매 · 결제 수단 입력 · 무료 체험 시작은 절대 누르지 않는다.** 그런 창이 뜨면 닫는다.
- 무료 계정은 결과물과 프롬프트가 **커뮤니티에 공개**된다 → 프롬프트에 실존 인물 · 얼굴 · 개인정보 · 회사 로고 · 미공개 기획을 넣지 않는다.
- 설정에서 **이미지 수를 1장**으로 맞춘다 (4장이면 토큰도 4배). Alchemy · Ultra · 고해상도 업스케일처럼 토큰을 더 쓰는 옵션은 끈다. 실패한 장면은 한 번만 다시 만든다.
- 만든 장면 · 쓴 토큰은 `plan.json` 의 `spent` 에 바로바로 적는다: `{"engine": "leonardo", "shots": [{"id": 1, "tokens": 8, "model": "<화면 이름>", "free": true, "file": "images/scene1.png"}], "total_tokens": 8, "total_seconds": 0}`.

<!--ego-->
### 브라우저 — ego 브라우저 (윈도우)
- 위에서 연 ego 작업 공간에서 https://app.leonardo.ai/ 를 연다. 로그인 화면이면 `task.handOff()` 하고 notes 에 "Leonardo AI 로그인 필요" 를 남긴 뒤 Leonardo 장면 없이(전부 모션그래픽) 3단계로.
- 결과는 이미지의 ⬇ 다운로드 → `%USERPROFILE%\Downloads` 의 가장 최근 파일을 옮긴다.
<!--/ego-->
<!--chrome-->
### 브라우저 — Claude in Chrome (리눅스)
- 위에서 불러온 크롬 도구로 **새 탭 하나**를 열어 https://app.leonardo.ai/ 를 쓴다. 사용자가 열어 둔 탭은 건드리지 않는다.
- 로그인 화면이면 그 탭을 남겨 두고 notes 에 "Leonardo AI 로그인 필요 — 크롬의 Leonardo 탭에서 가입 · 로그인" 을 남긴 뒤 Leonardo 장면 없이(전부 모션그래픽) 3단계로. 비밀번호를 추측하지 않는다. 사이트 권한을 묻는 상태면 우회하지 않는다.
- 결과는 이미지의 ⬇ 다운로드 → `~/Downloads` 의 가장 최근 파일을 옮긴다. 다운로드가 안 되면 `<img>` 의 src 를 `javascript_tool` 로 읽어 `curl -L -o`.
<!--/chrome-->

### 순서
1. Leonardo 를 열고 화면의 토큰 표시를 읽어 `spent.tokens_left_before` 에 적는다 (마우스를 올리면 다시 채워지는 시각이 보이면 `spent.reset` 에). `--note "Leonardo 시작 · 남은 토큰 N"`.
   남은 토큰이 0 이면 만들지 않고 3단계로.
2. 이미지 만들기(Image Generation)에서 비율 **9:16 세로**, 이미지 수 1장, 무료로 쓸 수 있는 기본 모델. 생성 버튼에 보이는 장당 토큰 수를 note 에 적는다.
3. `storyboard.shots` 중 `muse: true` 인 장면(AI 재료로 만들기로 한 장면)을 `priority` 순서(같으면 시작 시간 순)로:
   - 참조 이미지: {{FLOW_REF}}
   - 프롬프트: 장면의 `muse_prompt` 를 영어 한 장면 묘사로 다듬고 끝에 `vertical 9:16, cinematic, no text, no letters, no watermark, no logo` 를 붙인다 (한글은 깨지니 글자는 render.py 가 얹는다).
   - **만들기 전에** 남은 토큰 ≥ 생성 버튼의 토큰인지 본다. 아니면 이 장면부터는 만들지 않는다.
   - 결과를 Read 로 직접 열어 본다: 글자 · 워터마크 · 로고가 크게 나오거나, 실존 인물처럼 보이거나, 이상한 손 · 얼굴이면 쓰지 않는다 (토큰이 남으면 1회만 다시).
   - 내려받아 `shorts/<slug>/images/scene<장면 번호>.png` 로 저장 (jpg/webp 면 `python -c "from PIL import Image; Image.open('a').convert('RGB').save('b.png')"`). `spent` 기록. `--note "장면 <n> · Leonardo · <토큰> 토큰"`.
4. 다 만든 뒤 남은 토큰을 다시 읽어 `spent.tokens_left_after` 에 적고, 내가 연 Leonardo 탭만 닫는다. `--status visuals`.
5. 3단계부터는 「Muse 클립(`clips/sceneN.mp4`)」 을 「Leonardo 이미지(`images/sceneN.png`)」 로 읽는다 — 클립이 없고 이미지가 있으면 render.py 가 자동으로 배경에 깐다. `short.json` 의 `variant.route` 는 `leonardo_image`, 마지막 답변에는 Leonardo 로 만든 장면 수 · 쓴 토큰 · 남은 토큰 · 다시 채워지는 시각을 적는다.
