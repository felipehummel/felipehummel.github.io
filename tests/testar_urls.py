#!/usr/bin/env python3
"""Confere se todo endereço do blog antigo continua respondendo.

  python3 tests/testar_urls.py                  # testa a pasta public/, imitando o GitHub Pages
  python3 tests/testar_urls.py https://endereco # testa um site no ar
"""
import http.server, re, sys, threading, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PUB = RAIZ / "public"
CANONICO = "https://www.felipehummel.com"


class Pages(http.server.SimpleHTTPRequestHandler):
    """Regras do GitHub Pages: pasta sem barra vira 301; índice é index.html ou, sem ele, index.xml."""

    def do_GET(self):
        rel = urllib.parse.unquote(self.path.split("?")[0])
        alvo, cod = PUB / rel.lstrip("/"), 200
        if alvo.is_dir():
            if not rel.endswith("/"):
                self.send_response(301)
                self.send_header("Location", urllib.parse.quote(rel) + "/")
                self.end_headers()
                return
            alvo = next((alvo / n for n in ("index.html", "index.xml") if (alvo / n).is_file()), None)
        elif rel.endswith("/"):
            alvo = None
        if not alvo or not alvo.is_file():
            alvo, cod = PUB / "404.html", 404
        corpo = alvo.read_bytes()
        self.send_response(cod)
        self.send_header("Content-Type", "application/xml" if alvo.suffix == ".xml" else self.guess_type(str(alvo)))
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *a):
        pass


class SemRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


abrir = urllib.request.build_opener(SemRedir).open


def pegar(url):
    try:
        r = abrir(url, timeout=20)
    except urllib.error.HTTPError as e:
        r = e
    return r.status, r.headers, r.read()


def main():
    if len(sys.argv) > 1:
        base = sys.argv[1].rstrip("/")
    else:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
    falhas = 0
    linhas = [l for l in (RAIZ / "tests/urls.txt").read_text(encoding="utf-8").splitlines() if l and l[0] != "#"]
    for linha in linhas:
        caminho, tipo, quer = (x.strip() for x in linha.split("|"))
        st, cab, corpo = pegar(base + caminho)
        erro, viu = "", f"{st} {cab.get('Content-Type', '').split(';')[0]}"
        texto = corpo.decode("utf-8", "replace")
        if st != 200:
            erro = f"status {st}"
        elif tipo == "html":
            canon = re.search(r'rel="?canonical"? href="?([^" >]+)', texto)
            if quer not in texto:
                erro = "conteúdo diferente"
            elif not canon or canon[1] != CANONICO + caminho:
                erro = f"canonical {canon and canon[1]}"
        elif tipo == "redir":
            m = re.search(r'http-equiv="?refresh"? content="0; ?url=([^"]+)"', texto)
            destino = m and re.sub(r"^https?://[^/]+", "", m[1])
            viu += f" -> {destino}"
            if destino != quer or pegar(base + quer)[0] != 200:
                erro = f"redireciona para {destino}"
        elif tipo == "feed":
            itens = ET.fromstring(corpo).findall("channel/item")
            viu += f", {len(itens)} itens"
            if len(itens) != int(quer) or any(not i.findtext("guid") for i in itens):
                erro = "itens do feed"
        elif quer and quer not in texto:
            erro = "conteúdo diferente"
        if not erro and caminho.endswith("/") and caminho != "/":
            st2, cab2, _ = pegar(base + caminho[:-1])
            viu += f"; sem barra {st2}"
            if st2 != 301 or not cab2["Location"].endswith(caminho):
                erro = f"sem barra: {st2}"
        falhas += bool(erro)
        print(f"{'FALHA' if erro else 'ok   '} {caminho:70} {viu}{'  <- ' + erro if erro else ''}")
    # Links internos quebrados
    if len(sys.argv) == 1:
        for f in PUB.rglob("*.html"):
            for u in re.findall(r'(?:href|src)=["\']?(/[^"\' >#]*)', f.read_text(encoding="utf-8")):
                if not u.startswith("//") and pegar(base + u)[0] != 200:
                    falhas += 1
                    print("FALHA link interno", u, "em", f.relative_to(PUB))
    print(f"\n{len(linhas)} endereços, {falhas} falhas")
    return falhas > 0


sys.exit(main())
