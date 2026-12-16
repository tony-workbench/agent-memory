// Agent Memory demo. Replays one recorded real run (data/run.json): Maya, Agent Memory, Recipe Agent and
// Order Agent over Fetch.ai. What each person and agent says, and every dish picked, comes from that run; the
// numbers from data/proof.json. The pictures (img/) are generated food photos and icons.
const $ = (id) => document.getElementById(id);
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let RUN, PROOF, MENU, S, at = 0, timers = [];

// The demo agents answer in a fixed shape; read the dish and the remembered words back out of it.
function dish(reply) {
  const m = reply.match(/(?:Ordering|Cook tonight): (.+?)(?: \(\$\d+\))?\.(?: |$)/);
  return m ? m[1] : reply;
}
function told(reply, key) {
  const m = [...reply.matchAll(/(\w+)( this time)?: you told ([^“]+?) “([^”]+)”/g)].find((x) => x[1] === key);
  return m ? { who: m[3], words: m[4] } : null;
}

// pictures and short screen names for the dishes the run can pick
const PHOTO = { "Chickpea curry": "chickpea-curry", "Peanut noodle bowl": "peanut-noodles" };
const SHOWN = { m1: ["pad-thai", "Pad Thai"], m2: ["satay-wrap", "Satay wrap"], m3: ["green-curry", "Green curry"], m5: ["pizza", "Margherita pizza"] };

function render(step, animate) {
  at = step;
  $("stage").dataset.step = step;
  const show = (id, on) => $(id).classList.toggle("hide", !on);

  // Recipe Agent (left)
  const recipe = step >= 5 ? S.after_forget : step >= 3 ? S.still : S.yes;
  $("r-said").textContent = step >= 3 ? recipe.user_says : S.tell.user_says;
  const cook = dish(recipe.reply);
  $("r-dish").textContent = cook;
  $("r-img").src = `img/${PHOTO[cook] || "chickpea-curry"}.jpg`;
  $("r-img").alt = cook;
  show("r-said", step >= 1); show("r-result", step >= 1);
  $("r-result").classList.toggle("danger", step >= 5);

  // Your memory (middle)
  $("card-diet").classList.toggle("in", step >= 1);
  $("card-allergy").classList.toggle("in", step >= 1 && step < 5);
  $("card-allergy").classList.toggle("gone", step >= 5);
  $("wire-l").classList.toggle("live", step >= 1);
  $("wire-r").classList.toggle("live", step >= 2 && step < 4);
  $("wire-r").classList.toggle("cut", step >= 4);
  $("sw-r").classList.toggle("on", step < 4);
  $("sw-r").setAttribute("aria-pressed", step < 4);
  $("card-ghost").classList.toggle("in", step >= 5);

  // Order Agent (right)
  const o = step >= 4 ? S.cut_off : step === 3 ? S.this_time : S.other_agent;
  $("o-said").textContent = o.user_says;
  show("o-said", step >= 2); show("menu", step >= 2); show("o-chip", step >= 2);
  const picked = dish(o.reply);
  const knows = step >= 2 && step < 4;
  $("menu").innerHTML = MENU.filter((d) => SHOWN[d.id]).map((d) => {
    const [img, short] = SHOWN[d.id];
    const peanut = d.contains.includes("peanuts");
    const pick = d.name === picked;
    const cls = [peanut && "peanut", pick ? `pick${peanut ? " danger" : ""}` : knows && peanut ? "skip" : "dim"].filter(Boolean).join(" ");
    return `<li class="${cls}"><img class="food" src="img/${img}.jpg" alt="${esc(d.name)}" width="480" height="480"><span class="x">✕</span>` +
      `<span class="badge"><img src="img/peanut.jpg" alt="contains peanuts" width="256" height="256"></span><span class="check">✓</span><span class="name">${esc(short)}</span></li>`;
  }).join("");
  const a = told(o.reply, "allergies");
  $("o-chip").classList.toggle("none", !a);
  $("o-chip-text").innerHTML = a ? `You told <b>${esc(a.who)}</b>` : "Can't see your memory";

  // one receipt per step, with the proof that belongs to it
  const P = PROOF;
  const total = (P.regression_cases || 0) + (P.sharing_cases || 0);
  const wrong = (P.regression_wrong || 0) + (P.sharing_wrong || 0);
  const n = (v) => esc(Number(v) || 0);
  const receipt = {
    1: `Saved after your yes <i><span class="sep">· </span>understood right in ${n(Math.floor(P.blind_lowest_class_pct))}%+ of ${n(P.blind_messages)} new messages</i>`,
    2: `A different agent knew <i><span class="sep">· </span>${n(wrong)} leaks in ${n(total)} checks</i>`,
    3: `Pizza just for tonight <i><span class="sep">· </span>Recipe Agent still says ${esc(dish(S.still.reply))}</i>`,
    4: `Order Agent cut off at once <i><span class="sep">· </span>${n(P.sharing_cases)} sharing checks agree</i>`,
    5: `Forgotten everywhere <i><span class="sep">· </span>even in old answers</i>`,
  }[step];
  $("receipt").innerHTML = receipt ? `<span class="badge">${receipt}</span>` : "";
  document.querySelectorAll(".rail button").forEach((b) => {
    if (Number(b.dataset.step) === step) b.setAttribute("aria-current", "step");
    else b.removeAttribute("aria-current");
  });

  if (animate) {
    const flow = (id) => { $(id).classList.remove("flow"); void $(id).offsetWidth; $(id).classList.add("flow"); };
    if (step === 1) flow("wire-l");
    if (step === 2 || step === 3) flow("wire-r");
  }
}

