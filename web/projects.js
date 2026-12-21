// Проекты: дерево файлов, справа выбранный файл
import { esc, ic, ib, btn, B, sums, G, table, head, menu, api, get, clock, size, when, plural, DASH } from "./ui.js";
import { S, go, draw, proj, act, jobOf } from "./app.js";
import { ibPlay, wave, timer } from "./player.js";
import { cur, edit, newProject } from "./voice.js";
import { actions, cleanVersions, select } from "./project.js";

const T = { q: "", open: new Set(), data: {}, sel: "", peaks: {} };

async function load(id) { try { T.data[id] = await get("project/" + id); } catch { delete T.data[id]; T.open.delete(id); } }
export const open = () => changed();
export async function changed() {
  await Promise.all(S.projects.filter(p => T.open.has(p.id) && T.data[p.id]?.updated !== p.updated).map(p => load(p.id)));
  if (T.sel && !proj(T.sel.split("/")[0])) T.sel = "";
}

/** Строки дерева: {id, icon, name, lvl, seconds, size, at, play:[ключ, путь], kids} */
function files(p) {
  const d = T.data[p.id];
  if (!d) return [];
  const out = [], w = Math.max(2, String(d.phrases.length).length), no = i => String(i + 1).padStart(w, "0");
  const snd = (ph, v) => [`${p.id}/${ph}/${v}`, `audio/${p.id}/${ph}/${v}`];
  if (d.full && !d.fullLost) out.push({ id: p.id + "/full", icon: "audio", name: "ozvuchka.wav", lvl: 1, seconds: d.full.seconds, size: d.sizes.full, at: d.full.at, play: [`${p.id}/full/${d.full.at}`, `audio/${p.id}/full/0`], voice: d.voice });
  const now = d.phrases.map((ph, i) => ({ ph, v: cur(ph), i })).filter(x => x.v?.size);
  if (now.length) {
    out.push({ id: p.id + "/now", icon: "book", name: "Фразы", lvl: 1, dir: true, size: d.sizes.phrases, at: Math.max(...now.map(x => x.v.at)) });
    if (T.open.has(p.id + "/now")) for (const { ph, v, i } of now) out.push({ id: `${p.id}/${ph.id}/${v.n}`, icon: "audio", name: no(i) + ".wav", lvl: 2, seconds: v.seconds, size: v.size, at: v.at, play: snd(ph.id, v.n), phrase: ph.id, text: ph.text, voice: v.voice });
  }
  const old = [...d.phrases.flatMap(ph => ph.versions.filter(v => v.n !== ph.cur).map(v => ({ ph, v, k: ph.id, n: v.n }))), ...d.dropped.map((v, n) => ({ v, k: "dropped", n }))].filter(x => x.v.size);
  if (old.length) {
    out.push({ id: p.id + "/old", icon: "book", name: "Прошлые версии", lvl: 1, dir: true, size: d.sizes.old, at: Math.max(...old.map(x => x.v.at)) });
    if (T.open.has(p.id + "/old")) for (const { ph, v, k, n } of old) out.push({ id: `${p.id}/${k}/${n}/${v.at}`, icon: "audio", name: v.file.split("/").pop(), lvl: 2, seconds: v.seconds, size: v.size, at: v.at, play: [`${p.id}/${k}/${n}/${v.at}`, `audio/${p.id}/${k}/${n}`], phrase: ph?.id, text: v.text, voice: v.voice });
  }
  if (d.note) out.push({ id: p.id + "/text", icon: "file", name: "tekst.txt", lvl: 1, size: d.sizes.note, at: d.full?.at || d.updated, body: d.text });
  return out;
}
const all = () => S.projects.filter(p => !T.q || p.name.toLowerCase().includes(T.q)).flatMap(p => [
  { id: p.id, icon: "book", name: p.name, lvl: 0, dir: true, seconds: p.seconds, size: p.size, at: p.updated, project: p }, ...(T.open.has(p.id) ? files(p) : [])]);

const name = r => `<div style="display:flex;align-items:center;gap:8px;padding-left:${r.lvl * 24}px"><span class="muted" style="display:flex;width:12px;flex:none">${r.dir ? ic(T.open.has(r.id) ? "chevronDown" : "chevronRight", "s12") : ""}</span><span class="muted" style="display:flex">${ic(r.icon)}</span><span class="${r.lvl ? "" : "strong"}" style="overflow:hidden;text-overflow:ellipsis">${esc(r.name)}</span></div>`;

