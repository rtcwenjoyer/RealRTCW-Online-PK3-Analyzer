#!/usr/bin/env python3
"""RealRTCW Online PK3 Analyzer — improved GitHub search edition."""
import hashlib
import ipaddress
import json
import os
import socket
import urllib.parse
import urllib.request
import urllib.error
import zipfile
import io
import html
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "8080"))
MAX_BYTES = 100 * 1024 * 1024
MAX_FILES = 30000
GITHUB_API = "https://api.github.com"
USER_AGENT = "RealRTCW-PK3-Analyzer/1.2"

PAGE = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RealRTCW PK3 Analyzer</title>
<style>
:root{color-scheme:dark}body{font-family:Arial,sans-serif;background:#10151d;color:#e8edf5;margin:0;padding:22px}
main{max-width:900px;margin:auto}h1{color:#8ec5ff}section{background:#1a2431;border:1px solid #304155;border-radius:12px;padding:18px;margin:16px 0}
input{box-sizing:border-box;width:100%;padding:12px;border-radius:7px;border:1px solid #52657c;background:#0e1722;color:white;margin:8px 0}
button{padding:11px 16px;border:0;border-radius:7px;background:#2878c7;color:white;font-weight:bold;cursor:pointer}
button:disabled{opacity:.5}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0c121a;padding:14px;border-radius:8px}
.small{color:#aab8c8;font-size:13px}a{color:#8ec5ff;overflow-wrap:anywhere}
</style></head><body><main>
<h1>RealRTCW PK3 Analyzer</h1>
<p class="small">Анализатор архивов PK3 и поиск публичных PK3-файлов на GitHub.</p>
<section><h2>Автопоиск PK3 на GitHub</h2>
<form id="searchForm"><input name="query" value="RealRTCW" placeholder="Например: RealRTCW, RTCW, Wolfenstein" required>
<button id="searchBtn">Найти PK3</button></form><pre id="searchResult">Введите запрос и нажмите «Найти PK3».</pre></section>
<section><h2>Анализ PK3 по прямой ссылке</h2>
<form id="analyzeForm"><input name="url" type="url" placeholder="https://.../file.pk3" required>
<button id="analyzeBtn">Анализировать PK3</button></form><pre id="analyzeResult">Вставьте прямую HTTPS-ссылку на PK3.</pre></section>
<p class="small">Поиск использует публичный GitHub API. Доступность файлов зависит от настроек репозитория и ограничений GitHub.</p>
</main><script>
async function send(form, endpoint, output, button){
 const fd=new FormData(form); const data=Object.fromEntries(fd.entries());
 output.textContent="Выполняется запрос…"; button.disabled=true;
 try{const r=await fetch(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
 const j=await r.json(); output.textContent=j.text||j.error||"Нет результата";}
 catch(e){output.textContent="Ошибка соединения: "+e}
 finally{button.disabled=false}
}
const sf=document.getElementById("searchForm");
sf.addEventListener("submit",e=>{e.preventDefault();send(sf,"/search",document.getElementById("searchResult"),document.getElementById("searchBtn"))});
const af=document.getElementById("analyzeForm");
af.addEventListener("submit",e=>{e.preventDefault();send(af,"/analyze",document.getElementById("analyzeResult"),document.getElementById("analyzeBtn"))});
</script></body></html>"""

def github_json(url):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.loads(response.read().decode("utf-8"))

def repo_default_branch(owner, repo):
    data = github_json(f"{GITHUB_API}/repos/{owner}/{repo}")
    return data.get("default_branch") or "main"

def scan_repo_for_pk3(owner, repo, branch, max_dirs=100):
    """Walk directories with Contents API; avoids oversized recursive git-tree responses."""
    base = f"{GITHUB_API}/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}/contents"
    queue = deque([""])
    found, checked, errors = [], 0, 0
    seen = set()
    while queue and checked < max_dirs:
        current = queue.popleft()
        if current in seen:
            continue
        seen.add(current)
        path_part = urllib.parse.quote(current, safe="/")
        url = f"{base}/{path_part}?ref={urllib.parse.quote(branch, safe='')}"
        try:
            data = github_json(url)
            checked += 1
            if not isinstance(data, list):
                continue
            for item in data:
                path = item.get("path", "")
                kind = item.get("type")
                if kind == "dir":
                    queue.append(path)
                elif kind == "file" and path.lower().endswith(".pk3"):
                    found.append({
                        "path": path,
                        "url": item.get("download_url") or
                               f"https://raw.githubusercontent.com/{owner}/{repo}/{urllib.parse.quote(branch, safe='')}/{urllib.parse.quote(path, safe='/')}",
                        "size": item.get("size", 0),
                    })
        except Exception:
            errors += 1
            checked += 1
    return found, checked, errors

def search_github_pk3(query):
    terms = [query.strip()] if query.strip() else []
    for term in ("RTCW", "Return to Castle Wolfenstein", "Wolfenstein"):
        if term.lower() not in [x.lower() for x in terms]:
            terms.append(term)

    repos, repo_seen, search_errors = [], set(), []
    # Search repository metadata. Keep API errors visible instead of silently returning zero.
    for term in terms:
        q = urllib.parse.quote(f"{term} in:name,description")
        url = f"{GITHUB_API}/search/repositories?q={q}&sort=stars&order=desc&per_page=10"
        try:
            result = github_json(url)
            for repo in result.get("items", []):
                full = repo.get("full_name")
                if full and full.lower() not in repo_seen:
                    repo_seen.add(full.lower())
                    repos.append(repo)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")[:500]
            except Exception:
                pass
            search_errors.append(f"{term}: HTTP {exc.code} {exc.reason}. {body}")
        except Exception as exc:
            search_errors.append(f"{term}: {type(exc).__name__}: {exc}")

    # Always try the primary RealRTCW repository directly, even if repository search fails.
    if "wolfetplayer/realrtcw" not in repo_seen:
        try:
            direct = github_json(f"{GITHUB_API}/repos/wolfetplayer/RealRTCW")
            repos.append(direct)
            repo_seen.add("wolfetplayer/realrtcw")
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")[:500]
            except Exception:
                pass
            search_errors.append(f"Прямая проверка wolfetplayer/RealRTCW: HTTP {exc.code}. {body}")
        except Exception as exc:
            search_errors.append(f"Прямая проверка wolfetplayer/RealRTCW: {type(exc).__name__}: {exc}")

    repos.sort(key=lambda r: (0 if r.get("full_name","").lower() == "wolfetplayer/realrtcw" else 1,
                              -(r.get("stargazers_count") or 0)))

    found_all, checked_repos, notes = [], 0, []
    for repo in repos[:12]:
        full = repo.get("full_name", "unknown/unknown")
        if "/" not in full:
            continue
        owner, name = full.split("/", 1)
        branch = repo.get("default_branch") or "main"
        try:
            items, dirs, errors = scan_repo_for_pk3(owner, name, branch, max_dirs=100)
            checked_repos += 1
            if items:
                notes.append(f"РЕПОЗИТОРИЙ: {full} (★ {repo.get('stargazers_count', 0)})")
                for item in items:
                    item["repo"] = full
                    found_all.append(item)
            elif errors:
                notes.append(f"РЕПОЗИТОРИЙ: {full} — проверено папок: {dirs}, ошибок API: {errors}, PK3 не найден.")
            else:
                notes.append(f"РЕПОЗИТОРИЙ: {full} — PK3 не найден (проверено папок: {dirs}).")
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")[:500]
            except Exception:
                pass
            checked_repos += 1
            notes.append(f"РЕПОЗИТОРИЙ: {full} — HTTP {exc.code}: {body}")
        except Exception as exc:
            checked_repos += 1
            notes.append(f"РЕПОЗИТОРИЙ: {full} — {type(exc).__name__}: {exc}")

    unique, urls = [], set()
    for item in found_all:
        url = item.get("url")
        if url and url not in urls:
            urls.add(url)
            unique.append(item)

    lines = [f"АВТОПОИСК PK3 НА GITHUB\nЗапрос: {query}\nНайдено репозиториев: {len(repos)}\nПроверено репозиториев: {checked_repos}\n"]
    lines.extend(notes or ["GitHub не вернул подходящих репозиториев."])
    if search_errors:
        lines.append("\nОШИБКИ ПОИСКА GITHUB:")
        lines.extend("• " + err for err in search_errors[:8])
    lines.append(f"\nВсего найдено PK3: {len(unique)}")
    for item in unique:
        size = item.get("size", 0)
        lines.append(f"\n• {item['repo']} / {item['path']} ({size:,} байт)\n  Прямая ссылка: {item['url']}")
    lines.append("\nПримечание: поиск охватывает найденные публичные репозитории и ограниченное число папок в каждом; это не полный поиск по всему GitHub.")
    return "\n".join(lines)

def is_public_https_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Разрешены только прямые HTTPS-ссылки.")
    host = parsed.hostname
    if host.lower() not in ("github.com", "raw.githubusercontent.com", "objects.githubusercontent.com",
                            "githubusercontent.com", "release-assets.githubusercontent.com"):
        # Allow other HTTPS hosts, but reject private/reserved IP resolutions.
        pass
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                raise ValueError("Ссылка ведёт на непубличный адрес; запрос заблокирован.")
    except socket.gaierror:
        raise ValueError("Не удалось определить адрес сервера.")
    return url

def download_pk3(url):
    url = is_public_https_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=45) as response:
        final = response.geturl()
        is_public_https_url(final)
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"Файл превышает лимит {MAX_BYTES // (1024*1024)} МБ.")
    return data

def analyze_pk3(data):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Файл не является корректным ZIP/PK3-архивом.")
    infos = archive.infolist()
    if len(infos) > MAX_FILES:
        raise ValueError(f"В архиве слишком много файлов (лимит {MAX_FILES}).")
    categories = {"Текстуры": 0, "Модели": 0, "Звуки": 0, "Карты": 0,
                  "Скрипты/шейдеры": 0, "Меню/интерфейс": 0, "Прочее": 0}
    hashes, duplicates, paths = {}, [], {}
    total_uncompressed = 0
    for info in infos:
        if info.is_dir():
            continue
        name = info.filename
        low = name.lower()
        total_uncompressed += info.file_size
        ext = os.path.splitext(low)[1]
        if ext in (".tga", ".jpg", ".jpeg", ".png", ".dds", ".ktx"):
            categories["Текстуры"] += 1
        elif ext in (".md3", ".mdc", ".mdr", ".md5mesh", ".md5anim", ".obj"):
            categories["Модели"] += 1
        elif ext in (".wav", ".ogg", ".mp3"):
            categories["Звуки"] += 1
        elif ext in (".bsp", ".aas"):
            categories["Карты"] += 1
        elif ext in (".shader", ".cfg", ".script", ".arena", ".bot"):
            categories["Скрипты/шейдеры"] += 1
        elif any(x in low for x in ("menu", "ui/", "interface")) or ext in (".menu", ".roq"):
            categories["Меню/интерфейс"] += 1
        else:
            categories["Прочее"] += 1
        try:
            content = archive.read(info)
            digest = hashlib.sha256(content).hexdigest()
            if digest in hashes:
                duplicates.append((name, hashes[digest]))
            else:
                hashes[digest] = name
            if low in paths and paths[low] != digest:
                duplicates.append((name, f"тот же путь с другим содержимым: {paths[low]}"))
            paths[low] = digest
        except Exception:
            pass
    lines = ["АНАЛИЗ PK3 ЗАВЕРШЁН",
             f"Файлов в архиве: {len([x for x in infos if not x.is_dir()])}",
             f"Размер архива: {len(data):,} байт",
             f"Суммарный распакованный размер: {total_uncompressed:,} байт",
             "", "СОДЕРЖИМОЕ:"]
    lines.extend(f"• {name}: {count}" for name, count in categories.items())
    lines.append(f"\nСовпадающих файлов по SHA-256: {len(duplicates)}")
    for a, b in duplicates[:30]:
        lines.append(f"• {a} — совпадает с {b}")
    return "\n".join(lines)

class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path not in ("/", "/index.html"):
            self.send_error(404, "Not Found")
            return
        raw = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1024 * 1024:
                raise ValueError("Некорректный размер запроса.")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if path == "/search":
                query = str(payload.get("query", "")).strip()[:100]
                if not query:
                    raise ValueError("Введите поисковый запрос.")
                self.send_json(200, {"text": search_github_pk3(query)})
            elif path == "/analyze":
                url = str(payload.get("url", "")).strip()
                if not url:
                    raise ValueError("Вставьте HTTPS-ссылку на PK3.")
                data = download_pk3(url)
                self.send_json(200, {"text": analyze_pk3(data)})
            else:
                self.send_json(404, {"error": "Неизвестный адрес."})
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", "replace")[:700]
            except Exception:
                detail = ""
            message = f"GitHub/сервер вернул HTTP {exc.code}: {exc.reason}. {detail}"
            self.send_json(502, {"error": message})
        except Exception as exc:
            self.send_json(400, {"error": f"Ошибка: {exc}"})

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

if __name__ == "__main__":
    print(f"RealRTCW PK3 Analyzer listening on {HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
