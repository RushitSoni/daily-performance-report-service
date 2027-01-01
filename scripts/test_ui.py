"""One-row-at-a-time test page for scripts/test_set.json.

    python scripts\\test_ui.py      then open http://127.0.0.1:8010

The JSON file and the prompt are read again on every request, so edits need no restart.
"""
import hashlib, importlib, json, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from app import config
from app.llm import client, worksplit as w

CASES = HERE / "test_set.json"
SAVED = ROOT / "test_results" / "ui_results.json"
lock = threading.Lock()  # one model call at a time
original_ask = client.ask

def key(r): return "|".join((r["department"], r.get("task", ""), r["activity"]))
def tag(): return hashlib.sha1(f"{w.PROMPT}{config.MODEL}".encode()).hexdigest()[:8]
def read(path, default): return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default

def ask(r):
    about = {}
    def record(system, data, model, reject=None):
        out = original_ask(system, data, model, reject=reject)
        for o in out or []: about[o["id"]] = o.get("about", "")
        return out
    client.ask = record
    item = dict(key=(r["department"], r.get("task", ""), r["activity"]), note=r.get("task_note", ""),
                product=r.get("company_project", ""), before=r.get("before", ""), after=r.get("after", ""))
    start = time.time()
    if not w._label([item]) or not about:
        raise RuntimeError("The model gave no answer. Check that Ollama is running.")
    return dict(got=w._cache[item["key"]], about=next(iter(about.values())),
                seconds=round(time.time() - start), tag=tag())

PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Classification tests</title>
<style>
:root{color-scheme:light dark;--bg:#fff;--fg:#1c2430;--line:#d5dbe3;--head:#eef1f5;--ok:#d9f2e0;--bad:#fbdcdc}
@media(prefers-color-scheme:dark){:root{--bg:#171b21;--fg:#e4e8ee;--line:#353d48;--head:#222831;--ok:#1d4029;--bad:#55262a}}
body{margin:16px;font:14px/1.4 system-ui,sans-serif;background:var(--bg);color:var(--fg)}
table{border-collapse:collapse;width:100%}td,th{border:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{position:sticky;top:0;background:var(--head)}td.a{max-width:460px;overflow-wrap:anywhere}
.ok{background:var(--ok)}.bad{background:var(--bad)}button,input,select{font:inherit;padding:4px 10px}small{opacity:.7}
@page{size:A4 landscape;margin:10mm}
@media print{:root{--bg:#fff;--fg:#000;--line:#999;--head:#eee;--ok:#d9f2e0;--bad:#fbdcdc}
*{print-color-adjust:exact;-webkit-print-color-adjust:exact}body{margin:0;font-size:10px}
p,button,td:nth-child(5),th:nth-child(5){display:none}th{position:static}tr{break-inside:avoid}}
</style>
<h2>Classification tests</h2>
<div id="info"></div>
<p><input id="q" placeholder="Search" aria-label="Search"> <select id="f" aria-label="Filter"><option value="all">All rows</option>
<option value="new">Not tested</option><option value="bad">Wrong</option><option value="ok">Correct</option></select>
<button id="reload">Reload JSON</button> <button onclick="window.print()">Download PDF</button> <b id="sum"></b> <span id="msg" role="alert"></span></p>
<table><thead><tr><th>#<th>Activity<th>Department<th>Expected<th>Test<th>Model said<th>Result<th>Model's topic</tr></thead><tbody id="b"></tbody></table>
<script>
let rows=[],tag="",busy={};
const $=id=>document.getElementById(id);
const state=r=>!r.res?"new":r.res.got===r.expected?"ok":"bad";
function cell(tr,text){const td=tr.insertCell();td.textContent=text;return td}
function draw(){
 const q=$("q").value.toLowerCase(),f=$("f").value;$("b").textContent="";
 rows.forEach((r,i)=>{
  if(f!=="all"&&state(r)!==f)return;
  if(!(r.activity+r.department+r.category).toLowerCase().includes(q))return;
  const tr=$("b").insertRow();cell(tr,i+1);
  const a=cell(tr,"");a.className="a";a.append(r.activity);
  const d=document.createElement("details"),s=document.createElement("summary"),info=document.createElement("small");
  s.textContent=r.category||"context";info.style.whiteSpace="pre-line";
  info.textContent=["task","task_note","company_project","before","after"].map(k=>k+": "+(r[k]||"-")).join("\\n");
  d.append(s,info);a.append(d);
  cell(tr,r.department);cell(tr,r.expected);
  const btn=document.createElement("button");btn.textContent=busy[r.key]?"Asking...":r.res?"Ask again":"Ask model";
  btn.disabled=!!busy[r.key];btn.onclick=()=>test(r);cell(tr,"").append(btn);
  cell(tr,r.res?r.res.got+" ("+r.res.seconds+"s)":"");
  const st=state(r),res=cell(tr,st==="new"?"":st==="ok"?"Correct":"Wrong");res.className=st==="new"?"":st;
  if(r.res&&r.res.tag!==tag)res.append(" (old prompt)");
  cell(tr,r.res?r.res.about:"");
 });
 const now=rows.filter(r=>r.res&&r.res.tag===tag),ok=now.filter(r=>state(r)==="ok").length;
 $("info").textContent=new Date().toLocaleString()+". "+now.length+" tested, "+ok+" correct, "+(now.length-ok)+" wrong, of "+rows.length+" rows.";
 $("sum").textContent=rows.length+" rows. Current prompt: "+now.length+" tested, "+ok+" correct, "+(now.length-ok)+" wrong.";
}
async function call(url,body){
 const res=await fetch(url,body&&{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
 const data=await res.json();if(!res.ok)throw new Error(data.error);return data;
}
async function load(){try{const d=await call("/cases");rows=d.rows;tag=d.tag;$("msg").textContent="";draw()}catch(e){$("msg").textContent=e.message}}
async function test(r){
 busy[r.key]=1;$("msg").textContent="";draw();
 try{const res=await call("/ask",{key:r.key});tag=res.tag;(rows.find(x=>x.key===r.key)||r).res=res}
 catch(e){$("msg").textContent=e.message}
 delete busy[r.key];draw();
}
$("q").oninput=$("f").onchange=draw;$("reload").onclick=load;load();
</script>"""

class Handler(BaseHTTPRequestHandler):
    def send(self, body, status=200, kind="application/json"):
        data = (body if isinstance(body, str) else json.dumps(body)).encode("utf-8", "replace")
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/": return self.send(PAGE, kind="text/html")
        if self.path != "/cases": return self.send({"error": "Not found"}, 404)
        try:
            with lock: importlib.reload(w)
            saved = read(SAVED, {})
            rows = [dict(r, key=key(r), res=saved.get(key(r))) for r in read(CASES, [])]
            self.send(dict(rows=rows, tag=tag()))
        except Exception as e:
            self.send({"error": f"Could not load: {e}"}, 500)

    def do_POST(self):
        if self.path != "/ask" or self.headers.get("Content-Type") != "application/json":
            return self.send({"error": "Not found"}, 404)
        try:
            wanted = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["key"]
            with lock:
                importlib.reload(w)  # picks up prompt edits and clears the label cache
                row = next((r for r in read(CASES, []) if key(r) == wanted), None)
                if not row: raise RuntimeError("Row not found. Click Reload JSON.")
                result = ask(row)
                saved = read(SAVED, {})
                saved[wanted] = result
                SAVED.parent.mkdir(exist_ok=True)
                SAVED.write_text(json.dumps(saved, indent=1), encoding="utf-8")
            self.send(result)
        except Exception as e:
            self.send({"error": str(e)}, 500)

    def log_message(self, *args): pass

if __name__ == "__main__":
    print("Open http://127.0.0.1:8010  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", 8010), Handler).serve_forever()
