// Gamepad (W3C Gamepad API, "standard" mapping) + keyboard → semantic actions.
//
// Xbox controller: A=accept B=back X=options Y=admin LB/RB=tabs
// Menu=quick menu View=dashboard Guide=home, D-pad and sticks=navigation.
const listeners = new Set();
const state = { pads: {}, held: {}, config: null, last: 0 };
const REPEAT_DELAY = 380, REPEAT_RATE = 110, REPEAT_FAST = 55;

const DEFAULT_MAP = { accept: 0, back: 1, options: 2, admin: 3, lb: 4, rb: 5, view: 8, menu: 9, guide: 16 };
const DPAD = { up: 12, down: 13, left: 14, right: 15 };

const KEYS = {
  ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
  Enter: "accept", " ": "accept", Escape: "back", Backspace: "back",
  x: "options", y: "admin", q: "lb", e: "rb", m: "menu", v: "view", Home: "guide",
};

export function onAction(fn) { listeners.add(fn); return () => listeners.delete(fn); }
function emit(action, source = "pad") { for (const fn of [...listeners]) fn(action, source); }

export function configure(controller) { state.config = controller; }

function mapping() {
  const c = state.config || {};
  const m = { ...DEFAULT_MAP, ...((c.profiles || {})[c.active_profile || "xbox"] || {}) };
  if (c.swap_ab) [m.accept, m.back] = [m.back, m.accept];
  return m;
}

export function connectedPads() {
  return [...(navigator.getGamepads ? navigator.getGamepads() : [])].filter(Boolean)
    .map(p => ({ index: p.index, id: p.id, mapping: p.mapping, buttons: p.buttons.length }));
}

/** Raw state of the first gamepad, for the controller test screen. */
export function rawPad() {
  const p = [...(navigator.getGamepads ? navigator.getGamepads() : [])].find(Boolean);
  if (!p) return null;
  return { id: p.id, buttons: p.buttons.map(b => b.pressed), axes: p.axes.map(a => +a.toFixed(2)) };
}

function press(key, action, now) {
  const h = state.held[key];
  if (!h) { state.held[key] = { t: now, next: now + REPEAT_DELAY }; emit(action); return; }
  // Held direction: repeats, then speeds up after a second (long lists, big libraries).
  if (["up", "down", "left", "right"].includes(action) && now >= h.next) { h.next = now + (now - h.t > 1200 ? REPEAT_FAST : REPEAT_RATE); emit(action); }
}
function release(key) { delete state.held[key]; }

function poll(now) {
  const pads = navigator.getGamepads ? navigator.getGamepads() : [];
  const m = mapping();
  const dz = (state.config && state.config.deadzone) || 0.35;
  for (const p of pads) {
    if (!p) continue;
    const btn = i => p.buttons[i] && (p.buttons[i].pressed || p.buttons[i].value > 0.6);
    for (const [action, idx] of Object.entries(m)) {
      const key = `${p.index}:b${idx}`;
      btn(idx) ? press(key, action, now) : release(key);
    }
    const ax = p.axes || [];
    const dirs = {
      up: btn(DPAD.up) || ax[1] < -dz || ax[3] < -dz * 1.4,
      down: btn(DPAD.down) || ax[1] > dz || ax[3] > dz * 1.4,
      left: btn(DPAD.left) || ax[0] < -dz,
      right: btn(DPAD.right) || ax[0] > dz,
    };
    for (const [d, on] of Object.entries(dirs)) {
      const key = `${p.index}:${d}`;
      on ? press(key, d, now) : release(key);
    }
  }
  requestAnimationFrame(poll);
}

export function start() {
  window.addEventListener("keydown", (e) => {
    const a = KEYS[e.key] || KEYS[e.key.toLowerCase?.()];
    if (!a || e.ctrlKey || e.altKey || e.metaKey) return;
    e.preventDefault();
    emit(a, "keyboard");
  });
  window.addEventListener("gamepadconnected", (e) => emit("padconnected", e.gamepad.id));
  window.addEventListener("gamepaddisconnected", (e) => emit("paddisconnected", e.gamepad.id));
  window.addEventListener("mousemove", () => document.body.classList.add("mouse"), { once: true });
  requestAnimationFrame(poll);
}
