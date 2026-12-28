#!/usr/bin/env python3
"""Converte o export.json do Ghost em Markdown para o Hugo.

Uso: python3 scripts/importar_ghost.py CAMINHO/export.json
Só posts e páginas publicados e públicos entram. O resto é apenas listado.
"""
import html, json, re, sys
from html.parser import HTMLParser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SITE = "https://www.felipehummel.com"


def limpar_url(u):
    u = u.replace("__GHOST_URL__", SITE)
    u = re.sub(r"([?&])ref=(?:www\.)?felipehummel\.com(&|$)", lambda m: m[1] if m[2] == "&" else "", u)
    u = re.sub(r"^https?://storage\.ghost\.io/c/[^?]*?/content/images/", "/content/images/", u)
    u = re.sub(r"^https?://(www\.)?felipehummel\.com(?=/)", "", u)
    if re.match(r"^(twitter|x)\.com/", u):
        u = "https://" + u
    return u


class ParaMarkdown(HTMLParser):
    INLINE = {"strong": "**", "b": "**", "em": "*", "i": "*", "code": "`"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocos, self.buf, self.links = [], [], []
        self.pilha, self.listas, self.cru, self.nivel_cru = [], [], [], 0
        self.desconhecidas = set()

    def fechar(self, prefixo=""):
        t = "".join(self.buf)
        self.buf = []
        t = re.sub(r"[ \t\n]+(?=\\\n)|[ \t]+", lambda m: "" if "\n" in m[0] else " ", t).strip()
        t = re.sub(r"(\\\n?)+$", "", t).strip() if t.endswith("\\") else t
        if t:
            if "blockquote" in self.pilha:
                prefixo = "> " + prefixo
                t = t.replace("\n", "\n> ")
            self.blocos.append(prefixo + t)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.nivel_cru or tag in ("iframe", "figure", "table", "div", "script", "video", "audio"):
            if tag not in ("img", "br", "hr", "input", "source"):
                self.nivel_cru += 1
            self.cru.append(self.get_starttag_text())
            return
        if tag in ("p", "blockquote", "ul", "ol", "li") or re.fullmatch(r"h[1-6]", tag):
            if tag != "p" or "li" not in self.pilha:
                if self.buf and "".join(self.buf).strip():
                    self.fechar()
            self.pilha.append(tag)
            if tag in ("ul", "ol"):
                self.listas.append([tag, 0])
        elif tag in self.INLINE:
            self.buf.append(self.INLINE[tag])
        elif tag == "a":
            self.links.append(limpar_url(a.get("href", "")))
            self.buf.append("[")
        elif tag == "br":
            self.buf.append("\\\n")
        elif tag == "hr":
            self.fechar()
            self.blocos.append("---")
        elif tag == "img":
            self.buf.append(f"![{a.get('alt', '')}]({limpar_url(a.get('src', ''))})")
        else:
            self.desconhecidas.add(tag)

    def handle_endtag(self, tag):
        if self.nivel_cru:
            self.cru.append(f"</{tag}>")
            self.nivel_cru -= 1
            if not self.nivel_cru:
                self.blocos.append("".join(self.cru))
                self.cru = []
            return
        if tag in self.INLINE:
            m = self.INLINE[tag]
            # Markdown não aceita espaço colado por dentro do marcador.
            i = len(self.buf) - 1
            while i >= 0 and self.buf[i] != m:
                i -= 1
            miolo = "".join(self.buf[i + 1:])
            nucleo = miolo.strip()
            del self.buf[i:]
            if nucleo:
                ini = miolo[: len(miolo) - len(miolo.lstrip())]
                fim = miolo[len(miolo.rstrip()):]
                self.buf.append(f"{ini}{m}{nucleo}{m}{fim}")
        elif tag == "a":
            self.buf.append(f"]({self.links.pop()})")
        elif re.fullmatch(r"h[1-6]", tag):
            t = "".join(self.buf)
            self.buf = [re.sub(r"^\*\*(.*)\*\*$", r"\1", t.strip())]
            self.fechar("#" * int(tag[1]) + " ")
            self.pilha.pop()
        elif tag == "li":
            l = self.listas[-1]
            l[1] += 1
            self.fechar("- " if l[0] == "ul" else f"{l[1]}. ")
            self.pilha.pop()
        elif tag in ("p", "blockquote", "ul", "ol"):
            if tag == "p" and "li" in self.pilha:
                self.pilha.pop()
                return
            self.fechar()
            self.pilha.pop()
            if tag in ("ul", "ol"):
                self.listas.pop()

    def handle_data(self, d):
        if self.nivel_cru:
            self.cru.append(html.escape(d, quote=False))
        else:
            self.buf.append(re.sub(r"([\\*_\[\]`<])", r"\\\1", d).replace("\n", " "))


def para_markdown(h):
    h = re.sub(r"<!--.*?-->", "", h or "", flags=re.S)
    p = ParaMarkdown()
    p.feed(h)
    p.fechar()
    if p.desconhecidas:
        print("  aviso: tags sem conversão:", p.desconhecidas)
    return re.sub(r"(?m)^((?:- |\d+\. ).*)\n\n(?=- |\d+\. )", r"\1\n", "\n\n".join(p.blocos)) + "\n"


def y(v):
    return json.dumps(v, ensure_ascii=False)


def main(caminho):
    d = json.load(open(caminho, encoding="utf-8"))
    d = d["db"][0]["data"] if "db" in d else d.get("data", d)
    tags = {t["id"]: t for t in d.get("tags", [])}
    meta = {m["post_id"]: m for m in d.get("posts_meta", [])}
    por_post = {}
    for pt in sorted(d.get("posts_tags", []), key=lambda x: x.get("sort_order", 0)):
        por_post.setdefault(pt["post_id"], []).append(tags[pt["tag_id"]])
    for p in d["posts"]:
        tipo = p.get("type", "post")
        if p["status"] != "published" or p.get("visibility", "public") != "public":
            print(f"FORA  {tipo:4} {p['status']}/{p.get('visibility')}  {p['title']}")
            continue
        pub = [t["name"] for t in por_post.get(p["id"], []) if t.get("visibility", "public") == "public"]
        f = [("title", p["title"])]
        if tipo == "post":
            f += [("slug", p["slug"]), ("date", p["published_at"]), ("lastmod", p["updated_at"])]
            f += [("guid", p["id"])]
        if pub:
            f.append(("tags", pub))
        if p.get("custom_excerpt"):
            f.append(("description", p["custom_excerpt"]))
        m = meta.get(p["id"], {})
        c = limpar_url(p.get("feature_image") or "")
        if c:
            f.append(("image", c))
        if m.get("feature_image_caption"):
            f.append(("imageCaption", re.sub(r"\?utm_source=ghost[^\"']*", "", m["feature_image_caption"])))
        if p["slug"] == "wheres-my-feedback-loop":
            f.append(("lang", "en"))
        destino = RAIZ / "content" / ("posts" if tipo == "post" else "") / f"{p['slug']}.md"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text("---\n" + "".join(f"{k}: {y(v)}\n" for k, v in f) + "---\n\n" + para_markdown(p["html"]), encoding="utf-8")
        print(f"OK    {tipo:4} /{p['slug']}/")

if __name__ == "__main__":
    main(sys.argv[1])
