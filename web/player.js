// Один проигрыватель на всю программу. Звук берём целиком, чтобы файл в папке ролика не был занят.
import { api, esc, ib, btn, clock } from "./ui.js";

const audio = new Audio();
let key = "", url = "", waiting = "";
let onChange = () => { }, onError = () => { };
export const setup = (a, b) => { onChange = a; onError = b; };

export const playing = k => key === k && !audio.paused;
export const at = k => key === k ? audio.currentTime : 0;

async function open(k, path) {
  if (key === k) return true;
  waiting = k;
  const blob = await (await api(path)).blob();
  if (waiting !== k) return false; // пока грузилось, нажали другое
  audio.pause();
  if (url) URL.revokeObjectURL(url);
  url = URL.createObjectURL(blob);
  audio.src = url;
  key = k;
  return true;
}
export async function toggle(k, path) {
  try {
    if (key === k && !audio.paused) return audio.pause();
    if (await open(k, path)) await audio.play();
  } catch (e) { if (e.name !== "AbortError") onError(e.title ? e : { title: "Не получается включить звук", what: "Проверьте, что подключены колонки или наушники." }); }
}
export async function seek(k, path, part) {
  try {
    if (!await open(k, path)) return;
    if (!isFinite(audio.duration)) await new Promise((r, no) => { audio.onloadedmetadata = r; audio.onerror = no; });
    audio.currentTime = part * audio.duration;
    await audio.play();
  } catch (e) { if (e.name !== "AbortError") onError(e.title ? e : { title: "Не получается включить звук" }); }
}
/** Файл изменился: старый звук из памяти убираем. */
export function forget(prefix) { if (key.startsWith(prefix)) { audio.pause(); audio.removeAttribute("src"); key = ""; onChange(); } }

for (const e of ["play", "pause", "ended"]) audio.addEventListener(e, () => onChange());
(function tick() {
  for (const w of document.querySelectorAll(".wave")) {
    const p = w.dataset.k === key && audio.duration ? audio.currentTime / audio.duration * 100 : 0;
    w.style.setProperty("--p", p + "%");
    const t = w.parentElement.querySelector("[data-time]");
    if (t) t.textContent = clock(w.dataset.k === key && audio.currentTime ? audio.currentTime : +t.dataset.time);
  }
  requestAnimationFrame(tick);
})();

const play = (k, path) => ({ k, path });
export const ibPlay = (label, k, path, off = false) => ib(playing(k) ? "pause" : "play", playing(k) ? "Пауза" : label, "play", play(k, path), off);
export const btnPlay = (k, path) => btn(playing(k) ? "Пауза" : "Слушать", "sec", playing(k) ? "pause" : "play", "play", play(k, path));

const bars = p => `<svg viewBox="0 0 ${p.length * 4} 100" preserveAspectRatio="none" aria-hidden="true">${p.map((v, i) => `<rect x="${i * 4}" y="${(50 - Math.max(3, v * 48)).toFixed(1)}" width="2" height="${Math.max(6, v * 96).toFixed(1)}"/>`).join("")}</svg>`;
export const wave = (k, path, peaks, h = 40) => `<div class="wave" data-live data-key="${esc(k)}" data-do="seek" data-k="${esc(k)}" data-path="${esc(path)}" style="height:${h}px">${peaks ? bars(peaks) + `<div class="on">${bars(peaks)}</div>` : ""}</div>`;
export const timer = s => `<span class="num muted" data-time="${s}" style="white-space:nowrap">${clock(s)}</span>`;
