// Готовая озвучка: общий файл, фразы, справа выбранная фраза и её версии
import { esc, ib, btn, tag, B, sums, G, row, table, head, fail, menu, sheet, api, get, num, plural, size, when, DASH, oops } from "./ui.js";
import { S, go, draw, refresh, act, jobOf } from "./app.js";
import { ibPlay, btnPlay, wave, timer, forget } from "./player.js";
import { progress, status, cur, mark, edit } from "./voice.js";

const P = { p: null, sel: "", peaks: {}, text: null };
const key = (ph, v) => `${P.p.id}/${ph.id}/${v.n}`;
const no = i => String(i + 1).padStart(Math.max(2, String(P.p.phrases.length).length), "0");

export async function open(id) {
  if (P.p?.id !== id) Object.assign(P, { p: null, sel: "", text: null });
  await load(id);
}
export function select(phid) { P.want = phid; }
async function load(id) {
  const p = await get("project/" + id);
  if (id !== S.id) return;
  if (P.p?.full?.at !== p.full?.at) forget(id + "/full");
  P.p = p;
  if (P.want) { P.sel = P.want; P.want = ""; P.text = null; }
  if (!p.phrases.some(x => x.id === P.sel)) { P.sel = ""; P.text = null; }
  if (p.ready && !p.fullLost) peaks(`${id}/full/${p.full.at}`, `peaks/${id}/full/0?bars=150`);
}
async function peaks(k, path) {
  if (P.peaks[k]) return;
  try { P.peaks[k] = (await get(path)).peaks; draw(); } catch { /* файла нет: покажем без волны */ }
}
export async function changed() {
  try { await load(S.id); } catch (e) { go("projects"); }
}
export const leave = () => { P.text = null; };

export function view() {
  const p = P.p;
  if (!p || p.id !== S.id) return `<main class="main">${head("")}</main>`;
  const j = jobOf(p.id), left = p.phrases.filter(x => x.todo).length, sel = p.phrases.find(x => x.id === P.sel);
  const k = `${p.id}/full/${p.full?.at}`, path = `audio/${p.id}/full/0`;
  let top = "";
  if (p.error && !j) top += `<div style="padding:16px 24px 0">${fail(p.error, left ? btn("Озвучить", "sec", "audio", "again") : "")}</div>`;
  if (j) top += progress(j);
  else if (p.ready && !p.fullLost) top += `<div style="padding:16px 24px"><div class="card" style="padding:12px 16px;display:flex;align-items:center;gap:16px">${btnPlay(k, path)}${wave(k, path, P.peaks[k])}${timer(p.full.seconds)}</div></div>`;
  else if (p.ready) top += `<div style="padding:16px 24px">${fail({ title: "Общего файла нет в папке" }, btn("Собрать заново", "sec", "audio", "assemble"))}</div>`;
  else if (left && !p.error) top += `<div style="padding:16px 24px"><div class="card" style="padding:12px 16px;display:flex;align-items:center;gap:12px"><span class="grow">Озвучено ${p.phrases.length - left} из ${p.phrases.length}</span>${btn("Озвучить", "pri", "audio", "again")}</div></div>`;
  const body = p.phrases.length ? `<div class="body tbox">${table([["№", 7], ["Фраза", 51], ["Проверка", 18], ["Длина", 10, "r"], ["", 14, "r"]], p.phrases.map((ph, i) => {
    const v = cur(ph), ok = v && !ph.todo;
    return { key: ph.id, cls: ph.id === P.sel ? "sel" : "", act: ["sel", { id: ph.id }], cells: [`<span class="muted num">${no(i)}</span>`, `<span class="txt2">${esc(ph.text)}</span>`, status(ph, i, j), ok ? num(v.seconds) + " с" : DASH,
      row((ok ? ibPlay(`Послушать фразу ${i + 1}`, key(ph, v), "audio/" + key(ph, v)) : "") + ib("redo", `Переозвучить фразу ${i + 1}`, "redo", { id: ph.id }, !!j), 2, "justify-content:flex-end")] };
  }))}</div>` : `<div class="body"><div class="empty">Текста пока нет</div></div>`;
  const right = (p.phrases.length && !sel ? sums(`${B(p.phrases.length)} ${plural(p.phrases.length, "фраза", "фразы", "фраз")}`, B(size(p.sizes.all).split(" ")[0]) + " " + size(p.sizes.all).split(" ")[1]) : "") + btn(p.phrases.length ? "Изменить текст" : "Написать текст", "sec", "pencil", "edit", {}, !!j) + btn("Открыть папку", "sec", "book", "folder") + ib("more", "Действия с проектом", "more");
  return `<main class="main" data-key="${p.id}">${head(p.name, right, ["Проекты", "projects"])}${top}${body}</main>${sel ? dock(sel, p.phrases.indexOf(sel), j) : ""}`;
}

