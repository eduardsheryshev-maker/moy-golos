// Голоса: список и новый голос из записи
import { esc, ic, ib, btn, tag, B, row, table, card, head, menu, sheet, api, get, size, long, num, clock, plural, oops, DASH } from "./ui.js";
import { S, go, draw, refresh, act } from "./app.js";
import { ibPlay, wave, timer, forget } from "./player.js";

export function view() {
  const rows = S.voices.map(v => ({ key: v.id, cells: [
    row(ibPlay("Послушать " + v.name, "voice/" + v.id, `voice/${v.id}/audio`) + B(v.name) + (v.id === S.settings.main_voice ? tag("Основной", "blue") : "")),
    long(Math.round(v.seconds)), tag(...v.quality.total), v.used || DASH, size(v.size), ib("more", "Действия: " + v.name, "more", { id: v.id })] }));
  return `<main class="main">${head("Голоса", btn("Добавить голос", "pri", "plus", "add"))}<div class="body tbox">${rows.length ? table([["Голос", 40], ["Запись", 14], ["Качество записи", 16], ["Проектов", 10, "r"], ["Размер", 12, "r"], ["", 8, "r"]], rows, "margin-top:-1px") : `<div class="empty">Голосов пока нет</div>`}</div></main>`;
}
export const on = {
  add: () => go("voice-new"),
  more: (d, el) => {
    const v = S.voices.find(x => x.id === d.id);
    menu(el, [
      ...(v.id !== S.settings.main_voice ? [{ icon: "check", text: "Сделать основным", go: () => act(() => api("settings", { main_voice: v.id })) }] : []),
      { icon: "pencil", text: "Изменить", go: () => sheet({ title: "Голос", ok: "Сохранить", fields: [{ name: "name", label: "Название", value: v.name }, { name: "text", label: "Что сказано в записи", value: v.text, area: true }], go: async f => { await api("voice/" + v.id, f); await refresh(true); } }) },
      "-",
      { icon: "trash", text: "Удалить", danger: true, go: () => sheet({ title: `Удалить голос «${v.name}»?`, text: "Готовые озвучки останутся.", ok: "Удалить", danger: true, go: async () => { await api("voice/" + v.id, undefined, "DELETE"); forget("voice/" + v.id); await refresh(true); } }) },
    ]);
  },
};

// ── новый голос ──
const N = { name: "", d: null, text: null, allowed: false, rec: null, busy: "", saving: false };
const reset = () => { stopRec(); Object.assign(N, { name: "", d: null, text: null, allowed: false, busy: "", saving: false }); };

function stopRec() {
  if (!N.rec) return;
  const r = N.rec; N.rec = null;
  clearInterval(r.timer); r.stream.getTracks().forEach(t => t.stop()); r.ctx.close();
  if (r.media.state !== "inactive") r.media.stop();
}
async function record() {
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 } }); }
  catch (e) { throw e.name === "NotFoundError" ? { title: "Микрофон не найден", what: "Подключите микрофон или выберите готовый файл." } : { title: "Нет доступа к микрофону", what: "Разрешите программе микрофон в окне вопроса и в настройках Windows." }; }
  forget("draft/");
  const media = new MediaRecorder(stream), chunks = [], ctx = new AudioContext(), an = ctx.createAnalyser(), began = Date.now();
  ctx.createMediaStreamSource(stream).connect(an);
  const buf = new Float32Array(an.fftSize);
  const r = N.rec = { media, stream, ctx, level: 0, seconds: 0, keep: true };
  media.ondataavailable = e => chunks.push(e.data);
  media.onstop = () => { if (r.keep) take(new Blob(chunks)); };
  media.start(500);
  N.d = null; N.text = null;
  r.timer = setInterval(() => {
    an.getFloatTimeDomainData(buf);
    r.level = Math.min(1, Math.max(0, (20 * Math.log10(Math.sqrt(buf.reduce((a, x) => a + x * x, 0) / buf.length) + 1e-5) + 60) / 50));
    r.seconds = (Date.now() - began) / 1000;
    if (r.seconds > 600) stopRec();
    draw();
  }, 100);
  draw();
}
/** Любой звук или видео → моно 24 кГц WAV. Перевод делает само окно, поэтому лишних программ не нужно. */
async function toWav(blob) {
  let a;
  try { a = await new OfflineAudioContext(1, 1, 24000).decodeAudioData(await blob.arrayBuffer()); }
  catch { throw { title: "Этот файл не читается", what: "Подойдёт запись MP3, WAV, M4A, OGG или видео MP4 со звуком." }; }
  const n = a.length, out = new DataView(new ArrayBuffer(44 + n * 2)), ch = Array.from({ length: a.numberOfChannels }, (_, i) => a.getChannelData(i));
  const str = (o, s) => [...s].forEach((c, i) => out.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); out.setUint32(4, 36 + n * 2, true); str(8, "WAVEfmt "); out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true);
  out.setUint32(24, 24000, true); out.setUint32(28, 48000, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true); str(36, "data"); out.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) { let x = 0; for (const c of ch) x += c[i]; x = Math.max(-1, Math.min(1, x / ch.length)); out.setInt16(44 + i * 2, x * 32767, true); }
  return out.buffer;
}
async function take(blob) {
  if (blob.size > 300 * 2 ** 20) return oops({ title: "Файл слишком большой", what: "Вырежьте из записи десять минут чистой речи." });
  forget("draft/");
  Object.assign(N, { d: null, text: null, busy: "Читаю запись" }); draw();
  try { N.d = await get("voice-draft", await toWav(blob)); } catch (e) { oops(e); }
  N.busy = ""; draw();
  watch(N.d?.id);
}
async function watch(id) {
  while (id && N.d?.id === id && !N.d.ready) {
    await new Promise(r => setTimeout(r, 1000));
    try { const d = await get("voice-draft/" + id); if (N.d?.id === id) { N.d = d; if (d.ready && d.error) oops({ title: d.error, what: "Впишите сами, что сказано в записи." }); } } catch { return; }
    if (S.page === "voice-new") draw();
  }
}

