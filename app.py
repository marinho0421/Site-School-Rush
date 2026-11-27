#!/usr/bin/env python3
"""
School Rush - site de download do jogo.
Servidor único, sem dependências externas (só Python 3.8+).

Uso:   python3 app.py
Abra:  http://localhost:8000          (site)
       http://localhost:8000/admin    (painel do dono)
"""
import hashlib
import hmac
import html
import json
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
# DATA_DIR (opcional): pasta onde ficam "data" e "uploads" (ex.: disco persistente do Render)
ROOT = Path(os.environ.get("DATA_DIR") or BASE)
DATA = ROOT / "data"
UPLOADS = ROOT / "uploads"
GAMES = UPLOADS / "games"
IMAGES = UPLOADS / "images"
CONTENT_FILE = DATA / "content.json"
AUTH_FILE = DATA / "auth.json"

PORT = int(os.environ.get("PORT", "8000"))
HOST = os.environ.get("HOST", "0.0.0.0")
SESSION_TTL = 60 * 60 * 8  # 8 horas
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_JSON_BYTES = 1024 * 1024

for d in (DATA, GAMES, IMAGES):
    d.mkdir(parents=True, exist_ok=True)

LOCK = threading.Lock()

# ---------------------------------------------------------------- conteúdo
DEFAULT_CONTENT = {
    "site": {
        "title": "School Rush",
        "tagline": "Chegue a tempo para a prova!",
    },
    "about": {
        "game_title": "Sobre o School Rush",
        "game_text": (
            "O School Rush é um jogo de plataforma 2D que mistura aventura, exploração e "
            "aprendizado em uma jornada cheia de desafios.\n\n"
            "A história acompanha um estudante que perde a hora no dia de uma prova e acaba "
            "perdendo o ônibus escolar. Determinado a chegar à escola a tempo, ele decide "
            "atravessar uma floresta por um caminho mais rápido. Porém, durante o percurso, "
            "encontra um misterioso portal que o transporta para diferentes lugares, onde terá "
            "que explorar cenários, superar obstáculos e coletar os Fragmentos do Conhecimento.\n\n"
            "O jogador pode escolher entre dois personagens, João e Emília, e embarcar nessa "
            "aventura enquanto percorre diferentes fases, interage com personagens e enfrenta "
            "desafios pelo caminho.\n\n"
            "Desenvolvido em Python com a biblioteca Pygame, o School Rush apresenta uma "
            "identidade visual em pixel art e busca proporcionar uma experiência divertida, "
            "combinando elementos clássicos dos jogos de plataforma com uma proposta educativa.\n\n"
            "Mais do que chegar à escola, o desafio é adquirir conhecimento, superar cada "
            "obstáculo e conseguir chegar a tempo para realizar a prova!"
        ),
        "characters_title": "Personagens",
        "characters_text": (
            "No School Rush, o jogador pode escolher entre dois personagens jogáveis: João e "
            "Emília. Ambos são estudantes de 15 anos e frequentam uma escola pública de "
            "Pernambuco.\n\n"
            "Os dois personagens compartilham a mesma história, objetivos e experiências durante "
            "o jogo. A única diferença entre eles está no nome e no gênero, permitindo que o "
            "jogador escolha com qual personagem deseja viver essa aventura.\n\n"
            "Independentemente da escolha, João e Emília enfrentam os mesmos desafios, exploram "
            "os mesmos cenários e precisam coletar os Fragmentos do Conhecimento para conseguir "
            "chegar à escola a tempo de realizar a prova."
        ),
        # imagens dos personagens: "static:" = arquivo do site, "media:" = enviado pelo painel
        "character_images": [{"src": "static:personagem.png", "caption": "João e Emília"}],  # (antigo)
        "joao_image": "static:joao.png",
        "emilia_image": "static:emilia.png",
        "joao_name": "João",
        "emilia_name": "Emília",
        "choice_title": "Escolha o seu herói!",
        "choice_text": (
            "No início da aventura, você decide com quem quer jogar: João ou Emília. "
            "A escolha é só sua e não muda a história, as fases nem os desafios. "
            "Qualquer que seja o personagem, o objetivo é o mesmo: coletar os Fragmentos do "
            "Conhecimento e chegar à escola a tempo da prova."
        ),
    },
    "devs": {
        "intro": "As pessoas que deram vida ao School Rush.",
        "list": [
            {
                "name": "Nome do Desenvolvedor",
                "role": "Programação",
                "bio": "Edite esta seção no painel para contar quem fez o jogo.",
                "photo": "",
            }
        ],
    },
    "download": {
        "headline": "Baixe o School Rush",
        "description": "Pegue o jogo, descompacte e jogue. É de graça!",
        "version": "1.0",
        "requirements": "Windows 10 ou superior\nNão precisa instalar Python: tudo já vem junto.",
        "notes": "Primeira versão do jogo.",
        "files": [],
    },
}


