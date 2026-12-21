#!/usr/bin/env python3
"""Construit le site publié dans _site/.

- copie le site tel quel (index.html, pages, images, redirections…)
- transforme chaque article de content/articles/*.md en page HTML dans articles/
- ajoute ces articles en tête de la liste « Articles et conférences » de l’accueil

Si un article est incomplet (texte alternatif d’image manquant, date illisible…),
le script s’arrête avec un message clair : le site déjà en ligne reste inchangé.
"""
import datetime
import json
import html
import re
import shutil
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

import markdown
import yaml

try:
    from PIL import Image
except ImportError:  # le site se publie quand même, mais sans optimiser les images
    Image = None

ROOT = Path(__file__).parent
OUT = ROOT / "_site"
CONTENT = ROOT / "content" / "articles"
SITE = "https://delaisement.fr"

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]
MOIS_COURT = ["Janv.", "Fév.", "Mars", "Avr.", "Mai", "Juin", "Juil.",
              "Août", "Sept.", "Oct.", "Nov.", "Déc."]
# Écritures des mois déjà présentes dans la liste de l’accueil
MOIS_LU = {"janv.": 1, "fév.": 2, "févr.": 2, "mars": 3, "avr.": 4, "mai": 5, "juin": 6,
           "juil.": 7, "août": 8, "sept.": 9, "oct.": 10, "nov.": 11, "déc.": 12}

# Ne pas copier dans le site publié
EXCLUDE = {".git", ".github", ".gitignore", "_site", "content", "build.py",
           ".pages.yml", "README.md", "requirements.txt", "prerender.js", "__pycache__"}


class ArticleError(Exception):
    pass


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def parse_date(value, name):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ArticleError(f"{name} : la date « {value} » n’est pas lisible (format attendu : 2026-12-21).")


