// 🛒 쇼핑 쇼츠: 계획 세우기 → 덩어리 미리보기 · 예상 크레딧 → 동의하고 만들기
let current = new URLSearchParams(location.search).get("id") || "";
let shownStatus = "";

const won = (n) => (n || n === 0) ? `${Math.round(n).toLocaleString("ko-KR")}원` : "–";
const usd = (n) => (n || n === 0) ? `$${Number(n).toFixed(2)}` : "–";
const ROLE = { hook: "훅", problem: "문제", demo: "시연", proof: "증거", detail: "디테일", price: "가격", compare: "비교", cta: "엔딩·CTA", ending: "엔딩" };

async function loadList() {
  let plans = [];
  try { plans = (await api("api/shop/list")).plans; } catch { $("#plans").innerHTML = `<div class="empty">서버에 연결하지 못했어요 (start.bat 실행)</div>`; return; }
  $("#plans").innerHTML = plans.slice(0, 8).map(({ job: j, product, estimate: e, result }) => {
    const st = j.stale ? "stale" : j.status === "done" ? "done" : j.status === "failed" ? "failed" : "";
    const what = product || j.topic || "인기 상품 자동";
    const sub = j.status === "awaiting_approval" && e ? `승인 기다림 · Muse ${e.muse_seconds}초 · 약 ${usd(e.usd)}` : (LABEL[j.status] || j.status) + (j.stale ? " (에이전트 멈춤)" : "");
    return `<a class="job ${st}" href="shop.html?id=${encodeURIComponent(j.id)}" style="text-decoration:none;color:inherit${j.id === current ? ";border-color:var(--accent)" : ""}">
      <span class="pulse"></span>
      <div><div class="t">${esc(what)}</div><div class="s">${esc(sub)} · ${esc((j.log || []).slice(-1)[0] || "")}</div></div>
      <span class="chip">${result ? "영상 완성" : esc(j.created?.slice(5, 16).replace("T", " ") || "")}</span></a>`;
  }).join("") || `<div class="empty">아직 계획이 없어요. 위 버튼을 눌러 보세요.</div>`;
}

