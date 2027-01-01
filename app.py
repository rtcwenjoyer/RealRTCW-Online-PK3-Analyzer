#!/usr/bin/env python3
"""RealRTCW Resource Finder 2.1 — fixed repository list, API cache and 429 cooldown."""
import json, os, urllib.parse, urllib.request, urllib.error, time, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8080"))
API = "https://api.github.com"
UA = "RealRTCW-Resource-Finder/2.1"
CACHE_TTL = 15 * 60
MAX_RESULTS = 250
REPOSITORIES = [
    ("wolfetplayer", "RealRTCW", "RealRTCW"),
    ("iortcw", "iortcw", "ioRTCW engine"),
    ("id-Software", "RTCW-SP", "Original RTCW single-player source"),
    ("id-Software", "RTCW-MP", "Original RTCW multiplayer source"),
    ("id-Software", "Enemy-Territory", "Enemy Territory source"),
    ("etlegacy", "etlegacy", "ET:Legacy engine and assets"),
]
SOURCE_EXTS = {".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".inl", ".asm", ".s"}
GRAPHICS_EXTS = {".glsl", ".vert", ".frag", ".geom", ".tesc", ".tese", ".shader", ".material",
                 ".tga", ".dds", ".png", ".jpg", ".jpeg", ".ktx"}
MODEL_EXTS = {".md3", ".mdc", ".mdr", ".md5mesh", ".md5anim", ".obj", ".ase", ".bsp", ".map", ".aas"}
ARCHIVE_EXTS = {".pk3", ".zip"}
ALLOWED = SOURCE_EXTS | GRAPHICS_EXTS | MODEL_EXTS | ARCHIVE_EXTS
LABELS = {
    "source": "Исходники", "graphics": "Графика / шейдеры",
    "models": "Модели / карты", "archives": "PK3 / архивы"
}
CACHE = {}
CACHE_LOCK = threading.Lock()
RATE_LOCK = threading.Lock()
RATE_LIMIT_UNTIL = 0

PAGE = r"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>RealRTCW Resource Finder</title>
<style>
*{box-sizing:border-box}body{margin:0;padding:22px;background:#0d1420;color:#e8eef7;font:15px Arial,sans-serif}
main{max-width:980px;margin:auto}h1{color:#8ecbff}section{background:#172333;border:1px solid #30445c;border-radius:13px;padding:18px;margin:17px 0}
input{width:100%;padding:12px;border:1px solid #52677f;border-radius:8px;background:#0b1420;color:white;margin:8px 0}
button{padding:12px 17px;border:0;border-radius:8px;background:#287bc5;color:white;font-weight:bold;cursor:pointer}
button:disabled{opacity:.5}.tabs{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
.tab{background:#26384d}.tab.active{background:#287bc5}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0a111a;padding:14px;border-radius:9px;min-height:120px}
.muted{color:#aab8ca;font-size:13px;line-height:1.5}
</style></head><body><main>
<h1>RealRTCW Project Resource Finder 2.1</h1>
<p class="muted">Поиск исходников и ресурсов в заранее известных публичных репозиториях. Без GitHub Search API.</p>
<section><h2>Поиск файлов</h2>
<form id="f"><input name="query" value="RealRTCW" placeholder="Название проекта" required>
<div class="tabs">
<button type="button" class="tab active" data-kind="all">Всё</button>
<button type="button" class="tab" data-kind="source">Исходники</button>
<button type="button" class="tab" data-kind="graphics">Графика и шейдеры</button>
<button type="button" class="tab" data-kind="models">Модели и карты</button>
<button type="button" class="tab" data-kind="archives">PK3 и архивы</button>
</div><input type="hidden" name="kind" value="all">
<button id="go">Проверить репозитории</button>
</form>
<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:10px">
<button type="button" id="copy" disabled>📋 Скопировать результаты</button>
<span id="copyStatus" class="muted" aria-live="polite"></span>
</div>
<pre id="out">Выбери категорию и нажми «Проверить репозитории».</pre></section>
<section><h2>Как работает поиск</h2>
<p class="muted">Проверяются напрямую RealRTCW, ioRTCW, RTCW-SP, RTCW-MP, Enemy Territory и ET:Legacy. Результаты кэшируются на 15 минут. При ограничении GitHub сайт остановится и покажет причину, а не будет отправлять повторные запросы.</p>
</section></main>
<script>
const form=document.getElementById('f'),out=document.getElementById('out'),go=document.getElementById('go');
const copy=document.getElementById('copy'),copyStatus=document.getElementById('copyStatus');
document.querySelectorAll('.tab').forEach(b=>b.onclick=()=>{
 document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));b.classList.add('active');
 form.elements.kind.value=b.dataset.kind;
});
form.onsubmit=async e=>{e.preventDefault();go.disabled=true;copy.disabled=true;copyStatus.textContent='';out.textContent='Проверяю известные репозитории GitHub…';
 try{let r=await fetch('/search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(new FormData(form).entries()))});
 let j=await r.json();out.textContent=j.text||j.error||'Пустой ответ';copy.disabled=!out.textContent.trim();}
 catch(x){out.textContent='Ошибка соединения: '+x;copy.disabled=false;}
 finally{go.disabled=false;}};
copy.onclick=async()=>{
 const text=out.textContent;
 try{
  if(navigator.clipboard && window.isSecureContext){await navigator.clipboard.writeText(text);}
  else{
   const area=document.createElement('textarea');area.value=text;area.style.position='fixed';area.style.opacity='0';
   document.body.appendChild(area);area.select();
   const ok=document.execCommand('copy');area.remove();
   if(!ok)throw new Error('Копирование не поддерживается браузером');
  }
  copyStatus.textContent='Скопировано!';
 }catch(err){copyStatus.textContent='Не удалось скопировать. Выдели текст результатов вручную.';}
};
</script></body></html>"""

class GitHubError(Exception):
    def __init__(self, status, message, retry_after=0):
        self.status=status; self.message=message; self.retry_after=retry_after
        super().__init__(f"HTTP {status}: {message}")

def api_get(url):
    global RATE_LIMIT_UNTIL
    with RATE_LOCK:
        remaining = RATE_LIMIT_UNTIL - time.time()
    if remaining > 0:
        raise GitHubError(429, f"локальная пауза после лимита GitHub. Подождите примерно {int(remaining)+1} сек.", remaining)
    req=urllib.request.Request(url,headers={
        "Accept":"application/vnd.github+json","User-Agent":UA,
        "X-GitHub-Api-Version":"2022-11-28"
    })
    try:
        with urllib.request.urlopen(req,timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body=e.read().decode("utf-8","replace")[:700]
        retry=0
        try: retry=int(e.headers.get("Retry-After","0"))
        except: pass
        if e.code in (403,429):
            wait=max(retry,300)
            with RATE_LOCK: RATE_LIMIT_UNTIL=time.time()+wait
            raise GitHubError(e.code,body,wait)
        raise GitHubError(e.code,body,retry)

def classify(path):
    ext=os.path.splitext(path.lower())[1]
    if ext in SOURCE_EXTS:return "source"
    if ext in GRAPHICS_EXTS:return "graphics"
    if ext in MODEL_EXTS:return "models"
    if ext in ARCHIVE_EXTS:return "archives"
    return None

def repo_tree(owner,repo):
    meta=api_get(f"{API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}")
    branch=meta.get("default_branch") or "master"
    tree=api_get(f"{API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}/git/trees/{urllib.parse.quote(branch)}?recursive=1")
    return meta,tree

def run_search(query,kind):
    now=time.time()
    cache_key=(query.lower(),kind)
    with CACHE_LOCK:
        cached=CACHE.get(cache_key)
        if cached and now-cached[0]<CACHE_TTL:
            return cached[1]+"\n\n(Результат из кэша; повторный запрос к GitHub не выполнялся.)"
    results=[]; lines=[]; checked=0; errors=[]; truncated=[]
    for owner,repo,description in REPOSITORIES:
        full=f"{owner}/{repo}"
        try:
            meta,tree=repo_tree(owner,repo)
            checked+=1
            if tree.get("truncated"): truncated.append(full)
            entries=tree.get("tree",[])
            count=0
            for item in entries:
                if item.get("type")!="blob":continue
                path=item.get("path","")
                cat=classify(path)
                if not cat or (kind!="all" and cat!=kind):continue
                if query.lower() not in ("", "all", "realrtcw", "rtcw", "wolfenstein"):
                    hay=(full+" "+path+" "+description).lower()
                    if query.lower() not in hay:continue
                html_url=f"https://github.com/{owner}/{repo}/blob/{urllib.parse.quote(meta.get('default_branch') or 'master',safe='')}/{urllib.parse.quote(path,safe='/')}"
                results.append((cat,full,path,item.get("size",0),html_url))
                count+=1
            lines.append(f"• {full} — найдено: {count} файлов")
        except GitHubError as e:
            errors.append(f"{full}: GitHub HTTP {e.status}: {e.message}")
            if e.status in (403,429):break
        except Exception as e:
            errors.append(f"{full}: {type(e).__name__}: {e}")
    order={"source":0,"graphics":1,"models":2,"archives":3}
    results.sort(key=lambda x:(order[x[0]],x[1].lower(),x[2].lower()))
    title=[f"ПОИСК ФАЙЛОВ REALRTCW / RTCW 2.1",f"Запрос: {query}",f"Категория: {kind}",f"Проверено репозиториев: {checked} из {len(REPOSITORIES)}",""]
    title.extend(lines)
    if truncated:title.append("\nGitHub сообщил об обрезанном дереве: "+", ".join(truncated))
    if errors:
        title.append("\nОШИБКИ:")
        title.extend("• "+e for e in errors)
    title.append(f"\nВсего найдено файлов: {len(results)}")
    for cat,repo,path,size,url in results[:MAX_RESULTS]:
        title.append(f"\n[{LABELS[cat]}] {repo}/{path} ({size:,} байт)\n{url}")
    if len(results)>MAX_RESULTS:title.append(f"\nПоказаны первые {MAX_RESULTS} из {len(results)}.")
    if not results and not errors:title.append("\nПодходящих файлов в проверенных репозиториях не обнаружено.")
    if errors and any("HTTP 403" in x or "HTTP 429" in x for x in errors):
        title.append("\nGitHub временно ограничил запросы. Не нажимай поиск повторно; подожди паузу, указанную в сообщении.")
    output="\n".join(title)
    with CACHE_LOCK:CACHE[cache_key]=(time.time(),output)
    return output

class Handler(BaseHTTPRequestHandler):
    def send_json(self,status,obj):
        raw=json.dumps(obj,ensure_ascii=False).encode("utf-8")
        self.send_response(status);self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        path=urllib.parse.urlparse(self.path).path
        if path=="/favicon.ico":self.send_response(204);self.end_headers();return
        if path not in ("/","/index.html"):self.send_error(404);return
        raw=PAGE.encode("utf-8");self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Length",str(len(raw)))
        self.end_headers();self.wfile.write(raw)
    def do_POST(self):
        try:
            if urllib.parse.urlparse(self.path).path!="/search":
                self.send_json(404,{"error":"Неизвестный адрес."});return
            n=int(self.headers.get("Content-Length","0"))
            if n<1 or n>100000:raise ValueError("Некорректный запрос.")
            data=json.loads(self.rfile.read(n).decode("utf-8"))
            query=str(data.get("query","RealRTCW")).strip()[:80]
            kind=str(data.get("kind","all"))
            if kind not in ("all","source","graphics","models","archives"):kind="all"
            self.send_json(200,{"text":run_search(query,kind)})
        except GitHubError as e:
            self.send_json(200,{"text":f"GitHub временно ограничил запросы (HTTP {e.status}).\n{e.message}\nПодожди несколько минут перед новой попыткой."})
        except Exception as e:self.send_json(400,{"error":f"{type(e).__name__}: {e}"})
    def log_message(self,fmt,*args):print("%s - %s"%(self.address_string(),fmt%args))

if __name__=="__main__":
    print(f"RealRTCW Resource Finder 2.1 listening on {HOST}:{PORT}")
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