def read_article(path):
    raw = path.read_text(encoding="utf-8")
    m = re.match(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", raw, re.S)
    if not m:
        raise ArticleError(f"{path.name} : le début du fichier (titre, date…) est introuvable.")
    meta = yaml.safe_load(m.group(1)) or {}
    return meta, m.group(2)


def check_alt(alt, src, where):
    alt = (alt or "").strip()
    if not alt:
        raise ArticleError(f"{where} : l’image « {src} » n’a pas de texte alternatif. "
                           "Décris ce qu’on voit sur l’image, pour les personnes qui ne la voient pas.")
    if re.search(r"\.(jpe?g|png|gif|webp|svg)$", alt, re.I) or alt.lower() == Path(src).stem.lower():
        raise ArticleError(f"{where} : le texte alternatif de l’image « {src} » ressemble à un nom de fichier. "
                           "Décris plutôt ce qu’on voit sur l’image.")
    return alt


def media_src(src):
    # Dans Pages CMS, les images sont enregistrées avec le chemin /articles/media/...
    # Les pages d’articles sont dans le dossier articles/ : on utilise un chemin relatif.
    return re.sub(r"^/?articles/media/", "media/", src)


def render_body(body, where):
    out = markdown.markdown(body, extensions=["extra", "sane_lists"], output_format="html")
    # Le titre de la page est le seul h1 : les titres du texte descendent d’un niveau
    # et on évite les sauts de niveau (un h2 ne peut pas être suivi d’un h4)
    prev = [1]

    def heading(m):
        if m.group(1):  # balise fermante : même niveau que l’ouvrante
            return f"</h{prev[0]}"
        level = min(prev[0] + 1, min(6, int(m.group(2)) + 1))
        prev[0] = level
        return f"<h{level}"

    out = re.sub(r"<(/?)h([1-6])", heading, out)

    def img(m):
        tag = m.group(0)
        src = re.search(r'src="([^"]*)"', tag)
        alt = re.search(r'alt="([^"]*)"', tag)
        src = src.group(1) if src else ""
        alt = check_alt(html.unescape(alt.group(1)) if alt else "", src, where)
        return f'<img loading="lazy" src="{html.escape(media_src(src), quote=True)}" alt="{html.escape(alt, quote=True)}">'

    return re.sub(r"<img[^>]*>", img, out)


MAX_LARGEUR = 1600   # px : au-delà, l’image est réduite (le texte des articles fait environ 700 px de large)
QUALITE_WEBP = 85


_a_la_main = []


def utilisees_a_la_main():
    """Noms des images déjà utilisées par les articles écrits à la main (on ne les supprime pas)."""
    if not _a_la_main:
        noms = set()
        for p in (ROOT / "articles").glob("*.html"):
            noms.update(Path(unquote(x)).name for x in re.findall(r'src="media/([^"]+)"', p.read_text(encoding="utf-8")))
        _a_la_main.append(noms)
    return _a_la_main[0]


def optimise_images(page, slug):
    """Écoconception : chaque image JPG ou PNG d’un nouvel article est convertie en WebP et réduite à
    1600 px de large au plus. Les dimensions sont ajoutées pour éviter que la page saute au chargement.
    Les anciennes images (articles écrits à la main) ne sont pas touchées."""
    if Image is None:
        print("Attention : Pillow n’est pas installé, les images ne sont pas optimisées.", file=sys.stderr)
        return page

    def tag(m):
        before, src, after = m.group(1), html.unescape(m.group(2)), m.group(3)
        if not src.startswith("media/") or re.search(r"\.(svg|gif)$", src, re.I):
            return m.group(0)
        f = OUT / "articles" / unquote(src)
        deja = f.with_name(slugify(f.stem) + ".webp")
        if not f.exists() and deja.exists():  # même image déjà convertie pour un autre article
            with Image.open(deja) as im:
                w, h = im.size
            return f'{before}src="{html.escape("media/" + deja.name, quote=True)}"{after} width="{w}" height="{h}">'
        if not f.exists():
            raise ArticleError(f"{slug} : l’image « {src} » est introuvable dans articles/media. "
                               "Elle n’a peut-être pas été envoyée : réimporte-la dans l’article.")
        with Image.open(f) as im:
            im.load()
            if im.width > MAX_LARGEUR:
                im = im.resize((MAX_LARGEUR, round(im.height * MAX_LARGEUR / im.width)), Image.LANCZOS)
            w, h = im.size
            new = f.with_name(slugify(f.stem) + ".webp")
            if f.suffix.lower() == ".webp" and new == f and w == im.width and f.stat().st_size < 400_000:
                pass  # déjà léger
            else:
                im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(
                    new, "WEBP", quality=QUALITE_WEBP, alpha_quality=100, method=6)
        if new != f and f.name not in utilisees_a_la_main():
            f.unlink(missing_ok=True)
        new_src = "media/" + new.name
        print(f"image : {src} → {new_src} ({w}×{h}, {new.stat().st_size // 1024} Ko)")
        return f'{before}src="{html.escape(new_src, quote=True)}"{after} width="{w}" height="{h}">'

    return re.sub(r'(<img[^>]*?)src="([^"]*)"([^>]*?)>', tag, page)


def seo_head(title, desc, path, date_iso, lang):
    """Balises de référencement d’une page d’article : description, adresse canonique,
    aperçu de partage (Open Graph) et données structurées (schema.org Article)."""
    url = f"{SITE}/{path}"
    full = f"{title} – Elodie Delaisement"
    d = html.escape(desc, quote=True)
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": title, "description": desc,
          "datePublished": date_iso, "inLanguage": lang, "mainEntityOfPage": url,
          "image": f"{SITE}/og-image.jpg",
          "author": {"@type": "Person", "name": "Elodie Delaisement", "url": f"{SITE}/"}}
    ld_json = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    return (f'<meta name="description" content="{d}">\n'
            f'<link rel="canonical" href="{url}">\n'
            f'<meta property="og:type" content="article"><meta property="og:locale" content="{"fr_FR" if lang == "fr" else "en_US"}">'
            f'<meta property="og:site_name" content="Elodie Delaisement">\n'
            f'<meta property="og:title" content="{html.escape(full, quote=True)}"><meta property="og:description" content="{d}">\n'
            f'<meta property="og:url" content="{url}"><meta property="og:image" content="{SITE}/og-image.jpg">'
            f'<meta name="twitter:card" content="summary_large_image">\n'
            f'<link rel="icon" href="../favicon.svg" type="image/svg+xml"><link rel="icon" href="../favicon-48.png" sizes="48x48" type="image/png">'
            f'<link rel="apple-touch-icon" href="../apple-touch-icon.png">\n'
            f'<script type="application/ld+json">{ld_json}</script>\n')