def load_content():
    with LOCK:
        if CONTENT_FILE.exists():
            try:
                saved = json.loads(CONTENT_FILE.read_text(encoding="utf-8"))
            except Exception:
                saved = {}
        else:
            saved = {}
    merged = json.loads(json.dumps(DEFAULT_CONTENT))
    for sec, val in saved.items():
        if isinstance(val, dict) and sec in merged:
            merged[sec].update(val)
    return merged


def save_content(content):
    with LOCK:
        tmp = CONTENT_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(CONTENT_FILE)


# ---------------------------------------------------------------- senha
def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return {"salt": salt.hex(), "hash": dk.hex()}


def check_password(password):
    env_pw = os.environ.get("ADMIN_PASSWORD")
    if env_pw:
        return hmac.compare_digest(password.encode(), env_pw.encode())
    if not AUTH_FILE.exists():
        return False
    auth = json.loads(AUTH_FILE.read_text())
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(auth["salt"]), 200_000)
    return hmac.compare_digest(dk.hex(), auth["hash"])


def password_is_set():
    return bool(os.environ.get("ADMIN_PASSWORD")) or AUTH_FILE.exists()


def set_password(password):
    AUTH_FILE.write_text(json.dumps(hash_password(password)))
    try:
        os.chmod(AUTH_FILE, 0o600)
    except OSError:
        pass


SESSIONS = {}  # token -> expiração
FAILS = {}  # ip -> [timestamps]


def new_session():
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = time.time() + SESSION_TTL
    return token


def session_ok(token):
    exp = SESSIONS.get(token)
    if not exp:
        return False
    if exp < time.time():
        SESSIONS.pop(token, None)
        return False
    return True


def too_many_fails(ip):
    now = time.time()
    FAILS[ip] = [t for t in FAILS.get(ip, []) if now - t < 600]
    return len(FAILS[ip]) >= 8


# ---------------------------------------------------------------- utilidades
def esc(s):
    return html.escape(str(s or ""), quote=True)


def paragraphs(text):
    parts = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    return "".join(f"<p>{esc(p).replace(chr(10), '<br>')}</p>" for p in parts)


def human_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def safe_filename(name):
    name = os.path.basename(name.replace("\\", "/"))
    name = re.sub(r"[^\w.\- ()]", "_", name, flags=re.UNICODE).strip(" .")
    return name[:120] or "jogo"


def img_url(ref):
    if not ref:
        return ""
    if ref.startswith("static:"):
        return "/static/" + quote(ref[7:])
    if ref.startswith("media:"):
        return "/media/" + quote(ref[6:])
    return ""


# ---------------------------------------------------------------- páginas
PIXEL_TREE = """<svg class="tree" viewBox="0 0 16 22" shape-rendering="crispEdges" aria-hidden="true">
<g fill="#1f6b2a"><rect x="5" y="0" width="6" height="1"/><rect x="3" y="1" width="10" height="1"/><rect x="2" y="2" width="12" height="2"/><rect x="1" y="4" width="14" height="3"/><rect x="2" y="7" width="12" height="2"/></g>
<g fill="#2e9a3d"><rect x="5" y="1" width="5" height="1"/><rect x="3" y="2" width="6" height="1"/><rect x="2" y="4" width="7" height="2"/><rect x="3" y="7" width="5" height="1"/></g>
<g fill="#17521f"><rect x="10" y="3" width="3" height="1"/><rect x="11" y="5" width="4" height="2"/><rect x="9" y="8" width="5" height="1"/></g>
<g fill="#1f6b2a"><rect x="3" y="9" width="10" height="2"/><rect x="2" y="11" width="12" height="2"/><rect x="1" y="13" width="14" height="2"/></g>
<g fill="#2e9a3d"><rect x="3" y="9" width="5" height="1"/><rect x="2" y="11" width="6" height="1"/><rect x="2" y="13" width="5" height="1"/></g>
<g fill="#17521f"><rect x="10" y="12" width="3" height="1"/><rect x="11" y="14" width="4" height="1"/></g>
<g fill="#6b3f1d"><rect x="7" y="15" width="3" height="7"/></g><g fill="#8a5628"><rect x="7" y="15" width="1" height="7"/></g>
</svg>"""

