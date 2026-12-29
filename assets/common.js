// 공용 도우미
const $ = (s, el = document) => el.querySelector(s);
const esc = (s = "") => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const STEPS = ["queued", "topic", "scripting", "visuals", "voice", "rendering", "reviewing", "uploading", "done"];
const LABEL = { queued: "대기", topic: "주제 받기", scripting: "대본·사실 확인", visuals: "영상 재료", voice: "내레이션", rendering: "렌더", reviewing: "평가", uploading: "업로드 중", planning: "분석·계획", awaiting_approval: "승인 기다림", producing: "Muse 제작", done: "완료", failed: "실패" };
const ACTIVE = new Set(STEPS.slice(0, 8));

function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove("show"), 2600);
}

async function api(path, opts) {
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(data.error || r.statusText), { data, status: r.status });
  return data;
}

const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function ripple(e) {
  if (REDUCED) return;
  const b = e.currentTarget, r = b.getBoundingClientRect(), s = Math.max(r.width, r.height);
  const span = document.createElement("span");
  span.className = "ripple";
  Object.assign(span.style, { width: s + "px", height: s + "px", left: e.clientX - r.left - s / 2 + "px", top: e.clientY - r.top - s / 2 + "px" });
  b.appendChild(span); setTimeout(() => span.remove(), 650);
}

function observe() {
  const els = document.querySelectorAll(".reveal:not(.in)");
  if (REDUCED || !("IntersectionObserver" in window)) { els.forEach((el) => el.classList.add("in")); return; }
  const io = new IntersectionObserver((es) => es.forEach((e) => e.isIntersecting && (e.target.classList.add("in"), io.unobserve(e.target))), { threshold: .12 });
  els.forEach((el) => io.observe(el));
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast("복사했어요"); }
  catch { const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); toast("복사했어요"); }
}
