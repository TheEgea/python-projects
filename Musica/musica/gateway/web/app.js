/* SPDX-License-Identifier: GPL-3.0-only */
/* Copyright (C) 2026 Eloi Egea (https://github.com/TheEgea) */
"use strict";

const $ = (sel) => document.querySelector(sel);
const API = "/musica/api";
const expanded = new Set();  // jobs con el detalle abierto

/* ---------------- utilidades ---------------- */
function toast(msg, ms = 2800) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}

function fmtDuration(sec) {
  if (!sec) return "";
  const s = Math.round(sec), m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
}

async function api(path, opts) {
  const res = await fetch(API + path, opts);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

async function post(path, body) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

/* ---------------- búsqueda ---------------- */
$("#search-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#search-input").value.trim();
  if (q.length < 2) return;
  $("#search-btn").disabled = true;
  $("#search-hint").textContent = "Buscando en Spotify…";
  try {
    const r = await api(`/search?q=${encodeURIComponent(q)}`);
    render(r);
    const n = r.artists.length + r.albums.length + r.tracks.length;
    if (r.source === "youtube") {
      $("#search-hint").textContent = n
        ? `Spotify no responde ahora mismo (${r.warning}). ${n} canciones de YouTube para "${q}"`
        : `Spotify no responde y YouTube no tiene nada para "${q}"`;
    } else {
      $("#search-hint").textContent = n ? `${n} resultados para "${q}"` : `Nada en Spotify para "${q}"`;
    }
  } catch (err) {
    $("#search-hint").textContent = "";
    toast("Error: " + err.message);
  } finally {
    $("#search-btn").disabled = false;
  }
});

function cover(url, emoji) {
  return url ? `<img class="cover" src="${esc(url)}" alt="" loading="lazy">` : `<div class="cover ph">${emoji}</div>`;
}

function render(r) {
  $("#results").hidden = false;
  $("#artists").innerHTML = r.artists.map((a) => `
    <article class="card">
      ${cover(a.image, "🎤")}
      <div class="meta"><div class="title" title="${esc(a.name)}">${esc(a.name)}</div><div class="sub">Discografía + colaboraciones (solo lo que falta)</div></div>
      <button class="btn primary small dl" data-kind="artist" data-id="${esc(a.id)}" data-name="${esc(a.name)}">⬇ Todo</button>
    </article>`).join("") || `<p class="hint">—</p>`;
  $("#albums").innerHTML = r.albums.map((al) => `
    <article class="card">
      ${cover(al.image, "💿")}
      <div class="meta"><div class="title" title="${esc(al.name)}">${esc(al.name)}</div>
        <div class="sub">${esc(al.artist)}${al.year ? " · " + esc(al.year) : ""} · ${al.total_tracks} temas</div></div>
      <button class="btn primary small dl" data-kind="album" data-id="${esc(al.id)}" data-name="${esc(al.name)}">⬇ Álbum</button>
    </article>`).join("") || `<p class="hint">—</p>`;
  const yt = r.source === "youtube";
  $("#tracks").innerHTML = r.tracks.map((t) => `
    <div class="row-item">
      ${cover(t.image, yt ? "▶" : "🎵")}
      <div class="meta"><div class="title" title="${esc(t.title)}">${esc(t.title)}</div>
        <div class="sub">${esc(t.artist)} · ${esc(t.album)} ${t.duration ? "· " + fmtDuration(t.duration) : ""}</div></div>
      <button class="btn ${yt ? "youtube" : "primary"} small dl" data-kind="${yt ? "youtube" : "track"}" data-id="${esc(t.id)}"
              data-url="${esc(t.url || "")}" data-name="${esc(t.title)}">⬇</button>
    </div>`).join("") || `<p class="hint">—</p>`;
}

document.addEventListener("click", async (e) => {
  const btn = e.target.closest("button.dl");
  if (!btn) return;
  btn.disabled = true;
  try {
    const r = btn.dataset.kind === "youtube"
      ? await post("/download/youtube", { url: btn.dataset.url })
      : await post("/download", { kind: btn.dataset.kind, id: btn.dataset.id });
    toast(r.created ? `Encolado: ${btn.dataset.name}` : `Ya estaba en la cola: ${btn.dataset.name}`);
    btn.textContent = "✓";
    loadJobs();
  } catch (err) {
    btn.disabled = false;
    toast("Error: " + err.message);
  }
});

/* ---------------- YouTube ---------------- */
$("#yt-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const url = $("#yt-input").value.trim();
  $("#yt-btn").disabled = true;
  $("#search-hint").textContent = "Consultando YouTube…";
  try {
    const r = await post("/download/youtube", { url });
    toast(r.created ? `Encolado: ${r.job.name}` : `Ya estaba en la cola: ${r.job.name}`);
    $("#yt-input").value = "";
    $("#search-hint").textContent = "";
    loadJobs();
  } catch (err) {
    $("#search-hint").textContent = "";
    toast("Error: " + err.message);
  } finally {
    $("#yt-btn").disabled = false;
  }
});

