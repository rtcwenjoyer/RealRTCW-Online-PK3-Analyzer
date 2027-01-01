#!/usr/bin/env python3
"""RealRTCW Project Resource Finder: source code, shaders, models, textures and PK3."""
import json, os, urllib.parse, urllib.request, urllib.error, socket, ipaddress
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8080"))
API = "https://api.github.com"
UA = "RealRTCW-Project-Resource-Finder/2.0"
MAX_REPOS = 12
MAX_DIRS_PER_REPO = 120

PAGE = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RealRTCW Project Resource Finder</title>
<style>
*{box-sizing:border-box}body{margin:0;padding:22px;background:#0d1420;color:#e8eef7;font:15px Arial,sans-serif}
main{max-width:1000px;margin:auto}h1{color:#8ecbff;margin-bottom:5px}.muted{color:#aab8ca}
section{background:#172333;border:1px solid #30445c;border-radius:13px;padding:18px;margin:17px 0}
input{width:100%;padding:13px;border:1px solid #52677f;border-radius:8px;background:#0b1420;color:white;margin:8px 0}
button{border:0;border-radius:8px;padding:12px 17px;background:#287bc5;color:white;font-weight:bold;cursor:pointer}
button:disabled{opacity:.55}.tabs{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
.tab{background:#26384d}.tab.active{background:#287bc5}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0a111a;padding:14px;border-radius:9px;min-height:100px}
a{color:#8ecbff;overflow-wrap:anywhere}.hint{font-size:13px;color:#aab8ca;line-height:1.5}
</style></head><body><main>
<h1>RealRTCW Project Resource Finder</h1>
<p class="muted">Поиск исходников движка и игровых ресурсов в публичных GitHub-репозиториях.</p>
<section>
<h2>Поиск файлов проекта</h2>
<form id="searchForm">
<input name="query" value="RealRTCW" placeholder="RealRTCW, ioRTCW, RTCW..." required>
<div class="tabs" id="tabs">
<button type="button" class="tab active" data-kind="all">Всё</button>
<button type="button" class="tab" data-kind="source">Исходники</button>
<button type="button" class="tab" data-kind="graphics">Графика и шейдеры</button>
<button type="button" class="tab" data-kind="models">Модели и карты</button>
<button type="button" class="tab" data-kind="archives">PK3 и архивы</button>
</div>
<input type="hidden" name="kind" id="kind" value="all">
<button id="searchBtn">Найти файлы</button>
</form>
<pre id="result">Выбери категорию и нажми «Найти файлы».</pre>
</section>
<section>
<h2>Что именно ищет сайт</h2>
<p class="hint"><b>Исходники:</b> C, C++, заголовки и скрипты. <b>Графика:</b> GLSL, shader, материалы, изображения текстур. <b>Модели и карты:</b> MD3, MDC, MD5, BSP. <b>Архивы:</b> PK3.</p>
<p class="hint">Поиск идёт по публичным репозиториям GitHub, связанным с RTCW/RealRTCW/ioRTCW. Это не полный поиск по всему GitHub. Файлы не скачиваются на сервер — показываются ссылки на GitHub.</p>
</section>
</main><script>
let kind="all";
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>{
 document.querySelectorAll(".tab").forEach(x=>x.classList.remove("active"));
 b.classList.add("active");kind=b.dataset.kind;document.getElementById("kind").value=kind;
}));
const form=document.getElementById("searchForm"),btn=document.getElementById("searchBtn"),out=document.getElementById("result");
form.addEventListener("submit",async e=>{
 e.preventDefault();btn.disabled=true;out.textContent="Ищу репозитории и файлы… Это может занять до минуты.";
 try{
  const body=Object.fromEntries(new FormData(form).entries());
  const r=await fetch("/search",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const j=await r.json();out.textContent=j.text||j.error||"Пустой ответ";
 }catch(err){out.textContent="Ошибка соединения: "+err}
 finally{btn.disabled=false}
});
</script></body></html>"""

SOURCE = {
 ".c":"C", ".h":"C/C++ headers", ".cpp":"C++", ".hpp":"C++ headers",
 ".cc":"C++", ".cxx":"C++", ".inl":"C++ include", ".asm":"Assembly",
 ".s":"Assembly", ".py":"Python", ".java":"Java", ".kt":"Kotlin"
}
GRAPHICS = {
 ".glsl":"GLSL shader", ".vert":"Vertex shader", ".frag":"Fragment shader",
 ".geom":"Geometry shader", ".tesc":"Tessellation shader", ".tese":"Tessellation shader",
 ".shader":"id Tech shader script", ".material":"Material definition",
 ".tga":"Texture/image", ".dds":"Texture/image", ".png":"Texture/image",
 ".jpg":"Texture/image", ".jpeg":"Texture/image", ".ktx":"Texture/image"
}
MODELS = {
 ".md3":"MD3 model", ".mdc":"MDC model", ".mdr":"MDR model",
 ".md5mesh":"MD5 model", ".md5anim":"MD5 animation", ".obj":"OBJ model",
 ".ase":"ASE model", ".bsp":"BSP map", ".map":"Map source", ".aas":"Navigation data"
}
ARCHIVES = {".pk3":"PK3 game archive", ".zip":"ZIP archive"}
ALL_EXTS = set(SOURCE)|set(GRAPHICS)|set(MODELS)|set(ARCHIVES)
CATEGORY = {"source":set(SOURCE),"graphics":set(GRAPHICS),"models":set(MODELS),"archives":set(ARCHIVES)}

def api_get(url):
    req=urllib.request.Request(url,headers={"Accept":"application/vnd.github+json","User-Agent":UA,"X-GitHub-Api-Version":"2022-11-28"})
    with urllib.request.urlopen(req,timeout=22) as r:
        return json.loads(r.read().decode("utf-8"))

def repo_search(query):
    q=urllib.parse.quote(query)
    return api_get(f"{API}/search/repositories?q={q}&sort=stars&order=desc&per_page=20")

def get_repo_tree(owner,repo,branch):
    # Fast path: recursive tree. GitHub may mark huge trees as truncated.
    url=f"{API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}/git/trees/{urllib.parse.quote(branch)}?recursive=1"
    try:
        data=api_get(url)
        if not data.get("truncated"):
            return data.get("tree",[]), False, []
    except Exception:
        pass
    # Fallback: walk directory contents, which avoids one huge tree response.
    root=f"{API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}/contents"
    todo=deque([""]); seen=set(); entries=[]; errors=[]; count=0
    while todo and count<MAX_DIRS_PER_REPO:
        path=todo.popleft()
        if path in seen: continue
        seen.add(path)
        encoded=urllib.parse.quote(path,safe="/")
        url=(f"{root}/{encoded}?ref={urllib.parse.quote(branch)}" if path else f"{root}?ref={urllib.parse.quote(branch)}")
        try:
            items=api_get(url); count+=1
            if not isinstance(items,list): continue
            for item in items:
                entries.append({"path":item.get("path",""),"type":item.get("type",""),"size":item.get("size",0),"html_url":item.get("html_url","")})
                if item.get("type")=="dir": todo.append(item.get("path",""))
        except Exception as e:
            count+=1
            if len(errors)<4: errors.append(f"{path or '/'}: {type(e).__name__}: {e}")
    return entries, True, errors

def kind_for(ext):
    if ext in SOURCE:return "source",SOURCE[ext]
    if ext in GRAPHICS:return "graphics",GRAPHICS[ext]
    if ext in MODELS:return "models",MODELS[ext]
    if ext in ARCHIVES:return "archives",ARCHIVES[ext]
    return None,None

def search_files(query,kind):
    # Prioritize the repositories most relevant to the user's stated project.
    searches=[
      "RealRTCW in:name,description",
      "ioRTCW in:name,description",
      "RTCW in:name,description",
      '"Return to Castle Wolfenstein" in:name,description'
    ]
    if query and query.lower() not in ("realrtcw","all"):
        searches.insert(0,f"{query} in:name,description")
    repos=[]; seen=set(); errors=[]
    for q in searches:
        try:
            data=repo_search(q)
            for repo in data.get("items",[]):
                full=repo.get("full_name","")
                if full and full.lower() not in seen:
                    seen.add(full.lower());repos.append(repo)
        except urllib.error.HTTPError as e:
            try: detail=e.read().decode("utf-8","replace")[:300]
            except: detail=str(e)
            errors.append(f"Поиск «{q}»: HTTP {e.code}: {detail}")
        except Exception as e: errors.append(f"Поиск «{q}»: {type(e).__name__}: {e}")
    priority={"wolfetplayer/realrtcw":0,"iortcw/iortcw":1,"id-software/rtc w-sp":2}
    repos.sort(key=lambda x:(0 if x.get("full_name","").lower() in ("wolfetplayer/realrtcw","iortcw/iortcw","id-software/rtc w-sp") else 1,-x.get("stargazers_count",0)))
    selected=repos[:MAX_REPOS]
    results=[]; repo_lines=[]
    for repo in selected:
        full=repo["full_name"]; owner,name=full.split("/",1); branch=repo.get("default_branch") or "main"
        tree,fallback,walk_errors=get_repo_tree(owner,name,branch)
        found=0
        for item in tree:
            if item.get("type")!="blob": continue
            path=item.get("path",""); ext=os.path.splitext(path.lower())[1]
            cat,label=kind_for(ext)
            if not cat or (kind!="all" and cat!=kind): continue
            # Exclude vendored dependency folders that swamp results.
            low=path.lower()
            if any(part in low for part in ("/.git/","/node_modules/","/vendor/")): continue
            url=item.get("html_url") or f"https://github.com/{owner}/{name}/blob/{urllib.parse.quote(branch,safe='')}/{urllib.parse.quote(path,safe='/')}"
            results.append({"repo":full,"path":path,"url":url,"category":cat,"label":label,"size":item.get("size",0)})
            found+=1
        status=f"{full}: найдено файлов — {found}"
        if fallback: status+=" (обход папок)"
        if walk_errors: status+=f"; ошибки обхода: {len(walk_errors)}"
        repo_lines.append(status)
    # Deduplicate exact repository/path pairs and cap output for readability.
    unique=[]; known=set()
    for x in results:
        k=(x["repo"].lower(),x["path"].lower())
        if k not in known: known.add(k);unique.append(x)
    unique.sort(key=lambda x:(["source","graphics","models","archives"].index(x["category"]),x["repo"].lower(),x["path"].lower()))
    lines=[f"ПОИСК ФАЙЛОВ REALRTCW / RTCW\nЗапрос: {query}\nКатегория: {kind}\nНайдено репозиториев: {len(repos)}; проверено: {len(selected)}\n"]
    lines.extend(repo_lines or ["Подходящие публичные репозитории не найдены."])
    if errors:
        lines.append("\nОШИБКИ GITHUB API:")
        lines.extend("• "+x for x in errors[:6])
    lines.append(f"\nНайдено файлов: {len(unique)}")
    if unique:
        for x in unique[:180]:
            lines.append(f"\n[{x['category'].upper()}] {x['label']}\n{x['repo']} / {x['path']} ({x['size']:,} байт)\n{x['url']}")
        if len(unique)>180: lines.append(f"\nПоказаны первые 180 из {len(unique)} файлов.")
    else:
        lines.append("\nФайлы выбранной категории не найдены в проверенных репозиториях. Попробуй категорию «Всё» или другой запрос.")
    lines.append("\nВажно: это поиск по публичным репозиториям GitHub, а не по закрытым репозиториям или всему интернету.")
    return "\n".join(lines)

class Handler(BaseHTTPRequestHandler):
    def send_json(self,status,obj):
        raw=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status);self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        path=urllib.parse.urlparse(self.path).path
        if path=="/favicon.ico": self.send_response(204);self.end_headers();return
        if path not in ("/","/index.html"): self.send_error(404);return
        raw=PAGE.encode()
        self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_POST(self):
        try:
            path=urllib.parse.urlparse(self.path).path
            length=int(self.headers.get("Content-Length","0"))
            if length<1 or length>100000: raise ValueError("Некорректный размер запроса.")
            data=json.loads(self.rfile.read(length).decode())
            if path!="/search": self.send_json(404,{"error":"Неизвестный адрес."});return
            query=str(data.get("query","RealRTCW")).strip()[:100]
            kind=str(data.get("kind","all"))
            if kind not in ("all","source","graphics","models","archives"): kind="all"
            self.send_json(200,{"text":search_files(query,kind)})
        except urllib.error.HTTPError as e:
            try: detail=e.read().decode("utf-8","replace")[:500]
            except: detail=str(e)
            self.send_json(502,{"error":f"GitHub API HTTP {e.code}: {detail}"})
        except Exception as e:
            self.send_json(400,{"error":f"{type(e).__name__}: {e}"})
    def log_message(self,fmt,*args): print("%s - %s"%(self.address_string(),fmt%args))

if __name__=="__main__":
    print(f"RealRTCW Project Resource Finder listening on {HOST}:{PORT}")
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
