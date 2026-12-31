/* SPDX-License-Identifier: GPL-3.0-only */
/* Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea) */
"use strict";

const $ = (sel) => document.querySelector(sel);
const state = { source: "youtube", queue: [], downloading: false };

/* ---------------- utilidades ---------------- */
function toast(msg, ms = 2600) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}

function fmtDuration(s) {
  if (!s) return "";
  const m = Math.floor(s / 60), sec = String(Math.floor(s % 60)).padStart(2, "0");
  return `${m}:${sec}`;
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

/* ---------------- pestañas ---------------- */
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $("#tab-" + btn.dataset.tab).classList.add("active");
    if (btn.dataset.tab === "biblioteca") loadLibrary();
  });
});

/* ---------------- selector de fuente ---------------- */
document.querySelectorAll(".src").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".src").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.source = btn.dataset.source;
  });
});

/* ---------------- búsqueda ---------------- */
$("#search-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = $("#search-input").value.trim();
  if (!query) return;
  const results = $("#results");
  const hint = $("#search-hint");
  hint.innerHTML = `<span class="spinner"></span> Buscando en ${state.source}…`;
  results.innerHTML = "";
  try {
    const data = await api("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, source: state.source, limit: 12 }),
    });
    hint.textContent = `${data.length} resultado(s) en ${state.source}`;
    renderResults(data);
  } catch (err) {
    hint.textContent = "";
    results.innerHTML = `<p class="hint">⚠️ ${escapeHtml(err.message)}</p>`;
  }
});

function renderResults(items) {
  const grid = $("#results");
  grid.innerHTML = "";
  items.forEach((item) => {
    const card = document.createElement("div");
    card.className = "card";
    const meta = item.artist || fmtDuration(item.duration) || "";
    card.innerHTML = `
      <img class="thumb" src="${escapeHtml(item.thumbnail || "")}" alt="" loading="lazy"
           onerror="this.style.visibility='hidden'">
      <div class="body">
        <p class="title">${escapeHtml(item.title)}</p>
        <p class="meta">${escapeHtml(meta)}</p>
        <button class="btn primary small add">＋ Añadir</button>
      </div>`;
    card.querySelector(".add").addEventListener("click", () => addToQueue(item));
    grid.appendChild(card);
  });
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ---------------- cola ---------------- */
function addToQueue(item) {
  state.queue.push({
    title: item.title,
    artist: item.artist || null,
    url: item.url || null,
    thumbnail: item.thumbnail || "",
  });
  renderQueue();
  toast(`Añadido: ${item.title}`);
}

function renderQueue() {
  const ul = $("#queue");
  ul.innerHTML = "";
  state.queue.forEach((item, i) => {
    const li = document.createElement("li");
    li.className = "q-item";
    li.dataset.index = i;
    li.innerHTML = `
      <div class="q-top">
        <img class="q-thumb" src="${escapeHtml(item.thumbnail)}" alt="" onerror="this.style.visibility='hidden'">
        <div class="q-info">
          <div class="q-title">${escapeHtml(item.title)}</div>
          <div class="q-artist">${escapeHtml(item.artist || "")}</div>
        </div>
        <div class="q-actions">
          <button class="icon-btn up" title="Subir">▲</button>
          <button class="icon-btn down" title="Bajar">▼</button>
          <button class="icon-btn del" title="Quitar">✕</button>
        </div>
      </div>
      <div class="progress" hidden><i></i></div>
      <div class="q-status" hidden></div>`;
    li.querySelector(".up").addEventListener("click", () => move(i, -1));
    li.querySelector(".down").addEventListener("click", () => move(i, 1));
    li.querySelector(".del").addEventListener("click", () => { state.queue.splice(i, 1); renderQueue(); });
    ul.appendChild(li);
    if (item.progress) paintProgress(li, item.progress);
  });
  $("#queue-count").textContent = state.queue.length;
  setQueueLocked(state.downloading);
}

function move(i, dir) {
  const j = i + dir;
  if (j < 0 || j >= state.queue.length) return;
  [state.queue[i], state.queue[j]] = [state.queue[j], state.queue[i]];
  renderQueue();
}

$("#clear-queue").addEventListener("click", () => {
  if (state.downloading) return toast("Espera a que terminen las descargas");
  state.queue = [];
  renderQueue();
});

/* ---------------- descarga + progreso (SSE) ---------------- */
$("#download-btn").addEventListener("click", async () => {
  if (!state.queue.length || state.downloading) return;
  state.downloading = true;
  state.queue.forEach((q) => delete q.progress);
  renderQueue();

  try {
    const { job_id } = await api("/api/download", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: state.queue.map((q) => ({ title: q.title, url: q.url, artist: q.artist })) }),
    });

    const es = new EventSource(`/api/progress/${job_id}`);
    es.onmessage = (e) => {
      const ev = JSON.parse(e.data);
      updateItemProgress(ev);
    };
    es.addEventListener("done", () => {
      es.close();
      state.downloading = false;
      setQueueLocked(false);
      toast("✅ Descargas completadas");
      loadLibrary();
    });
    es.onerror = () => {
      es.close();
      state.downloading = false;
      setQueueLocked(false);
    };
  } catch (err) {
    state.downloading = false;
    setQueueLocked(false);
    toast("⚠️ " + err.message);
  }
});