def build_page(slug, meta, body):
    where = slug
    title = str(meta.get("title") or "").strip()
    if not title:
        raise ArticleError(f"{slug} : le titre est obligatoire.")
    d = parse_date(meta.get("date"), slug)
    summary = str(meta.get("summary") or "").strip()
    if not summary:
        raise ArticleError(f"{slug} : le résumé est obligatoire (une ou deux phrases, affichées sur l’accueil).")
    kind = str(meta.get("kind") or "Article")
    lang = str(meta.get("lang") or "fr")
    date_txt = f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]} {d.year}"

    feat = ""
    cover = meta.get("cover")
    if cover:
        alt = check_alt(meta.get("cover_alt"), str(cover), f"{slug} (image de couverture)")
        feat = (f'<div class="feature"><img src="{html.escape(media_src(str(cover)), quote=True)}" '
                f'alt="{html.escape(alt, quote=True)}"></div>')

    content = render_body(body, where)
    t = html.escape(title)
    foreign = f' lang="{html.escape(lang, quote=True)}"' if lang != "fr" else ""
    fr = ' lang="fr"' if lang != "fr" else ""
    page = f'''<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{t} – Elodie Delaisement</title>
{seo_head(title, summary, f"articles/{slug}.html", d.isoformat(), lang)}<link rel="stylesheet" href="../base.css"><link rel="stylesheet" href="article.css"></head>
<body><a class="skip" href="#main">Aller au contenu</a>
<div class="wrap"><header class="top"><b>Elodie Delaisement</b><a href="../index.html#articles">Retour au portfolio</a></header>
<main id="main" tabindex="-1"><article{foreign}>
<p class="meta"{fr}>{html.escape(kind)} · {date_txt}</p>
<h1>{t}</h1>
{feat}
{content}
<a class="back"{fr} href="../index.html#articles">← Retour au portfolio</a>
</article></main></div></body></html>
'''
    entry = {"when": f"{MOIS_COURT[d.month - 1]} {d.year}", "href": f"articles/{slug}.html",
             "title": html.escape(title, quote=False), "text": html.escape(summary, quote=False)}
    return page, entry, (d.year, d.month, d.day)


def js_string(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("${", "\\${") + '"'


def js_entry(e):
    return ("{ when: %s, href: %s, title: %s, text: %s }"
            % tuple(js_string(e[k]) for k in ("when", "href", "title", "text")))


def inject_in_index(index_html, new_entries):
    marker = "/*NEW-ARTICLES*/"
    if marker not in index_html:
        raise ArticleError("index.html : le repère /*NEW-ARTICLES*/ est introuvable dans la liste ARTICLES.")
    start = index_html.index("const ARTICLES = [")
    end = index_html.index("];", start)
    block = index_html[start:end]
    old = [ln for ln in block.splitlines() if re.match(r'\s*\{ when: "', ln)]

    def old_key(line):
        m = re.match(r'\s*\{ when: "([^"]+?) (\d{4})"', line)
        return (int(m.group(2)), MOIS_LU.get(m.group(1).lower(), 0), 0) if m else (0, 0, 0)

    items = [(old_key(ln), ln.strip().rstrip(",")) for ln in old]
    items += [(k, js_entry(e)) for k, e in new_entries]
    items.sort(key=lambda it: it[0], reverse=True)  # tri stable : les plus récents d’abord
    rebuilt = "const ARTICLES = [\n  " + marker + "\n" + ",\n".join("  " + s for _, s in items) + "\n"
    return index_html[:start] + rebuilt + index_html[end:]


def ecrire_plan_du_site():
    """sitemap.xml : l’accueil et chaque page d’article (les anciennes adresses redirigées n’y figurent pas)."""
    urls = [f"{SITE}/"] + [f"{SITE}/articles/{p.name}" for p in sorted((OUT / "articles").glob("*.html"))]
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
           + "".join(f"  <url><loc>{html.escape(u)}</loc></url>\n" for u in urls) + "</urlset>\n")
    (OUT / "sitemap.xml").write_text(xml, encoding="utf-8")


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT, OUT, ignore=lambda d, names: [n for n in names if Path(d) == ROOT and n in EXCLUDE])

    pages, entries, errors, slugs = {}, [], [], set()
    for path in sorted(CONTENT.glob("*.md")) if CONTENT.exists() else []:
        try:
            meta, body = read_article(path)
            if meta.get("draft"):
                print(f"brouillon ignoré : {path.name}")
                continue
            slug = slugify(re.sub(r"^\d{4}-\d{2}-\d{2}-", "", path.stem))
            if not slug:
                raise ArticleError(f"{path.name} : nom de fichier inutilisable.")
            if slug in slugs or (ROOT / "articles" / f"{slug}.html").exists():
                raise ArticleError(f"{path.name} : une page « {slug} » existe déjà. Change le nom du fichier.")
            slugs.add(slug)
            page, entry, key = build_page(slug, meta, body)
            pages[slug] = optimise_images(page, slug)
            entries.append((key, entry))
            print(f"article : {slug}")
        except ArticleError as e:
            errors.append(str(e))
    if errors:
        print("\nLe site n’a pas été publié :", file=sys.stderr)
        for e in errors:
            print(" - " + e, file=sys.stderr)
        sys.exit(1)

    (OUT / "articles").mkdir(exist_ok=True)
    for slug, page in pages.items():
        (OUT / "articles" / f"{slug}.html").write_text(page, encoding="utf-8")
    idx = OUT / "index.html"
    try:
        idx.write_text(inject_in_index(idx.read_text(encoding="utf-8"), entries), encoding="utf-8")
    except ArticleError as e:
        print(f"\n{e}", file=sys.stderr)
        sys.exit(1)
    ecrire_plan_du_site()
    print(f"{len(pages)} article(s) ajouté(s) → {OUT}")


if __name__ == "__main__":
    main()