CLOUD = """<svg class="cloud c{n}" viewBox="0 0 28 12" shape-rendering="crispEdges" aria-hidden="true">
<g fill="#ffffff"><rect x="6" y="0" width="8" height="2"/><rect x="14" y="2" width="6" height="2"/><rect x="2" y="2" width="12" height="2"/><rect x="0" y="4" width="28" height="4"/><rect x="2" y="8" width="24" height="2"/></g>
<g fill="#dcebfa"><rect x="2" y="8" width="24" height="2"/><rect x="0" y="7" width="10" height="1"/><rect x="18" y="7" width="10" height="1"/></g>
</svg>"""


def layout(title, active, body, extra_head=""):
    nav_items = [
        ("download", "/", "⬇ Download"),
        ("sobre", "/sobre", "Sobre o Jogo"),
        ("devs", "/desenvolvedores", "Desenvolvedores"),
    ]
    nav = "".join(
        f'<a class="tab{" active" if k == active else ""}" href="{href}">{label}</a>'
        for k, href, label in nav_items
    )
    clouds = "".join(CLOUD.format(n=i) for i in range(1, 6))
    trees = "".join(f'<div class="t t{i}">{PIXEL_TREE}</div>' for i in range(1, 9))
    return f"""<!doctype html>
<html lang="pt-BR"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<link rel="icon" href="/static/joao.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Press+Start+2P&family=Nunito:wght@400;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/static/style.css">{extra_head}
</head><body>
<div class="sky" aria-hidden="true"><div class="sun"></div>{clouds}</div>
<header class="top">
  <a class="logo" href="/" aria-label="School Rush"><img src="/static/logo.png" alt="School Rush"></a>
  <nav class="tabs">{nav}</nav>
</header>
<main class="wrap">{body}</main>
<footer class="ground">
  <div class="grass-edge"></div>
  <div class="trees" aria-hidden="true">{trees}</div>
  <div class="grass"></div>
  <div class="dirt">
    <p>© {time.strftime('%Y')} School Rush · feito com Python + Pygame · <a href="/admin">admin</a></p>
  </div>
</footer>
</body></html>"""


def page_download(c):
    d = c["download"]
    s = c["site"]
    files = d.get("files", [])
    if files:
        buttons = "".join(
            f"""<a class="btn-download" href="/files/{esc(f['id'])}">
<span class="big">⬇ {esc(f.get('label') or f['name'])}</span>
<span class="small">{esc(f['name'])} · {human_size(f['size'])}</span></a>"""
            for f in files
        )
    else:
        buttons = '<div class="soon">O jogo ainda não foi enviado. Volte em breve!</div>'
    req = "".join(f"<li>{esc(l)}</li>" for l in (d.get("requirements") or "").splitlines() if l.strip())
    body = f"""
<section class="hero">
  <div class="hero-text">
    <h1 class="pixel-title"><img src="/static/logo.png" alt="{esc(s['title'])}"></h1>
    <p class="tagline">{esc(s['tagline'])}</p>
  </div>
  <img class="hero-sprite" src="/static/personagem.png" alt="Personagem do School Rush" width="152" height="328">
</section>
<section class="card">
  <h2>{esc(d['headline'])}</h2>
  <p>{esc(d['description'])}</p>
  <div class="downloads">{buttons}</div>
  <div class="two-col">
    <div><h3>Versão {esc(d['version'])}</h3>{paragraphs(d.get('notes'))}</div>
    <div><h3>Requisitos</h3><ul class="req">{req}</ul></div>
  </div>
</section>"""
    return layout(f"{s['title']} — Download", "download", body)


