// Место на диске: из чего складывается и какие проекты самые большие
import { esc, B, btn, card, table, head, get, api, size, num, DASH } from "./ui.js";
import { S, go } from "./app.js";
import { cleanVersions } from "./project.js";

const M = { d: null };
let timer;
export async function open() {
  M.d = await get("storage");
  clearTimeout(timer);
  if (M.d.program == null) timer = setTimeout(() => S.page === "disk" && open().catch(() => { }), 3000);
}
export const changed = open;

export function view() {
  const d = M.d, top = head("Место на диске", btn("Открыть папку", "sec", "book", "folder"));
  if (!d) return `<main class="main">${top}</main>`;
  const kpi = (k, v) => `<div style="display:flex;flex-direction:column;gap:4px"><span class="caps">${k}</span><span class="kpi2 num">${v}</span></div>`;
  const sum = k => d.projects.reduce((a, p) => a + p[k], 0), mb = b => b ? num(b / 2 ** 20, b < 2 ** 20 * .05 ? 2 : 1) : DASH;
  const parts = [["Программа озвучки", d.program], ["Модель голоса", d.model], ["Проверка речи", d.stt], ["Озвучки", sum("all")], ["Голоса", d.voices]];
  const most = Math.max(1, ...parts.map(p => p[1] || 0));
  const t1 = card("Что занимает место", table([["Что", 42], ["", 34], ["Размер", 24, "r"]], parts.map(([n, b]) => ({ cells: [`<span class="strong">${n}</span>`, `<div class="bar-line"><span style="width:${(b || 0) / most * 100}%;min-width:${b ? 2 : 0}px"></span></div>`, size(b)] }))));
  const t2 = card("Озвучки по проектам", d.projects.length ? table([["Проект", 34], ["Итоговые, МБ", 16, "r"], ["Фразы, МБ", 14, "r"], ["Прошлые версии, МБ", 22, "r"], ["Вместе", 14, "r"]], [
    ...d.projects.map(p => ({ key: p.id, act: ["open", { id: p.id }], cells: [`<span class="strong txt2">${esc(p.name)}</span>`, mb(p.full), mb(p.phrases), mb(p.old), B(size(p.all))] })),
    { cls: "tot", cells: ["Всего", mb(sum("full")), mb(sum("phrases")), mb(sum("old")), size(sum("all"))] }]) : `<div class="empty">Озвучек пока нет</div>`, d.projects.length ? btn("Удалить прошлые версии", "sec", "trash", "clean", {}, !sum("old")) : "");
  return `<main class="main">${top}<div class="body pad" style="display:flex;flex-direction:column;gap:24px"><div style="display:flex;gap:32px">${kpi("Программа занимает", d.program == null ? "считаю" : size(d.total))}${kpi(d.disk ? `Свободно на диске ${esc(d.disk)}` : "Свободно на диске", size(d.free))}</div><div class="cols" style="grid-template-columns:minmax(0,1fr) minmax(0,1.6fr);align-items:start">${t1}${t2}</div></div></main>`;
}
export const on = { folder: () => api("open-folder", {}), clean: () => cleanVersions(null), open: d => go("project/" + d.id) };