export function view() {
  const rows = all(), sel = rows.find(r => r.id === T.sel), sum = S.projects.reduce((a, p) => a + p.size, 0), [n, unit] = size(sum).split(" ");
  const right = `<div class="field search">${ic("search")}<input placeholder="Найти" aria-label="Найти" data-in="q" value="${esc(T.q)}" autocomplete="off"></div>${btn("Новый проект", "pri", "plus", "new")}`;
  const body = !S.projects.length ? `<div class="body"><div class="empty">Проектов пока нет</div></div>` : !rows.length ? `<div class="body"><div class="empty">Ничего нет</div></div>`
    : `<div class="bar">${sums(`${B(S.projects.length)} ${plural(S.projects.length, "проект", "проекта", "проектов")}`, `${B(n)} ${unit}`)}</div><div class="body tbox">${table([["Название", 44], ["Длина", 11, "r"], ["Размер", 14, "r"], ["Изменён", 22], ["", 9, "r"]], rows.map(r => {
      const j = r.project && jobOf(r.id);
      return { key: r.id, cls: r.id === T.sel ? "sel" : "", act: ["row", { id: r.id }], cells: [name(r), r.seconds ? clock(r.seconds) : DASH, r.size ? size(r.size) : DASH, j ? `Озвучено ${j.done} из ${j.total}` : when(r.at), ib("more", "Действия: " + r.name, "more", { id: r.id })] };
    }))}</div>`;
  return `<main class="main">${head("Проекты", right)}${body}</main>${sel && !sel.dir ? dock(sel) : ""}`;
}
function dock(r) {
  const p = proj(r.id.split("/")[0]), v = S.voices.find(x => x.id === r.voice);
  const prop = (k, x) => x ? `<div class="prop" style="padding:4px 0"><span class="k" style="flex-basis:96px">${k}</span><span class="v" style="overflow-wrap:anywhere">${esc(x)}</span></div>` : "";
  return `<aside class="dock" data-key="${esc(r.id)}" aria-label="${esc(r.name)}"><div class="dock-h"><b class="grow">${esc(r.name)}</b>${ib("more", "Действия", "more", { id: r.id })}${ib("close", "Закрыть", "close")}</div>
<div class="dock-b" style="gap:16px">${r.play ? `<div class="card" style="padding:16px;display:flex;align-items:center;gap:12px">${ibPlay("Слушать", ...r.play)}${wave(...r.play, T.peaks[r.play[0]], 48)}${timer(r.seconds)}</div>` : ""}
${r.text || r.body ? `<div style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(r.text || r.body)}</div>` : ""}
<div>${prop("Проект", p.name)}${r.play ? prop("Голос", v ? v.name : "Удалён") : ""}${prop("Прислал", p.source ? `Чат «${p.source}»` : "")}${prop("Размер", size(r.size))}${prop("Папка", p.folder)}</div></div>
<div class="dock-f" style="flex-direction:row">${btn("Открыть папку", "sec", "book", "folder", { id: p.id })}${btn("Фразы", "sec", "list", "phrases", { id: p.id, phrase: r.phrase || "" })}</div></aside>`;
}

const find = id => all().find(r => r.id === id);
export const on = {
  row: async d => {
    const r = find(d.id);
    if (r.dir) {
      if (T.open.has(r.id)) T.open.delete(r.id);
      else { if (r.project) { await load(r.id); T.open.add(r.id + "/now"); } T.open.add(r.id); }
    } else {
      T.sel = T.sel === r.id ? "" : r.id;
      if (r.play && !T.peaks[r.play[0]]) get(r.play[1].replace("audio/", "peaks/") + "?bars=70").then(x => { T.peaks[r.play[0]] = x.peaks; draw(); }, () => { });
    }
    draw();
  },
  close: () => { T.sel = ""; draw(); },
  new: () => newProject(id => go("project/" + id)),
  folder: d => api("open-folder", { project: d.id }),
  phrases: d => { if (d.phrase) select(d.phrase); go("project/" + d.id); },
  more: (d, el) => {
    const r = find(d.id), p = proj(d.id.split("/")[0]), dir = { icon: "book", text: "Открыть папку", go: () => act(() => api("open-folder", { project: p.id })) };
    if (r.project) return menu(el, [{ icon: "list", text: "Открыть фразы", go: () => go("project/" + p.id) }, dir, ...actions(p)]);
    menu(el, [
      ...(r.phrase ? [{ icon: "list", text: "Открыть фразу", go: () => on.phrases({ id: p.id, phrase: r.phrase }) }] : !r.body ? [{ icon: "list", text: "Открыть фразы", go: () => go("project/" + p.id) }] : []),
      ...(r.body ? [{ icon: "pencil", text: "Изменить текст", go: () => edit(T.data[p.id]) }] : []), dir,
      ...(r.id.endsWith("/old") ? ["-", { icon: "trash", text: "Удалить прошлые версии", danger: true, go: () => cleanVersions(p) }] : [])]);
  },
};
export const input = { q: el => { T.q = el.value.trim().toLowerCase(); draw(); } };