function table(head, rows) {
  return `<table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}

function renderEstimate(job, plan) {
  const e = plan.estimate || {}, s = e.screen || {}, a = plan.approval || job.approval;
  const free = "free_cover_seconds" in e;
  const lines = [
    ["Muse 장면", `${e.muse_clips ?? "–"}개 · <b>${e.muse_seconds ?? "–"}초</b> (나머지는 무료 모션그래픽)`],
    ["예상 가격", `<b>${usd(e.usd)}</b> ≈ ${won(e.krw)} <span class="hint">(공식 API 초당 $0.08 · 1달러 ${e.krw_per_usd || "–"}원 기준)</span>`],
    ["예상 크레딧", e.credits != null ? `<b>${e.credits}</b> 크레딧 <span class="hint">(muse.ai 화면: ${esc(s.credits_note || `초당 ${s.credits_per_second}`)})</span>` : `<span class="hint">muse.ai 화면에서 크레딧 단가를 읽지 못했어요</span>`],
    ["남은 크레딧", s.credits_left != null ? `${s.credits_left}` : "–"],
    ["무료로 만들 수 있는 분량", free ? `<b>${e.free_cover_seconds}초</b> (장면 ${esc((e.free_shot_ids || []).join(", ") || "없음")}) · 무료 한도 ${e.free_seconds}초${s.reset ? ` · ${esc(s.reset)} 다시 참` : ""}<br><span class="hint">${esc(s.free_note || "")}</span>`
      : `<span class="hint">무료 한도를 확인하지 못했어요${s.login_needed ? " — muse.ai 로그인 필요" : ""}. 메타가 무료 한도를 공개하지 않아 화면에서만 알 수 있어요.</span>`],
    ...(free ? [["무료를 넘는 부분", `${e.paid_seconds}초 · 약 ${usd(e.paid_usd)} ≈ ${won(e.paid_krw)}`]] : []),
  ];
  let action = "";
  if (a) action = `<div class="linkbox">✅ ${esc(a.at?.replace("T", " ") || "")} 승인 — ${a.mode === "free" ? "무료 분량만" : `예상 ${usd(a.usd)}(${a.max_seconds}초)까지`}${plan.spent ? ` · 쓴 것: ${plan.spent.total_seconds ?? 0}초 / ${plan.spent.total_credits ?? 0} 크레딧` : ""}</div>`;
  else if (job.status === "awaiting_approval") action = `
    <div class="upload-row">
      <button class="btn-make" id="okFree" ${free && e.free_cover_seconds > 0 ? "" : "disabled title='무료 분량을 확인하지 못했어요'"}>🆓 무료 분량만 만들기</button>
      <button class="btn-make" id="okBudget" style="background:var(--accent)">💳 동의하고 만들기 (최대 ${usd(e.usd)})</button>
      <button class="btn" id="cancel">취소</button>
    </div>
    <p class="hint">「무료 분량만」은 크레딧이 차감되는 장면을 만들지 않고 모션그래픽으로 둬요. 「동의하고 만들기」는 위 Muse ${e.muse_seconds}초${e.credits != null ? ` · ${e.credits} 크레딧` : ""}을 넘으면 멈춰요. 어느 쪽이든 크레딧 구매·결제는 하지 않습니다.</p>`;
  $("#estimate").innerHTML = `<h3>예상 크레딧 · 가격</h3><div class="kv">${lines.map(([k, v]) => `<span class="hint">${k}</span><span>${v}</span>`).join("")}</div>${action}`;
  const go = async (mode, btn) => {
    const msg = mode === "free" ? "무료 분량만 Muse Video 2로 만들까요?" : `Muse Video 2로 최대 ${e.muse_seconds}초 (약 ${usd(e.usd)} ≈ ${won(e.krw)})까지 만들까요?`;
    if (!confirm(msg)) return;
    btn.disabled = true;
    try { await post("api/shop/approve", { id: current, mode }); toast("제작을 시작했어요"); load(); }
    catch (err) { toast(err.message); btn.disabled = false; }
  };
  $("#okFree")?.addEventListener("click", (ev) => go("free", ev.currentTarget));
  $("#okBudget")?.addEventListener("click", (ev) => go("budget", ev.currentTarget));
  $("#cancel")?.addEventListener("click", async () => { if (!confirm("이 계획을 취소할까요?")) return; await post("api/shop/cancel", { id: current }).catch((e) => toast(e.message)); load(); });
}

function render(job, plan, animatic) {
  $("#detail").hidden = false;
  const p = plan?.product || {};
  const res = plan?.result;
  $("#dHead").innerHTML = `<div class="meta"><span class="chip">${esc(LABEL[job.status] || job.status)}</span>${job.stale ? `<span class="chip">에이전트 멈춤</span>` : ""}<span>${esc(job.id)}</span></div>
    <h2>${esc(p.name || job.topic || "계획 세우는 중…")}</h2>
    ${res ? `<a class="btn" href="short.html?slug=${encodeURIComponent(res.slug)}">🎬 완성된 쇼츠 보기</a>` : ""}
    <div class="hint">${(job.log || []).slice(-4).map(esc).join("<br>")}</div>`;
  if (animatic) {
    const src = `shop/${encodeURIComponent(job.id)}/animatic.mp4`;
    const v = $("#anim video");
    if (!v || !v.src.endsWith(src)) $("#anim").innerHTML = `<video src="${src}" controls loop playsinline muted></video>`;
  }
  if (!plan) { ["#estimate", "#product", "#structure", "#seconds", "#shots"].forEach((s) => $(s).innerHTML = `<span class="hint">에이전트가 분석 중이에요…</span>`); return; }
  renderEstimate(job, plan);
  $("#product").innerHTML = `<h3>고른 상품</h3><div class="kv">
    <span class="hint">상품</span><span>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.name)}</a>` : esc(p.name || "")} · ${esc(p.source || "")}</span>
    <span class="hint">가격 · 리뷰</span><span>${esc(p.price || "–")} · ${esc(p.reviews || "–")}</span>
    <span class="hint">고른 이유</span><span>${esc(p.why || "")}</span>
    <span class="hint">다른 후보</span><span>${(plan.candidates || []).map((c) => esc(c.name)).join(" · ") || "–"}</span></div>`;
  const ra = plan.reference_analysis || {};
  const refs = (plan.references || []).map((r) => `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title || r.url)}</a> ${r.views ? `<span class="hint">${esc(r.views)}</span>` : ""}${r.main ? " <span class='chip v'>기준</span>" : ""}`).join("<br>");
  const obj = (o) => o && typeof o === "object" ? Object.entries(o).map(([k, v]) => `<b>${esc(k)}</b> ${esc(typeof v === "object" ? JSON.stringify(v) : v)}`).join(" · ") : esc(o || "–");
  $("#structure").innerHTML = `<div class="kv">
    <span class="hint">참고 영상</span><span>${refs || "–"}</span>
    <span class="hint">흐름</span><span>${esc(ra.structure || "–")}</span>
    <span class="hint">🪝 훅</span><span>${obj(ra.hook)}</span>
    <span class="hint">🏁 엔딩</span><span>${obj(ra.ending)}</span>
    <span class="hint">리듬</span><span>${obj(ra.rhythm)}</span></div>`;
  $("#seconds").innerHTML = (ra.seconds || []).length ? table(["초", "역할", "화면", "카메라", "자막", "말", "소리"],
    ra.seconds.map((x) => [x.t + (x.cut ? " ✂️" : ""), esc(ROLE[x.role] || x.role || ""), esc(x.shot || ""), esc(x.camera || ""), esc(x.caption || ""), esc(x.narration || ""), esc(x.audio || "")])) : `<span class="hint">${ra.missing ? "기준 영상을 열지 못해 일반 구조로 계획했어요" : "아직 없어요"}</span>`;
  const shots = plan.storyboard?.shots || [];
  $("#shots").innerHTML = table(["초", "역할", "만들기", "화면 글자 · 내레이션", "Muse 프롬프트"],
    shots.map((s) => [`${s.start}–${s.end}${s.ref_seconds ? `<br><span class="hint">원본 ${esc(s.ref_seconds)}</span>` : ""}`, esc(ROLE[s.role] || s.role || ""),
      s.muse === false ? "모션그래픽" : `Muse · ${s.muse_seconds || s.end - s.start}초${(plan.estimate?.free_shot_ids || []).includes(s.id) ? " 🆓" : ""}`,
      `<b>${esc(s.onscreen || "")}</b><br>${esc(s.narration || "")}`, `<span class="hint">${esc(s.muse_prompt || "")}</span>`]));
}

