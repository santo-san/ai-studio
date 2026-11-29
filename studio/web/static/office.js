/* Kantor virtual AI Studio: tampilan 2D top-down pixel art.
 * Semua grafis dibuat prosedural (placeholder orisinal), jadi tidak butuh aset eksternal.
 * Status karyawan berasal dari /api/state; update real time lewat SSE /api/events.
 */
(() => {
  const W = 960, H = 640, T = 32;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let state = null, scene = null;

  // Posisi meja: alur pipeline berbentuk ular (kiri->kanan, lalu kanan->kiri)
  const DESKS = {
    idea: [96, 176], script: [256, 176], review: [416, 176],
    voice: [416, 336], subtitle: [256, 336], visual: [96, 336],
    render: [96, 496], qc: [256, 496], publish: [416, 496],
    consultant_gemini: [736, 480], consultant_cli: [848, 480],
  };
  const MEETING = [780, 200], COFFEE = [580, 590], WHITEBOARD = [64, 40], STATSBOARD = [328, 40];

  // ------------------------------------------------------------------ tekstur prosedural
  function makeTextures(s) {
    const g = s.make.graphics({ x: 0, y: 0, add: false });
    const tex = (key, w, h, draw) => { g.clear(); draw(g); g.generateTexture(key, w, h); };
    tex("floor", T, T, (g) => { g.fillStyle(0x3b3f5c).fillRect(0, 0, T, T); g.fillStyle(0x363a55).fillRect(0, 0, T / 2, T / 2).fillRect(T / 2, T / 2, T / 2, T / 2); g.fillStyle(0x2f3350).fillRect(0, T - 1, T, 1); });
    tex("carpet", T, T, (g) => { g.fillStyle(0x5f3dc4).fillRect(0, 0, T, T); g.fillStyle(0x6741d9).fillRect(2, 2, T - 4, T - 4); });
    tex("wall", T, T, (g) => { g.fillStyle(0x23263f).fillRect(0, 0, T, T); g.fillStyle(0x2c3050).fillRect(0, 0, T, 6); });
    tex("desk", 72, 36, (g) => { g.fillStyle(0x6b4423).fillRect(0, 4, 72, 32); g.fillStyle(0x8b5a2b).fillRect(0, 0, 72, 28); g.fillStyle(0xa0693a).fillRect(2, 2, 68, 4); });
    tex("mon_off", 26, 20, (g) => { g.fillStyle(0x111111).fillRect(0, 0, 26, 18); g.fillStyle(0x222631).fillRect(2, 2, 22, 13); g.fillStyle(0x444).fillRect(10, 18, 6, 2); });
    tex("mon_on", 26, 20, (g) => { g.fillStyle(0x111111).fillRect(0, 0, 26, 18); g.fillStyle(0x74c0fc).fillRect(2, 2, 22, 13); g.fillStyle(0xe7f5ff).fillRect(4, 4, 12, 2).fillRect(4, 8, 16, 2).fillRect(4, 12, 9, 2); g.fillStyle(0x444).fillRect(10, 18, 6, 2); });
    tex("mon_err", 26, 20, (g) => { g.fillStyle(0x111111).fillRect(0, 0, 26, 18); g.fillStyle(0xff6b6b).fillRect(2, 2, 22, 13); g.fillStyle(0xffffff).fillRect(12, 4, 2, 6).fillRect(12, 12, 2, 2); g.fillStyle(0x444).fillRect(10, 18, 6, 2); });
    tex("chair", 22, 22, (g) => { g.fillStyle(0x343a40).fillRect(0, 0, 22, 22); g.fillStyle(0x495057).fillRect(3, 3, 16, 16); });
    tex("cup", 8, 9, (g) => { g.fillStyle(0xffffff).fillRect(0, 2, 6, 7); g.fillStyle(0x6b4423).fillRect(1, 2, 4, 2); g.fillStyle(0xffffff).fillRect(6, 4, 2, 3); });
    tex("paper", 12, 14, (g) => { g.fillStyle(0xf8f9fa).fillRect(0, 0, 12, 14); g.fillStyle(0xadb5bd).fillRect(2, 3, 8, 1).fillRect(2, 6, 8, 1).fillRect(2, 9, 6, 1); });
    tex("plant", 20, 28, (g) => { g.fillStyle(0x8b5a2b).fillRect(5, 18, 10, 10); g.fillStyle(0x2f9e44).fillCircle(10, 10, 9); g.fillStyle(0x40c057).fillCircle(7, 8, 5); });
    tex("coffee", 34, 40, (g) => { g.fillStyle(0x495057).fillRect(0, 0, 34, 40); g.fillStyle(0x212529).fillRect(6, 8, 22, 14); g.fillStyle(0xfa5252).fillRect(24, 3, 4, 3); g.fillStyle(0xadb5bd).fillRect(12, 26, 10, 10); });
    tex("table", 150, 84, (g) => { g.fillStyle(0x5c3b1e).fillRect(0, 6, 150, 78); g.fillStyle(0x7a4f2a).fillRect(0, 0, 150, 76); g.fillStyle(0x8f5e33).fillRect(4, 4, 142, 6); });
    tex("sofa", 120, 40, (g) => { g.fillStyle(0x364fc7).fillRect(0, 0, 120, 40); g.fillStyle(0x4263eb).fillRect(6, 10, 108, 26); });
    tex("board", 240, 64, (g) => { g.fillStyle(0xadb5bd).fillRect(0, 0, 240, 64); g.fillStyle(0xf8f9fa).fillRect(4, 4, 232, 56); });
    tex("darkboard", 240, 64, (g) => { g.fillStyle(0x6b4423).fillRect(0, 0, 240, 64); g.fillStyle(0x1b3a2b).fillRect(4, 4, 232, 56); });
    g.destroy();
  }

  function makeCharacter(s, key, color) {
    // karakter 16x24 dua frame (tangan/kaki bergantian), diskalakan 2x
    const g = s.make.graphics({ x: 0, y: 0, add: false });
    const c = Phaser.Display.Color.HexStringToColor(color).color;
    const hair = [0x2b2118, 0x4a2c17, 0x111111, 0x7a4a1e][key.length % 4];
    for (const f of [0, 1]) {
      g.clear();
      g.fillStyle(hair).fillRect(4, 0, 8, 3);
      g.fillStyle(0xf1c27d).fillRect(4, 3, 8, 6);
      g.fillStyle(0x222222).fillRect(6, 5, 1, 1).fillRect(9, 5, 1, 1);
      g.fillStyle(c).fillRect(3, 9, 10, 8);
      g.fillStyle(0xf1c27d).fillRect(f ? 1 : 2, f ? 9 : 11, 2, 4).fillRect(f ? 13 : 12, f ? 11 : 9, 2, 4);
      g.fillStyle(0x343a40).fillRect(4, 17, 3, f ? 7 : 6).fillRect(9, 17, 3, f ? 6 : 7);
      g.generateTexture(`${key}_${f}`, 16, 24);
    }
    g.destroy();
    if (!s.anims.exists(`${key}_anim`)) {
      s.anims.create({ key: `${key}_anim`, frames: [{ key: `${key}_0` }, { key: `${key}_1` }], frameRate: 6, repeat: -1 });
    }
  }

  // ------------------------------------------------------------------ scene
  class Office extends Phaser.Scene {
    constructor() { super("office"); this.people = {}; }
    preload() { makeTextures(this); }
    create() {
      scene = this;
      for (let y = 0; y < H; y += T) for (let x = 0; x < W; x += T) this.add.image(x + T / 2, y + T / 2, y < 2 * T ? "wall" : "floor");
      for (let y = 96; y < 336; y += T) for (let x = 640; x < 940; x += T) this.add.image(x + T / 2, y + T / 2, "carpet");
      this.add.rectangle(636, 96, 4, 240, 0x23263f).setOrigin(0);
      this.add.text(660, 102, "RUANG RAPAT", { fontFamily: "monospace", fontSize: "12px", color: "#e5dbff" });
      this.add.image(MEETING[0], MEETING[1], "table").setInteractive({ useHandCursor: true }).on("pointerdown", () => openMeeting());
      this.pendingText = this.add.text(MEETING[0], MEETING[1] + 6, "", { fontFamily: "monospace", fontSize: "11px", color: "#fff", align: "center", wordWrap: { width: 130 } }).setOrigin(0.5);
      this.pendingPapers = this.add.group();
      // papan tulis jadwal & papan statistik
      this.add.image(WHITEBOARD[0] + 120, WHITEBOARD[1], "board").setInteractive({ useHandCursor: true }).on("pointerdown", () => openSchedule());
      this.boardText = this.add.text(WHITEBOARD[0] + 10, WHITEBOARD[1] - 26, "", { fontFamily: "monospace", fontSize: "11px", color: "#212529", lineSpacing: 2 });
      this.add.image(STATSBOARD[0] + 120, STATSBOARD[1], "darkboard");
      this.statsText = this.add.text(STATSBOARD[0] + 10, STATSBOARD[1] - 26, "", { fontFamily: "monospace", fontSize: "11px", color: "#d3f9d8", lineSpacing: 2 });
      // dekorasi
      this.add.image(COFFEE[0], COFFEE[1], "coffee");
      this.add.text(COFFEE[0] - 22, COFFEE[1] + 22, "KOPI", { fontFamily: "monospace", fontSize: "10px", color: "#ced4da" });
      [[560, 120], [560, 420], [30, 600], [620, 380]].forEach(([x, y]) => this.add.image(x, y, "plant"));
      this.add.image(800, 618, "sofa");
      this.add.text(680, 404, "KONSULTAN", { fontFamily: "monospace", fontSize: "12px", color: "#ced4da" });
      this.events.emit("ready");
      refresh();
    }

    ensurePerson(e) {
      if (this.people[e.id]) return this.people[e.id];
      const [x, y] = DESKS[e.id] || [700, 560];
      const p = { id: e.id, home: [x, y + 6] };
      const desk = this.add.image(x, y + 20, "desk");
      p.monitor = this.add.image(x, y + 8, "mon_off").setInteractive({ useHandCursor: true });
      p.monitor.on("pointerdown", () => openPreview(e.id));
      this.add.image(x, y + 46, "chair").setDepth(1);
      makeCharacter(this, `char_${e.id}`, e.color);
      p.sprite = this.add.sprite(x, y + 44, `char_${e.id}_0`).setScale(2).setDepth(2).setInteractive({ useHandCursor: true });
      p.sprite.on("pointerdown", () => openEmployee(e.id));
      p.name = this.add.text(x, y + 74, e.name, { fontFamily: "monospace", fontSize: "11px", color: "#fff", backgroundColor: "#00000088", padding: { x: 3, y: 1 } }).setOrigin(0.5).setDepth(3);
      p.cup = this.add.image(x + 18, y + 40, "cup").setDepth(3).setVisible(false);
      p.icon = this.add.text(x, y - 18, "", { fontFamily: "monospace", fontSize: "20px", color: "#fff", stroke: "#000", strokeThickness: 4 }).setOrigin(0.5).setDepth(4);
      p.bar = this.add.rectangle(x - 24, y - 4, 0, 4, 0xffc93c).setOrigin(0, 0.5).setDepth(4);
      p.barBg = this.add.rectangle(x - 24, y - 4, 48, 4, 0x000000, 0.5).setOrigin(0, 0.5).setDepth(3);
      p.desk = desk;
      this.people[e.id] = p;
      return p;
    }

    apply(e) {
      const p = this.ensurePerson(e);
      if (p.walking) return;
      const st = e.status;
      p.state = st;
      this.tweens.killTweensOf([p.sprite, p.cup, p.icon]);
      p.sprite.setPosition(p.home[0], p.home[1] + 38).setAngle(0);
      p.sprite.anims.stop(); p.sprite.setTexture(`char_${e.id}_0`);
      p.cup.setVisible(false); p.icon.setText(""); p.icon.setY(p.home[1] - 24);
      const working = st === "working";
      p.monitor.setTexture(st === "error" ? "mon_err" : working ? "mon_on" : "mon_off");
      p.bar.width = working ? 48 * Math.min(100, e.progress || 0) / 100 : 0;
      p.barBg.setVisible(working);
      if (working) {
        p.sprite.anims.play(`char_${e.id}_anim`);
        this.tweens.add({ targets: p.monitor, alpha: { from: 1, to: 0.8 }, duration: 400, yoyo: true, repeat: -1 });
      } else {
        this.tweens.killTweensOf(p.monitor); p.monitor.setAlpha(1);
      }
      if (st === "idle") {
        p.cup.setVisible(true).setPosition(p.home[0] + 18, p.home[1] + 34);
        this.tweens.add({ targets: p.cup, y: p.home[1] + 26, duration: 900, yoyo: true, repeat: -1, repeatDelay: 2200, ease: "Sine.easeInOut" });
      } else if (st === "error") {
        p.icon.setText("!").setColor("#ff6b6b");
        this.tweens.add({ targets: p.icon, y: p.home[1] - 32, duration: 300, yoyo: true, repeat: -1 });
      } else if (st === "done") {
        p.icon.setText("✓").setColor("#51cf66");
      } else if (st === "waiting") {
        this.walk(p, [MEETING[0] - 60, MEETING[1] + 50], false);
      }
    }

    walk(p, to, comeBack = true, carry = false) {
      p.walking = true;
      p.sprite.anims.play(`char_${p.id}_anim`);
      const paper = carry ? this.add.image(p.sprite.x, p.sprite.y - 30, "paper").setDepth(5) : null;
      const start = [p.sprite.x, p.sprite.y];
      const dist = Phaser.Math.Distance.Between(start[0], start[1], to[0], to[1]);
      const dur = Math.max(500, dist * 6);
      this.tweens.add({
        targets: paper ? [p.sprite, paper] : p.sprite, x: to[0], y: (t) => (t === paper ? to[1] - 30 : to[1]), duration: dur,
        onComplete: () => {
          if (paper) this.tweens.add({ targets: paper, alpha: 0, duration: 300, onComplete: () => paper.destroy() });
          if (!comeBack) { p.walking = false; p.sprite.anims.stop(); return; }
          this.tweens.add({ targets: p.sprite, x: start[0], y: start[1], duration: dur, delay: 300,
            onComplete: () => { p.walking = false; const e = state?.employees?.[p.id]; if (e) this.apply(e); } });
        },
      });
    }

    handoff(stage) {
      const order = state?.stages || [];
      const i = order.indexOf(stage);
      if (i < 0 || i >= order.length - 1) return;
      const p = this.people[stage], next = this.people[order[i + 1]];
      if (!p || !next) return;
      this.walk(p, [next.home[0] - 30, next.home[1] + 40], true, true);
    }

    render(st) {
      for (const e of Object.values(st.employees)) this.apply(e);
      const s = st.stats;
      this.statsText.setText(`STATISTIK  Video ${s.videos_made} · Upload ${s.uploaded}\nBiaya hari ini $${s.cost_today.toFixed(3)}\nBiaya bulan    $${s.cost_month.toFixed(2)}`);
      const q = st.queue.filter((j) => ["queued", "running"].includes(j.status)).slice(0, 2).map((j) => `• ${j.id} ${j.status}`);
      this.boardText.setText(`JADWAL KONTEN (${st.schedule.timezone})\n${st.schedule.enabled ? st.schedule.times.join("  ·  ") : "jadwal nonaktif"}  maks ${st.schedule.max_per_day}/hari\n${q.join("\n") || "antrian kosong"}`);
      this.pendingPapers.clear(true, true);
      st.pending.slice(0, 6).forEach((_, i) => this.pendingPapers.add(this.add.image(MEETING[0] - 50 + i * 20, MEETING[1] - 18, "paper")));
      this.pendingText.setText(st.pending.length ? `${st.pending.length} menunggu\napproval` : "belum ada\napproval");
    }
  }

  // ------------------------------------------------------------------ data
  async function api(path, opts) {
    const r = await fetch(path, opts);
    if (!r.ok) throw new Error(`${r.status}`);
    return r.json();
  }
  let refreshTimer = null;
  async function refresh() {
    try {
      state = await api("/api/state");
      $("brand-name").textContent = `${state.brand.name} · AI Studio`;
      const s = state.stats;
      $("stats").innerHTML = [["videos_made", "video"], ["pending_approval", "menunggu"], ["uploaded", "terunggah"]]
        .map(([k, l]) => `<span class="stat"><b>${s[k]}</b>${l}</span>`).join("") + `<span class="stat"><b>$${s.cost_today.toFixed(3)}</b>hari ini</span>`;
      if (scene) scene.render(state);
      if (openId && !$("panel").hidden && panelKind === "employee") openEmployee(openId);
    } catch (e) { console.warn("state", e); }
  }
  const refreshSoon = () => { clearTimeout(refreshTimer); refreshTimer = setTimeout(refresh, 250); };

  function connect() {
    const es = new EventSource("/api/events");
    es.onopen = () => $("live").classList.remove("off");
    es.onerror = () => $("live").classList.add("off");
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data);
      if (ev.type === "job_done" && scene) scene.handoff(ev.stage);
      if (ev.type === "job_ready") toast("Video baru menunggu approval di ruang rapat");
      if (ev.type === "job_failed") toast(`Gagal di ${ev.stage}: ${ev.data.error || ""}`.slice(0, 140));
      refreshSoon();
    };
  }

  // ------------------------------------------------------------------ panel
  let openId = null, panelKind = null;
  function showPanel(html, kind, id) {
    panelKind = kind; openId = id;
    $("panel-body").innerHTML = html; $("panel").hidden = false;
  }
  $("panel-close").onclick = () => { $("panel").hidden = true; openId = null; };
  function toast(t) { const el = $("toast"); el.textContent = t; el.hidden = false; clearTimeout(el._t); el._t = setTimeout(() => (el.hidden = true), 4000); }

  function openEmployee(id) {
    const e = state?.employees?.[id]; if (!e) return;
    showPanel(`<h2>${esc(e.name)}</h2><div class="role">${esc(e.role)}</div>
      <span class="badge ${esc(e.status)}">${esc(e.status)}</span>
      <p>${esc(e.desc)}</p>
      <div class="kv"><span>Tugas</span><span>${esc(e.task || "-")}</span>
      <span>Job</span><span>${esc(e.job_id || "-")}</span>
      <span>Model AI</span><span>${esc(e.model || "-")}</span>
      <span>Biaya hari ini</span><span>$${(e.cost_today || 0).toFixed(4)}</span></div>
      <p><b>Log terakhir</b></p><pre>${esc((e.logs || []).join("\n") || "belum ada aktivitas")}</pre>
      ${e.job_id ? `<button class="ghost" onclick="window.__preview('${esc(id)}')">Lihat hasil di monitor</button>` : ""}`, "employee", id);
  }

  async function openPreview(id) {
    const e = state?.employees?.[id]; if (!e || !e.job_id) { toast("Belum ada hasil di monitor ini"); return; }
    const d = await api(`/api/jobs/${encodeURIComponent(e.job_id)}`).catch(() => null);
    if (!d) { toast("Hasil belum tersedia"); return; }
    const m = (p) => `/media/${encodeURIComponent(d.id)}/${p}`;
    let body = "";
    if (["idea", "script", "review", "subtitle"].includes(id) && d.script) {
      body += `<p><b>${esc(d.script.title)}</b> · format ${esc(d.script.format)}</p><pre>${esc(d.script.scenes.join("\n\n"))}</pre><p>${esc(d.script.hashtags.join(" "))}</p>`;
      if (d.review) body += `<p>Review: ${d.review.passed ? "lolos" : "belum lolos"} · skor ${d.review.rounds.join(" → ")}</p>`;
    }
    if (id === "voice" && d.files.includes("audio/narration.wav")) body += `<audio controls src="${m("audio/narration.wav")}"></audio>`;
    if (["visual", "render", "qc", "publish"].includes(id) && d.files.includes("render/final.mp4")) body += `<video controls playsinline src="${m("render/final.mp4")}"></video>`;
    if (["publish", "render"].includes(id) && d.files.includes("render/cover.jpg")) body += `<img alt="cover" src="${m("render/cover.jpg")}">`;
    if (d.qc) body += `<pre>${esc(d.qc.checks.map((c) => `${c.passed ? "✓" : "✗"} ${c.name}: ${c.detail}`).join("\n"))}</pre>`;
    if (id === "publish" && d.publications?.length) body += `<div class="card">${d.publications.map((p) => `<p>${esc(p.platform)}: <a href="${/^https:\/\//.test(p.url || "") ? esc(p.url) : "#"}" target="_blank" rel="noopener">${esc(p.url || "-")}</a> · views ${p.views ?? "-"}</p>`).join("")}</div>`;
    showPanel(`<h2>Monitor ${esc(e.name)}</h2><div class="role">${esc(d.id)} · biaya $${d.cost}</div>${body || "<p>Belum ada hasil untuk ditampilkan.</p>"}`, "preview", id);
  }
  window.__preview = openPreview;

  function openMeeting() {
    const items = (state?.pending || []).map((j) => `<div class="card"><b>${esc(j.id)}</b>
      <video controls playsinline preload="none" poster="/media/${esc(j.id)}/render/cover.jpg" src="/media/${esc(j.id)}/render/final.mp4"></video>
      <div class="actions"><button onclick="window.__decide('${esc(j.id)}','approve')">Approve</button>
      <button class="danger" onclick="window.__decide('${esc(j.id)}','reject')">Reject</button></div></div>`).join("");
    showPanel(`<h2>Ruang Rapat</h2><div class="role">Approval video sebelum dipublikasikan</div>${items || "<p>Tidak ada video yang menunggu approval.</p>"}`, "meeting", "meeting");
  }
  window.__decide = async (id, action) => {
    await api(`/api/jobs/${encodeURIComponent(id)}/${action}`, { method: "POST" }).catch(() => toast("Gagal menyimpan keputusan"));
    toast(action === "approve" ? "Disetujui" : "Ditolak"); await refresh(); openMeeting();
  };

  function openSchedule() {
    const rows = (state?.queue || []).map((j) => `<div class="kv"><span>${esc(j.id)}</span><span>${esc(j.status)} · ${esc(j.current_stage || "-")}${j.error && j.status === "failed" ? `<br><small>${esc(j.error.slice(0, 160))}</small>` : ""}</span></div>`).join("");
    showPanel(`<h2>Papan Jadwal</h2><div class="role">${esc(state.schedule.times.join(", "))} (${esc(state.schedule.timezone)})</div>${rows || "<p>Antrian kosong.</p>"}`, "schedule", "schedule");
  }

  $("run-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const topic = $("topic").value.trim();
    const r = await api("/api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ topic: topic || null }) }).catch(() => null);
    toast(r ? `Masuk antrian: ${r.job_id}` : "Gagal menambah job"); $("topic").value = ""; refresh();
  };

  new Phaser.Game({
    type: Phaser.AUTO, parent: "game", width: W, height: H, pixelArt: true, backgroundColor: "#14182b",
    scale: { mode: Phaser.Scale.FIT, autoCenter: window.innerWidth < 720 ? Phaser.Scale.CENTER_HORIZONTALLY : Phaser.Scale.CENTER_BOTH }, scene: [Office],
  });
  connect();
  setInterval(refresh, 15000);
})();
