const COLORS = { purple: "#8f84e0", blue: "#4d94d6", pink: "#d9648a", amber: "#d99a2b", teal: "#1d9e75", coral: "#dd6f4a" };

const CSS = `
:host { display:block; min-height:100vh; background:var(--primary-background-color); color:var(--primary-text-color); font-family:var(--ha-font-family-body, Roboto, sans-serif); }
header { display:flex; align-items:center; gap:8px; height:var(--header-height,56px); padding:0 12px; background:var(--app-header-background-color); color:var(--app-header-text-color, var(--text-primary-color)); font-size:20px; }
main { max-width:1080px; margin:0 auto; padding:16px; display:grid; grid-template-columns:300px minmax(0,1fr); gap:0 16px; align-items:start; grid-template-areas:"people person" "users person" "alarm person" "doors person" "alerts person" "music person" "cameras person"; grid-template-rows:auto auto auto auto auto auto 1fr; }
@media (max-width:800px) { main { grid-template-columns:minmax(0,1fr); grid-template-areas:"people" "person" "users" "alarm" "doors" "alerts" "music" "cameras"; } }
section { background:var(--card-background-color); border:1px solid var(--divider-color); border-radius:12px; padding:16px; margin-bottom:16px; }
h2 { font-size:18px; font-weight:500; margin:0 0 4px; } h3 { font-size:15px; font-weight:500; margin:16px 0 6px; }
p { margin:4px 0 12px; color:var(--secondary-text-color); font-size:14px; line-height:1.45; }
button { font:inherit; font-size:14px; min-height:40px; padding:0 16px; border-radius:20px; border:1px solid var(--divider-color); background:none; color:var(--primary-color); cursor:pointer; }
button.main { background:var(--primary-color); color:var(--text-primary-color,#fff); border-color:transparent; }
button.danger { color:var(--error-color); } button:disabled { opacity:.5; cursor:default; }
:focus-visible { outline:2px solid var(--primary-color); outline-offset:2px; }
input[type=text], input[type=password], input[type=time], input[type=number] { font:inherit; min-height:40px; padding:0 12px; border-radius:8px; border:1px solid var(--divider-color); background:var(--primary-background-color); color:inherit; min-width:0; flex:1; box-sizing:border-box; }
select { font:inherit; font-size:14px; width:100%; min-height:40px; padding:0 8px; margin:4px 0 14px; border-radius:8px; border:1px solid var(--divider-color); background:var(--primary-background-color); color:inherit; box-sizing:border-box; }
form { display:flex; gap:8px; flex-wrap:wrap; } input.code { max-width:140px; font-size:18px; letter-spacing:3px; }
.person { display:flex; align-items:center; gap:12px; width:100%; min-height:56px; border:0; border-radius:10px; padding:8px; text-align:left; color:inherit; }
.person[aria-current=true] { background:var(--secondary-background-color); }
.dot { width:36px; height:36px; border-radius:50%; flex:none; display:flex; align-items:center; justify-content:center; color:#fff; font-weight:500; }
.grow { flex:1; min-width:0; } small { display:block; color:var(--secondary-text-color); font-size:12px; }
details { border-top:1px solid var(--divider-color); } summary { display:flex; align-items:center; gap:12px; min-height:52px; cursor:pointer; list-style:none; }
summary::-webkit-details-marker { display:none; } summary::before { content:"\\203A"; font-size:22px; width:12px; transition:transform .15s; } details[open] > summary::before { transform:rotate(90deg); }
.device { display:flex; align-items:center; gap:12px; min-height:44px; padding-left:24px; }
.tag { font-size:12px; padding:2px 8px; border-radius:10px; border:1px solid var(--error-color); color:var(--error-color); white-space:nowrap; }
.star { border:0; min-width:40px; padding:0; font-size:20px; color:var(--secondary-text-color); } .star[aria-pressed=true] { color:#d99a2b; }
.sw { appearance:none; width:40px; height:24px; border-radius:12px; background:var(--disabled-text-color,#999); position:relative; cursor:pointer; margin:0; flex:none; transition:background .15s; }
.sw::after { content:""; position:absolute; width:18px; height:18px; border-radius:50%; background:#fff; top:3px; left:3px; transition:left .15s; }
.sw:checked { background:var(--primary-color); } .sw:checked::after { left:19px; }
.colors { display:flex; gap:8px; margin:12px 0; } .colors button { width:32px; min-height:32px; padding:0; border-radius:50%; border:3px solid transparent; } .colors button[aria-pressed=true] { border-color:var(--primary-text-color); }
.msg { position:fixed; left:50%; bottom:24px; transform:translateX(-50%); z-index:5; max-width:90vw; box-sizing:border-box; padding:12px 20px; border-radius:24px; font-size:14px; background:var(--card-background-color); border:1px solid currentColor; } .bad { color:var(--error-color); } .good { color:var(--success-color,#0f8a4f); }
.row { display:flex; align-items:center; gap:12px; min-height:44px; padding:5px 0; } .row input:not(.sw) { flex:0 1 84px; } .row input[type=time] { flex:1 1 0; padding:0 6px; font-size:14px; }
.msg:empty { display:none; } form { margin-top:8px; }
`;