const SCALE = [[3, "До 3 секунд", "Голос не скопируется", "Мало", "red"], [10, "3–10 секунд", "Похоже, но без вашей манеры", "Можно лучше", "yellow"], [60, "10–20 секунд", "Лучшая быстрая копия", "Хорошо", "green"],
  [1800, "Минута и больше", "Быстрая копия лучше не станет, бывают сбои", "Лишнее", "gray"], [18000, "30 минут – 3 часа", "Тренировка голоса: речь живее", "Позже", "gray"], [1e9, "10 часов", "Почти то же, что 3 часа", "Лишнее", "gray"]];

function fresh_view() {
  const d = N.d, r = N.rec, q = d?.quality;
  const s = r ? r.seconds : q ? q.seconds : null, at = s == null ? -1 : SCALE.findIndex(x => s < x[0]);
  const rows = SCALE.map(([, a, b, t, c], i) => ({ cls: i === at ? "sel" : "", cells: [`<span class="strong">${a}</span>`, `<span class="txt2">${b}</span>`, i === at ? tag((d && d.whole > q.seconds + 1 ? "Взяли лучшие " : "У вас ") + long(Math.floor(s)), c === "gray" ? "yellow" : c) : tag(t, c)] }));
  const chk = (k, v) => `<div class="prop" style="padding:4px 0"><span class="k">${k}</span><span class="v">${v ? tag(...v) : '<span class="muted">Слушаю</span>'}</span></div>`;
  const box = r ? `<div class="card" style="padding:12px 16px;display:flex;align-items:center;gap:12px"><span class="strong">Идёт запись</span><div class="bar-line grow"><span style="width:${Math.round(r.level * 100)}%;transition:none"></span></div><span class="num muted">${clock(Math.floor(r.seconds))}</span></div>`
    : d ? `<div class="card" style="padding:12px 16px;display:flex;align-items:center;gap:12px">${ibPlay("Послушать запись", "draft/" + d.id, `voice-draft/${d.id}/audio`)}${wave("draft/" + d.id, `voice-draft/${d.id}/audio`, d.peaks)}${timer(q.seconds)}${ib("trash", "Удалить запись", "clear")}</div>` : N.busy ? `<div class="card" style="padding:12px 16px;min-height:66px;display:flex;align-items:center"><span class="muted">${N.busy}</span></div>` : "";
  const buttons = r ? btn("Остановить", "pri", "stop", "end") : btn(d ? "Записать заново" : "Записать", "sec", "mic", "rec", {}, !!N.busy) + btn("Выбрать файл", "sec", "upload", "file", {}, !!N.busy);
  const okAll = d && !["length", "noise", "volume"].some(k => q[k][1] === "red");
  const left = `<div style="display:flex;flex-direction:column;gap:24px">
<label class="fld"><span class="lab">Название</span><div class="field"><input value="${esc(N.name)}" data-in="name" autocomplete="off" aria-label="Название"></div></label>
<div class="fld"><span class="lab">Запись голоса</span>${box}<div style="display:flex;gap:8px">${buttons}</div></div>
${d ? `<div>${q.length[1] !== "green" ? chk("Длина", q.length) : ""}${chk("Шум", q.noise)}${chk("Громкость", q.volume)}${okAll && (d.speakers || !d.ready) ? chk("Голосов в записи", d.speakers) : ""}</div>
<label class="fld"><span class="lab">Что сказано в записи</span><div class="field area"><textarea rows="4" data-in="text" aria-label="Что сказано в записи" placeholder="${d.text_ready ? "" : "Слушаю запись"}">${esc(N.text ?? d.text)}</textarea></div></label>` : ""}
<button type="button" role="checkbox" aria-checked="${N.allowed}" data-do="allowed" style="display:flex;align-items:center;gap:8px;min-height:28px"><span class="chk${N.allowed ? " on" : ""}">${N.allowed ? ic("check", "s12") : ""}</span>Это мой голос, или мне разрешили его копировать</button></div>`;
  const ready = okAll && N.allowed && (d.text_ready || N.text) && !N.saving && !r;
  return `<main class="main">${head("Новый голос", btn("Создать голос", "pri", "check", "save", {}, !ready), ["Голоса", "voices"])}<div class="body pad"><div class="cols" style="grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:32px;align-items:start">${left}${card("Сколько записи нужно", table([["Запись", 25], ["Что получится", 47], ["", 28, "r"]], rows))}</div></div></main>`;
}
export const fresh = {
  view: fresh_view,
  leave: () => { if (N.rec) { N.rec.keep = false; stopRec(); } },
  on: {
    rec: record,
    end: stopRec,
    clear: () => { forget("draft/"); N.d = null; N.text = null; draw(); },
    allowed: () => { N.allowed = !N.allowed; draw(); },
    file: () => { const f = document.createElement("input"); f.type = "file"; f.accept = "audio/*,video/*"; f.onchange = () => f.files[0] && take(f.files[0]); f.click(); },
    save: async () => {
      N.saving = true; draw();
      try { await api("voices", { draft: N.d.id, name: N.name, text: N.text ?? N.d.text, allowed: N.allowed }); reset(); await refresh(true); go("voices"); } catch (e) { oops(e); }
      N.saving = false; draw();
    },
  },
  input: { name: el => { N.name = el.value; }, text: el => { N.text = el.value; draw(); } },
};
