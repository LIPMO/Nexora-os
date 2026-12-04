// DOM helpers, toasts, modals, confirmations, virtual keyboard and PIN pad.
import { focus, focusFirst, popScope, pushScope } from "./focus.js";
import { icon } from "./icons.js";

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "focus") { if (v) el.setAttribute("data-focus", ""); }
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export function btn(label, onclick, { kind = "", ico = null, def = false, disabled = false } = {}) {
  return h("button", { class: `btn ${kind}`, focus: true, onclick, "data-focus-default": def, disabled },
    ico ? h("span", { html: icon(ico) }) : null, label);
}

export function tag(text, kind = "") { return h("span", { class: `tag ${kind}` }, text); }

export function toast(title, message = "", level = "success", ms = 4200) {
  const box = document.getElementById("toasts");
  const t = h("div", { class: `toast ${level}` }, h("div", { class: "tt" }, title), message ? h("div", { class: "tm" }, message) : null);
  box.append(t);
  while (box.children.length > 4) box.firstChild.remove();
  setTimeout(() => t.remove(), ms);
}

export function errorToast(e, title = "Erreur") { toast(title, e.message || String(e), "error", 6000); }

// --- modals ----------------------------------------------------------------------
const modalStack = [];

export function openModal(content, { small = false, onBack = null } = {}) {
  const layer = document.getElementById("layer");
  const modal = h("div", { class: `modal ${small ? "small" : ""}` }, content);
  const back = h("div", { class: "modal-back" }, modal);
  layer.append(back);
  const entry = { back, modal, onBack, close: () => closeModal(entry) };
  modalStack.push(entry);
  pushScope(modal);
  return entry;
}

export function closeModal(entry = modalStack[modalStack.length - 1]) {
  if (!entry) return;
  const i = modalStack.indexOf(entry);
  if (i >= 0) modalStack.splice(i, 1);
  entry.back.remove();
  popScope(entry.modal);
}

export function topModal() { return modalStack[modalStack.length - 1]; }

/** Handle "back" for the top modal. Returns true when consumed. */
export function modalBack() {
  const m = topModal();
  if (!m) return false;
  if (m.onBack) m.onBack(); else closeModal(m);
  return true;
}

export function confirmDialog(title, message, { ok = "Confirmer", danger = false } = {}) {
  return new Promise((resolve) => {
    let entry;
    const done = (v) => { closeModal(entry); resolve(v); };
    entry = openModal([
      h("h2", {}, title), h("p", { class: "muted" }, message),
      h("div", { class: "btn-row" }, btn("Annuler", () => done(false), { def: !danger }),
        btn(ok, () => done(true), { kind: danger ? "danger" : "primary", def: danger ? false : false })),
    ], { small: true, onBack: () => done(false) });
    // Default focus: cancel for dangerous actions, confirm otherwise.
    const buttons = entry.modal.querySelectorAll("button");
    focus(danger ? buttons[0] : buttons[1]);
  });
}

export function infoDialog(title, body) {
  return new Promise((resolve) => {
    let entry;
    entry = openModal([h("h2", {}, title), body, h("div", { class: "btn-row" }, btn("OK", () => { closeModal(entry); resolve(); }, { kind: "primary", def: true }))],
      { small: true, onBack: () => { closeModal(entry); resolve(); } });
  });
}

// --- virtual keyboard ---------------------------------------------------------------
const LAYOUTS = {
  lower: ["1234567890-=", "azertyuiop^$", "qsdfghjklmù*", "<wxcvbn,;:!_"],
  upper: ["!@#%&/()[]+?", "AZERTYUIOP¨£", "QSDFGHJKLM%µ", ">WXCVBN.?/§'"],
};

