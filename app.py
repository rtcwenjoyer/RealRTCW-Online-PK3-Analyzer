#!/usr/bin/env python3
"""Online PK3 analyzer. Intended for deployment on a trusted Python web host."""
import hashlib
import ipaddress
import json
import os
import socket
import urllib.parse
import urllib.request
import zipfile
import io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8080"))
MAX_BYTES = 100 * 1024 * 1024  # 100 MB hard limit
TIMEOUT = 25

PAGE = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RealRTCW — онлайн-анализатор PK3</title>
<style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#10151d;color:#e9eef6;font:16px system-ui,Arial}
main{max-width:900px;margin:36px auto;padding:20px}.panel{background:#192331;border:1px solid #2a3a4d;border-radius:16px;padding:22px}
h1{font-size:clamp(25px,5vw,36px);margin:0 0 8px}p{color:#b9c6d6;line-height:1.5}
input{width:100%;padding:15px;border-radius:10px;border:1px solid #42536a;background:#0f1722;color:white;font-size:15px;margin:10px 0}
button{padding:13px 20px;border:0;border-radius:10px;background:#63a7ff;color:#071321;font-weight:700;font-size:16px;cursor:pointer}
button:disabled{opacity:.5}.hint{font-size:13px}.result{white-space:pre-wrap;overflow-wrap:anywhere;background:#0d141e;padding:16px;border-radius:10px;margin-top:18px;line-height:1.5}
.warn{color:#ffd28a}.ok{color:#9de5b0}
</style></head><body><main><div class="panel">
<h1>RealRTCW — онлайн-анализатор PK3</h1>
<p>Вставь прямую HTTPS-ссылку на файл <b>.pk3</b>. Сервер временно скачает архив в память, проверит его и покажет отчёт. На устройство файл не сохраняется.</p>
<form id="f"><input id="url" type="url" placeholder="https://example.com/mod.pk3" required>
<button id="go">Анализировать PK3</button></form>
<p class="hint warn">Ограничение: до 100 МБ на архив. Не вставляй приватные ссылки, токены или ссылки на неизвестные файлы.</p>
<hr style="border:0;border-top:1px solid #2a3a4d;margin:24px 0">
<h2>Автопоиск PK3 на GitHub</h2>
<p>Введи название игры или мода. Сервис найдёт публичные репозитории и проверит их список файлов на расширение .pk3.</p>
<form id="searchForm"><input id="query" type="text" value="RealRTCW" placeholder="Например: RealRTCW" required>
<button id="searchBtn" type="submit">Найти PK3</button></form>
<div id="searchOut" class="result" hidden></div>
<div id="out" class="result" hidden></div></div></main>
<script>
const f=document.querySelector('#f'),out=document.querySelector('#out'),go=document.querySelector('#go');
f.addEventListener('submit',async e=>{e.preventDefault();go.disabled=true;go.textContent='Анализирую…';out.hidden=false;out.textContent='Получаю архив и проверяю содержимое. Это может занять время…';
try{const r=await fetch('/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:document.querySelector('#url').value})});
const data=await r.json();out.textContent=data.report||data.error||'Неизвестный ответ сервера';}
catch(err){out.textContent='Ошибка соединения: '+err.message;}
finally{go.disabled=false;go.textContent='Анализировать PK3';}});
const sf=document.querySelector('#searchForm'),so=document.querySelector('#searchOut'),sb=document.querySelector('#searchBtn');
sf.addEventListener('submit',async e=>{e.preventDefault();sb.disabled=true;sb.textContent='Ищу…';so.hidden=false;so.textContent='Ищу публичные репозитории и проверяю файлы…';
try{const r=await fetch('/search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:document.querySelector('#query').value})});
const d=await r.json();so.textContent=d.report||d.error||'Нет результатов';}
catch(err){so.textContent='Ошибка соединения: '+err.message;}
finally{sb.disabled=false;sb.textContent='Найти PK3';}});
</script></body></html>"""

def public_host(host):
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        if not infos:
            return False
        for info in infos:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
            if not ip.is_global:
                return False
        return True
    except Exception:
        return False

def fetch_url(url):
    for _ in range(4):
        p = urllib.parse.urlparse(url)
        if p.scheme != "https" or not p.hostname or p.username or p.password:
            raise ValueError("Разрешены только публичные HTTPS-ссылки без логина и пароля.")
        if not public_host(p.hostname):
            raise ValueError("Адрес ведёт на локальный или непубличный сервер либо не прошёл проверку DNS.")
        req = urllib.request.Request(url, headers={"User-Agent":"RealRTCW-PK3-Analyzer/1.0", "Accept":"application/octet-stream"})
        # Disable automatic redirects; each destination is validated on next iteration.
        opener = urllib.request.build_opener(NoRedirect)
        try:
            resp = opener.open(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            if e.code in (301,302,303,307,308):
                loc = e.headers.get("Location")
                if not loc: raise ValueError("Сервер вернул перенаправление без адреса.")
                url = urllib.parse.urljoin(url, loc)
                continue
            raise ValueError(f"Сайт вернул HTTP {e.code}.")
        length = resp.headers.get("Content-Length")
        if length and int(length) > MAX_BYTES:
            raise ValueError("Файл больше лимита 100 МБ.")
        chunks=[]; total=0
        while True:
            chunk=resp.read(1024*1024)
            if not chunk: break
            total += len(chunk)
            if total > MAX_BYTES: raise ValueError("Файл больше лимита 100 МБ.")
            chunks.append(chunk)
        return b"".join(chunks), url
    raise ValueError("Слишком много перенаправлений.")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def category(name):
    n=name.lower()
    if n.endswith((".shader", ".glsl", ".vert", ".frag")) or "/scripts/" in n: return "ШЕЙДЕРЫ / СКРИПТЫ"
    if n.endswith((".md3",".mdc",".md5mesh",".md5anim",".obj",".ase")): return "МОДЕЛИ"
    if n.endswith((".png",".jpg",".jpeg",".tga",".dds",".ktx",".webp")):
        if "menu" in n or "ui/" in n or "gfx/" in n: return "МЕНЮ / UI"
        return "ТЕКСТУРЫ / ИЗОБРАЖЕНИЯ"
    if n.endswith((".wav",".ogg",".mp3")): return "ЗВУК"
    if n.endswith((".cfg",".arena",".bot",".skin",".txt")): return "КОНФИГИ / ДАННЫЕ"
    return "ДРУГОЕ"

def analyze(data, source):
    if not data.startswith(b"PK"):
        raise ValueError("Скачанный файл не похож на ZIP/PK3. Нужна прямая ссылка на архив.")
    try:
        z=zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        raise ValueError("Архив повреждён или имеет неподдерживаемый формат.")
    infos=[i for i in z.infolist() if not i.is_dir()]
    if len(infos)>30000: raise ValueError("В архиве слишком много файлов (лимит 30 000).")
    groups={}; hashes={}; duplicate_paths={}; errors=[]
    total_uncompressed=0
    for info in infos:
        name=info.filename.replace("\\","/")
        groups[category(name)]=groups.get(category(name),0)+1
        total_uncompressed += info.file_size
        if info.flag_bits & 1:
            errors.append("Зашифрованный файл: "+name)
            continue
        try:
            content=z.read(info)
            digest=hashlib.sha256(content).hexdigest()
            hashes.setdefault(digest,[]).append(name)
            duplicate_paths.setdefault(name.lower(),[]).append((name,digest))
        except Exception as ex:
            errors.append("Не удалось прочитать: "+name+" ("+str(ex)+")")
    exact=[v for v in hashes.values() if len(v)>1]
    path_conflicts=[]
    for vals in duplicate_paths.values():
        if len(vals)>1 and len({x[1] for x in vals})>1:
            path_conflicts.append([x[0] for x in vals])
    lines=[
      "РЕЗУЛЬТАТ АНАЛИЗА",
      f"Источник: {source}",
      f"Размер архива: {len(data)/1024/1024:.2f} МБ",
      f"Файлов: {len(infos)}",
      f"Суммарный распакованный размер: {total_uncompressed/1024/1024:.2f} МБ",
      "",
      "КАТЕГОРИИ:"
    ]
    for k,v in sorted(groups.items()): lines.append(f"• {k}: {v}")
    lines += ["",f"Одинаковое содержимое (групп): {len(exact)}",f"Одинаковые пути с разным содержимым: {len(path_conflicts)}"]
    if path_conflicts:
        lines += ["","ВОЗМОЖНЫЕ КОНФЛИКТЫ ПУТЕЙ (проверь порядок загрузки):"]
        for v in path_conflicts[:100]: lines.append("• "+" | ".join(v))
    if exact:
        lines += ["","ПРИМЕРЫ ПОЛНЫХ ДУБЛИКАТОВ:"]
        for v in exact[:50]: lines.append("• "+" | ".join(v[:5]))
    if errors: lines += ["","ПРЕДУПРЕЖДЕНИЯ:"]+["• "+e for e in errors[:50]]
    lines += ["","Важно: совпадение пути указывает на возможное переопределение файла, но само по себе не доказывает несовместимость модов."]
    return "\n".join(lines)


def github_json(url):
    req=urllib.request.Request(url,headers={
        "User-Agent":"RealRTCW-PK3-Analyzer/1.1",
        "Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28"
    })
    with urllib.request.urlopen(req,timeout=15) as response:
        return json.loads(response.read(8*1024*1024).decode("utf-8"))

def search_github_pk3(query):
    query=(query or "").strip()[:80]
    if len(query)<3:
        raise ValueError("Введи минимум 3 символа, например RealRTCW.")
    encoded=urllib.parse.quote(query+" in:name,description")
    data=github_json("https://api.github.com/search/repositories?q="+encoded+"&sort=stars&order=desc&per_page=5")
    repos=data.get("items",[])
    if not repos:
        return "GitHub не нашёл публичных репозиториев по этому запросу. Попробуй другое название."
    lines=["АВТОПОИСК PK3 НА GITHUB",f"Запрос: {query}",f"Проверено репозиториев: {len(repos)}","" ]
    found=0
    for repo in repos:
        full=repo.get("full_name","")
        branch=repo.get("default_branch") or "main"
        lines.append(f"РЕПОЗИТОРИЙ: {full} (★ {repo.get('stargazers_count',0)})")
        try:
            api="https://api.github.com/repos/"+urllib.parse.quote(full,safe="/")+"/git/trees/"+urllib.parse.quote(branch,safe="")+"?recursive=1"
            tree=github_json(api)
            pk3=[x for x in tree.get("tree",[]) if x.get("type")=="blob" and x.get("path","").lower().endswith(".pk3")]
            if not pk3:
                lines.append("• PK3 не найден в доступной части дерева файлов.")
            for item in pk3[:15]:
                path=item.get("path","")
                raw="https://raw.githubusercontent.com/"+full+"/"+urllib.parse.quote(branch,safe="")+"/"+urllib.parse.quote(path,safe="/")
                lines.append("• "+path)
                lines.append("  Прямая ссылка: "+raw)
                found+=1
            if tree.get("truncated"):
                lines.append("• ВНИМАНИЕ: GitHub усёк дерево; часть файлов могла не попасть в проверку.")
        except Exception as exc:
            lines.append("• Ошибка проверки дерева: "+str(exc))
        lines.append("")
    lines.append(f"Всего найдено PK3: {found}")
    lines.append("Скопируй прямую HTTPS-ссылку найденного файла в поле анализа выше.")
    lines.append("Ограничения: поиск проверяет до 5 публичных репозиториев; GitHub ограничивает частоту запросов. Это не полный поиск по всему GitHub.")
    return "\n".join(lines)

class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, obj):
        raw=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw))); self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        if self.path not in ("/","/index.html"):
            self.send_error(404); return
        b=PAGE.encode()
        self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Length",str(len(b))); self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        if self.path not in ("/analyze","/search"): self.send_error(404); return
        try:
            n=int(self.headers.get("Content-Length","0"))
            if n>10000: raise ValueError("Слишком большой запрос.")
            payload=json.loads(self.rfile.read(n))
            if self.path=="/search":
                report=search_github_pk3(payload.get("query",""))
                self.send_json(200,{"report":report})
            else:
                url=payload.get("url","")
                data,final=fetch_url(url)
                report=analyze(data,final)
                self.send_json(200,{"report":report})
        except Exception as e:
            self.send_json(400,{"error":"Ошибка: "+str(e)})
    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

if __name__=="__main__":
    print(f"PK3 analyzer listening on {HOST}:{PORT}")
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
