// Озвучка: текст слева, настройки справа, во время работы вместо текста — ход по фразам
import { esc, ic, ib, btn, tag, B, sums, G, table, pick, head, fail, menu, sheet, api, get, long, num, plural, oops, DASH } from "./ui.js";
import { S, go, draw, refresh, proj, jobOf, act } from "./app.js";
import { ibPlay } from "./player.js";

export const V = { text: "", voice: "", project: "", folder: "", stat: null, done: "", sending: false, full: null, ready: false };
const PAUSES = [0, .2, .3, .5, .8, 1, 1.5, 2];
const sec = x => `${num(x, Number.isInteger(x) ? 0 : 1)} ${Number.isInteger(x) ? plural(x, "секунда", "секунды", "секунд") : "секунды"}`;

const target = () => proj(V.project);
const voiceId = () => [V.voice, target()?.voice, S.settings.main_voice, S.voices[0]?.id].find(x => S.voices.some(v => v.id === x)) || "";
const pause = k => target()?.[k] ?? S.settings[k];

export async function open() {
  if (!V.ready) {
    V.ready = true;
    const d = S.settings.draft;
    if (!V.text) Object.assign(V, { text: d.text, project: d.project, voice: d.voice, done: d.done || "" });
    count();
  }
  if (V.project && !target()) V.project = "";
  if (jobOf(V.project)) await load();
}
async function load() { V.full = V.project && target() ? await get("project/" + V.project) : null; }
export async function changed(finished) {
  if (V.project && !target()) { V.project = ""; V.full = null; }
  if (jobOf(V.project)) await load();
  if (V.project && finished.includes(V.project) && !S.errors[V.project]) { V.full = null; go("project/" + V.project); }
}

let t1, t2;
function count() {
  clearTimeout(t1); clearTimeout(t2);
  t1 = setTimeout(async () => { const text = V.text; try { const r = text.trim() ? await get("split", { text }) : null; if (text === V.text) { V.stat = r; draw(); } } catch { /* сервер недоступен: скажет общий опрос */ } }, 200);
  t2 = setTimeout(keep, 800);
}
function keep() {
  S.settings.draft = { text: V.text, project: V.project, voice: V.voice, done: V.done };
  return api("settings", { draft: S.settings.draft }).catch(() => { });
}
export const leave = () => { clearTimeout(t2); if (V.ready) keep(); };

// V.done — текст, который уже озвучен или взят из проекта: его можно менять на другой без вопросов
const written = () => { const d = V.ready ? V : S.settings.draft; return d.text.trim() && d.text !== d.done; };

/** Открыть текст проекта здесь. Недописанный текст без спроса не затираем. */
export async function edit(p) {
  const put = () => { Object.assign(V, { ready: true, text: p.text, done: p.text, project: p.id, voice: p.voice, folder: "", full: null }); count(); go("voice"); };
  if (!written() || (V.ready ? V : S.settings.draft).text.trim() === p.text.trim()) return put();
  sheet({ title: "Заменить текст?", text: "В окне озвучки есть текст, который ещё не озвучен. Он пропадёт.", ok: "Заменить", go: () => { setTimeout(put); } });
}

