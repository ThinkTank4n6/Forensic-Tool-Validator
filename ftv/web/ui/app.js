"use strict";
// Forensic Tool Validator's page. One file, no framework, the same ribbon
// as Forensic Media Extractor: tabs of groups of glyph-and-label items, each
// calling something that already exists here.

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g,
  c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

let S = null;                   // what /api/state last said
const ui = {
  ribbonTab: "reference sets",
  view: "references",
  refSel: "",                   // the selected reference set's path
  refDetail: null,
  refEdits: {states: {}},
  toolSel: "",
  toolDraft: null,
  runJob: "",
  lastRun: null,
  chain: null,
};

async function api(path, body) {
  const opts = {headers: {"X-FTV-Token": TOKEN}};
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(path, opts);
  let data = {};
  try { data = await resp.json(); } catch (e) { /* not JSON */ }
  if (!resp.ok) throw new Error(data.error || `${resp.status} ${resp.statusText}`);
  return data;
}

function toast(text, bad = false) {
  $("toast-text").textContent = text;
  $("toast").classList.toggle("bad", bad);
  $("toast").style.display = "flex";
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").style.display = "none"; }, bad ? 15000 : 7000);
}

function fmtSize(n) {
  if (n == null) return "";
  const u = ["bytes", "KiB", "MiB", "GiB", "TiB"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return i ? `${n.toFixed(1)} ${u[i]}` : `${n.toLocaleString()} bytes`;
}

function outcomePill(o) {
  const cls = {"criteria met": "ok", "criteria not met": "bad", "not run": "warn"}[o] || "muted";
  return `<span class="pill ${cls}">${esc(o || "")}</span>`;
}

// ---- modals ---------------------------------------------------------------
function openModal(id) { $(id).classList.add("open"); }
function closeModal(id) { $(id).classList.remove("open"); }
document.addEventListener("click", ev => {
  const c = ev.target.closest("[data-close]");
  if (c) closeModal(c.dataset.close);
  const b = ev.target.closest("[data-browse]");
  if (b) openBrowse(b.dataset.browse, !!b.dataset.dirs);
});
document.addEventListener("keydown", ev => {
  if (ev.key === "Escape")
    document.querySelectorAll(".modal-overlay.open").forEach(m => m.classList.remove("open"));
});
$("toast-close").onclick = () => { $("toast").style.display = "none"; };

// ---- state ----------------------------------------------------------------
async function refresh() {
  S = await api("/api/state");
  const key = S.key;
  $("key-badge").textContent = key ? "signing key ✓" : "no signing key";
  $("key-badge").title = key ? `Ed25519 ${key.fingerprint}` : "Records will not be signed until a key is made (File › Signing key)";
  $("key-badge").style.color = key ? "" : "var(--warn)";
  if (ui.refSel && !S.references.some(r => r.path === ui.refSel)) { ui.refSel = ""; ui.refDetail = null; }
  if (ui.toolSel && !S.tools.some(t => t.id === ui.toolSel)) { ui.toolSel = ""; ui.toolDraft = null; }
  renderAll();
}

function renderAll() {
  renderRibbon();
  renderRefs();
  renderTools();
  renderValidateForm();
  renderLog();
}

function showView(name) {
  ui.view = name;
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + name));
}

// ---- the ribbon -------------------------------------------------------------
// Five tabs, in the order the work happens. Each tab but File opens its page.
const TAB_VIEW = {"reference sets": "references", "tools": "tools",
                  "validate": "validate", "records": "records"};

function selectedRef() { return S && S.references.find(r => r.path === ui.refSel); }
function selectedTool() { return S && S.tools.find(t => t.id === ui.toolSel); }