function dock(ph, i, j) {
  const v = cur(ph), vs = [...ph.versions].reverse();
  const heard = v && !ph.todo && v.ok !== null && v.heard.length ? `<div class="fld"><span class="lab">Программа услышала</span><span>${v.heard.map(([w, bad]) => bad ? `<b class="warnc" style="font-weight:600">${esc(w)}</b>` : esc(w)).join(" ")}</span>${v.missing.length ? `<span class="lab">Не услышала</span><span class="warnc">${esc(v.missing.join(" "))}</span>` : ""}</div>` : "";
  return `<aside class="dock" data-key="${ph.id}" aria-label="Фраза ${no(i)}"><div class="dock-h"><b class="grow">Фраза ${no(i)}</b>${ib("trash", "Удалить фразу", "drop", {}, !!j)}${ib("close", "Закрыть", "close")}</div>
<div class="dock-b" style="gap:16px"><div class="field area"><textarea rows="4" data-in="text" aria-label="Текст фразы"${j ? " disabled" : ""}>${esc(P.text ?? ph.text)}</textarea></div>${heard}
<div>${vs.map(x => `<div style="display:flex;align-items:center;gap:8px;min-height:36px;padding:4px 0;border-top:1px solid var(--b06)">${ibPlay("Послушать версию " + x.n, key(ph, x), "audio/" + key(ph, x), !x.size)}<span class="strong">Версия ${x.n}</span><span class="muted num" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${when(x.at)}, ${num(x.seconds)} с</span>${G}${x.n === ph.cur ? tag("Стоит сейчас", "gray") : btn("Вернуть", "sec", "", "version", { n: x.n }, !!j || !x.size)}</div>`).join("")}</div></div>
<div class="dock-f">${j ? btn(j.stopping ? "Останавливаю" : "Остановить", "sec", "stop", "stop", {}, j.stopping) : btn("Переозвучить фразу", "pri", "redo", "redo", { id: ph.id }, !(P.text ?? ph.text).trim())}</div></aside>`;
}

/** Действия с проектом: одни и те же здесь и в списке проектов. */
export const actions = (p, done = () => { }) => [
  { icon: "pencil", text: "Переименовать", go: () => sheet({ title: "Название проекта", ok: "Сохранить", fields: [{ name: "name", label: "Название", value: p.name }], go: async f => { await api("project/" + p.id, { name: f.name }); await refresh(true); } }) },
  { icon: "book", text: "Перенести в другую папку", go: () => sheet({ title: "Папка ролика", ok: "Перенести", fields: [{ name: "folder", label: "Папка", value: p.folder, folder: true }], go: async f => { await api("project/" + p.id, { folder: f.folder }); await refresh(true); } }) },
  { icon: "redo", text: "Озвучить всё заново", go: async () => { const x = await get("project/" + p.id); if (!x.text) return oops({ title: "Текста пока нет" }); await act(() => api("speak", { project: p.id, text: x.text, voice: x.voice, again: true })); } },
  "-",
  { icon: "disk", text: "Удалить прошлые версии", go: () => cleanVersions(p) },
  { icon: "trash", text: "Удалить проект", danger: true, go: () => sheet({ title: "Удалить проект?", text: `Озвучка «${p.name}» удалится из программы и из папки ролика. Другие файлы в папке останутся.`, ok: "Удалить", danger: true, go: async () => { await api("project/" + p.id, undefined, "DELETE"); forget(p.id); done(); await refresh(true); } }) },
];
export const cleanVersions = p => sheet({ title: "Удалить прошлые версии?", text: p ? `У проекта «${p.name}» останутся только те фразы, которые стоят сейчас.` : "Во всех проектах останутся только те фразы, которые стоят сейчас.", ok: "Удалить", danger: true, go: async () => { await api("clean-versions", p ? { project: p.id } : {}); await refresh(true); } });

export const on = {
  sel: d => { P.text = null; P.sel = P.sel === d.id ? "" : d.id; draw(); },
  close: () => { P.sel = ""; P.text = null; draw(); },
  redo: async d => { const text = d.id === P.sel && P.text != null ? P.text : undefined; const id = P.p.id; P.sel = d.id; await act(() => api(`project/${id}/phrase/${d.id}/redo`, { text })); P.text = null; draw(); },
  version: d => act(() => api(`project/${P.p.id}/phrase/${P.sel}/version`, { n: +d.n })).then(() => { P.text = null; draw(); }),
  drop: () => { const id = P.sel; sheet({ title: "Удалить фразу?", text: "Общий файл соберётся без неё.", ok: "Удалить", danger: true, go: async () => { await api(`project/${P.p.id}/phrase/${id}`, undefined, "DELETE"); await refresh(true); } }); },
  again: () => act(() => api(`project/${P.p.id}/again`, {})),
  assemble: () => act(() => api(`project/${P.p.id}/assemble`, {})),
  stop: () => act(() => api("stop", { project: P.p.id })),
  edit: () => edit(P.p),
  folder: () => api("open-folder", { project: P.p.id }),
  more: (d, el) => menu(el, actions(P.p, () => go("projects"))),
};
export const input = { text: el => { P.text = el.value; draw(); } };