function setQueueLocked(locked) {
  $("#download-btn").disabled = locked || state.queue.length === 0;
  $("#download-btn").innerHTML = locked ? '<span class="spinner"></span> Descargando…' : "Descargar todo";
  document.querySelectorAll(".q-actions").forEach((a) => (a.style.display = locked ? "none" : "flex"));
}

function updateItemProgress(ev) {
  if (state.queue[ev.index]) state.queue[ev.index].progress = ev;
  const li = document.querySelector(`.q-item[data-index="${ev.index}"]`);
  if (li) paintProgress(li, ev);
}

function paintProgress(li, ev) {
  const bar = li.querySelector(".progress");
  const fill = li.querySelector(".progress > i");
  const status = li.querySelector(".q-status");
  bar.hidden = false;
  status.hidden = false;
  fill.style.width = (ev.percent || 0) + "%";
  status.className = "q-status";
  const labels = {
    starting: "Preparando…",
    downloading: `Descargando ${Math.round(ev.percent)}%`,
    converting: "Convirtiendo a MP3…",
    finished: "Listo ✓",
    error: "Error: " + (ev.error || ""),
  };
  status.textContent = labels[ev.status] || ev.status;
  if (ev.status === "finished") status.classList.add("done");
  if (ev.status === "error") status.classList.add("error");
}

/* ---------------- biblioteca ---------------- */
async function loadLibrary() {
  const ul = $("#library");
  try {
    const data = await api("/api/library");
    $("#lib-folder").textContent = "📁 " + data.folder;
    $("#lib-count").textContent = data.items.length;
    ul.innerHTML = "";
    data.items.forEach((it) => {
      const li = document.createElement("li");
      li.innerHTML = `<span class="lib-title">${escapeHtml(it.title)}</span><span class="lib-size">${it.size_mb} MB</span>`;
      ul.appendChild(li);
    });
    const warn = $("#dupe-warning");
    const groups = data.duplicate_groups || [];
    if (groups.length) {
      warn.hidden = false;
      warn.textContent = `⚠️ ${groups.length} grupo(s) de posibles duplicados detectados. Pulsa "Deduplicar" para moverlos a la carpeta Duplicadas/.`;
    } else {
      warn.hidden = true;
    }
  } catch (err) {
    ul.innerHTML = `<p class="hint">⚠️ ${escapeHtml(err.message)}</p>`;
  }
}

$("#refresh-lib").addEventListener("click", loadLibrary);
$("#dedup-btn").addEventListener("click", async () => {
  try {
    const { moved } = await api("/api/library/dedup", { method: "POST" });
    toast(moved.length ? `Movidos ${moved.length} duplicado(s)` : "No hay duplicados");
    loadLibrary();
  } catch (err) {
    toast("⚠️ " + err.message);
  }
});

/* ---------------- init ---------------- */
renderQueue();
