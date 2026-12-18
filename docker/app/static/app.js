// Small page scripts: no framework, no build step.
"use strict";

const $ = (id) => document.getElementById(id);

async function api(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail ? String(data.detail) : `HTTP ${res.status}`);
  return data;
}

function say(text, bad) {
  const m = $("msg");
  if (!m) return;
  m.textContent = text || "";
  m.classList.toggle("bad", !!bad);
}

function clock(s) {
  s = Math.max(0, Math.round(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const mm = String(m).padStart(h ? 2 : 1, "0"), ss = String(sec).padStart(2, "0");
  return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

// ---------------------------------------------------------------- Live page

const STATE_TEXT = {
  idle: "Idle",
  waiting: "Waiting for the first layer",
  recording: "● Recording",
  paused: "❚❚ Paused",
};

function renderStatus(d) {
  const r = d.recorder, s = r.session, mk = d.moonraker;
  const badge = $("badge");
  badge.textContent = STATE_TEXT[r.state] || r.state;
  badge.className = "badge " + r.state;

  const can = {
    start: r.state === "idle" || r.state === "waiting",
    pause: r.state === "recording",
    resume: r.state === "paused",
    stop: !!s,
  };
  for (const a of Object.keys(can)) $("btn-" + a).disabled = !can[a];

  $("f-title").textContent = s ? s.display_title : "—";
  $("f-title").title = s ? s.title : "";
  $("f-elapsed").textContent = s ? clock(s.elapsed_s) : "—";
  $("f-segments").textContent = s ? `${s.segments} / ${s.gaps}` : "—";
  const p = r.printer || {};
  $("f-printer").textContent = mk.connected
    ? `${p.state || "unknown"}${p.file ? " · " + p.file : ""}`
    : "not connected to Moonraker";
  $("f-startat").textContent =
    r.start_at === "job" ? "when the job starts" : "at the first extrusion";
  $("f-error").textContent = r.last_error || "none";
  const c = r.last_command;
  $("f-command").textContent = c
    ? `${c.action} from ${c.source === "klipper" ? "Klipper (CAMREC)" : "this page"} at ` +
      new Date(c.at * 1000).toLocaleTimeString() + (c.error ? ` — refused: ${c.error}` : "")
    : "—";

  const notes = [];
  if (s && s.paused_by === "manual") notes.push("Paused by hand: it stays paused until you resume.");
  if (r.auto_suppressed) notes.push("Stopped by hand: this print won't be recorded again.");
  if (r.finalising) notes.push(`Joining ${r.finalising} recording(s) into the library…`);
  $("f-note").textContent = notes.join(" ");
}

async function refresh() {
  try {
    renderStatus(await api("GET", "/api/status"));
  } catch (e) {
    $("badge").textContent = "Server unreachable";
    $("badge").className = "badge error";
  }
}

function initLive() {
  document.querySelectorAll(".controls [data-action]").forEach((b) =>
    b.addEventListener("click", async () => {
      const action = b.dataset.action;
      if (action === "stop" && !confirm("Stop this recording? If a print is running it won't record again until the next print.")) return;
      b.disabled = true;
      try {
        await api("POST", "/api/record/" + action);
        say("");
      } catch (e) {
        say(e.message, true);
      }
      refresh();
    })
  );
  refresh();
  setInterval(refresh, 2000);
}

// ---------------------------------------------------------------- Recording page

function initRecording() {
  const player = $("player");
  document.querySelectorAll("[data-speed]").forEach((b) =>
    b.addEventListener("click", () => {
      if (player) player.playbackRate = Number(b.dataset.speed);
      document.querySelectorAll("[data-speed]").forEach((x) => x.classList.toggle("on", x === b));
    })
  );

  const keep = $("keep");
  if (keep) keep.addEventListener("click", async () => {
    const want = keep.dataset.keep !== "1";
    try {
      await api("PUT", `/api/recordings/${keep.dataset.id}/keep`, { keep: want });
      keep.dataset.keep = want ? "1" : "0";
      keep.textContent = want ? "★ Kept" : "☆ Keep";
      say("");
    } catch (e) {
      say(e.message, true);
    }
  });

  const del = $("delete");
  if (del) del.addEventListener("click", async () => {
    if (!confirm(`Delete "${del.dataset.title}"? The video file is removed for good.`)) return;
    try {
      await api("DELETE", `/api/recordings/${del.dataset.id}`);
      location.href = "/library";
    } catch (e) {
      say(e.message, true);
    }
  });
}

// ---------------------------------------------------------------- Settings page

function initSettings() {
  $("retention").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const days = Number($("days").value || 0), gb = Number($("gb").value || 0);
    if ((days || gb) && !confirm("Recordings beyond these limits are deleted for good, now and after every print. Recordings marked ★ Keep are never removed. Save?")) return;
    try {
      const r = await api("PUT", "/api/settings/retention", { days, gb });
      say(r.removed.length ? `Saved. Removed ${r.removed.length} old recording(s).` : "Saved.");
    } catch (e) {
      say(e.message, true);
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  if ($("badge") && $("btn-start")) initLive();
  if ($("keep") || $("player")) initRecording();
  if ($("retention")) initSettings();
});
