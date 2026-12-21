// Мой голос: состояние, переходы, боковое меню
import { esc, ic, ib, morph, api, get, size, finder, oops, layerOpen, closeLayer } from "./ui.js";
import * as player from "./player.js";
import * as voice from "./voice.js";
import * as project from "./project.js";
import * as projects from "./projects.js";
import * as voices from "./voices.js";
import * as chats from "./chats.js";
import * as disk from "./disk.js";

export const S = { rev: -1, settings: null, projects: [], voices: [], jobs: [], errors: {}, page: "", id: "", lost: false };
const PAGES = { "": voice, voice, project, projects, voices, "voice-new": voices.fresh, chats, disk };
const app = document.getElementById("app");

export const go = hash => { if (location.hash === "#/" + hash) route(); else location.hash = "#/" + hash; };
export const jobOf = id => S.jobs.find(j => j.project === id);
export const proj = id => S.projects.find(p => p.id === id);
const page = () => PAGES[S.page] || voice;

function side() {
  const cur = S.page || "voice";
  const item = (on, icon, label, href, cnt = "") => `<a class="item${on ? " cur" : ""}"${on ? ' aria-current="page"' : ""} href="#/${href}">${ic(icon)}<span class="lbl">${esc(label)}</span>${cnt === "" ? "" : `<span class="cnt">${esc(cnt)}</span>`}</a>`;
  return `<nav class="sb" aria-label="Разделы">
<div class="sb-top"><span class="me"><span style="color:var(--t92);display:flex">${ic("audio")}</span>Мой голос</span>${ib("search", "Поиск", "search")}</div>
<div class="nav">${item(cur === "voice", "mic", "Озвучка", "voice")}${item(cur === "voices" || cur === "voice-new", "people", "Голоса", "voices", S.voices.length || "")}${item(cur === "chats", "chat", "Чаты", "chats")}${item(cur === "disk", "disk", "Место на диске", "disk", S.total ? size(S.total) : "")}
<div class="gap16"></div>${item(cur === "projects", "grid", "Проекты", "projects", S.projects.length || "")}
<div class="sub">${S.projects.slice(0, 30).map(p => { const j = jobOf(p.id); return item(cur === "project" && S.id === p.id, "book", p.name, "project/" + p.id, j ? j.stage === "wait" ? "ждёт" : `${j.done} из ${j.total}` : ""); }).join("")}</div></div>
<div class="sb-foot">${ib(S.settings.theme === "light" ? "moon" : "sun", S.settings.theme === "light" ? "Тёмная тема" : "Светлая тема", "theme")}<span class="grow"></span>${ib("maximize", "Во весь экран", "full")}</div></nav>`;
}

let drawing = false, again = false;
export function draw() {
  if (drawing) { again = true; return; } // поле убрали со страницы, и его уход просит перерисовать её ещё раз
  drawing = true;
  try { paint(); } finally { drawing = false; }
  if (again) { again = false; draw(); }
}
function paint() {
  if (!S.settings) return;
  const light = S.settings.theme === "light";
  document.body.classList.toggle("light", light);
  app.classList.toggle("light", light);
  const t = document.createElement("div");
  t.innerHTML = side() + `<div class="split" data-key="${S.page || "voice"}">${page().view()}</div>`;
  // меню, окна и сообщения лежат рядом и не перерисовываются
  const fresh = [...t.children], old = [...app.children].filter(x => !x.matches(".pop,.scrim,.toast"));
  fresh.forEach((n, i) => old[i] ? morph(old[i], n) : app.insertBefore(n, app.querySelector(".pop,.scrim,.toast")));
}

let turn = 0;
export async function refresh(force = false) {
  const mine = ++turn;
  const m = await get("state?rev=" + (force ? -1 : S.rev));
  if (mine !== turn) return;
  const before = S.rev, busy = S.jobs.map(j => j.project);
  Object.assign(S, m);
  if (m.rev !== before || busy.length) await page().changed?.(busy.filter(x => !jobOf(x)));
  draw();
}

async function loop() {
  let bad = 0;
  for (; ;) {
    try { await refresh(); if (S.lost) { S.lost = false; draw(); } bad = 0; }
    catch (e) { if (++bad === 3) { S.lost = true; lost(); } }
    await new Promise(r => setTimeout(r, S.jobs.length ? 700 : 1500));
  }
}
function lost() {
  closeLayer();
  app.innerHTML = `<main class="main" style="margin-left:8px"><div class="empty" style="margin:auto"><b class="strong" style="font-weight:600">Программа закрылась</b><div>Откройте «Мой голос» ещё раз</div></div></main>`;
}

async function route() {
  const [name, id = ""] = location.hash.replace(/^#\//, "").split("/");
  const was = page();
  S.page = PAGES[name] ? name : ""; S.id = id;
  if (was !== page() || id) was.leave?.();
  closeLayer();
  draw();
  try { await page().open?.(id); } catch (e) { oops(e); if (S.page === "project") go("projects"); }
  draw();
}

/** Действие с сервером: ошибку показываем, экран обновляем. */
export async function act(fn) {
  try { const r = await fn(); await refresh(true); return r; } catch (e) { oops(e); }
}
const COMMON = {
  play: d => player.toggle(d.k, d.path),
  seek: (d, el, e) => { const r = el.getBoundingClientRect(); player.seek(d.k, d.path, Math.min(.999, Math.max(0, (e.clientX - r.left) / r.width))); },
  theme: () => { S.settings.theme = S.settings.theme === "light" ? "dark" : "light"; draw(); return api("settings", { theme: S.settings.theme }); },
  full: () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(),
  search: () => finder(q => [
    ...[["mic", "Озвучка", "voice"], ["people", "Голоса", "voices"], ["chat", "Чаты", "chats"], ["disk", "Место на диске", "disk"], ["grid", "Проекты", "projects"]].map(([icon, text, h]) => ({ icon, text, kind: "Раздел", go: () => go(h) })),
    ...S.projects.map(p => ({ icon: "book", text: p.name, kind: "Проект", go: () => go("project/" + p.id) })),
    ...S.voices.map(v => ({ icon: "mic", text: v.name, kind: "Голос", go: () => go("voices") })),
  ].filter(x => !q || x.text.toLowerCase().includes(q)).slice(0, 40)),
};
app.addEventListener("click", async e => {
  const el = e.target.closest("[data-do]");
  if (!el || el.closest(".pop,.scrim") || el.disabled) return;
  const fn = page().on?.[el.dataset.do] || COMMON[el.dataset.do];
  if (fn) try { await fn(el.dataset, el, e); } catch (x) { oops(x); }
});
for (const type of ["input", "change", "focusout"]) app.addEventListener(type, e => {
  const el = e.target.closest?.("[data-in]");
  if (el && !el.closest(".pop,.scrim")) Promise.resolve(page().input?.[el.dataset.in]?.(el, type)).catch(oops);
});
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && ["k", "л"].includes(e.key.toLowerCase())) { e.preventDefault(); if (!layerOpen()) COMMON.search(); }
  if (e.target.matches?.("input[data-in]") && e.key === "Enter") e.target.blur();
  page().key?.(e);
});
addEventListener("hashchange", route);
player.setup(draw, oops);
refresh(true).then(route).then(loop, lost);
