// 쇼츠 상세: 영상 · 장면 · 플랫폼별 문구와 올리기
const slug = new URLSearchParams(location.search).get("slug") || "";
const base = `shorts/${encodeURIComponent(slug)}/`;
const PLAT = {
  youtube: { name: "YouTube Shorts", color: "#ff0033", icon: "▶", url: "https://studio.youtube.com/" },
  tiktok: { name: "TikTok", color: "#111", icon: "♪", url: "https://www.tiktok.com/tiktokstudio/upload" },
  instagram: { name: "Instagram Reels", color: "#d62976", icon: "◎", url: "https://www.instagram.com/" },
  facebook: { name: "Facebook Reels", color: "#1877f2", icon: "f", url: "https://www.facebook.com/reels/create" },
};
let S = null;
let URLS = {}; // 사용자가 정한 플랫폼별 업로드 주소 (data/settings.json)
const HOSTS = { youtube: ["youtube.com", "youtu.be"], tiktok: ["tiktok.com"], instagram: ["instagram.com"], facebook: ["facebook.com", "fb.com"] };

function detectPlatform(url) {
  let host = "";
  try { const u = new URL(url.trim()); if (u.protocol !== "https:") return null; host = u.hostname.toLowerCase(); } catch { return null; }
  return Object.keys(HOSTS).find((p) => HOSTS[p].some((h) => host === h || host.endsWith("." + h))) || null;
}
const uploadUrl = (p) => URLS[p] || PLAT[p].url;

async function saveUrls(next, flashP) {
  try {
    URLS = (await post("api/settings", { upload_urls: next })).upload_urls;
    paintUrls(flashP);
    toast(flashP ? `${PLAT[flashP].name} 업로드 주소를 저장했어요` : "저장했어요");
    return true;
  } catch (e) { toast(`저장 실패: ${e.message}`); return false; }
}

function paintUrls(flashP) {
  Object.keys(PLAT).forEach((p) => {
    const inp = $(`input[data-url="${p}"]`), a = $(`a[data-open="${p}"]`);
    if (!inp) return;
    inp.value = URLS[p] || "";
    inp.classList.toggle("saved", !!URLS[p]);
    a.href = uploadUrl(p);
    a.textContent = URLS[p] ? "↗ 내 업로드 주소" : "↗ 업로드 페이지";
    if (p === flashP) { const card = inp.closest(".plat"); card.classList.remove("flash"); void card.offsetWidth; card.classList.add("flash"); }
  });
}

const fmt = (x) => `${Math.floor(x / 60)}:${String(Math.floor(x % 60)).padStart(2, "0")}`;

function copyFor(p, s) {
  if (s.platform_copy?.[p]) return s.platform_copy[p];
  const tags = s.hashtags || [];
  const src = (s.sources || []).map((x) => x.url).filter(Boolean);
  const title = /#shorts/i.test(s.title) ? s.title : `${s.title} #shorts`;
  if (p === "youtube") return `${title}\n\n${s.description || ""}\n\n${src.length ? "출처\n" + src.join("\n") + "\n\n" : ""}${tags.join(" ")}`;
  if (p === "tiktok") return `${s.title} ${tags.join(" ")}`.slice(0, 2200);
  if (p === "instagram") return `${s.title}\n\n${s.description || ""}\n\n${tags.filter((t) => t !== "#shorts").concat("#reels").slice(0, 5).join(" ")}`;
  return `${s.title}\n\n${s.description || ""}\n\n${tags.filter((t) => t !== "#shorts").join(" ")}`;
}

