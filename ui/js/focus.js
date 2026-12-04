// Spatial navigation: moves focus between [data-focus] elements of the active scope.
const scopes = [];          // stack of root elements (view, then modals)
let current = null;

export function pushScope(el) { scopes.push(el); focusFirst(el); }
export function popScope(el) {
  const i = scopes.lastIndexOf(el);
  if (i >= 0) scopes.splice(i, 1);
  const top = activeScope();
  if (top) { const keep = top.__lastFocus; keep && top.contains(keep) ? focus(keep) : focusFirst(top); }
}
export function setRoot(el) { scopes.length = 0; scopes.push(el); }
export function activeScope() { return scopes[scopes.length - 1]; }
export function focused() { return current && document.contains(current) ? current : null; }

function candidates(scope) {
  return [...scope.querySelectorAll("[data-focus]")].filter(e => !e.disabled && e.offsetParent !== null);
}

export function focus(el) {
  if (!el) return;
  if (current) current.classList.remove("focused");
  current = el;
  el.classList.add("focused");
  const scope = activeScope();
  if (scope) scope.__lastFocus = el;
  el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: document.body.classList.contains("no-anim") ? "auto" : "smooth" });
  el.dispatchEvent(new CustomEvent("nx-focus", { bubbles: true }));
}

export function focusFirst(scope = activeScope()) {
  if (!scope) return;
  const c = candidates(scope);
  focus(c.find(e => e.hasAttribute("data-focus-default")) || c[0]);
}

export function move(dir) {
  const scope = activeScope();
  if (!scope) return false;
  const list = candidates(scope);
  if (!current || !scope.contains(current)) { focusFirst(scope); return true; }
  const r = current.getBoundingClientRect();
  const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
  let best = null, bestScore = Infinity;
  for (const el of list) {
    if (el === current) continue;
    const b = el.getBoundingClientRect();
    const x = b.left + b.width / 2, y = b.top + b.height / 2;
    const dx = x - cx, dy = y - cy;
    let primary, secondary;
    if (dir === "left") { if (b.right > r.left + 2 && dx >= -2) continue; primary = -dx; secondary = Math.abs(dy); }
    else if (dir === "right") { if (b.left < r.right - 2 && dx <= 2) continue; primary = dx; secondary = Math.abs(dy); }
    else if (dir === "up") { if (b.bottom > r.top + 2 && dy >= -2) continue; primary = -dy; secondary = Math.abs(dx); }
    else { if (b.top < r.bottom - 2 && dy <= 2) continue; primary = dy; secondary = Math.abs(dx); }
    if (primary <= 0) continue;
    // Prefer elements overlapping on the perpendicular axis (same row/column).
    const overlap = (dir === "left" || dir === "right")
      ? Math.min(b.bottom, r.bottom) - Math.max(b.top, r.top) > 0
      : Math.min(b.right, r.right) - Math.max(b.left, r.left) > 0;
    const score = primary + secondary * (overlap ? 0.3 : 2.5);
    if (score < bestScore) { bestScore = score; best = el; }
  }
  if (best) { focus(best); return true; }
  return false;
}

export function activate() {
  const el = focused();
  if (el && activeScope() && activeScope().contains(el)) { el.click(); return true; }
  return false;
}