def page_about(c):
    a = c["about"]

    def fig(ref, name, cls):
        u = img_url(ref)
        if not u:
            return '<div class="hero-char"></div>'
        return (f'<figure class="hero-char {cls}"><img class="sprite" src="{esc(u)}" alt="{esc(name)}">'
                f'<figcaption>{esc(name)}</figcaption></figure>')

    body = f"""
<section class="card"><h1>{esc(a['game_title'])}</h1><div class="prose">{paragraphs(a['game_text'])}</div></section>
<section class="card chars"><h2>{esc(a['characters_title'])}</h2>
  <div class="duo">
    {fig(a.get('joao_image'), a.get('joao_name', 'João'), 'left')}
    <div class="prose duo-text">{paragraphs(a['characters_text'])}</div>
    {fig(a.get('emilia_image'), a.get('emilia_name', 'Emília'), 'right')}
  </div>
  <div class="choice"><h3>{esc(a.get('choice_title'))}</h3>{paragraphs(a.get('choice_text'))}</div>
</section>"""
    return layout(f"{c['site']['title']} — Sobre o Jogo", "sobre", body)


def page_devs(c):
    d = c["devs"]
    cards = ""
    for p in d.get("list", []):
        photo = img_url(p.get("photo"))
        pic = f'<img src="{esc(photo)}" alt="{esc(p.get("name"))}">' if photo else '<div class="nophoto">?</div>'
        cards += f"""<article class="dev">{pic}<h3>{esc(p.get('name'))}</h3>
<span class="role">{esc(p.get('role'))}</span><p>{esc(p.get('bio'))}</p></article>"""
    body = f"""<section class="card"><h1>Desenvolvedores</h1><p>{esc(d.get('intro'))}</p>
<div class="devs">{cards}</div></section>"""
    return layout(f"{c['site']['title']} — Desenvolvedores", "devs", body)


def page_admin(c, logged, setup=False, error=""):
    err = f'<p class="error">{esc(error)}</p>' if error else ""
    if setup:
        body = f"""<section class="card narrow"><h1>Criar senha</h1>
<p>Primeiro acesso: escolha a senha do painel (mínimo 8 caracteres).</p>{err}
<form method="post" action="/admin/setup"><label>Nova senha<input type="password" name="password" minlength="8" required autofocus></label>
<label>Repita a senha<input type="password" name="password2" minlength="8" required></label>
<button class="btn">Salvar senha</button></form></section>"""
        return layout("Admin — School Rush", "", body)
    if not logged:
        body = f"""<section class="card narrow"><h1>Painel do dono</h1>{err}
<form method="post" action="/admin/login"><label>Senha<input type="password" name="password" required autofocus></label>
<button class="btn">Entrar</button></form></section>"""
        return layout("Admin — School Rush", "", body)
    head = '<link rel="stylesheet" href="/static/admin.css"><script defer src="/static/admin.js"></script>'
    body = """<section class="card" id="admin-root"><h1>Painel do dono</h1><p>Carregando…</p></section>"""
    return layout("Admin — School Rush", "", body, head)