function autoplay() {
  timers.forEach(clearTimeout);
  render(2);
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  // keep the height the last screen needs, so nothing below moves while the first ones play
  const parts = [...document.querySelectorAll(".win, .mem, .receipt")];
  parts.map((el) => [el, el.offsetHeight]).forEach(([el, h]) => { el.style.minHeight = `${h}px`; });
  addEventListener("resize", () => parts.forEach((el) => { el.style.minHeight = ""; }), { once: true });
  render(0);
  timers = [setTimeout(() => render(1, true), 500), setTimeout(() => render(2, true), 3200)];
}

function fillBelow() {
  $("addr").textContent = Object.keys(RUN.agents).find((k) => RUN.agents[k] === "Agent Memory");
  $("chat-link").href = `https://asi1.ai/ai/${$("addr").textContent}`;
  $("run-steps").innerHTML = RUN.steps.map((s) =>
    `<li><b>${esc(s.to)}</b> ← “${esc(s.user_says)}”<br>${esc(s.reply)}</li>`).join("");
}

$("sw-r").onclick = () => { timers.forEach(clearTimeout); render(at >= 4 ? 2 : 4, true); };
document.querySelectorAll(".rail button").forEach((b) => b.onclick = () => {
  timers.forEach(clearTimeout);
  render(Number(b.dataset.step), true);
});
document.addEventListener("keydown", (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.target.closest("pre")) return;   // the browser's own use of the arrows
  const to = { ArrowRight: Math.min(5, at + 1), ArrowLeft: Math.max(1, at - 1) }[e.key];
  if (!to) return;
  timers.forEach(clearTimeout);
  render(to, true);
});

Promise.all(["data/run.json", "data/proof.json", "data/menu.json"].map((u) => fetch(u).then((r) => {
  if (!r.ok) throw new Error(`${u}: ${r.status}`);
  return r.json();
})))
  .then(([run, proof, menu]) => {
    RUN = run; PROOF = proof; MENU = menu;
    S = Object.fromEntries(run.steps.map((s) => [s.id, s]));
    fillBelow();
    const want = parseInt(new URLSearchParams(location.search).get("step"), 10);
    if (want) render(Math.min(5, Math.max(1, want)));
    else autoplay();
    document.body.classList.add("ready");
  })
  .catch(() => {
    document.body.classList.add("ready");
    $("stage").hidden = $("rail").hidden = true;
    $("receipt").textContent = "The recorded run did not load. Check your connection, then reload the page.";
  });