export function view() {
  const j = jobOf(V.project), p = target(), v = S.voices.find(x => x.id === voiceId());
  const err = j ? null : S.errors[V.project] || S.modelError;
  const main = j && V.full ? running(j, V.full) : `${err ? `<div style="padding:16px 24px 0">${fail(err)}</div>` : ""}
<textarea class="editor s15" data-key="text" data-in="text" aria-label="Текст для озвучки" placeholder="Текст" spellcheck="true"${j ? " disabled" : ""}>${esc(V.text)}</textarea>
<div class="bar" style="border-top:1px solid var(--b06);padding:12px 24px">${btn("Открыть файл", "sec", "upload", "file")}${G}${V.stat ? sums(`${B(V.stat.phrases)} ${plural(V.stat.phrases, "фраза", "фразы", "фраз")}`, `${B(V.stat.chars)} ${plural(V.stat.chars, "знак", "знака", "знаков")}`, `${B(long(V.stat.seconds).split(" ")[0])} ${long(V.stat.seconds).split(" ")[1]} звука`) : ""}</div>`;
  return `<main class="main" data-key="${j ? "run" : "edit"}">${head("Озвучка")}${main}</main>
<aside class="dock" aria-label="Настройки озвучки"><div class="dock-h"><b class="grow">Настройки</b></div><div class="dock-b" style="gap:16px">
${v ? pick("Голос", v.name, "voice", {}, ibPlay("Послушать голос", "voice/" + v.id, `voice/${v.id}/audio`)) : `<div class="fld"><span class="lab">Голос</span>${btn("Добавить голос", "sec", "plus", "add-voice")}</div>`}
${pick("Проект", p ? p.name : "Новый проект", "project", {}, ib("plus", "Новый проект", "new"))}
<div class="fld"><span class="lab">Папка ролика</span><div style="display:flex;gap:8px"><div class="field grow"><input value="${esc(p ? p.folder : V.folder)}" placeholder="${esc(S.projectsDir)}" data-in="folder" aria-label="Папка ролика" spellcheck="false" autocomplete="off"${j ? " disabled" : ""}></div>${btn("Выбрать", "sec", "", "folder", {}, !!j)}</div></div>
<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px">${pick("Пауза между фразами", sec(pause("gap")), "pause", { k: "gap" })}${pick("Пауза на пустой строке", sec(pause("para")), "pause", { k: "para" })}</div>
<button type="button" style="display:flex;align-items:center;gap:12px;min-height:36px" role="switch" aria-checked="${S.settings.check}" data-do="check"><span class="grow">Сверять звук с текстом</span><span class="sw${S.settings.check ? " on" : ""}"></span></button>
</div><div class="dock-f">${j ? btn(j.stopping ? "Останавливаю" : "Остановить", "sec", "stop", "stop", {}, j.stopping) : btn("Озвучить", "pri", "audio", "speak", {}, V.sending || !V.text.trim() || !v)}</div></aside>`;
}

export function progress(j) {
  const name = j.stage === "wait" ? "В очереди" : j.stage === "load" ? "Загружаю модель голоса" : j.only ? `Фраза ${j.phrase}` : `Фраза ${Math.min(j.done + 1, j.total)} из ${j.total}`;
  const part = j.total ? (j.done + (j.stage === "check" ? .7 : j.stage === "voice" ? .25 : 0)) / j.total * 100 : 0;
  return `<div style="padding:16px 24px;display:flex;flex-direction:column;gap:12px"><div style="display:flex;align-items:center;gap:8px">${B(name)}${G}${j.stage === "wait" || !j.left ? "" : `<span class="muted num">Осталось ${long(j.left > 60 ? Math.ceil(j.left / 30) * 30 : Math.ceil(j.left / 5) * 5)}</span>`}</div><div class="bar-line" role="progressbar" aria-valuenow="${Math.round(part)}" aria-valuemin="0" aria-valuemax="100" aria-label="Озвучка"><span style="width:${part}%"></span></div></div>`;
}
export const cur = ph => ph.versions.find(v => v.n === ph.cur);
export const mark = v => v.ok === null ? tag("Не сверено", "gray") : v.ok ? tag("Совпало", "green") : tag("Послушайте", "yellow");
// фраза уже готова, а номер в очереди ещё прежний: не показываем её как текущую
const active = (ph, i, j) => j && j.phrase === i + 1 && !["wait", "load"].includes(j.stage) && (ph.todo || j.only === ph.id);
export function status(ph, i, j) {
  if (active(ph, i, j)) return j.attempt === 1 ? tag(j.stage === "check" ? "Сверяю" : "Озвучиваю", "blue") : tag(j.attempt === 2 ? "Вторая попытка" : "Третья попытка", "yellow");
  if (ph.todo || !cur(ph)) return `<span class="muted">${j && !j.only ? "В очереди" : "Не озвучено"}</span>`;
  return mark(cur(ph));
}
function running(j, p) {
  const w = p.phrases.length > 99 ? 3 : 2;
  return progress(j) + `<div class="body tbox">${table([["№", 7], ["Фраза", 53], ["Проверка", 20], ["Длина", 11, "r"], ["", 9, "r"]], p.phrases.map((ph, i) => {
    const now = active(ph, i, j), v = cur(ph), ok = v && !ph.todo;
    return { key: ph.id, cls: now ? "sel" : "", cells: [`<span class="muted num">${String(i + 1).padStart(w, "0")}</span>`, `<span class="txt2" style="${now ? "color:var(--t92)" : ok ? "" : "color:var(--t60)"}">${esc(ph.text)}</span>`, status(ph, i, j), ok ? num(v.seconds) + " с" : DASH, ok ? ibPlay(`Послушать фразу ${i + 1}`, `${p.id}/${ph.id}/${v.n}`, `audio/${p.id}/${ph.id}/${v.n}`) : ""] };
  }))}</div>`;
}