export function keyboard(title, { value = "", secret = false, maxLength = 64, hint = "" } = {}) {
  return new Promise((resolve) => {
    let text = value, layout = "lower", shown = !secret, entry;
    const display = h("div", { class: "kb-input" });
    const render = () => {
      const t = shown ? text : "•".repeat(text.length);
      display.innerHTML = `${esc(t)}<span class="caret"></span>`;
    };
    const grid = h("div", { class: "kb" });
    const finish = (v) => { closeModal(entry); resolve(v); };
    const add = (c) => { if (text.length < maxLength) { text += c; render(); } };
    const build = () => {
      const keep = [...grid.children].indexOf(grid.querySelector(".focused"));
      grid.innerHTML = "";
      for (const row of LAYOUTS[layout]) for (const c of row) grid.append(h("div", { class: "key", focus: true, onclick: () => add(c) }, c));
      grid.append(
        h("div", { class: `key w2 ${layout === "upper" ? "on" : ""}`, focus: true, onclick: () => { layout = layout === "lower" ? "upper" : "lower"; build(); } }, "⇧ Maj"),
        h("div", { class: "key w4", focus: true, onclick: () => add(" ") }, "Espace"),
        h("div", { class: "key w2", focus: true, onclick: () => { text = text.slice(0, -1); render(); } }, "⌫"),
        secret ? h("div", { class: "key w2", focus: true, onclick: () => { shown = !shown; render(); } }, "👁") : h("div", { class: "key w2", focus: true, onclick: () => add("@") }, "@"),
        h("div", { class: "key w2 on", focus: true, onclick: () => finish(text) }, "OK ✓"),
      );
      const keys = grid.querySelectorAll("[data-focus]");
      if (keep >= 0 && keys[keep]) focus(keys[keep]);
    };
    entry = openModal([h("h2", {}, title), hint ? h("p", { class: "muted small" }, hint) : null, display, grid,
      h("p", { class: "muted small" }, "A : saisir  •  B : annuler  •  X : effacer  •  Menu : valider")],
      { onBack: () => finish(null) });
    entry.onOptions = () => { text = text.slice(0, -1); render(); };
    entry.onMenu = () => finish(text);
    render(); build(); focusFirst(entry.modal);
  });
}

export function pinPad(title, { length = 4, hint = "" } = {}) {
  return new Promise((resolve) => {
    let pin = "", entry;
    const dots = h("div", { class: "pin-dots" });
    const render = () => { dots.innerHTML = ""; for (let i = 0; i < Math.max(length, pin.length); i++) dots.append(h("i", { class: i < pin.length ? "on" : "" })); };
    const onKey = (e) => { if (/^[0-9]$/.test(e.key) && pin.length < 8) { pin += e.key; render(); e.preventDefault(); } };
    const finish = (v) => { window.removeEventListener("keydown", onKey); closeModal(entry); resolve(v); };
    window.addEventListener("keydown", onKey);
    const pad = h("div", { class: "pinpad" });
    for (const k of ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "✓"]) {
      pad.append(h("div", { class: "key", focus: true, "data-focus-default": k === "5", onclick: () => {
        if (k === "⌫") pin = pin.slice(0, -1);
        else if (k === "✓") { if (pin.length >= 4) finish(pin); return; }
        else if (pin.length < 8) pin += k;
        render();
      } }, k));
    }
    entry = openModal([h("h2", { style: { textAlign: "center" } }, title), hint ? h("p", { class: "muted small", style: { textAlign: "center" } }, hint) : null, dots, pad],
      { small: true, onBack: () => finish(null) });
    entry.onMenu = () => { if (pin.length >= 4) finish(pin); };
    render();
  });
}

export function progressBlock() {
  const bar = h("div", { class: "bar" }, h("i", { style: { width: "0%" } }));
  const msg = h("div", { class: "msg" }, "");
  const el = h("div", { class: "progress-line" }, bar, msg);
  return { el, update(j) { bar.firstChild.style.width = `${j.progress || 0}%`; msg.textContent = `${j.progress || 0}% — ${j.message || ""}`; } };
}

export function bar(pct) {
  const cls = pct > 90 ? "bad" : pct > 75 ? "warn" : "";
  return h("div", { class: `bar ${cls}` }, h("i", { style: { width: `${Math.min(100, pct || 0)}%` } }));
}

export function signal(strength) {
  const n = strength > 75 ? 4 : strength > 50 ? 3 : strength > 25 ? 2 : 1;
  return h("span", { class: "signal" }, ...[1, 2, 3, 4].map(i => h("i", { class: i <= n ? "on" : "", style: { height: `${i * 25}%` } })));
}
