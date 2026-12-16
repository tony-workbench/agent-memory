"""Live stage panel: one user's memory in the middle, their agents around it, a dot on every read or write.

    AGENT_MEMORY_DB=agent_memory.db PANEL_USER=agent1... KNOWN_AGENTS='{"agent1...": "Recipe Agent"}' python scripts/panel.py
    then open http://127.0.0.1:8110

Shows one user (PANEL_USER, their address). Reads the SQLite file read-only, escapes every
stored text before showing it, and serves only on this computer.
"""
import json
import os
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = os.environ.get("AGENT_MEMORY_DB", "agent_memory.db")
NAMES = json.loads(os.environ.get("KNOWN_AGENTS", "{}"))
PORT = int(os.environ.get("PANEL_PORT", "8110"))
USER = os.environ.get("PANEL_USER", "")
SPACE = "user:" + USER
HEADERS = {   # the page's own script and style are inside it, so they are allowed inline; nothing else loads
    "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def name(addr: str | None) -> str | None:
    return NAMES.get(addr, addr[:10] + "…" + addr[-4:] if addr and len(addr) > 16 else addr)


def show(v: str | dict) -> str:
    v = json.loads(v) if isinstance(v, str) else v
    return f"${v['amount']:g}" if "amount" in v else v.get("text", "")


def state() -> dict:
    """The user's shared values now, who may see them, and the latest reads and writes."""
    with closing(sqlite3.connect(f"file:{DB}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        cards, forgotten = {}, []
        for r in db.execute("SELECT key, value, deleted, writer FROM versions WHERE caller=? AND scope='profile' "
                            "ORDER BY seq", (SPACE,)):
            if r["deleted"]:
                cards.pop(r["key"], None)
                forgotten.append(r["key"])
            elif r["value"] is not None:   # a value a forget erased has no text left; its tombstone follows
                cards[r["key"]] = {"key": r["key"], "value": show(r["value"]), "told": name(r["writer"])}
                forgotten = [k for k in forgotten if k != r["key"]]
        grants = {}
        for g in db.execute("SELECT agent, can_write FROM grants WHERE user=?", (USER,)):
            grants.setdefault(g["agent"], []).append(g["can_write"])
        agents = {a: {"id": a, "name": name(a), "on": any(w >= 0 for w in ws)} for a, ws in grants.items() if a != "*"}
        events = []
        for r in db.execute("SELECT seq, writer, key FROM versions WHERE caller=? ORDER BY seq DESC LIMIT 20", (SPACE,)):
            if r["writer"] and r["writer"] != USER:
                events.append({"seq": r["seq"], "agent": r["writer"], "kind": "write", "key": r["key"]})
        for r in db.execute("SELECT seq, caller, returned FROM requests WHERE user=? ORDER BY seq DESC LIMIT 20", (USER,)):
            keys = [i["key"] for i in json.loads(r["returned"]) if i.get("shared")]
            events.append({"seq": r["seq"], "agent": r["caller"], "kind": "read" if keys else "none", "key": ", ".join(keys)})
        for e in events:
            agents.setdefault(e["agent"], {"id": e["agent"], "name": name(e["agent"]), "on": False})
    return {"cards": list(cards.values()), "forgotten": forgotten, "agents": list(agents.values()),
            "events": sorted(events, key=lambda e: -e["seq"])[:20]}


PAGE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><meta name=color-scheme content=dark><title>Agent Memory, live</title>
<style>
body{margin:0;background:#0b0d10;color:#ecebe6;font:18px/1.4 Inter,-apple-system,sans-serif;min-height:100vh;display:flex;flex-direction:column;align-items:center}
h1{margin:40px 0 34px;font-size:48px;letter-spacing:-.03em}h1 em{font-style:normal;color:#2dd4bf}
.hub{display:grid;grid-template-columns:260px 120px 290px 120px 260px;align-items:center}
.col,.lines{display:flex;flex-direction:column;gap:40px}
.ag{background:#14171c;border:1px solid #2a2f37;border-radius:14px;padding:16px 18px;font-weight:600;font-size:20px;transition:opacity .3s,border-color .3s,box-shadow .3s;height:58px}
.ag small{display:block;font-weight:400;color:#8b909a;font-size:14px;margin-top:2px}
.ag.off{opacity:.45}.ag.hit{border-color:#2dd4bf;box-shadow:0 0 30px -8px #2dd4bf}.ag.miss{border-color:#f87171;box-shadow:0 0 30px -8px #f87171}
.ln{position:relative;height:2px;background:#2a2f37;margin:44px 0}.ln.on{background:#2dd4bf}
.ln.off{background:repeating-linear-gradient(90deg,#2a2f37 0 6px,transparent 6px 12px)}
.p{position:absolute;top:-5px;width:12px;height:12px;border-radius:50%;background:#2dd4bf}
.left .p.in,.right .p.out{animation:r 1s ease-in-out forwards}.left .p.out,.right .p.in{animation:l 1s ease-in-out forwards}
@keyframes r{from{left:0}to{left:calc(100% - 12px)}}@keyframes l{from{left:calc(100% - 12px)}to{left:0}}
.mem{background:radial-gradient(circle at 50% 30%,#12302d,#14171c 70%);border:1px solid #1d6b62;border-radius:22px;padding:18px;min-height:240px;display:flex;flex-direction:column;gap:12px;box-shadow:0 0 70px -20px #2dd4bf}
.mt{text-align:center;color:#2dd4bf;font-size:14px;letter-spacing:.08em;text-transform:uppercase}
.card{background:#1b1f26;border:1px solid #2a2f37;border-radius:12px;padding:10px 14px;transition:border-color .3s,box-shadow .3s}
.card b{display:block;font-size:12px;color:#8b909a;font-weight:500;text-transform:uppercase;letter-spacing:.06em}
.card span{font-size:22px;font-weight:700}.card i{display:block;font-style:normal;font-size:13px;color:#8b909a}
.card.flash{border-color:#2dd4bf;box-shadow:0 0 24px -6px #2dd4bf}.card.ghost{border-style:dashed;background:none}
.card.ghost span{color:#8b909a;text-decoration:line-through;text-decoration-color:#f87171;font-weight:500}
@media (prefers-reduced-motion: reduce){*{animation:none!important;transition:none!important}}
</style>
<h1>Tell one agent. <em>Watch the others know.</em></h1>
<div class=hub><div class=col id=L></div><div class="lines left" id=LL></div><div class=mem id=M></div><div class="lines right" id=RL></div><div class=col id=R></div></div>
<script>
const esc=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=i=>document.getElementById(i);let last=null,shown='';
async function tick(){let d;
 try{const r=await fetch('state');if(!r.ok)throw 0;d=await r.json()}catch{$('M').innerHTML='<div class=mt>Your memory</div><p>The memory file could not be read. Check AGENT_MEMORY_DB and that the panel is running.</p>';shown='';return}
 const layout=JSON.stringify([d.agents,d.cards,d.forgotten]);
 if(layout!==shown){shown=layout;
  const half=Math.ceil(d.agents.length/2),sides=[d.agents.slice(0,half),d.agents.slice(half)];
  [['L','LL'],['R','RL']].forEach(([c,l],k)=>{
   $(c).innerHTML=sides[k].map((a,i)=>`<div class="ag ${a.on?'':'off'}" data-a="${esc(a.id)}">${esc(a.name)}<small>${a.on?'shared':'not shared'}</small></div>`).join('');
   $(l).innerHTML=sides[k].map(a=>`<div class="ln ${a.on?'on':'off'}" data-l="${esc(a.id)}"></div>`).join('')});
  $('M').innerHTML='<div class=mt>Your memory</div>'+d.cards.map(c=>`<div class=card data-k="${esc(c.key)}"><b>${esc(c.key)}</b><span>${esc(c.value)}</span><i>told to ${esc(c.told)}</i></div>`).join('')
   +d.forgotten.map(k=>`<div class="card ghost"><b>${esc(k)}</b><span>forgotten</span></div>`).join('');}
 const fresh=last===null?[]:d.events.filter(e=>e.seq>last).reverse();
 last=Math.max(last??0,...d.events.map(e=>e.seq),0);
 fresh.forEach((e,i)=>setTimeout(()=>pulse(e),i*900));}
const find=(attr,v)=>[...document.querySelectorAll(`[${attr}]`)].find(n=>n.getAttribute(attr)===v);
function pulse(e){const a=find('data-a',e.agent),l=find('data-l',e.agent);if(!a||!l)return;
 a.querySelector('small').textContent=e.kind==='write'?'wrote '+e.key:e.kind==='read'?'read '+e.key:'got nothing';
 a.classList.add(e.kind==='none'?'miss':'hit');setTimeout(()=>a.classList.remove('hit','miss'),1600);
 if(e.kind==='none')return;const p=document.createElement('span');p.className='p '+(e.kind==='write'?'in':'out');l.appendChild(p);setTimeout(()=>p.remove(),1100);
 (e.key||'').split(', ').forEach(k=>{const c=find('data-k',k);if(c){c.classList.add('flash');setTimeout(()=>c.classList.remove('flash'),1200)}})}
tick();setInterval(tick,1000);
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        # Only pages opened on this computer: a site that points its own name at 127.0.0.1 is refused.
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            self.send_error(403)
            return
        status, body, kind = 200, PAGE.encode(), "text/html; charset=utf-8"
        if self.path.startswith("/state"):
            kind = "application/json"
            try:
                body = json.dumps(state()).encode()
            except sqlite3.Error as e:
                print(f"cannot read {DB}: {e}", file=sys.stderr)
                status, body = 500, b'{"error": "the memory file could not be read"}'
        self.send_response(status)
        for k, v in HEADERS.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a) -> None:
        pass


if __name__ == "__main__":
    print(f"http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