function ribbonDefinition() {
  const ref = selectedRef();
  const haveRef = !!ref && !ref.missing;
  const seeded = haveRef && ref.how_built === "seeded drive";
  const tool = selectedTool();
  const running = !!ui.runJob;
  const last = ui.lastRun;
  return {
    "file": [
      {name: "Program", items: [
        {label: "Settings", glyph: "⚙", tip: "Examiner and agency, written into every record.", go: openSettings},
        {label: "Signing key", glyph: "⚿", tip: "The key every record is signed with, and its fingerprint to publish.", go: openKey},
        {label: "About", glyph: "ⓘ", tip: "Version, license and where this machine keeps its data.", go: () => { $("about-data").textContent = S.data_dir; openModal("about-modal"); }},
      ]},
      {name: "Data", items: [
        {label: "Data folder", glyph: "▤", tip: "Opens the folder holding the reference sets, runs, keys and log.", go: () => openPath(S.data_dir)},
      ]},
      {name: "Help", items: [
        {label: "Manual", glyph: "?", tip: "How to use this program, step by step: reference sets, tools, runs, reports and records.", go: () => openDoc("manual")},
        {label: "Method and limits", glyph: "⚖", tip: "What a run asserts, how results are judged, and what a record does not show.", go: () => openDoc("method")},
      ]},
    ],
    "reference sets": [
      {name: "Make", items: [
        {label: "Build a test image", glyph: "✛", tip: "Writes a FAT32 or NTFS image this program accounts for byte by byte: allocated, fragmented, deleted and carve-only files.", go: () => openModal("build-modal")},
        {label: "From a seeded drive", glyph: "⛁", tip: "Records a folder of files before you copy them onto a test drive of any file system, then takes the drive's image.", go: () => openModal("seed-modal")},
        {label: "Open a set", glyph: "⇤", tip: "Adds a reference set from another folder or another lab to this list.", go: () => openBrowse("__openref", false, "Choose a reference.json")},
      ]},
      {name: "NIST", items: [
        {label: "NIST test data", glyph: "⤓", tip: "Downloads NIST's CFReDS test images, checks them against the hashes NIST publishes where it publishes any, and writes a signed manifest.", go: openNist},
      ]},
      {name: "Selected set", items: [
        {label: "Attach image", glyph: "⇥", tip: "Hashes the seeded drive's image and records it in the set.", go: () => openModal("attach-modal"), needs: seeded},
        {label: "Check the image", glyph: "⚲", tip: "Hashes the image again and compares it with the hash the set records.", go: verifyRefImage, needs: haveRef && ref.has_source},
        {label: "Show its folder", glyph: "▤", tip: "Opens the set's folder.", go: () => openPath(ref.folder), needs: haveRef},
        {label: "Remove from list", glyph: "✕", tip: "Takes the set off this list. Nothing is deleted from disk.", go: forgetRef, needs: !!ref},
      ]},
    ],
    "tools": [
      {name: "Add", items: [
        {label: "FME", glyph: "▣", tip: "Forensic Media Extractor's release: point it at ForensicMediaExtractor.exe.", go: () => newTool("fme")},
        {label: "FME from source", glyph: "⌥", tip: "Forensic Media Extractor run with Python from a clone of its repository.", go: () => newTool("fme-source")},
        {label: "Command-line tool", glyph: "⌘", tip: "Any program that takes the image and an output folder on its command line.", go: () => newTool("command")},
        {label: "Run by hand", glyph: "✎", tip: "A tool with no command line: you run it and export what it recovered to a folder.", go: () => newTool("manual")},
      ]},
      {name: "Selected tool", items: [
        {label: "Ask its version", glyph: "ⓥ", tip: "Runs the version command and shows what the tool says.", go: testTool, needs: !!tool && tool.kind === "command"},
        {label: "Remove", glyph: "✕", tip: "Deletes this tool profile. Records already made keep a copy of it.", go: deleteTool, needs: !!tool},
      ]},
    ],
    "validate": [
      {name: "Run", items: [
        {label: "Run validation", glyph: "▶", tip: "Hashes the image, runs the tool, hashes what it wrote, compares, signs and logs.", go: startRun, needs: !running},
        {label: "Cancel", glyph: "■", tip: "Stops the tool and the run. A canceled run is not logged.", go: cancelRun, needs: running},
      ]},
      {name: "Last result", items: [
        {label: "Open report", glyph: "▦", tip: "The printable report for the run just made.", go: () => openReport(last.log_seq), needs: !!last},
        {label: "Show its folder", glyph: "▤", tip: "The run's folder: record, report, the tool's log and its output.", go: () => openPath(last.folder), needs: !!last},
      ]},
    ],
    "records": [
      {name: "Log", items: [
        {label: "Refresh", glyph: "↻", tip: "Reads the log again.", go: refresh},
        {label: "Check the log", glyph: "⛓", tip: "Walks the chain of hashes, and checks each record on disk against the hash the log took of it.", go: checkChain},
      ]},
      {name: "Check", items: [
        {label: "Verify a record", glyph: "✔", tip: "Checks a record.json or report.html, from this machine or another, against its signature.", go: () => openModal("verify-modal")},
      ]},
      {name: "Key", items: [
        {label: "Export public key", glyph: "⤓", tip: "The public half of this machine's key, to give to whoever needs to check its records.", go: () => { window.location = `/keys/public.pem?t=${encodeURIComponent(TOKEN)}`; }, needs: !!(S && S.key)},
      ]},
    ],
  };
}