// Names of people, rooms and devices are only ever set as text, never as HTML.
const el = (tag, props = {}, ...kids) => {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null) continue;
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else if (k.startsWith("aria-") || k === "for") node.setAttribute(k, v);
    else node[k] = v;
  }
  node.append(...kids.filter((x) => x !== null && x !== undefined && x !== false));
  return node;
};

// The same rules as Manager.allowed on the server, used here only to draw the switches.
const allows = (p, room, d) => p.devices[d.id] ?? (!d.sensitive && !!room.id && p.rooms.includes(room.id));

class WristHubPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.data = null;
    this.selected = null;
    this.open = new Set();
    this.queue = [];
    this.status = ["", ""];
  }

  set hass(value) {
    const first = !this._hass;
    this._hass = value;
    if (this.menu) this.menu.hass = value;
    if (first) this.load();
  }
  set narrow(value) { this._narrow = value; if (this.menu) this.menu.narrow = value; }

  async post(body) { return this._hass.callApi("POST", "wristhub/parent", body); }
  say(text, kind = "") {
    this.status = [text, kind];
    clearTimeout(this.timer);
    if (kind === "good") this.timer = setTimeout(() => this.say(""), 4000);
    if (this.line) { this.line.textContent = text; this.line.className = "msg " + kind; }
  }
  why(e) { return e?.body?.message || e?.message || "Something went wrong."; }

  async load() {
    try {
      this.data = await this._hass.callApi("GET", "wristhub/parent");
      if (!this.data.children.some((c) => c.id === this.selected)) this.selected = this.data.children[0]?.id ?? null;
    } catch (e) { this.say(this.why(e), "bad"); }
    this.draw();
  }

  // Shows a change at once and saves in order. If saving fails, the real settings
  // are loaded again, so a switch never claims something untrue.
  async change(id, edit) {
    const person = this.data.children.find((c) => c.id === id);
    edit(person);
    this.draw();
    if (!this.queue.includes(id)) this.queue.push(id);
    if (this.saving) return;
    this.saving = true;
    this.say("Saving...");
    try {
      while (this.queue.length) {
        const next = this.queue.shift();
        const p = this.data.children.find((c) => c.id === next);
        if (p) await this.post({ action: "save", id: p.id, name: p.name, color: p.color, rooms: p.rooms, devices: p.devices, favourites: p.favourites, siri: !!p.siri, announce: !!p.announce });
      }
      this.say("Saved. Their watch is up to date.", "good");
    } catch (e) {
      this.queue = [];
      this.say("Not saved. " + this.why(e), "bad");
      await this.load();
    } finally { this.saving = false; }
  }

  async act(body, done) {
    try {
      const reply = await this.post(body);
      this.say(done, "good");
      await this.load();
      return reply;
    } catch (e) { this.say(this.why(e), "bad"); return null; }
  }

  setDevice(p, room, d, on) {
    delete p.devices[d.id];
    if (allows(p, room, d) !== on) p.devices[d.id] = on;
    if (!on) p.favourites = p.favourites.filter((x) => x !== d.id);
  }

  setRoom(p, room, on) {
    p.rooms = p.rooms.filter((r) => r !== room.id);
    if (on) p.rooms.push(room.id);
    // Turning a room off also takes away everything picked in it.
    for (const d of room.devices) if (!on || !d.sensitive) delete p.devices[d.id];
    if (!on) p.favourites = p.favourites.filter((x) => !room.devices.some((d) => d.id === x));
  }

  draw() {
    const focus = this.shadowRoot.activeElement?.id;
    const top = this.shadowRoot.querySelector("main") && document.scrollingElement?.scrollTop;
    this.menu = el("ha-menu-button");
    this.menu.hass = this._hass;
    this.menu.narrow = this._narrow;
    this.line = el("div", { class: "msg " + this.status[1], "aria-live": "polite", textContent: this.status[0] });
    const person = this.data?.children.find((c) => c.id === this.selected);
    this.shadowRoot.replaceChildren(
      el("style", { textContent: CSS }),
      el("header", {}, this.menu, "WristHub"),
      el("main", {},
        el("div", { style: "grid-area:people" }, this.data ? this.people() : null),
        el("div", { style: "grid-area:users" }, this.data ? this.fullAccess() : null),
        el("div", { style: "grid-area:doors" }, this.data?.doors.length ? this.doors() : null),
        el("div", { style: "grid-area:alarm" }, this.data?.alarm?.found ? this.alarm() : null),
        el("div", { style: "grid-area:alerts" }, this.data?.alerts?.ready || this.data?.alerts?.report ? this.alerts() : null),
        el("div", { style: "grid-area:music" }, this.data?.music?.players.length ? this.music() : null),
        el("div", { style: "grid-area:cameras" }, this.data?.cameras?.length ? this.cameras() : null),
        el("div", { style: "grid-area:person" }, person ? this.person(person) : this.data ? el("section", {}, el("h2", {}, "Add your first person"),
          el("p", {}, "Give each child or guest their own account. You choose the rooms and devices, and this server enforces it.")) : null)),
      this.line);
    if (focus) this.shadowRoot.getElementById(focus)?.focus({ preventScroll: true });
    if (top) document.scrollingElement.scrollTop = top;
  }

  people() {
    const name = el("input", { type: "text", id: "new", placeholder: "Name", maxLength: 24, "aria-label": "Name of the new person" });
    return el("section", {},
      el("h2", {}, "People with limits"),
      el("p", {}, "They only see and use what you choose."),
      ...this.data.children.map((c) => el("button", {
        class: "person", id: "p-" + c.id, "aria-current": String(c.id === this.selected),
        onclick: () => { this.selected = c.id; this.say(""); this.draw(); },
      }, this.dot(c.name, COLORS[c.color]), el("span", { class: "grow" }, c.name, el("small", {}, c.paired ? "Watch connected" : "No watch yet")))),
      el("form", {
        onsubmit: async (e) => {
          e.preventDefault();
          if (!name.value.trim()) return this.say("Enter a name first.", "bad");
          const made = await this.act({ action: "save", name: name.value.trim() }, "Added. Now choose what they can use.");
          if (made) { this.selected = made.id; this.draw(); }
        },
      }, name, el("button", { class: "main", type: "submit" }, "Add")));
  }

  alarm() {
    const has = this.data.alarm.pin;
    const pin = el("input", { type: "password", id: "alarm-pin", inputMode: "numeric", autocomplete: "new-password", maxLength: 8, placeholder: "4 to 8 numbers", "aria-label": "Alarm PIN" });
    if (!this.data.alarm.needs && !has) {
      return el("section", {}, el("h2", {}, "Home Alarm"),
        el("p", {}, "Watches use your alarm's own PIN to arm and disarm, so there's nothing to set up here. Choose who can use it under each person."));
    }
    const save = (value, done) => this.act({ action: "alarm_pin", pin: value }, done);
    return el("section", {},
      el("h2", {}, "Home Alarm"),
      el("p", {}, has
        ? "A PIN is set. Every watch must enter it to arm or disarm."
        : "Home Assistant never asks for a PIN for this alarm. Set one here and every watch must enter it to arm and disarm."),
      el("form", {
        onsubmit: (e) => {
          e.preventDefault();
          if (!/^[0-9]{4,8}$/.test(pin.value)) return this.say("Use 4 to 8 numbers.", "bad");
          save(pin.value, "Alarm PIN saved.");
        },
      }, pin, el("button", { class: "main", type: "submit" }, has ? "Change" : "Save")),
      has ? el("button", { onclick: () => confirm("Remove the alarm PIN? Watches with limits won't be able to use the alarm, and others may not be asked for one.") && save("", "Alarm PIN removed.") }, "Remove PIN") : null);
  }

  doors() {
    const now = { on: "open now", off: "closed now" };
    return el("section", {},
      el("h2", {}, "Doors"),
      el("p", {}, "Choose the sensor that knows if each door is really open. Watches show what it says."),
      ...this.data.doors.flatMap((d) => [
        el("label", { for: "door-" + d.id }, d.name),
        el("select", { id: "door-" + d.id, onchange: (e) => this.act({ action: "door_sensor", id: d.id, sensor: e.target.value }, "Saved.").then((ok) => ok || this.load()) },
          el("option", { value: "", textContent: "No sensor", selected: !d.sensor }),
          ...this.data.sensors.map((s) => el("option", { value: s.id, textContent: `${s.name} (${now[s.state] ?? "not available"})`, selected: s.id === d.sensor }))),
      ]));
  }

  music() {
    const { players, playlists, usual } = this.data.music;
    return el("section", {},
      el("h2", {}, "Music"),
      el("p", {}, "Speakers that watches can play music on, together or one by one. They're the \u201cMusic\u201d room under each person."),
      ...players.map((p) => el("div", { class: "row" },
        el("label", { class: "grow", for: "m-" + p.id }, p.name),
        el("input", { type: "checkbox", class: "sw", id: "m-" + p.id, checked: p.on, onchange: (e) => this.act({ action: "music", player: p.id, on: e.target.checked }, "Saved.").then((ok) => ok || this.load()) }))),
      el("label", { for: "m-usual" }, "Play this when somebody just says \u201cplay music\u201d"),
      el("select", { id: "m-usual", onchange: (e) => this.act({ action: "music", usual: e.target.value }, "Saved.").then((ok) => ok || this.load()) },
        el("option", { value: "", textContent: "The first one in the list", selected: !usual }),
        ...playlists.map((i) => el("option", { value: i.id, textContent: i.name, selected: i.id === usual?.id }))));
  }

  // Alerts reach a watch whose app is closed, so they travel through Apple, sealed.
  alerts() {
    const { rules, devices, reach, report, ready } = this.data.alerts;
    const people = [...this.data.children.map((c) => ({ id: c.id, name: c.name })), ...this.data.users.map((u) => ({ id: u.id, name: u.name + " (full access)" }))];
    const save = (rule, change) => this.act({ action: "alert", id: rule.id, ...change }, "Saved.").then((ok) => ok || this.load());
    const one = (rule) => {
      const device = devices.find((d) => d.id === rule.device), key = "a" + rule.id, id = (x) => x + "-" + rule.id;
      const when = device?.when.find((w) => w.id === rule.when);
      const who = people.filter((p) => rule.who.includes(p.id)).map((p) => p.name.replace(" (full access)", ""));
      const number = (name, title, hint) => el("div", { class: "row" },
        el("label", { class: "grow", for: id(name) }, title, el("small", {}, hint)),
        el("input", { type: "number", id: id(name), min: 0, max: 1440, value: rule[name], onchange: (e) => save(rule, { [name]: Math.max(0, Math.min(1440, Math.round(+e.target.value) || 0)) }) }));
      const quiet = (i) => el("input", { type: "time", id: id("quiet" + i), value: rule.quiet[i], "aria-label": i ? "Quiet until" : "Quiet from",
        onchange: (e) => e.target.value && save(rule, { quiet: rule.quiet.map((t, n) => n === i ? e.target.value : t) }) });
      return el("details", { open: this.open.has(key), ontoggle: (e) => this.remember(key, e) },
        el("summary", {}, el("span", { class: "grow" }, device ? `${device.name} ${when?.words ?? ""}` : "Device is missing",
          el("small", {}, who.length ? who.join(", ") : "Nobody gets this yet"))),
        device && device.when.length > 1 ? el("select", { id: id("when"), "aria-label": "When", onchange: (e) => save(rule, { when: e.target.value }) },
          ...device.when.map((w) => el("option", { value: w.id, textContent: "When it " + w.words, selected: w.id === rule.when }))) : null,
        el("h3", {}, "Who gets it"),
        ...people.map((p) => el("div", { class: "row" },
          el("label", { class: "grow", for: id("w" + p.id) }, p.name, rule.who.includes(p.id) && !reach.includes(p.id) ? el("small", {}, "Open WristHub on their watch and allow notifications") : null),
          el("input", { type: "checkbox", class: "sw", id: id("w" + p.id), checked: rule.who.includes(p.id),
            onchange: (e) => save(rule, { who: e.target.checked ? [...rule.who, p.id] : rule.who.filter((x) => x !== p.id) }) }))),
        el("h3", {}, "How"),
        rule.when === "ring" ? null : number("minutes", "Wait", "Minutes it has to stay that way first"),
        rule.when === "ring" ? null : number("again", "Remind again", "Every so many minutes. 0 is never"),
        el("div", { class: "row" }, el("label", { class: "grow", for: id("urgent") }, "Urgent", el("small", {}, "Can get through a Focus, such as Sleep")),
          el("input", { type: "checkbox", class: "sw", id: id("urgent"), checked: rule.urgent, onchange: (e) => save(rule, { urgent: e.target.checked }) })),
        el("div", { class: "row" }, el("label", { class: "grow", for: id("q") }, "Quiet hours", el("small", {}, "No alerts between these times")),
          el("input", { type: "checkbox", class: "sw", id: id("q"), checked: !!rule.quiet, onchange: (e) => save(rule, { quiet: e.target.checked ? ["22:00", "07:00"] : null }) })),
        rule.quiet ? el("div", { class: "row" }, quiet(0), "to", quiet(1)) : null,
        el("label", { for: id("text") }, el("small", {}, "Your own words, if you like")),
        el("form", { onsubmit: (e) => e.preventDefault() }, el("input", { type: "text", id: id("text"), maxLength: 120, value: rule.text,
          placeholder: device ? `${device.name} ${when?.words ?? ""}` : "", onchange: (e) => save(rule, { text: e.target.value }) })),
        el("div", { style: "display:flex;gap:8px;margin:16px 0;flex-wrap:wrap" },
          el("button", { onclick: () => this.act({ action: "alert_test", id: rule.id }, "Test sent. Check the watch.") }, "Send a test"),
          el("button", { class: "danger", onclick: () => confirm("Remove this alert?") && this.act({ action: "alert_remove", id: rule.id }, "Removed.") }, "Remove")));
    };
    return el("section", {},
      el("h2", {}, "Alerts"),
      el("p", {}, "These reach a watch even when WristHub is closed. Apple delivers them, but they're locked here and only that watch can read them."),
      ready ? null : el("p", { class: "bad" }, report),
      ...rules.map(one),
      ready ? el("select", { id: "alert-new", "aria-label": "Add an alert", style: "margin-top:12px", onchange: async (e) => {
        const device = devices.find((d) => d.id === e.target.value);
        if (!device) return;
        const made = await this.act({ action: "alert", device: device.id, when: device.when[0].id }, "Added. Now choose who gets it.");
        if (made) { this.open.add("a" + made.id); this.draw(); }
      } }, el("option", { value: "", textContent: "Add an alert...", selected: true }),
        ...[...devices.filter((d) => d.alarm), ...devices.filter((d) => !d.alarm)].map((d) => el("option", { value: d.id, textContent: d.name }))) : null,
      ready && report ? el("p", {}, report) : null);
  }

  cameras() {
    const pick = (c, key, title, none, list) => [
      el("label", { for: key + "-" + c.id }, el("small", {}, title)),
      el("select", { id: key + "-" + c.id, onchange: (e) => this.act({ action: "camera", id: c.id, [key]: e.target.value }, "Saved.").then((ok) => ok || this.load()) },
        el("option", { value: "", textContent: none, selected: !c[key] }),
        ...list.map((x) => el("option", { value: x.id, textContent: x.name, selected: x.id === c[key] }))),
    ];
    return el("section", {},
      el("h2", {}, "Cameras"),
      el("p", {}, "Pick the door each camera looks at, to open it while you watch. When its doorbell rings, watches with WristHub open show the camera."),
      ...this.data.cameras.map((c) => el("details", { open: this.open.has("v" + c.id), ontoggle: (e) => this.remember("v" + c.id, e) },
        el("summary", {}, el("span", { class: "grow" }, c.name, el("small", {}, [c.door && "Opens a door", c.ring && "Doorbell"].filter(Boolean).join(", ") || "Picture only"))),
        ...pick(c, "door", "Door or lock it opens", "None", this.data.openers),
        ...pick(c, "ring", "Doorbell button", "Not a doorbell", this.data.buttons),
        c.live ? el("p", {}, c.live) : null)));
  }

  fullAccess() {
    return el("section", {},
      el("h2", {}, "Full access"),
      el("p", {}, "Home Assistant users. Their watch can control everything they can."),
      ...this.data.users.map((u) => el("details", { open: this.open.has("u" + u.id), ontoggle: (e) => this.remember("u" + u.id, e) },
        el("summary", {}, el("span", { class: "grow" }, u.name, el("small", {}, `${u.admin ? "Administrator" : "User"}, ${u.watches === 1 ? "1 watch" : u.watches + " watches"}`))),
        this.connect("pair_user", u.id, u.name),
        u.watches ? el("button", {
          class: "danger", onclick: () => confirm(`Sign out ${u.name}'s watches?`) && this.act({ action: "unpair_user", id: u.id }, "Signed out."),
        }, "Sign out watches") : null)));
  }

  connect(action, id, name) {
    const code = el("input", { type: "text", class: "code", id: "code-" + id, inputMode: "numeric", maxLength: 7, placeholder: "000 000", "aria-label": `Code on ${name}'s watch`, autocomplete: "off" });
    return el("div", {},
      el("p", {}, `On ${name}'s watch, open WristHub and tap Connect. Type the 6 numbers it shows.`),
      el("form", {
        onsubmit: (e) => {
          e.preventDefault();
          if (code.value.replace(/\D/g, "").length !== 6) return this.say("Enter the 6 numbers first.", "bad");
          this.act({ action, id, code: code.value }, `${name}'s watch is connected.`);
        },
      }, code, el("button", { type: "submit", class: "main" }, "Connect")));
  }

  remember(key, e) { e.target.open ? this.open.add(key) : this.open.delete(key); }
  dot(name, color) { return el("span", { class: "dot", "aria-hidden": "true", style: `background:${color}` }, name.slice(0, 1).toUpperCase()); }

  person(p) {
    const name = el("input", { type: "text", id: "name", value: p.name, maxLength: 24, "aria-label": "Name", onchange: () => name.value.trim() ? this.change(p.id, (c) => { c.name = name.value.trim(); }) : this.draw() });
    return el("div", {},
      el("section", {},
        el("div", { style: "display:flex;gap:12px;align-items:center" }, this.dot(p.name, COLORS[p.color]), name),
        el("div", { class: "colors", role: "group", "aria-label": "Color" }, ...Object.entries(COLORS).map(([k, v]) =>
          el("button", { id: "c-" + k, style: `background:${v}`, "aria-label": k, "aria-pressed": String(k === p.color), onclick: () => this.change(p.id, (c) => { c.color = k; }) }))),
        el("h3", {}, p.paired ? "Watch connected" : "Connect their watch"),
        this.connect("pair", p.id, p.name),
        el("div", { style: "display:flex;gap:8px;margin-top:16px;flex-wrap:wrap" },
          p.paired ? el("button", { onclick: () => confirm(`Disconnect ${p.name}'s watch?`) && this.act({ action: "unpair", id: p.id }, "Disconnected.") }, "Disconnect watch") : null,
          el("button", { class: "danger", onclick: () => confirm(`Remove ${p.name}? Their watch stops working at once.`) && this.act({ action: "remove", id: p.id }, "Removed.") }, "Remove person"))),
      el("section", {},
        el("div", { class: "device", style: "padding:0 0 12px" },
          el("label", { class: "grow", for: "siri" }, "Siri", el("small", {}, "Use what's switched on below by voice. Never opens doors or works the alarm.")),
          el("input", { type: "checkbox", class: "sw", id: "siri", checked: !!p.siri, onchange: (e) => this.change(p.id, (c) => { c.siri = e.target.checked; }) })),
        this.data.music?.players.length ? el("div", { class: "device", style: "padding:0 0 12px" },
          el("label", { class: "grow", for: "announce" }, "Announcements", el("small", {}, "Record a message on the watch and play it in the music rooms switched on below.")),
          el("input", { type: "checkbox", class: "sw", id: "announce", checked: !!p.announce, onchange: (e) => this.change(p.id, (c) => { c.announce = e.target.checked; }) })) : null,
        el("h2", {}, `What ${p.name} can use`),
        el("p", {}, "Switch on a room, or open it to pick devices. Anything marked \u201cOff by default\u201d needs its own switch, even when its room is on. A star puts it on their first screen (up to 10)."),
        ...this.data.rooms.map((room) => this.room(p, room))));
  }

  room(p, room) {
    const count = room.devices.filter((d) => allows(p, room, d)).length;
    const key = p.id + room.id;
    return el("details", { open: this.open.has(key), ontoggle: (e) => this.remember(key, e) },
      el("summary", {},
        el("span", { class: "grow" }, room.name, el("small", {}, count ? `${count} of ${room.devices.length} on` : "Off")),
        room.id && (p.rooms.includes(room.id) || room.devices.some((d) => !d.sensitive)) ? el("input", {
          type: "checkbox", class: "sw", id: "r-" + room.id, checked: p.rooms.includes(room.id), "aria-label": `Whole room: ${room.name}`,
          onclick: (e) => e.stopPropagation(), onchange: (e) => this.change(p.id, (c) => this.setRoom(c, room, e.target.checked)),
        }) : null),
      ...room.devices.map((d) => {
        const on = allows(p, room, d), star = p.favourites.includes(d.id);
        return el("div", { class: "device" },
          el("label", { class: "grow", for: "d-" + d.id }, d.name),
          d.sensitive ? el("span", { class: "tag" }, "Off by default") : null,
          on ? el("button", {
            class: "star", id: "s-" + d.id, "aria-pressed": String(star), "aria-label": `Show ${d.name} on their first screen`,
            onclick: () => !star && p.favourites.length >= 10 ? this.say("The first screen holds up to 10 devices. Remove one first.", "bad") : this.change(p.id, (c) => { c.favourites = star ? c.favourites.filter((x) => x !== d.id) : [...c.favourites, d.id]; }),
          }, star ? "\u2605" : "\u2606") : null,
          el("input", { type: "checkbox", class: "sw", id: "d-" + d.id, checked: on, onchange: (e) => this.change(p.id, (c) => this.setDevice(c, room, d, e.target.checked)) }));
      }));
  }
}

customElements.define("wristhub-panel", WristHubPanel);
