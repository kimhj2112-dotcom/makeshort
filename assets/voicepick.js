// 🎙️ 일레븐랩스 목소리 고르기 — makeshort 와 makelong 이 같은 파일을 쓴다 (고치면 양쪽에 복사)
// const vp = VoicePick(상자, { chars: () => 글자 수, unit: "쇼츠 1편", onChange }); vp.value() → {voice_id, model} | null
function VoicePick(box, { chars, unit, onChange = () => {} }) {
  const USE = { narrative_story: "이야기", conversational: "대화", characters_animation: "캐릭터", social_media: "SNS", entertainment_tv: "방송", advertisement: "광고", informative_educational: "정보·교육" };
  const AGE = { young: "젊은", middle_aged: "중년", old: "노년" }, SEX = { female: "여성", male: "남성", neutral: "중성" };
  const uid = "vp" + Math.random().toString(36).slice(2, 8);
  let data = null, chosen = null, model = "", limit = 24, playing = "";
  const audio = new Audio();
  audio.preload = "none";
  const num = (n) => Math.round(n).toLocaleString("ko-KR");
  const q = (s) => box.querySelector(s);

  box.classList.add("vp");
  box.innerHTML = `<details><summary>🎙️ 일레븐랩스 목소리 고르기 <span class="chip v vp-now">자동</span></summary>
    <div class="vp-body"><p class="hint vp-status" role="status">목소리를 불러오는 중…</p>
      <div class="vp-tools" hidden>
        <input type="search" class="vp-q" placeholder="이름·느낌 검색 (예: calm, 내레이션)" aria-label="목소리 검색">
        <select class="vp-sex" aria-label="성별"><option value="">여성·남성 모두</option><option value="female">여성</option><option value="male">남성</option></select>
        <select class="vp-free" aria-label="요금"><option value="">무료·유료 모두</option><option value="free">무료 플랜 가능</option><option value="paid">유료 플랜 전용</option></select>
        <select class="vp-model" aria-label="음성 모델"></select>
        <button type="button" class="btn vp-clear">자동으로 되돌리기</button>
      </div>
      <div class="vp-list" role="radiogroup" aria-label="일레븐랩스 목소리"></div>
      <button type="button" class="btn vp-more" hidden>더 보기</button>
      <details class="vp-plans" hidden><summary>요금제별 가격 보기</summary><div class="vp-table"></div></details></div></details>`;

  function cost(v) {
    const m = data.models[model], credits = chars() * m.credits * (v.rate || 1);
    const usd = v.fiat_rate ? credits / 1000 * v.fiat_rate : chars() / 1000 * m.usd_per_1k * (v.rate || 1);
    return { credits, usd, krw: usd * data.krw_per_usd };
  }
  const priceText = (v) => { const c = cost(v); return `${unit} 약 ${num(c.credits)}크레딧 · $${c.usd.toFixed(c.usd < 1 ? 3 : 2)} (${num(c.krw)}원)${v.rate && v.rate !== 1 ? ` · 요금 ${v.rate}배` : ""}`; };

  function shown() {
    const s = q(".vp-q").value.trim().toLowerCase(), sex = q(".vp-sex").value, fr = q(".vp-free").value;
    return data.voices.filter((v) => (!sex || v.gender === sex) && (!fr || (fr === "free") === v.free)
      && (!s || `${v.name} ${v.desc} ${USE[v.use_case] || ""} ${AGE[v.age] || ""}`.toLowerCase().includes(s)));
  }

  function draw() {
    const list = shown();
    q(".vp-list").innerHTML = list.slice(0, limit).map((v) => `<div class="vp-card ${chosen?.id === v.id ? "on" : ""}">
      <label><input type="radio" name="${uid}" value="${esc(v.id)}" ${chosen?.id === v.id ? "checked" : ""}><b>${esc(v.name)}</b></label>
      <div class="vp-tags"><span class="chip ${v.free ? "ok" : "v"}">${v.free ? "무료 플랜 가능" : "유료 플랜 · Starter $6/월~"}</span>${[SEX[v.gender], AGE[v.age], USE[v.use_case], v.lang === "ko" ? "" : "외국어 원어민"].filter(Boolean).map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>
      ${v.desc ? `<p title="${esc(v.desc)}">${esc(v.desc)}</p>` : ""}
      <div class="vp-foot"><small>${priceText(v)}</small>${v.preview ? `<button type="button" class="btn" data-play="${esc(v.id)}" aria-label="${esc(v.name)} 미리듣기">${playing === v.id ? "■ 멈춤" : "▶ 듣기"}</button>` : ""}</div></div>`).join("")
      || `<p class="hint">조건에 맞는 목소리가 없어요.</p>`;
    q(".vp-more").hidden = list.length <= limit;
    q(".vp-more").textContent = `더 보기 (${num(list.length - limit)}개 남음)`;
    q(".vp-table").innerHTML = `<table><thead><tr><th>요금제</th><th>월 요금</th><th>월 크레딧</th><th>${esc(unit)} 기준</th><th>라이브러리 목소리</th></tr></thead><tbody>${data.plans.map((p) =>
      `<tr><td>${esc(p.label)}</td><td>${p.usd ? `$${p.usd} (${num(p.usd * data.krw_per_usd)}원)` : "0원"}</td><td>${num(p.credits)}</td><td>약 ${num(Math.floor(p.credits / Math.max(1, chars() * data.models[model].credits)))}편</td><td>${p.usd ? "가능" : "API 불가"}</td></tr>`).join("")}</tbody></table>
      <p class="hint">2026-12-31 공식 가격 · 1달러 ${num(data.krw_per_usd)}원 기준 · 세금 별도. 요금제 안의 크레딧에서 먼저 빠져요. 구독은 <a href="https://elevenlabs.io/pricing" target="_blank" rel="noopener">elevenlabs.io</a>에서 직접 해야 해요.</p>`;
    now();
  }
  function now() {
    q(".vp-now").textContent = chosen ? `${chosen.name} · ${priceText(chosen)}` : "자동";
  }
  function status() {
    const a = data.account, out = [`목소리 ${data.voices.length}개 (${data.date}${data.live ? " 실시간" : " 저장 목록"})`];
    if (!data.key) out.push("⚠️ 이 PC에는 일레븐랩스 API 키가 없어요 — 키를 넣어야 고른 목소리로 바로 만들어요");
    if (a) out.push(`요금제 ${a.tier} · 이번 달 남은 크레딧 ${num(Math.max(0, a.limit - a.used))}`);
    if (!data.live) out.push("목소리별 추가 요금 배율은 키를 넣으면 나와요 (지금은 기본 1배로 계산)");
    if (data.error) out.push(data.error);
    if (chosen && !chosen.free && (!a || a.tier === "free")) out.push("고른 목소리는 유료 플랜(Starter $6/월 이상)이 있어야 API로 만들어져요. 안 되면 무료 목소리로 대신해요");
    q(".vp-status").textContent = out.join(" · ");
  }
  function set(v) { chosen = v; now(); if (data) { status(); draw(); } onChange(v); }

  async function load() {
    if (data || load.busy) return;
    load.busy = true;
    try {
      data = await api("api/eleven");
      model = data.default_model;
      q(".vp-model").innerHTML = Object.entries(data.models).map(([id, m]) => `<option value="${esc(id)}">${esc(m.label)} · 1천 자 $${m.usd_per_1k}</option>`).join("");
      q(".vp-model").value = model;
      q(".vp-tools").hidden = q(".vp-plans").hidden = false;
      status(); draw();
    } catch (e) { q(".vp-status").textContent = e.status === 404 ? "서버가 예전 버전이에요. 서버를 다시 켜 주세요" : `목소리를 불러오지 못했어요: ${e.message}`; }
    finally { load.busy = false; }
  }
  function mark() { box.querySelectorAll("[data-play]").forEach((b) => { b.textContent = b.dataset.play === playing ? "■ 멈춤" : "▶ 듣기"; }); }
  function stop() { audio.pause(); playing = ""; mark(); }
  audio.addEventListener("ended", stop);

  q("details").addEventListener("toggle", (e) => { if (e.target !== q("details")) return; if (e.target.open) load(); else stop(); });
  box.addEventListener("click", (e) => {
    const b = e.target.closest("[data-play]");
    if (b) {
      if (playing === b.dataset.play) return stop();
      const id = b.dataset.play;
      playing = id; audio.src = data.voices.find((v) => v.id === id).preview; mark();
      audio.play().catch((err) => { if (err.name !== "AbortError" && playing === id) { stop(); toast("미리듣기를 재생하지 못했어요"); } });
    } else if (e.target.closest(".vp-more")) { limit += 24; draw(); } else if (e.target.closest(".vp-clear")) set(null);
  });
  box.addEventListener("change", (e) => {
    if (e.target.name === uid) { const id = e.target.value; set(data.voices.find((v) => v.id === id)); box.querySelector(`input[value="${id}"]`)?.focus({ preventScroll: true }); return; }
    if (e.target.matches(".vp-model")) model = e.target.value;
    if (e.target.matches("select")) { limit = 24; draw(); }
  });
  q(".vp-q").addEventListener("input", () => { limit = 24; draw(); });
  return { value: () => chosen ? { voice_id: chosen.id, model } : null, clear: () => set(null), refresh: () => { if (data) draw(); } };
}
