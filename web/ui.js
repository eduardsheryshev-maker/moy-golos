// Кирпичики интерфейса: разметка строками, обновление на месте, меню, окна, запросы
import { ICONS } from "./icons.js";

export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const ic = (n, c = "") => `<svg class="ic ${c}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]}</svg>`;
const args = a => Object.entries(a).map(([k, v]) => v === false || v == null ? "" : ` data-${k}="${esc(v)}"`).join("");
export const ib = (icon, label, act, a = {}, off = false) => `<button type="button" class="ib${a.on ? " on" : ""}" aria-label="${esc(label)}" data-do="${act}"${args({ ...a, on: null })}${off ? " disabled" : ""}>${ic(icon)}</button>`;
export const btn = (text, kind, icon, act, a = {}, off = false) => `<button type="button" class="btn ${kind}" data-do="${act}"${args(a)}${off ? " disabled" : ""}>${icon ? ic(icon) : ""}${text}</button>`;
export const tag = (t, c) => `<span class="tag ${c}">${esc(t)}</span>`;
export const B = x => `<b class="strong" style="font-weight:600">${esc(x)}</b>`;
export const sums = (...p) => `<span class="muted num" style="white-space:nowrap">${p.filter(Boolean).join('<span class="sep"></span>')}</span>`;
export const G = '<span class="grow"></span>';
export const row = (x, gap = 8, style = "") => `<div style="display:flex;align-items:center;gap:${gap}px;${style}">${x}</div>`;
export const DASH = '<span class="dim">—</span>';
export const table = (cols, rows, style = "") => `<table style="${style}"><thead><tr>${cols.map(([t, w, c]) => `<th scope="col" class="${c || ""}" style="width:${w}%">${t}</th>`).join("")}</tr></thead><tbody>${
  rows.map(r => `<tr class="${r.cls || ""}"${r.key ? ` data-key="${esc(r.key)}"` : ""}${r.act ? ` data-do="${r.act[0]}"${args(r.act[1])}` : ""}>${r.cells.map((x, i) => `<td class="${cols[i][2] || ""}">${x}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
export const pick = (label, value, act, a = {}, extra = "") => `<div class="fld"><span class="lab">${esc(label)}</span><div style="display:flex;gap:8px"><button type="button" class="field grow" aria-haspopup="listbox" aria-label="${esc(label)}: ${esc(value)}" data-do="${act}"${args(a)}><span class="grow" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(value)}</span>${ic("chevronDown")}</button>${extra}</div></div>`;
export const card = (title, body, right = "", pad = 24) => `<section class="card" style="overflow:hidden"><div class="card-h" style="border-bottom:0;padding-left:${pad}px"><b class="grow">${esc(title)}</b>${right}</div>${body}</section>`;
export const fail = (e, button = "") => `<div class="card fail" role="alert"><span class="bad">${ic("alert")}</span><div class="grow"><b class="strong" style="font-weight:600">${esc(e.title)}</b>${e.what ? `<div>${esc(e.what)}</div>` : ""}</div>${button}</div>`;
export const head = (title, right = "", crumb = null) => `<header class="head">${crumb ? `<span class="crumb"><a href="#/${crumb[1]}">${esc(crumb[0])}</a>${ic("chevronRight", "s12")}</span>` : ""}<h1 class="grow" style="overflow:hidden;text-overflow:ellipsis">${esc(title)}</h1>${right}</header>`;

export const plural = (n, a, b, c) => { const x = n % 10, y = n % 100; return x === 1 && y !== 11 ? a : x > 1 && x < 5 && (y < 12 || y > 14) ? b : c; };
export const num = (x, d = 1) => x.toFixed(d).replace(".", ",");
export const clock = s => { s = Math.round(s); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
export const long = s => s < 60 ? `${s} ${plural(s, "секунда", "секунды", "секунд")}` : `${num(s / 60, s < 600 && s % 60 ? 1 : 0)} ${s < 600 && s % 60 ? "минуты" : plural(Math.round(s / 60), "минута", "минуты", "минут")}`;
export const size = b => b == null ? "считаю" : b >= 2 ** 30 ? `${num(b / 2 ** 30)} ГБ` : b >= 2 ** 20 * .1 ? `${num(b / 2 ** 20)} МБ` : b ? `${Math.max(1, Math.round(b / 1024))} КБ` : "0 МБ";
const MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split(" ");
export function when(t) {
  const d = new Date(t * 1000), n = new Date(), day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const ago = Math.round((day(n) - day(d)) / 864e5), hm = `${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`;
  return ago === 0 ? `Сегодня, ${hm}` : ago === 1 ? `Вчера, ${hm}` : `${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() !== n.getFullYear() ? " " + d.getFullYear() : ""}`;
}

// ── обновление страницы на месте: поле, в котором печатают, не трогаем ──
export function morph(a, b) {
  if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName || (a.dataset?.key || "") !== (b.dataset?.key || "")) { a.replaceWith(b); return; }
  if (a.nodeType === 3) { if (a.data !== b.data) a.data = b.data; return; }
  if (a.nodeType !== 1) return;
  for (const { name, value } of [...b.attributes]) if (a.getAttribute(name) !== value && !(name === "style" && "live" in a.dataset)) a.setAttribute(name, value);
  for (const { name } of [...a.attributes]) if (!b.hasAttribute(name)) a.removeAttribute(name);
  if (a.nodeName === "TEXTAREA") { if (a !== document.activeElement && a.value !== b.value) a.value = b.value; return; }
  if (a.nodeName === "INPUT") { if (a !== document.activeElement && a.value !== (b.getAttribute("value") || "")) a.value = b.getAttribute("value") || ""; return; }
  if (a.nodeName === "svg" && a.outerHTML === b.outerHTML) return;
  const old = [...a.childNodes], fresh = [...b.childNodes];
  fresh.forEach((n, i) => old[i] ? morph(old[i], n) : a.append(n));
  old.slice(fresh.length).forEach(n => n.remove());
}

// ── запросы ──
export class Oops extends Error { constructor(m) { super(m.title); this.title = m.title; this.what = m.what; } }
export async function api(path, body, method) {
  let r;
  const raw = body instanceof ArrayBuffer;
  try {
    r = await fetch("/api/" + path, { method: method || (body === undefined ? "GET" : "POST"), body: raw ? body : body === undefined ? undefined : JSON.stringify(body), headers: body === undefined || raw ? {} : { "Content-Type": "application/json" } });
  } catch { throw new Oops({ title: "Программа не отвечает", what: "Закройте окно и откройте «Мой голос» ещё раз." }); }
  if (!r.ok) throw new Oops(await r.json().catch(() => ({ title: "Что-то пошло не так", what: "Закройте окно и откройте «Мой голос» ещё раз." })));
  return r;
}
export const get = async (...a) => (await api(...a)).json();

// ── меню, окно, сообщение ──
let layer = null, back = null;
export function closeLayer() { layer?.remove(); layer = null; const f = back; back = null; if (f?.isConnected) f.focus(); }
export const layerOpen = () => !!layer;
const root = () => document.getElementById("app");

export function menu(anchor, items, wide = false) {
  closeLayer();
  back = anchor;
  layer = document.createElement("div");
  layer.className = "pop";
  layer.setAttribute("role", "menu");
  layer.innerHTML = items.map((x, i) => x === "-" ? "<hr>" : `<button type="button" role="menuitem" class="mi${x.danger ? " danger" : ""}${x.on ? " on" : ""}" data-i="${i}">${x.icon ? ic(x.icon) : ""}<span class="lbl">${esc(x.text)}</span>${x.on ? `<span class="val">${ic("check")}</span>` : ""}</button>`).join("");
  root().append(layer);
  const r = anchor.getBoundingClientRect();
  layer.style.width = Math.max(wide ? r.width : 0, 208) + "px";
  const w = layer.offsetWidth, h = layer.offsetHeight;
  layer.style.left = Math.max(8, Math.min(wide ? r.left : r.right - w, innerWidth - w - 8)) + "px";
  layer.style.top = (r.bottom + 4 + h > innerHeight - 8 && r.top - h - 4 > 8 ? r.top - h - 4 : Math.min(r.bottom + 4, innerHeight - h - 8)) + "px";
  layer.addEventListener("click", e => { const b = e.target.closest(".mi"); if (b) { const x = items[b.dataset.i]; closeLayer(); Promise.resolve(x.go()).catch(oops); } });
  (layer.querySelector(".mi.on") || layer.querySelector(".mi"))?.focus();
}

/** Окно. fields: [{name,label,value,folder}] → по кнопке go({name: значение}); ошибка остаётся в окне. */
export function sheet({ title, text = "", fields = [], ok, danger = false, go }) {
  closeLayer();
  back = document.activeElement;
  layer = document.createElement("div");
  layer.className = "scrim";
  layer.innerHTML = `<form class="sheet small" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="sheet-h"><h2>${esc(title)}</h2>${ib("close", "Закрыть", "x")}</div>
<div class="sheet-b">${text ? `<div>${esc(text)}</div>` : ""}${fields.map(f => `<label class="fld"><span class="lab">${esc(f.label)}</span><div style="display:flex;gap:8px"><div class="field grow${f.area ? " area" : ""}">${f.area ? `<textarea name="${f.name}" rows="4">${esc(f.value)}</textarea>` : `<input name="${f.name}" value="${esc(f.value)}" autocomplete="off" spellcheck="false">`}</div>${f.folder ? btn("Выбрать", "sec", "", "folder", { name: f.name }) : ""}</div></label>`).join("")}<div class="bad" role="alert" hidden></div></div>
<div class="sheet-f">${btn("Отмена", "sec", "", "x")}<button class="btn ${danger ? "danger" : "pri"}">${esc(ok)}</button></div></form>`;
  root().append(layer);
  const box = layer, form = box.firstChild, bad = box.querySelector(".bad");
  const say = e => { bad.hidden = false; bad.textContent = [e.title || e.message, e.what].filter(Boolean).join(". "); };
  box.addEventListener("mousedown", e => { if (e.target === box) closeLayer(); });
  form.addEventListener("click", async e => {
    const b = e.target.closest("[data-do]");
    if (!b) return;
    e.preventDefault(); e.stopPropagation();
    if (b.dataset.do === "x") return closeLayer();
    const input = form.elements[b.dataset.name];
    b.disabled = true;
    try { const { folder } = await get("pick-folder", { start: input.value }); if (folder) input.value = folder; } catch (x) { say(x); }
    b.disabled = false;
  });
  form.addEventListener("submit", async e => {
    e.preventDefault();
    const b = form.querySelector(".sheet-f button:last-child");
    if (b.disabled) return;
    b.disabled = true;
    try { await go(Object.fromEntries(new FormData(form))); if (layer === box) closeLayer(); } catch (x) { say(x); b.disabled = false; }
  });
  const first = form.querySelector("input,textarea") || form.querySelector(".sheet-f button:last-child");
  first.focus(); first.select?.();
}

let toastTimer;
export function toast(text, ms = 6000) {
  document.querySelector(".toast")?.remove();
  const t = document.createElement("div");
  t.className = "toast"; t.setAttribute("role", "status"); t.textContent = text;
  root().append(t);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.remove(), ms);
}
export const oops = e => { console.warn(e); toast([e.title || "Что-то пошло не так", e.what].filter(Boolean).join(". ")); };

/** Окно поиска: список обновляется, пока печатают. */
export function finder(find) {
  closeLayer();
  back = document.activeElement;
  layer = document.createElement("div");
  layer.className = "scrim";
  layer.innerHTML = `<div class="sheet small find" role="dialog" aria-modal="true" aria-label="Поиск"><div style="padding:8px"><div class="field">${ic("search")}<input aria-label="Поиск" placeholder="Найти" autocomplete="off"></div></div><div class="list" style="padding:0 4px 4px;max-height:50vh;overflow:auto"></div></div>`;
  root().append(layer);
  const box = layer, input = box.querySelector("input"), list = box.querySelector(".list");
  let found = [], cur = 0;
  const draw = () => { list.innerHTML = found.map((x, i) => `<button type="button" class="mi${i === cur ? " kb" : ""}" data-i="${i}">${ic(x.icon)}<span class="lbl">${esc(x.text)}</span><span class="val">${esc(x.kind)}</span></button>`).join("") || `<div class="empty">Ничего нет</div>`; };
  const run = () => { found = find(input.value.trim().toLowerCase()); cur = 0; draw(); };
  const go = i => { const x = found[i]; if (x) { back = null; closeLayer(); x.go(); } };
  input.addEventListener("input", run);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") go(cur);
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); cur = (cur + (e.key === "ArrowDown" ? 1 : -1) + found.length) % (found.length || 1); draw(); list.children[cur]?.scrollIntoView({ block: "nearest" }); }
  });
  box.addEventListener("mousedown", e => { if (e.target === box) closeLayer(); });
  list.addEventListener("click", e => { const b = e.target.closest(".mi"); if (b) go(+b.dataset.i); });
  run(); input.focus();
}

document.addEventListener("keydown", e => {
  if (!layer) return;
  if (e.key === "Escape") { e.preventDefault(); return closeLayer(); }
  if (layer.classList.contains("pop") && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    const m = [...layer.querySelectorAll(".mi")];
    m[(m.indexOf(document.activeElement) + (e.key === "ArrowDown" ? 1 : -1) + m.length) % m.length].focus();
  }
  if (layer.classList.contains("scrim") && e.key === "Tab") { // фокус не уходит под окно
    const f = [...layer.querySelectorAll("button:not(:disabled),input,textarea")];
    const at = f.indexOf(document.activeElement), last = f.length - 1;
    if (e.shiftKey ? at <= 0 : at === last) { e.preventDefault(); f[e.shiftKey ? last : 0].focus(); }
  }
});
document.addEventListener("mousedown", e => { if (layer?.classList.contains("pop") && !layer.contains(e.target)) { const a = back; closeLayer(); if (a?.contains(e.target)) { document.addEventListener("click", x => { x.stopPropagation(); x.preventDefault(); }, { capture: true, once: true }); } } });