/* ---------------- cola ---------------- */
const KIND_ICON = { artist: "🎤", album: "💿", track: "🎵", youtube: "▶" };
const STATUS = { queued: "en cola", running: "descargando", done: "hecho", failed: "falló" };

function jobHtml(j) {
  const unit = j.kind === "artist" ? "álbumes" : "temas";
  const pct = j.total ? Math.round((j.done / j.total) * 100) : (j.status === "done" ? 100 : 0);
  const err = j.errors ? ` · <span class="err">${j.errors} errores</span>` : "";
  const failed = j.status === "failed" ? `<div class="err small">${esc(j.error)}</div>` : "";
  const open = expanded.has(j.id);
  return `
    <li class="job ${j.status}" data-id="${j.id}">
      <div class="job-head">
        <span class="kind">${KIND_ICON[j.kind] || "•"}</span>
        <div class="meta">
          <div class="title" title="${esc(j.name)}">${esc(j.name)}</div>
          <div class="sub">${esc(j.artist || "")} · ${STATUS[j.status] || j.status} ${j.total ? `${j.done}/${j.total} ${unit}` : ""}${err}</div>
        </div>
        <button class="btn ghost tiny detail" data-id="${j.id}" title="Detalle">${open ? "▾" : "▸"}</button>
      </div>
      <div class="bar"><div class="fill" style="width:${pct}%"></div></div>
      ${failed}
      <div class="detail-box" id="detail-${j.id}" ${open ? "" : "hidden"}></div>
    </li>`;
}

async function loadJobs() {
  try {
    const r = await api("/jobs");
    const active = r.jobs.filter((j) => j.status === "queued" || j.status === "running").length;
    $("#queue-count").textContent = active;
    $("#jobs").innerHTML = r.jobs.map(jobHtml).join("") || `<li class="hint">Nada en la cola. Busca algo y dale a ⬇.</li>`;
    for (const id of expanded) loadDetail(id);
  } catch (err) {
    toast("No se pudo leer la cola: " + err.message);
  }
}

function trackIcon(status) {
  return { done: "✓", skipped: "↷", error: "✗" }[status] || "…";
}

async function loadDetail(id) {
  const box = document.getElementById("detail-" + id);
  if (!box) return;
  try {
    const d = await api("/jobs/" + id);
    const albums = (d.albums || []).map((a) =>
      `<div class="trow ${a.status}">💿 ${esc(a.name)} · ${STATUS[a.status] || a.status} ${a.total ? `${a.done}/${a.total}` : ""}${a.errors ? ` · <span class="err">${a.errors} err</span>` : ""}</div>`);
    const fmt = mp3Wanted() ? "?format=mp3" : "";
    const tracks = (d.tracks || []).map((t) =>
      `<div class="trow ${t.status}">${trackIcon(t.status)} ${esc(t.title)}${t.error ? ` <span class="err">— ${esc(t.error)}</span>` : ""}
        ${t.file ? `<a class="save" href="${API}/jobs/${id}/tracks/${t.n}/file${fmt}" title="Bajar a este PC">💾</a>` : ""}</div>`);
    const nFiles = (d.tracks || []).filter((t) => t.file).length;
    const zip = nFiles > 1
      ? `<div class="trow"><a class="save all" href="${API}/jobs/${id}/zip${fmt}" title="Bajar todas a este PC">💾 Todo (${nFiles}) en zip</a></div>` : "";
    box.innerHTML = albums.concat(tracks, [zip]).join("") || `<div class="hint">Sin pistas todavía.</div>`;
  } catch (err) {
    box.innerHTML = `<div class="err">${esc(err.message)}</div>`;
  }
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest("button.detail");
  if (!btn) return;
  const id = btn.dataset.id;
  const box = document.getElementById("detail-" + id);
  if (expanded.has(id)) { expanded.delete(id); box.hidden = true; btn.textContent = "▸"; }
  else { expanded.add(id); box.hidden = false; btn.textContent = "▾"; loadDetail(id); }
});

/* ---------------- bajar al PC: opus tal cual o MP3 ---------------- */
function mp3Wanted() { return $("#mp3-toggle").checked; }
try { $("#mp3-toggle").checked = localStorage.getItem("musica-mp3") === "1"; } catch (_) {}
$("#mp3-toggle").addEventListener("change", () => {
  try { localStorage.setItem("musica-mp3", mp3Wanted() ? "1" : "0"); } catch (_) {}
  for (const id of expanded) loadDetail(id);
});

$("#refresh-jobs").addEventListener("click", loadJobs);
loadJobs();
setInterval(loadJobs, 3000);