function render(s) {
  document.title = `${s.title} · makeshort`;
  const v = s.files?.video ? base + s.files.video : "";
  const thumb = s.files?.thumb ? base + s.files.thumb : "";
  $("#phone").innerHTML = v ? `<video id="vid" src="${v}" poster="${thumb}" controls playsinline preload="metadata"></video>` : `<div class="ph">아직 렌더 전이에요</div>`;
  $("#dl").href = v; $("#dl").setAttribute("download", `${s.slug}.mp4`);
  $("#dlSrt").href = s.files?.srt ? base + s.files.srt : "#";
  const r = s.render || {};
  $("#head").innerHTML = `
    <div class="meta"><span>${esc(s.date)}</span><span>· ${esc(s.category || "")}</span>${r.duration ? `<span>· ${r.duration}초 · ${esc(r.size)} · ${r.fps}fps</span>` : ""}<span>· ${r.visual_mode === "motion" ? "자체 모션그래픽" : esc(r.visual_mode || "")}</span></div>
    <h1>${esc(s.title)}</h1>
    <p class="lead">${esc(s.hook || "")}</p>
    <div class="meta">${(s.hashtags || []).map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div>`;

  const tl = r.timeline || [];
  $("#scenes").innerHTML = (s.scenes || []).map((sc, i) => `
    <button class="scene" data-t="${tl[i]?.start ?? ""}" data-i="${i}">
      <span class="tc">${tl[i] ? fmt(tl[i].start) : `#${i + 1}`}<br><span class="hint">${esc(sc.motif || "")}</span></span>
      <span><div class="on">${esc(sc.onscreen || "")}</div><div class="nar">${esc(sc.narration)}</div></span>
    </button>`).join("");

  $("#plats").innerHTML = Object.entries(PLAT).map(([k, p]) => {
    const up = (s.uploads || {})[k];
    return `<div class="plat">
      <header><input type="checkbox" value="${k}" ${k === "youtube" ? "checked" : ""} aria-label="${p.name}에 올리기"><span class="logo" style="background:${p.color}">${p.icon}</span>${p.name}</header>
      <textarea data-p="${k}" aria-label="${p.name} 문구">${esc(copyFor(k, s))}</textarea>
      <input type="url" data-url="${k}" placeholder="내 업로드 주소 (비우면 기본 페이지)" aria-label="${p.name} 업로드 주소">
      <div class="row">
        <button class="btn go" data-ready="${k}" title="문구 복사 + mp4 내려받기 + 업로드 주소 열기">⚡ 올리기 준비</button>
        <button class="btn" data-copy="${k}">📋 문구 복사</button>
        <a class="btn" data-open="${k}" href="${p.url}" target="_blank" rel="noopener">↗ 업로드 페이지</a>
      </div>
      <div class="state">${up ? `${up.status === "uploaded" ? "✅ 올림" : up.status === "login_needed" ? "🔑 로그인 필요" : "⚠️ " + esc(up.status)} ${up.url ? `· <a href="${esc(up.url)}" target="_blank" rel="noopener">열기</a>` : ""} ${esc(up.at || "")}` : "아직 안 올림"}</div>
    </div>`;
  }).join("");

  paintUrls();
  const rv = s.review || [];
  $("#infoPanel").innerHTML = `
    <h4>🧭 제작 기록</h4>
    <dl class="kv">
      <dt>주제</dt><dd>${esc(s.topic || "")}</dd>
      <dt>고른 이유</dt><dd>${esc(s.why_selected || "")}</dd>
      <dt>주제 출처</dt><dd>${esc((s.research?.topic_from || []).join(" · "))} · 대본: ${esc(s.research?.script_from || "")}</dd>
      ${s.variant ? `<dt>생성 버전</dt><dd>v${esc(s.variant.version)} · ${[["angle", "형식"], ["motion", "모션"], ["music", "음악"], ["voice", "목소리"], ["route", "재료"]].map(([k, l]) => `${l} ${esc(s.variant[k] || "")}`).join(" · ")}${s.variant.voice_used ? ` · 일레븐랩스 ${esc(s.variant.voice_used.name)}` : ""}${r.music ? ` · ${esc(r.music)}` : ""}</dd>` : ""}
      <dt>영상 재료</dt><dd>${esc(s.candidates?.reason || s.candidates?.note || "")}</dd>
      <dt>내레이션</dt><dd>${esc(r.voice || "")} · 말 속도 +${s.tts_rate ?? 0}%</dd>
      <dt>출처</dt><dd class="sources">${(s.sources || []).map((x) => `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title || x.url)}</a>`).join("<br>")}</dd>
    </dl>
    ${(s.research?.shorts_trends || []).length ? `<h4 style="margin-top:16px">📈 반영한 쇼츠 트렌드</h4><ul class="hint">${s.research.shorts_trends.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
    ${rv.length ? `<h4 style="margin-top:16px">✅ 평가</h4><div class="review">${rv.map((x) => `<div><b>${esc(x.item)}</b><span class="stars">${"★".repeat(x.score)}${"☆".repeat(5 - x.score)}</span><span class="hint">${esc(x.why || "")}</span></div>`).join("")}</div>` : ""}
    ${(s.notes || []).length ? `<h4 style="margin-top:16px">📝 메모</h4><ul class="hint">${s.notes.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}`;
  observe();

  // 영상 재생 위치 ↔ 장면 강조
  const vid = $("#vid");
  if (vid) vid.addEventListener("timeupdate", () => {
    const t = vid.currentTime;
    document.querySelectorAll(".scene").forEach((b, i) => b.classList.toggle("now", tl[i] && t >= tl[i].start && t < tl[i].end));
  });
}

document.addEventListener("click", async (e) => {
  const sc = e.target.closest(".scene");
  if (sc && $("#vid") && sc.dataset.t !== "") { const v = $("#vid"); v.currentTime = +sc.dataset.t; v.play().catch(() => {}); }
  const ready = e.target.closest("[data-ready]");
  if (ready) {
    // 손으로 올리기 한 번에: 문구 복사 → mp4 내려받기 → 내 업로드 주소 새 탭
    const p = ready.dataset.ready;
    window.open(uploadUrl(p), "_blank", "noopener");
    await copyText($(`textarea[data-p="${p}"]`).value);
    const a = document.createElement("a"); a.href = $("#dl").href; a.download = `${slug}.mp4`; document.body.appendChild(a); a.click(); a.remove();
    toast(`${PLAT[p].name}: 문구 복사 · mp4 내려받기 · 업로드 페이지 열기 완료 — 영상을 끌어다 놓고 문구를 붙여넣으세요`);
    return;
  }
  const c = e.target.closest("[data-copy]");
  if (c) copyText($(`textarea[data-p="${c.dataset.copy}"]`).value);
});

// 주소 붙여넣기 → 플랫폼 자동 판별 → 저장
async function saveLink() {
  const url = $("#linkIn").value.trim();
  if (!url) return toast("주소를 붙여넣어 주세요");
  const p = detectPlatform(url);
  if (!p) return toast("유튜브 · 틱톡 · 인스타그램 · 페이스북의 https 주소만 넣을 수 있어요");
  if (await saveUrls({ ...URLS, [p]: url }, p)) {
    $("#linkIn").value = "";
    const cb = $(`.plat header input[value="${p}"]`); if (cb) cb.checked = true;
  }
}
$("#btnLink").addEventListener("click", saveLink);
$("#linkIn").addEventListener("keydown", (e) => { if (e.key === "Enter") saveLink(); });
$("#linkIn").addEventListener("paste", () => setTimeout(() => { if (detectPlatform($("#linkIn").value)) saveLink(); }, 0));
// 카드 안 주소 칸: 바꾸고 나가면 저장 (비우면 기본 페이지로)
document.addEventListener("change", (e) => {
  const inp = e.target.closest("input[data-url]");
  if (!inp) return;
  const p = inp.dataset.url, url = inp.value.trim();
  if (url && detectPlatform(url) !== p) { toast(`${PLAT[p].name} 주소가 아니에요`); inp.value = URLS[p] || ""; return; }
  const next = { ...URLS }; if (url) next[p] = url; else delete next[p];
  saveUrls(next, p);
});

$("#btnUpload").addEventListener("click", async (e) => {
  ripple(e);
  const platforms = [...document.querySelectorAll(".plat header input:checked")].map((i) => i.value);
  if (!platforms.length) return toast("올릴 곳을 하나 이상 고르세요");
  const privacy = $("#privacy").value;
  const names = platforms.map((p) => PLAT[p].name).join(", ");
  const dest = platforms.map((p) => `· ${PLAT[p].name}: ${URLS[p] || "기본 업로드 페이지"}`).join("\n");
  if (!confirm(`${names}에 올릴까요?\n${dest}\n유튜브 공개 범위: ${$("#privacy").selectedOptions[0].text}\n(틱톡·인스타·페이스북은 각 플랫폼 기본 공개 설정을 따릅니다)`)) return;
  try {
    const job = await post("api/upload", { slug, platforms, privacy });
    toast(`업로드 에이전트 시작 (${(job.agent_id || "").slice(0, 7)}) — 메인 화면에서 진행 상황을 볼 수 있어요`);
  } catch (err) { toast(`실패: ${err.message}`); }
});

$("#btnRender").addEventListener("click", async (e) => {
  ripple(e);
  try { await post("api/render", { slug }); toast("다시 렌더를 시작했어요 (2~3분)"); }
  catch (err) { toast(`실패: ${err.message}`); }
});

(async () => {
  try { URLS = (await api("api/settings")).upload_urls || {}; } catch {}
  try { S = await (await fetch(base + "short.json", { cache: "no-store" })).json(); render(S); }
  catch { $("#head").innerHTML = `<div class="empty">쇼츠를 찾지 못했어요: ${esc(slug)}</div>`; }
})();