function renderRibbon() {
  const definition = ribbonDefinition();
  const tabs = $("ribbon-tabs");
  tabs.innerHTML = Object.keys(definition).map(name =>
    `<div class="ribbon-tab${name === ui.ribbonTab ? " active" : ""}" role="tab" tabindex="0" ` +
    `data-ribbon="${esc(name)}">${esc(name)}</div>`).join("");
  tabs.querySelectorAll("[data-ribbon]").forEach(tab => {
    const go = () => {
      ui.ribbonTab = tab.dataset.ribbon;
      if (TAB_VIEW[ui.ribbonTab]) showView(TAB_VIEW[ui.ribbonTab]);
      renderRibbon();
    };
    tab.addEventListener("click", go);
    tab.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
  const groups = definition[ui.ribbonTab] || [];
  $("ribbon-groups").innerHTML = groups.map((group, gi) =>
    `<div class="ribbon-group"><div class="ribbon-items">` +
    group.items.map((item, i) => {
      const off = item.needs === false;
      return `<div class="ribbon-item${off ? " disabled" : ""}" role="button" tabindex="${off ? -1 : 0}" ` +
        `data-go="${gi}:${i}" title="${esc(item.tip || item.label)}">` +
        `<span class="ribbon-glyph">${item.glyph}</span><span>${esc(item.label)}</span></div>`;
    }).join("") +
    `</div><div class="ribbon-group-name">${esc(group.name)}</div></div>`).join("");
  $("ribbon-groups").querySelectorAll("[data-go]").forEach(el => {
    const [gi, i] = el.dataset.go.split(":").map(Number);
    const item = groups[gi].items[i];
    if (item.needs === false) return;
    const go = async () => {
      try { await item.go(); } catch (e) { toast(e.message, true); }
    };
    el.addEventListener("click", go);
    el.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });
}

// ---- jobs -------------------------------------------------------------------
async function watch(job, onProgress) {
  $("job-badge").style.display = "";
  try {
    while (true) {
      const j = (await api(`/api/jobs/${job.id}`)).job;
      $("job-badge").textContent = `${j.title}: ${j.stage}`;
      if (onProgress) onProgress(j);
      if (j.state !== "running") return j;
      await new Promise(r => setTimeout(r, 400));
    }
  } finally {
    $("job-badge").style.display = "none";
  }
}

async function openPath(path) {
  await api("/api/open", {path});
}

function openDoc(name) {
  window.open(`/docs/${name}?t=${encodeURIComponent(TOKEN)}`, "_blank", "noopener");
}

function openReport(seq) {
  window.open(`/runs/${seq}/report?t=${encodeURIComponent(TOKEN)}`, "_blank", "noopener");
}

// ---- reference sets ----------------------------------------------------------
function renderRefs() {
  const list = $("ref-list");
  if (!S.references.length) {
    list.innerHTML = `<p class="empty">No reference sets yet. Build one from the ribbon.</p>`;
    return;
  }
  list.innerHTML = S.references.map(r => {
    if (r.missing) {
      return `<div class="case missing${r.path === ui.refSel ? " sel" : ""}" data-ref="${esc(r.path)}">
        <div class="who"><div class="num">${esc(r.name)}</div><div class="sub">${esc(r.reason)}</div></div></div>`;
    }
    const states = Object.entries(r.by_state || {}).map(([k, v]) => `${v} ${k}`).join(" · ");
    return `<div class="case${r.path === ui.refSel ? " sel" : ""}" data-ref="${esc(r.path)}" tabindex="0">
      <div class="who"><div class="num">${esc(r.name)}</div>
        <div class="sub">${esc(r.filesystem || "file system not stated")} · ${esc(states)}</div></div>
      <div class="stat"><strong>${r.expected}</strong>files</div>
      ${r.has_source ? "" : `<span class="pill warn">no image yet</span>`}</div>`;
  }).join("");
  list.querySelectorAll("[data-ref]").forEach(el =>
    el.addEventListener("click", () => selectRef(el.dataset.ref)));
}

async function selectRef(path) {
  ui.refSel = path;
  ui.refEdits = {states: {}};
  renderRefs();
  renderRibbon();
  const r = selectedRef();
  if (!r || r.missing) {
    $("ref-detail").innerHTML = `<p class="empty">${esc(r ? r.reason : "")}</p>`;
    ui.refDetail = null;
    return;
  }
  ui.refDetail = (await api(`/api/references/detail?path=${encodeURIComponent(path)}`)).reference;
  renderRefDetail();
}

function renderRefDetail() {
  const d = ui.refDetail;
  if (!d) return;
  const s = d.summary;
  const built = d.how_built !== "seeded drive";
  const groups = Object.keys(S.states).filter(k => (s.by_state || {})[k] || k in (d.acceptance || {}));
  const acc = d.acceptance || {};
  const rows = d.expected.map(e => {
    const state = built ? esc(e.state) :
      `<select data-state="${esc(e.sha256)}">` + Object.keys(S.states).map(k =>
        `<option value="${k}"${(ui.refEdits.states[e.sha256] || e.state) === k ? " selected" : ""}>${k}</option>`).join("") + `</select>`;
    return `<tr><td>${esc(e.path)}${e.notes ? ` <span class="hint">(${esc(e.notes)})</span>` : ""}</td>
      <td class="plain">${esc(e.format)}</td><td class="plain">${state}</td>
      <td class="plain" style="white-space:nowrap;">${fmtSize(e.size)}</td>
      <td title="${esc(e.sha256)}">${esc(e.sha256.slice(0, 16))}…</td></tr>`;
  }).join("");
  $("ref-detail").innerHTML = `
    <div class="row" style="align-items:center;"><h2 style="margin:0;flex:1;">${esc(d.name)}</h2>
      ${s.has_source ? `<span class="pill ok">image recorded</span>` : `<span class="pill warn">no image yet — Attach image</span>`}</div>
    <div class="kv">
      <span class="k">How it was made</span><span class="v plain">${{"built": "Built by this program", "NIST layout": "From NIST's image and layout"}[d.how_built] || "Seeded drive"}${d.created_by ? `, by ${esc(d.created_by)}` : ""}, ${esc(d.created)}</span>
      <span class="k">File system</span><span class="v plain">${esc(d.filesystem || "not stated")}</span>
      <span class="k">Image</span><span class="v">${esc(s.source_path || "—")}</span>
      <span class="k">Image size</span><span class="v plain">${s.source_size ? fmtSize(s.source_size) : "—"}</span>
      <span class="k">Image SHA-256</span><span class="v">${esc(s.source_sha256 || "—")}</span>
      <span class="k">Reference set ID</span><span class="v" title="A hash of the image's hash and every expected file's hash and state">${esc(d.reference_id)}</span>
    </div>
    <div class="field"><label for="rd-name">Name</label><input type="text" id="rd-name" value="${esc(d.name)}"></div>
    <div class="field"><label for="rd-desc">Description</label><textarea id="rd-desc" rows="3" class="plain" style="font-family:inherit;">${esc(d.description || "")}</textarea></div>
    ${built ? "" : `<div class="field"><label for="rd-fs">File system</label><input type="text" id="rd-fs" value="${esc(d.filesystem || "")}"></div>`}
    <div class="section">Acceptance criteria</div>
    <p class="helpline">The share of each group that must come back byte for byte for a run to meet the
      criteria. Leave a box empty to report a group without requiring it. Set these before the run; the record keeps what they were.</p>
    <table class="accept"><thead><tr><th>Group</th><th>Files</th><th>Required %</th></tr></thead><tbody>
      ${groups.map(g => `<tr><td class="plain">${esc(S.states[g])}</td><td>${(s.by_state || {})[g] || 0}</td>
        <td><input type="number" min="0" max="100" step="1" data-acc="${g}" value="${acc[g] ?? ""}"></td></tr>`).join("")}
    </tbody></table>
    ${(d.seed_notes || []).concat(d.layout_notes || [], (d.left_out || []).map(x => `Left out: ${x.path}: ${x.why}.`)).map(n => `<p class="hint" style="color:var(--warn);">${esc(n)}</p>`).join("")}
    <div class="row" style="margin:10px 0 14px;"><button id="rd-save">Save changes</button>
      <span class="hint" style="align-self:center;">${built ? "The files on this image are where they were put, so their states are fixed." : "Mark each file as you left it on the drive before imaging."}</span></div>
    <div class="section">Expected files (${d.expected.length})</div>
    <div class="table-wrap" style="max-height:460px;"><table>
      <thead><tr><th>Path on the image</th><th>Format</th><th>State</th><th>Size</th><th>SHA-256</th></tr></thead>
      <tbody id="rd-files">${rows}</tbody></table></div>`;
  $("ref-detail").querySelectorAll("[data-state]").forEach(sel =>
    sel.addEventListener("change", () => { ui.refEdits.states[sel.dataset.state] = sel.value; }));
  $("rd-save").onclick = saveRef;
}

async function saveRef() {
  const body = {path: ui.refSel, name: $("rd-name").value, description: $("rd-desc").value,
                acceptance: {}};
  if ($("rd-fs")) body.filesystem = $("rd-fs").value;
  $("ref-detail").querySelectorAll("[data-acc]").forEach(i => { body.acceptance[i.dataset.acc] = i.value; });
  if (Object.keys(ui.refEdits.states).length) body.states = ui.refEdits.states;
  try {
    await api("/api/references/update", body);
    toast("Saved. The reference set ID changes when its files' states change.");
    await refresh();
    await selectRef(ui.refSel);
  } catch (e) { toast(e.message, true); }
}

async function verifyRefImage() {
  const r = selectedRef();
  const {job} = await api("/api/references/verify", {path: r.path});
  const done = await watch(job);
  if (done.state !== "done") return toast(done.error, true);
  const res = done.result;
  if (res.ok) toast("The image is the one the set records: its SHA-256 matches.");
  else toast(`Not the image the set records: ${res.reason}`, true);
}

async function forgetRef() {
  await api("/api/references/forget", {path: ui.refSel});
  ui.refSel = ""; ui.refDetail = null;
  $("ref-detail").innerHTML = `<p class="empty">Taken off the list. Its folder is still on disk.</p>`;
  await refresh();
}

$("build-go").onclick = async () => {
  $("build-err").textContent = "";
  try {
    const {job} = await api("/api/references/build", {
      name: $("build-name").value, folder: $("build-folder").value, filesystem: $("build-fs").value,
      size_mb: Number($("build-size").value), partitioned: $("build-part").checked,
      media_dir: $("build-media").value});
    closeModal("build-modal");
    const done = await watch(job);
    if (done.state !== "done") return toast(done.error, true);
    toast(`Built: ${done.result.expected} files recorded.`);
    await refresh();
    await selectRef(done.result.path);
  } catch (e) { $("build-err").textContent = e.message; }
};

$("seed-go").onclick = async () => {
  $("seed-err").textContent = "";
  try {
    const {job} = await api("/api/references/seed", {
      seed: $("seed-dir").value, name: $("seed-name").value, folder: $("seed-folder").value});
    closeModal("seed-modal");
    const done = await watch(job);
    if (done.state !== "done") return toast(done.error, true);
    toast(`${done.result.expected} files hashed and kept. Copy them onto the drive, delete the ones to test as deleted, mark them here, then image the drive and attach it.`);
    await refresh();
    await selectRef(done.result.path);
  } catch (e) { $("seed-err").textContent = e.message; }
};

$("attach-go").onclick = async () => {
  $("attach-err").textContent = "";
  try {
    const {job} = await api("/api/references/attach", {
      path: ui.refSel, image: $("attach-image").value, filesystem: $("attach-fs").value});
    closeModal("attach-modal");
    const done = await watch(job);
    if (done.state !== "done") return toast(done.error, true);
    toast("Image hashed and attached.");
    await refresh();
    await selectRef(ui.refSel);
  } catch (e) { $("attach-err").textContent = e.message; }
};

// ---- NIST test data -----------------------------------------------------------
let nistBusy = false;

async function openNist() {
  openModal("nist-modal");
  $("nist-pass-row").style.display = S.key && S.key.protected ? "" : "none";
  await renderNist();
}

async function renderNist() {
  const {datasets} = await api("/api/nist/state");
  $("nist-list").innerHTML = datasets.map(d => {
    const s = d.summary;
    const here = s ? `${s.files - s["not-fetched"]} of ${s.files} files here · ${s.verified} verified · ` +
      `${s.unpublished} with no published hash` + (s.problems ? ` · <b style="color:var(--err)">${s.problems} problem(s)</b>` : "") +
      ` · manifest ${d.signed ? "signed" : "not signed"}` : "Not downloaded";
    return `<div class="outcomebox" data-nist="${esc(d.id)}">
      <div class="row" style="align-items:center;"><h3 style="flex:1;color:var(--text);">${esc(d.title)}</h3>
        <span class="pill ${d.publishes_hashes ? "ok" : "warn"}">${d.publishes_hashes ? "NIST publishes hashes" : "no hashes published by NIST"}</span></div>
      <div class="hint" style="margin:2px 0 6px;">${esc(d.about)}</div>
      <div class="hint">${here}</div>
      ${d.supplied ? `<div class="path-row" style="margin-top:8px;"><input type="text" id="nist-local" placeholder="Folder holding ${esc(d.supplied)}" aria-label="Folder holding ${esc(d.supplied)}">
        <button class="secondary" data-browse="nist-local" data-dirs="1">Browse…</button></div>` : ""}
      <div class="row" style="margin-top:8px;align-items:center;">
        <input type="text" data-only placeholder="all files, or a pattern such as dfr-0[1-5]-fat*  L0_*" style="flex:1;" aria-label="Which files of ${esc(d.title)}">
        <button class="small" data-fetch>${d.supplied ? "Take the zip" : "Download"}</button>
        <button class="secondary small" data-refs title="Makes a reference set for each unpacked image that matches, from NIST's layout" ${s ? "" : "disabled"}>Make reference sets</button>
        <button class="secondary small" data-check ${s ? "" : "disabled"}>Check</button>
        <button class="secondary small" data-folder="${esc(d.folder)}" ${s ? "" : "disabled"}>Folder</button>
      </div></div>`;
  }).join("");
  $("nist-list").querySelectorAll("[data-nist]").forEach(box => {
    const id = box.dataset.nist;
    box.querySelector("[data-fetch]").onclick = () => nistRun("/api/nist/fetch",
      {dataset: id, only: box.querySelector("#nist-local") ? "" : box.querySelector("[data-only]").value,
        local: (box.querySelector("#nist-local") || {}).value || "", passphrase: $("nist-pass").value});
    box.querySelector("[data-refs]").onclick = () => nistRun("/api/nist/reference",
      {dataset: id, only: box.querySelector("[data-only]").value});
    box.querySelector("[data-check]").onclick = () => nistRun("/api/nist/verify", {dataset: id});
    box.querySelector("[data-folder]").onclick = e => openPath(e.target.dataset.folder).catch(x => toast(x.message, true));
  });
}

async function nistRun(path, body) {
  if (nistBusy) return;
  nistBusy = true;
  $("nist-err").textContent = ""; $("nist-result").innerHTML = "";
  try {
    const {job} = await api(path, body);
    const done = await watch(job, j => {
      $("nist-bar").style.width = `${Math.round(j.fraction * 100)}%`;
      $("nist-status").textContent = j.stage;
    });
    $("nist-status").textContent = "";
    if (done.state !== "done") { $("nist-err").textContent = done.state === "cancelled" ? "Canceled." : done.error; return; }
    const r = done.result;
    if (r.made) {
      $("nist-result").innerHTML = `<div class="outcomebox ${r.made.length ? "ok" : "bad"}"><h3>${r.made.length} reference set(s) made</h3>` +
        r.made.map(m => `<div>${esc(m.name)}: ${m.expected} expected, ${m.left_out} left out, ${m.notes.length} place(s) where NIST's layout and image disagree</div>`).join("") +
        r.skipped.map(x => `<div class="hint">Not made: ${esc(x.image)}: ${esc(x.why)}</div>`).join("") + "</div>";
      await refresh();
      return;
    }
    const s = r.summary || {};
    const lines = (r.problems || []).map(p => `<div>${esc(typeof p === "string" ? p : `${p.name}: ${p.why}`)}</div>`).join("");
    $("nist-result").innerHTML = `<div class="outcomebox ${r.ok ? "ok" : "bad"}">
      <h3>${r.ok ? (path.endsWith("verify") ? "Nothing has changed" : "Downloaded and checked") : "Problems found"}</h3>
      <div class="hint">${s.verified || 0} verified against NIST's published hashes · ${s.unpublished || 0} with no published hash, recorded as first downloaded${r.checked !== undefined ? ` · ${r.checked} hashed again` : ""}</div>
      ${lines}<div class="mono" style="margin-top:6px;">${esc(r.manifest || r.folder)}</div></div>`;
    await renderNist();
  } catch (e) { $("nist-err").textContent = e.message; }
  finally { nistBusy = false; }
}

// ---- tools ------------------------------------------------------------------
function renderTools() {
  const list = $("tool-list");
  if (!S.tools.length) {
    list.innerHTML = `<p class="empty">No tools yet. Add FME from the ribbon.</p>`;
  } else {
    list.innerHTML = S.tools.map(t => `<div class="case${t.id === ui.toolSel ? " sel" : ""}" data-tool="${esc(t.id)}" tabindex="0">
      <div class="who"><div class="num">${esc(t.name)}</div>
      <div class="sub">${t.kind === "manual" ? "run by hand" : esc(t.program)}</div></div></div>`).join("");
    list.querySelectorAll("[data-tool]").forEach(el => el.addEventListener("click", () => {
      ui.toolSel = el.dataset.tool;
      ui.toolDraft = {...selectedTool()};
      renderTools(); renderRibbon(); renderToolEditor();
    }));
  }
}

function newTool(preset) {
  ui.toolSel = "";
  ui.toolDraft = {...S.presets[preset]};
  if (!ui.toolDraft.name) ui.toolDraft.name = "";
  ui.ribbonTab = "tools";
  showView("tools");
  renderTools(); renderRibbon(); renderToolEditor();
  $("te-name").focus();
}

function renderToolEditor() {
  const t = ui.toolDraft;
  if (!t) { $("tool-editor").innerHTML = `<p class="empty">Add a tool from the ribbon, or choose one to edit.</p>`; return; }
  const cmd = t.kind === "command";
  $("tool-editor").innerHTML = `
    <h2>${t.id ? "Edit tool" : "New tool"} <span class="pill muted">${cmd ? "command line" : "run by hand"}</span></h2>
    ${t.notes ? `<p class="helpline">${esc(t.notes)}</p>` : ""}
    <div class="field"><label for="te-name">Name</label><input type="text" id="te-name" value="${esc(t.name)}" placeholder="e.g. Cellebrite Physical Analyzer"></div>
    ${cmd ? `
    <div class="field"><label for="te-program">Program</label>
      <div class="path-row"><input type="text" id="te-program" value="${esc(t.program)}">
      <button class="secondary" data-browse="te-program">Browse…</button></div></div>
    <div class="field"><label for="te-args">Arguments <span class="hint">{image} and {out} are replaced by the image and an empty output folder</span></label>
      <input type="text" id="te-args" value="${esc(t.args)}"></div>
    <div class="field"><label for="te-vargs">Version arguments <span class="hint">what makes it print its version</span></label>
      <input type="text" id="te-vargs" value="${esc(t.version_args)}"></div>
    <div class="row">
      <div class="field" style="flex:1;"><label for="te-workdir">Working folder <span class="hint">optional</span></label>
        <div class="path-row"><input type="text" id="te-workdir" value="${esc(t.workdir)}">
        <button class="secondary" data-browse="te-workdir" data-dirs="1">Browse…</button></div></div>
      <div class="field" style="width:130px;"><label for="te-timeout">Time limit (min)</label>
        <input type="number" id="te-timeout" min="0" value="${t.timeout_minutes || 0}"></div>
    </div>` : ""}
    <div class="field"><label for="te-ignore">Set aside from the additional files <span class="hint">one pattern a line: the tool's own reports, previews and logs. A file here that matches an expected file still counts.</span></label>
      <textarea id="te-ignore" rows="4" class="plain">${esc((t.ignore || []).join("\n"))}</textarea></div>
    <div class="row"><button id="te-save">Save</button>
      ${cmd ? `<button class="secondary" id="te-test">Ask its version</button>` : ""}</div>
    <div class="err" id="te-err"></div>
    <pre id="te-out" class="loadbox mono" style="display:none;white-space:pre-wrap;"></pre>`;
  $("te-save").onclick = saveTool;
  if (cmd) $("te-test").onclick = testTool;
}

function toolFromForm() {
  const t = {...ui.toolDraft, name: $("te-name").value,
             ignore: $("te-ignore").value.split("\n").map(s => s.trim()).filter(Boolean)};
  if (t.kind === "command") {
    Object.assign(t, {program: $("te-program").value, args: $("te-args").value,
      version_args: $("te-vargs").value, workdir: $("te-workdir").value,
      timeout_minutes: Number($("te-timeout").value || 0)});
  }
  return t;
}

async function saveTool() {
  $("te-err").textContent = "";
  try {
    const {tool} = await api("/api/tools/save", toolFromForm());
    ui.toolSel = tool.id; ui.toolDraft = {...tool};
    toast(`Saved ${tool.name}.`);
    await refresh();
    renderToolEditor();
  } catch (e) { $("te-err").textContent = e.message; }
}

async function testTool() {
  if (!ui.toolDraft) return;
  if (!$("te-out")) renderToolEditor();
  $("te-err").textContent = "";
  $("te-out").style.display = "block";
  $("te-out").textContent = "Asking…";
  try {
    const r = await api("/api/tools/test", toolFromForm());
    $("te-out").textContent = `Program: ${r.program}\nVersion found: ${r.version || "(none recognized)"}\n\n${r.output || "(it printed nothing)"}`;
  } catch (e) { $("te-out").style.display = "none"; $("te-err").textContent = e.message; }
}

async function deleteTool() {
  const t = selectedTool();
  if (!t || !confirm(`Remove the profile for ${t.name}? Records already made keep a copy of it.`)) return;
  await api("/api/tools/delete", {id: t.id});
  ui.toolSel = ""; ui.toolDraft = null;
  renderToolEditor();
  await refresh();
}

// ---- validate ---------------------------------------------------------------
function renderValidateForm() {
  const keepRef = $("run-ref").value || ui.refSel;
  const keepTool = $("run-tool").value || ui.toolSel;
  const usable = S.references.filter(r => !r.missing);
  $("run-ref").innerHTML = usable.length ? usable.map(r =>
    `<option value="${esc(r.path)}"${r.path === keepRef ? " selected" : ""}${r.has_source ? "" : " disabled"}>` +
    `${esc(r.name)} (${r.expected} files${r.has_source ? "" : ", no image yet"})</option>`).join("")
    : `<option value="">— build or open a reference set first —</option>`;
  $("run-tool").innerHTML = S.tools.length ? S.tools.map(t =>
    `<option value="${esc(t.id)}"${t.id === keepTool ? " selected" : ""}>${esc(t.name)}</option>`).join("")
    : `<option value="">— add a tool first —</option>`;
  if (!$("run-examiner").value) $("run-examiner").value = S.settings.examiner || "";
  if (!$("run-agency").value) $("run-agency").value = S.settings.agency || "";
  $("run-pass-row").style.display = S.key && S.key.protected ? "" : "none";
  syncManual();
}

function syncManual() {
  const t = S && S.tools.find(x => x.id === $("run-tool").value);
  const manual = !!t && t.kind === "manual";
  $("run-manual").style.display = manual ? "" : "none";
  $("run-rehash").closest("label").style.display = manual ? "none" : "";
}
$("run-tool").addEventListener("change", syncManual);

async function startRun() {
  ui.ribbonTab = "validate"; showView("validate");
  $("run-err").textContent = "";
  if (!$("run-ref").value) return ($("run-err").textContent = "Choose a reference set with an image.");
  if (!$("run-tool").value) return ($("run-err").textContent = "Add a tool first.");
  if (!S.key && !confirm("This machine has no signing key, so the record will not be signed. Run anyway?")) return;
  let job;
  try {
    job = (await api("/api/runs/start", {
      reference: $("run-ref").value, tool: $("run-tool").value,
      manual_output: $("run-output").value, stated_version: $("run-stated").value,
      examiner: $("run-examiner").value, agency: $("run-agency").value,
      note: $("run-note").value, rehash_after: $("run-rehash").checked,
      passphrase: $("run-pass").value})).job;
  } catch (e) { $("run-err").textContent = e.message; return; }
  ui.runJob = job.id;
  $("run-go").disabled = true; $("run-stop").style.display = "";
  renderRibbon();
  const done = await watch(job, j => {
    $("run-bar").style.width = `${Math.round(j.fraction * 100)}%`;
    $("run-status").textContent = `${j.stage} · ${j.seconds} s`;
  });
  ui.runJob = "";
  $("run-go").disabled = false; $("run-stop").style.display = "none";
  if (done.state === "done") {
    ui.lastRun = done.result;
    $("run-status").textContent = `Finished in ${done.seconds} s.`;
    $("run-bar").style.width = "100%";
    renderRunResult(done.result);
    await refresh();
  } else {
    $("run-status").textContent = done.state === "cancelled" ? "Canceled." : "Stopped.";
    if (done.state !== "cancelled") $("run-err").textContent = done.error;
    renderRibbon();
  }
}

async function cancelRun() {
  if (ui.runJob) await api(`/api/jobs/${ui.runJob}/cancel`, {});
}
$("run-go").onclick = startRun;
$("run-stop").onclick = cancelRun;

function renderRunResult(r) {
  const ok = r.outcome === "criteria met";
  const t = r.totals || {};
  $("run-result").innerHTML = `<h2>Result</h2>
    <div class="outcomebox ${ok ? "ok" : "bad"}"><h3>${esc(r.outcome.charAt(0).toUpperCase() + r.outcome.slice(1))}</h3>
      ${r.reason ? `<div>${esc(r.reason)}</div>` : ""}
      ${r.totals ? `<div class="hint">${t.recovered} of ${t.expected} recovered byte for byte · ${t.partial} partly · ${t.missed} missed · ${t.additional} additional file(s)</div>` : ""}
    </div>
    <div class="kv"><span class="k">Signed</span><span class="v plain">${r.signed ? "Yes" : "<b>No</b> — make a signing key under File"}</span>
      <span class="k">Log entry</span><span class="v plain">#${r.log_seq}</span>
      <span class="k">Record</span><span class="v">${esc(r.record)}</span></div>
    <div class="row"><button id="rr-open">Open the report</button>
      <button class="secondary" id="rr-folder">Show its folder</button></div>`;
  $("rr-open").onclick = () => openReport(r.log_seq);
  $("rr-folder").onclick = () => openPath(r.folder).catch(e => toast(e.message, true));
}

// ---- records ----------------------------------------------------------------
function renderLog() {
  const rows = S.log.map(e => `<tr>
    <td>${e.seq}</td><td>${esc((e.time || "").replace("T", " ").replace("+00:00", ""))}</td>
    <td class="plain">${esc(e.tool)}</td><td>${esc(e.tool_version || "")}</td>
    <td class="plain">${esc(e.reference)}</td><td class="plain">${outcomePill(e.outcome)}</td>
    <td class="plain">${e.signed_by ? `<span title="${esc(e.signed_by)}">yes</span>` : "<b>no</b>"}</td>
    <td class="plain" style="white-space:nowrap;"><button class="secondary tiny" data-report="${e.seq}">Report</button>
      <button class="secondary tiny" data-folder="${esc(e.folder)}">Folder</button></td></tr>`).join("");
  $("log-rows").innerHTML = rows || `<tr><td colspan="8" class="plain empty">No runs yet.</td></tr>`;
  $("log-rows").querySelectorAll("[data-report]").forEach(b => b.onclick = () => openReport(b.dataset.report));
  $("log-rows").querySelectorAll("[data-folder]").forEach(b => b.onclick = () => openPath(b.dataset.folder).catch(e => toast(e.message, true)));
}

async function checkChain() {
  const c = (await api("/api/log/check", {})).check;
  ui.chain = c;
  const good = c.intact && !c.records_changed.length && !c.records_missing.length;
  $("chain-state").className = `pill ${good ? "ok" : "bad"}`;
  $("chain-state").textContent = good ? `chain intact · ${c.entries} entries` :
    (!c.intact ? `chain broken at entry ${c.broken_at}` :
     `${c.records_changed.length} record(s) changed, ${c.records_missing.length} missing`);
  toast(good ? "The log's chain is intact, and every record on disk matches the hash the log took of it."
             : `The log does not hold: ${$("chain-state").textContent}.`, !good);
}

$("verify-go").onclick = async () => {
  $("verify-err").textContent = ""; $("verify-result").innerHTML = "";
  try {
    const {result: v, record: r} = await api("/api/verify", {path: $("verify-path").value});
    $("verify-result").innerHTML = `
      <div class="outcomebox ${v.valid ? "ok" : "bad"}"><h3>${v.valid ? "Valid signature" : "Not valid"}</h3><div>${esc(v.reason)}</div></div>
      <div class="kv">
        ${v.fingerprint ? `<span class="k">Key fingerprint</span><span class="fp">${esc(v.fingerprint)}</span>` : ""}
        ${v.owner ? `<span class="k">Key owner (as the key says)</span><span class="v plain">${esc(v.owner)}</span>` : ""}
        ${v.valid ? `<span class="k">This machine's key</span><span class="v plain">${v.this_machines_key ? "Yes" : "No — compare the fingerprint with the one its owner published"}</span>` : ""}
        <span class="k">Tool</span><span class="v plain">${esc(r.tool)} ${esc(r.version || "")}</span>
        <span class="k">Reference set</span><span class="v plain">${esc(r.reference)}</span>
        <span class="k">Outcome</span><span class="v plain">${outcomePill(r.outcome)}</span>
        <span class="k">Run at (UTC)</span><span class="v plain">${esc(r.created)}</span>
      </div>`;
  } catch (e) { $("verify-err").textContent = e.message; }
};

// ---- settings and key ---------------------------------------------------------
function openSettings() {
  $("set-examiner").value = S.settings.examiner || "";
  $("set-agency").value = S.settings.agency || "";
  $("set-where").textContent = S.data_dir;
  openModal("settings-modal");
}
$("set-save").onclick = async () => {
  try {
    await api("/api/settings", {examiner: $("set-examiner").value, agency: $("set-agency").value});
    closeModal("settings-modal");
    $("run-examiner").value = $("set-examiner").value;
    $("run-agency").value = $("set-agency").value;
    toast("Saved.");
    await refresh();
  } catch (e) { toast(e.message, true); }
};

function openKey() {
  const k = S.key;
  const form = (replace) => `
    <div class="field"><label for="key-owner">Whose key this is</label>
      <input type="text" id="key-owner" value="${esc(S.settings.examiner || "")}" placeholder="Det. A. Example, County DA CID"></div>
    <div class="row">
      <div class="field" style="flex:1;"><label for="key-pass">Passphrase <span class="hint">asked for at each run; blank for none</span></label>
        <input type="password" id="key-pass" autocomplete="new-password"></div>
      <div class="field" style="flex:1;"><label for="key-pass2">Again</label>
        <input type="password" id="key-pass2" autocomplete="new-password"></div>
    </div>
    <div class="err" id="key-err"></div>
    <div class="actions"><button id="key-make">${replace ? "Make a new key" : "Make the key"}</button></div>`;
  $("key-body").innerHTML = k ? `
    <p class="helpline">Every record made on this machine is signed with this key. Publish its
      fingerprint where a reader can find it (the lab's SOP, your CV, a web page): a signature
      shows a record is unchanged since it was signed, and the fingerprint is how a reader knows it was yours.</p>
    <div class="kv"><span class="k">Owner</span><span class="v plain">${esc(k.owner)}</span>
      <span class="k">Made</span><span class="v plain">${esc(k.created)}</span>
      <span class="k">Protected by a passphrase</span><span class="v plain">${k.protected ? "Yes" : "No"}</span>
      <span class="k">Fingerprint</span><span class="fp">${esc(k.fingerprint)}</span></div>
    <div class="row"><button class="secondary" id="key-export">Export public key</button></div>
    <details style="margin-top:14px;"><summary class="hint" style="cursor:pointer;">Replace this key</summary>
      <p class="hint">The old key is kept beside the new one, renamed, so records it signed stay checkable.</p>
      ${form(true)}</details>` : `
    <p class="helpline">No key yet. Records are signed with an Ed25519 key kept in this machine's
      data folder; make one now, before the first run, so every record carries a signature.</p>${form(false)}`;
  if ($("key-export")) $("key-export").onclick = () => { window.location = `/keys/public.pem?t=${encodeURIComponent(TOKEN)}`; };
  $("key-make").onclick = async () => {
    $("key-err").textContent = "";
    if ($("key-pass").value !== $("key-pass2").value) return ($("key-err").textContent = "The two passphrases differ.");
    try {
      await api("/api/keys/generate", {owner: $("key-owner").value, passphrase: $("key-pass").value, replace: !!k});
      await refresh();
      openKey();
      toast("Key made. Its fingerprint is shown here and printed on every report.");
    } catch (e) { $("key-err").textContent = e.message; }
  };
  openModal("key-modal");
}

// ---- browsing ----------------------------------------------------------------
const browse = {target: "", dirs: false, path: "", pick: ""};

function openBrowse(target, dirsOnly, title) {
  browse.target = target; browse.dirs = dirsOnly; browse.pick = "";
  $("browse-title").textContent = title || (dirsOnly ? "Choose a folder" : "Choose a file");
  $("browse-pick").style.display = dirsOnly ? "none" : "";
  $("browse-pick").disabled = true;
  const start = target.startsWith("__") ? "" : ($(target).value || "");
  openModal("browse-modal");
  browseTo(start);
}

async function browseTo(path) {
  let d;
  try { d = await api(`/api/browse?path=${encodeURIComponent(path || "")}`); }
  catch (e) { toast(e.message, true); return; }
  browse.path = d.path; browse.parent = d.parent; browse.pick = "";
  $("browse-path").value = d.path;
  $("browse-pick").disabled = true;
  $("browse-sel").textContent = browse.dirs ? "Open a folder, then Use this folder." : "Nothing selected.";
  $("browse-roots").innerHTML = d.roots.map(r => `<button class="secondary tiny" data-root="${esc(r)}">${esc(r)}</button>`).join("");
  $("browse-roots").querySelectorAll("[data-root]").forEach(b => b.onclick = () => browseTo(b.dataset.root));
  const sep = d.path.includes("\\") ? "\\" : "/";
  const join = n => d.path.endsWith(sep) ? d.path + n : d.path + sep + n;
  $("browse-list").innerHTML =
    d.dirs.map(n => `<div class="entry" data-dir="${esc(join(n))}"><span>📁 ${esc(n)}</span></div>`).join("") +
    (browse.dirs ? "" : d.files.map(f => `<div class="entry browse-file" data-file="${esc(join(f.name))}"><span>${esc(f.name)}</span><span class="sz">${fmtSize(f.size)}</span></div>`).join(""));
  $("browse-list").querySelectorAll("[data-dir]").forEach(el => el.ondblclick = el.onclick = () => browseTo(el.dataset.dir));
  $("browse-list").querySelectorAll("[data-file]").forEach(el => {
    el.onclick = () => {
      $("browse-list").querySelectorAll(".sel").forEach(x => x.classList.remove("sel"));
      el.classList.add("sel");
      browse.pick = el.dataset.file;
      $("browse-sel").textContent = browse.pick;
      $("browse-pick").disabled = false;
    };
    el.ondblclick = () => { browse.pick = el.dataset.file; finishBrowse(browse.pick); };
  });
}

async function finishBrowse(value) {
  closeModal("browse-modal");
  if (browse.target === "__openref") {
    try {
      const {reference: r} = await api("/api/references/open", {path: value});
      await refresh();
      ui.ribbonTab = "reference sets"; showView("references");
      await selectRef(r.path);
    } catch (e) { toast(e.message, true); }
    return;
  }
  $(browse.target).value = value;
  $(browse.target).dispatchEvent(new Event("change"));
}

$("browse-up").onclick = () => browse.parent && browseTo(browse.parent);
$("browse-goto").onclick = () => browseTo($("browse-path").value);
$("browse-path").addEventListener("keydown", e => { if (e.key === "Enter") browseTo($("browse-path").value); });
$("browse-pick").onclick = () => browse.pick && finishBrowse(browse.pick);
$("browse-pick-dir").onclick = () => finishBrowse(browse.target === "__openref" ? browse.path : browse.path);
$("browse-newdir").onclick = async () => {
  const name = prompt("Name of the new folder");
  if (!name) return;
  try { const r = await api("/api/mkdir", {parent: browse.path, name}); browseTo(r.path); }
  catch (e) { toast(e.message, true); }
};

// ---- start --------------------------------------------------------------------
showView(ui.view);
refresh().then(() => {
  if (S.references.length) selectRef(S.references[0].path);
  if (!S.key) toast("No signing key yet: make one under File › Signing key before the first run.");
}).catch(e => toast(e.message, true));