# ---------------------------------------------------------------- handler
class Handler(BaseHTTPRequestHandler):
    server_version = "SchoolRush/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # -- helpers
    def client_ip(self):
        return self.client_address[0]

    def token(self):
        raw = self.headers.get("Cookie", "")
        try:
            jar = cookies.SimpleCookie(raw)
            return jar["sr_session"].value if "sr_session" in jar else ""
        except Exception:
            return ""

    def is_admin(self):
        return session_ok(self.token())

    def send_bytes(self, code, data, ctype="text/html; charset=utf-8", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_html(self, text, code=200, headers=None):
        h = {"Cache-Control": "no-store"}
        h.update(headers or {})
        self.send_bytes(code, text.encode("utf-8"), headers=h)

    def send_json(self, obj, code=200):
        self.send_bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                        "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def redirect(self, where, headers=None):
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def read_body(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("Corpo grande demais")
        return self.rfile.read(n)

    def read_form(self):
        from urllib.parse import parse_qs
        raw = self.read_body(10_000).decode("utf-8", "replace")
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def serve_file(self, path, ctype=None, download_name=None, cache=True):
        try:
            size = path.stat().st_size
            f = open(path, "rb")
        except OSError:
            return self.send_bytes(404, b"Nao encontrado", "text/plain; charset=utf-8")
        ctype = ctype or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        with f:
            start, end = 0, size - 1
            code = 200
            rng = self.headers.get("Range")
            if rng:
                m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
                if m and (m.group(1) or m.group(2)):
                    if m.group(1):
                        start = int(m.group(1))
                        end = int(m.group(2)) if m.group(2) else size - 1
                    else:
                        start = max(0, size - int(m.group(2)))
                    end = min(end, size - 1)
                    if start > end:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    code = 206
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("X-Content-Type-Options", "nosniff")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if download_name:
                self.send_header("Content-Disposition",
                                 f"attachment; filename*=UTF-8''{quote(download_name)}")
            self.send_header("Cache-Control", "public, max-age=3600" if cache else "no-store")
            self.end_headers()
            if self.command == "HEAD":
                return
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1024 * 1024, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    # -- GET / HEAD
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        c = None
        if path == "/":
            return self.send_html(page_download(load_content()))
        if path == "/sobre":
            return self.send_html(page_about(load_content()))
        if path == "/desenvolvedores":
            return self.send_html(page_devs(load_content()))
        if path == "/admin":
            if not password_is_set():
                return self.send_html(page_admin(None, False, setup=True))
            return self.send_html(page_admin(load_content(), self.is_admin()))
        if path == "/api/admin/content":
            if not self.is_admin():
                return self.send_json({"error": "não autorizado"}, 401)
            return self.send_json(load_content())
        if path.startswith("/static/"):
            p = (STATIC / path[8:]).resolve()
            if STATIC in p.parents and p.is_file():
                return self.serve_file(p, cache=not path.endswith((".js", ".css")))
        if path.startswith("/media/"):
            p = (IMAGES / path[7:]).resolve()
            if IMAGES in p.parents and p.is_file() and p.suffix.lower() in IMAGE_EXT:
                return self.serve_file(p)
        if path.startswith("/files/"):
            fid = path[7:]
            for f in load_content()["download"]["files"]:
                if f["id"] == fid:
                    p = GAMES / f["id"]
                    return self.serve_file(p, "application/octet-stream", f["name"], cache=False)
        self.send_html(layout("Página não encontrada", "",
                              '<section class="card"><h1>404</h1><p>Esta fase não existe. '
                              '<a href="/">Voltar ao início</a></p></section>'), 404)

    # -- POST
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/admin/setup":
                if password_is_set():
                    return self.redirect("/admin")
                f = self.read_form()
                pw = f.get("password", "")
                if len(pw) < 8 or pw != f.get("password2"):
                    return self.send_html(page_admin(None, False, setup=True,
                                                     error="As senhas precisam ser iguais e ter 8+ caracteres."))
                set_password(pw)
                return self.login_ok()
            if path == "/admin/login":
                ip = self.client_ip()
                if too_many_fails(ip):
                    return self.send_html(page_admin(None, False, error="Muitas tentativas. Aguarde 10 minutos."), 429)
                f = self.read_form()
                if check_password(f.get("password", "")):
                    return self.login_ok()
                FAILS.setdefault(ip, []).append(time.time())
                time.sleep(0.8)
                return self.send_html(page_admin(None, False, error="Senha incorreta."), 401)
            if path == "/admin/logout":
                SESSIONS.pop(self.token(), None)
                return self.redirect("/admin", {"Set-Cookie": "sr_session=; Max-Age=0; Path=/"})

            # --- API protegida
            if not path.startswith("/api/admin/"):
                return self.send_json({"error": "não encontrado"}, 404)
            if not self.is_admin():
                return self.send_json({"error": "não autorizado"}, 401)
            if self.headers.get("X-Requested-With") != "SchoolRush":
                return self.send_json({"error": "requisição inválida"}, 400)

            if path == "/api/admin/content":
                incoming = json.loads(self.read_body(MAX_JSON_BYTES))
                cur = load_content()
                # arquivos de download são geridos só pelos endpoints de upload/exclusão
                for sec in ("site", "about", "devs"):
                    if isinstance(incoming.get(sec), dict):
                        cur[sec].update(incoming[sec])
                dl = incoming.get("download", {})
                for k in ("headline", "description", "version", "requirements", "notes"):
                    if k in dl:
                        cur["download"][k] = str(dl[k])
                labels = {f.get("id"): str(f.get("label", ""))[:80]
                          for f in dl.get("files", []) if isinstance(f, dict)}
                for f in cur["download"]["files"]:  # só o rótulo muda; nunca adiciona/remove arquivos
                    if f["id"] in labels:
                        f["label"] = labels[f["id"]]
                save_content(cur)
                return self.send_json({"ok": True})

            if path == "/api/admin/password":
                data = json.loads(self.read_body(10_000))
                if os.environ.get("ADMIN_PASSWORD"):
                    return self.send_json({"error": "A senha está definida pela variável ADMIN_PASSWORD."}, 400)
                if not check_password(data.get("current", "")) or len(data.get("new", "")) < 8:
                    return self.send_json({"error": "Senha atual incorreta ou nova senha curta (mín. 8)."}, 400)
                set_password(data["new"])
                return self.send_json({"ok": True})

            if path == "/api/admin/upload-game":
                return self.upload_game()
            if path == "/api/admin/upload-image":
                return self.upload_image()
            if path == "/api/admin/delete-game":
                fid = json.loads(self.read_body(10_000)).get("id", "")
                cur = load_content()
                files = cur["download"]["files"]
                keep = [f for f in files if f["id"] != fid]
                if len(keep) != len(files):
                    cur["download"]["files"] = keep
                    save_content(cur)
                    try:
                        (GAMES / fid).unlink()
                    except OSError:
                        pass
                return self.send_json({"ok": True})
            return self.send_json({"error": "não encontrado"}, 404)
        except (ValueError, json.JSONDecodeError) as e:
            return self.send_json({"error": f"Dados inválidos: {e}"}, 400)

    def login_ok(self):
        tok = new_session()
        self.redirect("/admin", {
            "Set-Cookie": f"sr_session={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_TTL}"
        })

    def upload_game(self):
        """Corpo bruto = arquivo; nome em X-Filename (URL-encoded). Gravado em blocos."""
        name = safe_filename(unquote(self.headers.get("X-Filename", "jogo")))
        label = unquote(self.headers.get("X-Label", "")) or name
        size = int(self.headers.get("Content-Length") or 0)
        if size <= 0:
            return self.send_json({"error": "Arquivo vazio"}, 400)
        free = shutil.disk_usage(GAMES).free
        if size > free - 50 * 1024 * 1024:
            return self.send_json({"error": "Sem espaço em disco no servidor"}, 507)
        fid = secrets.token_hex(12)
        dest = GAMES / (fid + ".part")
        got = 0
        try:
            with open(dest, "wb") as out:
                while got < size:
                    chunk = self.rfile.read(min(1024 * 1024, size - got))
                    if not chunk:
                        break
                    out.write(chunk)
                    got += len(chunk)
            if got != size:
                dest.unlink(missing_ok=True)
                self.close_connection = True
                return self.send_json({"error": "Envio interrompido"}, 400)
            dest.replace(GAMES / fid)
        except OSError as e:
            dest.unlink(missing_ok=True)
            return self.send_json({"error": f"Erro ao gravar: {e}"}, 500)
        cur = load_content()
        cur["download"]["files"].append({
            "id": fid, "name": name, "label": label[:80], "size": size,
            "date": time.strftime("%Y-%m-%d %H:%M"),
        })
        save_content(cur)
        return self.send_json({"ok": True, "id": fid})

    def upload_image(self):
        name = safe_filename(unquote(self.headers.get("X-Filename", "img.png")))
        ext = Path(name).suffix.lower()
        size = int(self.headers.get("Content-Length") or 0)
        if ext not in IMAGE_EXT:
            return self.send_json({"error": "Use PNG, JPG, GIF ou WEBP"}, 400)
        if not 0 < size <= MAX_IMAGE_BYTES:
            return self.send_json({"error": "Imagem vazia ou maior que 10 MB"}, 400)
        data = self.rfile.read(size)
        fname = secrets.token_hex(8) + ext
        (IMAGES / fname).write_bytes(data)
        return self.send_json({"ok": True, "src": "media:" + fname})


def main():
    mimetypes.add_type("text/javascript", ".js")
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    print(f"\n  School Rush no ar!  →  http://localhost:{PORT}")
    print(f"  Painel do dono      →  http://localhost:{PORT}/admin")
    if not password_is_set():
        print("  (primeiro acesso ao /admin: você cria a senha)\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrado.")


if __name__ == "__main__":
    main()