async function load() {
  loadList();
  if (!current) return;
  try {
    const d = await api(`api/shop?id=${encodeURIComponent(current)}`);
    render(d.job, d.plan, d.animatic);
    shownStatus = d.job.status;
  } catch (e) { $("#detail").hidden = false; $("#dHead").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

$("#btnPlan").addEventListener("click", async (e) => {
  ripple(e);
  const b = e.currentTarget; b.disabled = true;
  try {
    const job = await post("api/shop/plan", { product: $("#product").value, ref_url: $("#refUrl").value, source: document.querySelector("input[name=source]:checked").value });
    current = job.id; history.replaceState(null, "", `shop.html?id=${encodeURIComponent(job.id)}`);
    toast("계획 에이전트를 시작했어요 (10~20분)");
    load();
  } catch (err) {
    if (err.status === 409 && confirm("이미 진행 중인 계획이 있어요. 하나 더 시작할까요?")) {
      try { const job = await post("api/shop/plan", { product: $("#product").value, ref_url: $("#refUrl").value, source: document.querySelector("input[name=source]:checked").value, force: true }); current = job.id; load(); } catch (e2) { toast(e2.message); }
    } else toast(err.message);
  } finally { b.disabled = false; }
});

load();
// 승인 화면을 보는 중에는 버튼이 다시 그려지지 않게 — 진행 중일 때만 새로고침
setInterval(() => { if (!current || !["awaiting_approval", "done", "failed"].includes(shownStatus)) load(); else loadList(); }, 8000);
