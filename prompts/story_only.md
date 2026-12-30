## 2단계 — 영상 모델 없이 실사 스토리 이미지 그대로 (무료)
사용자가 Muse · 구글 Flow · Leonardo 를 쓰지 않고 **계획 때 만든 실사 스토리 이미지 그대로** 만들기를 골랐다. 크레딧 · 토큰을 쓰는 곳이 없고 브라우저도 열지 않는다 (목소리 단계의 일레븐랩스 · 배경음악만 4단계대로).
1. 1단계에서 옮긴 `shorts/<slug>/images/scene<k>.png` 가 장면마다 있는지 본다. 없는 장면은 색 배경 + 자막으로 나간다 — notes 에 장면 번호를 적는다 (새로 만들지 않는다).
2. `plan.json` 의 `spent` 에 `{"engine": "story", "shots": [], "total_seconds": 0, "total_credits": 0}` 을 적는다. `--status visuals --note "실사 스토리 이미지 <n>장 그대로"`.
3. 3단계부터는 클립 없이 이미지만 쓴다. `short.json` 의 `variant.route` 는 `story_image`, 마지막 답변에는 실사 이미지 장면 수와 없던 장면을 적는다.
