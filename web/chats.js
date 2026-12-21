// Чаты: текст, который вставляют в чат, и кто что озвучивал
import { esc, B, btn, card, table, when, head, get, api, toast } from "./ui.js";
import { S, go, draw } from "./app.js";

const C = { data: null };
export const open = async () => { C.data = await get("chats"); };
export const changed = open;

export function view() {
  const d = C.data, off = !S.settings.chats;
  const sw = `<button type="button" role="switch" aria-checked="${!off}" data-do="allow" style="display:flex;align-items:center;gap:12px;min-height:28px">Чаты могут озвучивать<span class="sw${off ? "" : " on"}"></span></button>`;
  if (!d) return `<main class="main">${head("Чаты", sw)}</main>`;
  const rows = d.rows.map(r => ({ key: r.chat + r.project, act: r.alive ? ["open", { id: r.project }] : null, cells: [B(r.chat), esc(r.name), when(r.at), r.count] }));
  return `<main class="main">${head("Чаты", sw)}<div class="body pad"><div class="cols" style="grid-template-columns:repeat(2,minmax(0,1fr));align-items:start">
<section class="card" style="overflow:hidden"><div class="card-h"><b class="grow">Текст для чата</b>${btn("Скопировать", "pri", "copy", "copy")}</div><div style="padding:16px;white-space:pre-wrap;overflow-wrap:anywhere">${esc(d.text)}</div></section>
${card("Кто озвучивал", rows.length ? table([["Чат", 32], ["Проект", 34], ["Когда", 22], ["Озвучек", 12, "r"]], rows) : `<div class="empty">Пока никто</div>`)}</div></div></main>`;
}
export const on = {
  copy: async () => { await navigator.clipboard.writeText(C.data.text); toast("Скопировано", 2000); },
  allow: () => { S.settings.chats = !S.settings.chats; draw(); return api("settings", { chats: S.settings.chats }); },
  open: d => go("project/" + d.id),
};