async function speak() {
  if (V.sending || jobOf(V.project) || !V.text.trim()) return;
  V.sending = true; draw();
  try {
    const r = await get("speak", { text: V.text, voice: voiceId(), project: V.project, folder: V.project ? "" : V.folder, gap: pause("gap"), para: pause("para") });
    V.project = r.project; V.folder = ""; V.done = V.text;
    keep();
    await refresh(true);
    await load();
  } catch (e) { oops(e); }
  V.sending = false; draw();
}
export function newProject(then) {
  sheet({
    title: "Новый проект", ok: "Создать", fields: [{ name: "name", label: "Название", value: "" }, { name: "folder", label: "Папка ролика", value: "", folder: true }],
    go: async f => { const { id } = await get("projects", { name: f.name.trim() || f.folder.trim().split(/[\\/]/).filter(Boolean).pop() || "", folder: f.folder }); await refresh(true); then(id); },
  });
}
async function choose(id) {
  if (id !== V.project && !written()) V.text = V.done = id ? (await get("project/" + id)).text : "";
  Object.assign(V, { project: id, folder: "", voice: "", full: null });
  if (jobOf(id)) await load();
  count(); draw();
}
const plain = f => f.trim().replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase();
const same = (a, b) => plain(a) === plain(b);
async function setFolder(folder) {
  const p = target(), other = S.projects.find(x => x.id !== p?.id && same(x.folder, folder));
  if (!p && other) return choose(other.id); // в этой папке уже есть проект: в него и озвучиваем
  if (!p) V.folder = folder;
  else if (folder && !same(folder, p.folder)) sheet({ title: "Перенести озвучку?", text: `Файлы проекта «${p.name}» переедут в папку ${folder}`, ok: "Перенести", go: async () => { await api("project/" + p.id, { folder }); await refresh(true); } });
  draw();
}

export const on = {
  speak,
  stop: () => act(() => api("stop", { project: V.project })),
  "add-voice": () => go("voice-new"),
  voice: (d, el) => menu(el, S.voices.map(v => ({ text: v.name, on: v.id === voiceId(), go: () => { V.voice = v.id; count(); draw(); } })), true),
  project: (d, el) => menu(el, [{ text: "Новый проект", icon: "plus", on: !V.project, go: () => choose("") }, ...(S.projects.length ? ["-"] : []), ...S.projects.map(p => ({ text: p.name, on: p.id === V.project, go: () => choose(p.id) }))], true),
  new: () => newProject(choose),
  folder: async (d, el) => { el.disabled = true; try { const { folder } = await get("pick-folder", { start: target()?.folder || V.folder }); if (folder) await setFolder(folder); } finally { el.disabled = false; } },
  pause: (d, el) => menu(el, PAUSES.map(x => ({ text: sec(x), on: Math.abs(x - pause(d.k)) < .01, go: () => act(() => target() ? api("project/" + V.project, { [d.k]: x }) : api("settings", { [d.k]: x })) })), true),
  check: () => { S.settings.check = !S.settings.check; draw(); return api("settings", { check: S.settings.check }); },
  file: () => {
    const f = document.createElement("input"); f.type = "file"; f.accept = ".txt,.md,text/plain";
    f.onchange = async () => {
      const b = f.files[0]; if (!b) return;
      if (b.size > 2e6) return oops({ title: "Файл слишком большой", what: "Нужен обычный текстовый файл." });
      const a = await b.arrayBuffer(); let text;
      try { text = new TextDecoder("utf-8", { fatal: true }).decode(a); } catch { text = new TextDecoder("windows-1251").decode(a); }
      V.text = text; count(); draw();
    };
    f.click();
  },
};
let warmed = 0;
export const input = {
  text: (el, type) => {
    if (type !== "input") return;
    V.text = el.value; count(); draw();
    if (Date.now() - warmed > 60000 && V.text.trim() && S.voices.length) { warmed = Date.now(); api("warm", {}).catch(() => { }); }
  },
  folder: (el, type) => type === "focusout" && el.value.trim() !== (target()?.folder ?? V.folder) ? setFolder(el.value.trim()) : null,
};
export const key = e => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); speak(); } };
