#!/usr/bin/env python3
"""Static site generator for maxdarkosadze.com.

Content lives in content/en.json and content/ka.json (and content/site.json).
Running `python3 build.py` regenerates every HTML page in en/ and ka/.

Nothing here needs a package manager, a framework or an internet connection.
"""

import html
import hashlib
import json
import urllib.parse
import os
import subprocess
import re
import shutil
from datetime import date

ROOT = os.path.dirname(os.path.abspath(__file__))
CONTENT_DIR = os.path.join(ROOT, "content")
LANGS = ["en", "ka"]
PAGE_KEYS = ["home", "about", "articles", "films", "game", "news", "foundation", "gallery", "legend", "guestbook", "booking", "faq", "search", "contact", "press"]


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def load(name):
    with open(os.path.join(CONTENT_DIR, name), encoding="utf-8") as fh:
        return json.load(fh)


IMAGES = {}


def load_manifest():
    """Pixel sizes written by tools/images.py; absent is fine."""
    path = os.path.join(ROOT, "assets", "img", "manifest.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def img_tag(src, alt, depth, *, eager=False, extra="", sizes=""):
    """An <img> that reserves its own space and offers a phone-sized file."""
    attrs = [
        'src="%s"' % asset(src, depth),
        'alt="%s"' % esc(alt or ""),
    ]
    size = IMAGES.get(src)
    if size:
        attrs.append('width="%d" height="%d"' % (size[0], size[1]))
    small = src.rsplit(".", 1)[0] + "-800.jpg"
    if small in IMAGES and size and size[0] > IMAGES[small][0]:
        attrs.append('srcset="%s %dw, %s %dw"' % (
            asset(small, depth), IMAGES[small][0], asset(src, depth), size[0]))
        attrs.append('sizes="%s"' % (sizes or "(max-width: 700px) 100vw, %dpx" % min(size[0], 1140)))
    attrs.append('loading="%s"' % ("eager" if eager else "lazy"))
    attrs.append('decoding="async"')
    attrs.append("data-slot")
    if extra:
        attrs.append(extra)
    tag = "<img %s>" % " ".join(attrs)

    # the same picture in WebP, when it has been written, for the browsers that
    # ask for it; everything else takes the JPEG exactly as before
    webp = src.rsplit(".", 1)[0] + ".webp"
    small_webp = small.rsplit(".", 1)[0] + ".webp"
    if webp in IMAGES:
        if small_webp in IMAGES and size and size[0] > IMAGES[small_webp][0]:
            srcset = "%s %dw, %s %dw" % (asset(small_webp, depth), IMAGES[small_webp][0],
                                         asset(webp, depth), IMAGES[webp][0])
        else:
            srcset = asset(webp, depth)
        source = '<source type="image/webp" srcset="%s"%s>' % (
            srcset,
            ' sizes="%s"' % (sizes or "(max-width: 700px) 100vw, %dpx" % min(size[0], 1140))
            if size else "")
        return "<picture>%s%s</picture>" % (source, tag)
    return tag


def preload_image(src, depth, sizes):
    """Ask for the first screen's photograph from the <head>, at high priority,
    in the same WebP and the same sizes the <picture> will choose — so on a slow
    connection it does not wait behind the fonts."""
    small = src.rsplit(".", 1)[0] + "-800.webp"
    big = src.rsplit(".", 1)[0] + ".webp"
    if big not in IMAGES:
        return ""
    if small in IMAGES and IMAGES[small][0] < IMAGES[big][0]:
        srcset = "%s %dw, %s %dw" % (asset(small, depth), IMAGES[small][0], asset(big, depth), IMAGES[big][0])
    else:
        srcset = "%s %dw" % (asset(big, depth), IMAGES[big][0])
    return ('<link rel="preload" as="image" type="image/webp" fetchpriority="high" '
            'imagesrcset="%s" imagesizes="%s">' % (esc(srcset), esc(sizes)))


def esc(text):
    return html.escape(str(text), quote=True)


PLACEHOLDER_RE = re.compile(r"\[\[([^\[\]]*)\]\]")


LINK_RE = re.compile(r"\[([^\[\]]+)\]\((https?://[^)\s]+)\)")


def inline(text):
    """Escape, then render [text](url) links, **bold**, *italic* and [[placeholders]]."""
    out = esc(text)
    out = LINK_RE.sub(
        r'<a href="\2" target="_blank" rel="noopener me">\1</a>', out
    )
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", out)
    while True:
        new = PLACEHOLDER_RE.sub(r'<span class="ph">\1</span>', out)
        if new == out:
            return new
        out = new


def plain(text):
    """Strip the [[ ]] placeholder markers — for meta tags and structured data."""
    out = str(text)
    while True:
        new = PLACEHOLDER_RE.sub(r"\1", out)
        if new == out:
            return new
        out = new


def prefix(depth):
    return "../" * depth


def asset(path, depth):
    return prefix(depth) + path


def git_date(*paths):
    """The day the given paths last changed in git (YYYY-MM-DD); today when
    git has nothing to say (a fresh checkout without history, say)."""
    rel = [os.path.relpath(p, ROOT) if os.path.isabs(p) else p for p in paths]
    try:
        # uncommitted edits are today's changes
        dirty = subprocess.run(["git", "status", "--porcelain", "--"] + rel, cwd=ROOT,
                               capture_output=True, text=True, timeout=10).stdout.strip()
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--"] + rel, cwd=ROOT,
                             capture_output=True, text=True, timeout=10).stdout.strip()
        if out and not dirty:
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    return date.today().isoformat()


def build_stamp():
    """A short fingerprint of the stylesheet and the script. Every page asks for
    them as style.css?v=<stamp>, so a page can only ever be drawn with the exact
    stylesheet it was built with — a phone holding yesterday's copy of the CSS
    fetches the new one the moment it opens a new page."""
    h = hashlib.sha1()
    for rel in ("assets/css/style.css", "assets/js/main.js"):
        with open(os.path.join(ROOT, rel), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()[:10]


def stamped(path, depth):
    return "%s?v=%s" % (asset(path, depth), STAMP)


def page_path(lang, key, slug=None):
    if key == "article":
        return "%s/articles/%s.html" % (lang, slug)
    if key == "home":
        return "%s/index.html" % lang
    if key == "game":                     # the address says what it is
        return "%s/void-mafia.html" % lang
    return "%s/%s.html" % (lang, key)


def link(lang, key, depth, slug=None):
    return prefix(depth) + page_path(lang, key, slug)


def word_count(article):
    words = 0
    for block in article["blocks"]:
        if "text" in block:
            words += len(str(block["text"]).split())
        for item in block.get("items", []):
            words += len(str(item).split())
    return words


def reading_time(article):
    return max(1, round(word_count(article) / 180))


MONTHS = {
    "ka": ["იანვარი", "თებერვალი", "მარტი", "აპრილი", "მაისი", "ივნისი", "ივლისი",
           "აგვისტო", "სექტემბერი", "ოქტომბერი", "ნოემბერი", "დეკემბერი"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}


def human_date(lang, iso):
    """2026-09-21 as a reader says it: "21 სექტემბერი 2026", "21 September 2026"."""
    try:
        y, m, d = (int(x) for x in iso.split("-"))
    except (ValueError, AttributeError):
        return iso or ""
    return "%d %s %d" % (d, MONTHS.get(lang, MONTHS["en"])[m - 1], y)


def date_tag(lang, iso):
    """A <time> the reader sees and a machine can read."""
    if not iso:
        return ""
    return '<time datetime="%s">%s</time>' % (esc(iso), esc(human_date(lang, iso)))


# --------------------------------------------------------------------------
# components
# --------------------------------------------------------------------------

MISSING_IMAGES = set()


def figure(src, alt, caption, depth, classes="fig"):
    # a photograph that has not been supplied yet is left out, not shown as an
    # empty frame; the build lists it at the end so it can be added
    if not os.path.exists(os.path.join(ROOT, src)):
        MISSING_IMAGES.add(src)
        return ""
    size = IMAGES.get(src)
    if size and size[1] > size[0] and "fig-portrait" not in classes:
        classes += " fig-tall"      # taller than it is wide: do not let it run away
    caption_html = (
        '<figcaption>%s</figcaption>' % inline(caption) if caption else ""
    )
    # a tall picture is capped by the screen's height, so its width follows
    # from its proportions; given here, the page can hold the space before the
    # file arrives instead of opening it up when it does
    ratio = ' style="--ar: %.4f"' % (size[0] / size[1]) if size else ""
    return (
        '<figure class="%s"%s>'
        '<div class="img-slot" data-path="%s">%s</div>%s</figure>'
    ) % (classes, ratio, esc(src), img_tag(src, alt, depth), caption_html)


def editor_note(data, *parts):
    """Show the draft note only while the page still contains placeholders."""
    if not any("[[" in json.dumps(p, ensure_ascii=False) for p in parts):
        return ""
    return '<p class="editor-note">%s</p>' % esc(data["ui"]["editorNote"])


def blocks_html(blocks, depth):
    out = []
    for block in blocks:
        kind = block.get("type", "p")
        if kind == "p":
            out.append("<p>%s</p>" % inline(block["text"]))
        elif kind == "lead":
            out.append('<p class="lead">%s</p>' % inline(block["text"]))
        elif kind == "h2":
            out.append("<h2>%s</h2>" % inline(block["text"]))
        elif kind == "h3":
            out.append("<h3>%s</h3>" % inline(block["text"]))
        elif kind == "quote":
            cite = (
                "<cite>%s</cite>" % inline(block["cite"]) if block.get("cite") else ""
            )
            out.append(
                '<blockquote><p>%s</p>%s</blockquote>'
                % (inline(block["text"]), cite)
            )
        elif kind == "list":
            items = "".join("<li>%s</li>" % inline(i) for i in block["items"])
            out.append('<ul class="rich-list">%s</ul>' % items)
        elif kind == "note":
            out.append('<p class="note">%s</p>' % inline(block["text"]))
        elif kind == "image":
            out.append(
                figure(block["src"], block.get("alt", ""), block.get("caption"), depth)
            )
    return "\n".join(out)


def article_card(data, article, depth):
    ui = data["ui"]
    href = link(data["lang"], "article", depth, article["slug"])
    return """
      <a class="card" href="%s">
        <div class="card-media img-slot" data-path="%s">%s</div>
        <div class="card-body">
          <span class="tag">%s</span>
          <h3>%s</h3>
          <p>%s</p>
          <span class="card-date">%s</span>
          <span class="card-more">%s <span aria-hidden="true">&rarr;</span></span>
        </div>
      </a>""" % (
        href,
        esc(article["image"]),
        img_tag(article["image"], article.get("imageAlt", article["title"]), depth),
        esc(article["category"]),
        inline(article["title"]),
        inline(article["summary"]),
        date_tag(data["lang"], article.get("date", "")),
        esc(ui["readMore"]),
    )


def head(data, title, description, depth, key, slug=None):
    site = SITE
    base = site["baseUrl"].rstrip("/")
    lang = data["lang"]
    other = data["other"]
    canonical = "%s/%s" % (base, page_path(lang, key, slug)) if base else ""
    alt_self = "%s/%s" % (base, page_path(lang, key, slug)) if base else ""
    alt_other = "%s/%s" % (base, page_path(other, key, slug)) if base else ""
    # each page has its own share card when tools/og_images.py has drawn one
    card = "assets/og/%s-article-%s.jpg" % (lang, slug) if key == "article" \
        else "assets/og/%s-%s.jpg" % (lang, key)
    if not os.path.exists(os.path.join(ROOT, card)):
        card = "assets/img/og.jpg"
    og_image = "%s/%s" % (base, card) if base else asset(card, depth)

    tags = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>%s</title>" % esc(title),
        '<meta name="description" content="%s">' % esc(description),
        '<meta name="author" content="%s">' % esc(data["meta"]["siteName"]),
        '<meta name="theme-color" content="#08090b">',
        '<meta name="robots" content="index, follow, max-image-preview:large, '
        'max-snippet:-1, max-video-preview:-1">',
    ]
    for field, meta in (("googleVerification", "google-site-verification"),
                        ("bingVerification", "msvalidate.01")):
        if SITE.get(field, "").strip():
            tags.append('<meta name="%s" content="%s">' % (meta, esc(SITE[field].strip())))
    if canonical:
        tags += [
            '<link rel="canonical" href="%s">' % esc(canonical),
            '<link rel="alternate" hreflang="%s" href="%s">' % (lang, esc(alt_self)),
            '<link rel="alternate" hreflang="%s" href="%s">' % (other, esc(alt_other)),
            '<link rel="alternate" hreflang="x-default" href="%s/ka/">' % esc(base),
        ]
    tags += [
        '<meta property="og:type" content="%s">' % ("article" if key == "article" else "website"),
        '<meta property="og:site_name" content="%s">' % esc(data["meta"]["siteName"]),
        '<meta property="og:title" content="%s">' % esc(title),
        '<meta property="og:description" content="%s">' % esc(description),
        '<meta property="og:locale" content="%s">' % ("ka_GE" if lang == "ka" else "en_GB"),
        '<meta property="og:image" content="%s">' % esc(og_image),
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        '<meta property="og:image:alt" content="%s">' % esc(title),
        '<meta name="twitter:card" content="summary_large_image">',
        '<meta name="twitter:image" content="%s">' % esc(og_image),
        # the mark, in the shapes each reader needs: .ico for the tab and for
        # Google, which reads it before anything else; the SVG for browsers that
        # take vector; a 96 and a 192 for search results and phone home screens
        '<link rel="icon" href="%s" sizes="any">' % asset("favicon.ico", depth),
        '<link rel="icon" type="image/svg+xml" href="%s">' % asset("assets/img/favicon.svg", depth),
        '<link rel="icon" type="image/png" sizes="96x96" href="%s">' % asset("assets/icons/icon-96.png", depth),
        '<link rel="icon" type="image/png" sizes="192x192" href="%s">' % asset("assets/icons/icon-192.png", depth),
        '<link rel="apple-touch-icon" href="%s">' % asset("assets/icons/apple-touch-icon.png", depth),
        '<link rel="manifest" href="%s">' % asset("manifest.webmanifest", depth),
        '<link rel="me" href="%s">' % esc(data["meta"]["links"]["instagram"]),
        '<link rel="me" href="%s">' % esc(data["meta"]["links"]["imdb"]),
        # the stylesheet first: nothing is drawn until it has arrived, so on a
        # slow connection it must not share the line with the fonts
        '<link rel="stylesheet" href="%s">' % stamped("assets/css/style.css", depth),
        # then only the two faces this language sets its text in
        '<link rel="preload" as="font" type="font/woff2" crossorigin href="%s">'
        % asset("assets/fonts/noto-serif-georgian.woff2" if lang == "ka"
                else "assets/fonts/newsreader-latin.woff2", depth),
        '<link rel="preload" as="font" type="font/woff2" crossorigin href="%s">'
        % asset("assets/fonts/noto-sans-georgian.woff2" if lang == "ka"
                else "assets/fonts/inter-latin.woff2", depth),
        THEME_BOOT,
    ]
    if SITE.get("analytics", {}).get("goatcounter"):
        tags.append(
            '<script data-goatcounter="https://%s.goatcounter.com/count" '
            'async src="//gc.zgo.at/count.js"></script>'
            % esc(SITE["analytics"]["goatcounter"])
        )
    if SITE.get("analytics", {}).get("plausible"):
        tags.append(
            '<script defer data-domain="%s" src="https://plausible.io/js/script.js"></script>'
            % esc(SITE["analytics"]["plausible"])
        )
    return "\n  ".join(tags)


THEME_BOOT = (
    "<script>"
    "try{var t=localStorage.getItem('md-theme');"
    "if(t){document.documentElement.setAttribute('data-theme',t);}}catch(e){}"
    "</script>"
)



def hero_film(data, depth):
    """The attributes that let the home page run the film quietly behind the
    title. Nothing is written if the film has not been rendered, and the page
    itself never loads it — main.js decides, by screen size and by whether the
    visitor asked for less motion."""
    lang = data["lang"]
    mp4 = "assets/video/showreel-%s.mp4" % lang
    webm = "assets/video/showreel-%s.webm" % lang
    if not os.path.exists(os.path.join(ROOT, mp4)):
        return ""
    bits = ' data-hero-film="%s"' % esc(asset(mp4, depth))
    if os.path.exists(os.path.join(ROOT, webm)):
        bits += ' data-hero-film-webm="%s"' % esc(asset(webm, depth))
    return bits + ' data-film-pause="%s" data-film-play="%s"' % (
        esc(data["ui"]["filmPause"]), esc(data["ui"]["filmPlay"]))


def film_section(data, depth, alt=False):
    """The short film, if it has been rendered. The page never shows a player
    with nothing behind it: no file, no section."""
    f = data.get("film")
    lang = data["lang"]
    name = "assets/video/showreel-%s.mp4" % lang
    if not f or not os.path.exists(os.path.join(ROOT, name)):
        return ""
    up = "../" * depth
    poster = "assets/video/showreel-poster.jpg"
    # the poster is attached by main.js when the film comes near the screen:
    # a video's poster cannot be lazy-loaded, and 117KB for a picture far down
    # the page was being fetched on every visit
    poster_tag = (' data-poster="%s%s"' % (up, poster)) if os.path.exists(os.path.join(ROOT, poster)) else ""
    webm = name.replace(".mp4", ".webm")
    webm_source = ('\n        <source src="%s%s" type="video/webm">' % (up, webm)
                   if os.path.exists(os.path.join(ROOT, webm)) else "")
    return """
<section class="section film%s" id="film">
  <div class="wrap">
    <header class="section-head">
      <p class="eyebrow">%s</p>
      <h2>%s</h2>
      <p>%s</p>
    </header>
    <figure class="film-frame">
      <video class="film-video" controls playsinline preload="none"
             width="1280" height="720"%s>
        <source src="%s%s" type="video/mp4">%s
      </video>
      <figcaption>%s</figcaption>
    </figure>
  </div>
</section>
""" % (" section-alt" if alt else "", esc(f["eyebrow"]), inline(f["title"]), inline(f["lead"]),
       poster_tag, up, name, webm_source, inline(f["caption"]))


def film_jsonld(data):
    """Tells Google there is a film here, and what it shows."""
    f = data.get("film")
    name = "assets/video/showreel-%s.mp4" % data["lang"]
    base = SITE["baseUrl"].rstrip("/")
    full = os.path.join(ROOT, name)
    if not f or not base or not os.path.exists(full):
        return ""
    payload = {
        "@context": "https://schema.org",
        "@type": "VideoObject",
        "name": plain(f["title"]),
        "description": plain(f["lead"]),
        "thumbnailUrl": "%s/assets/video/showreel-poster.jpg" % base,
        "contentUrl": "%s/%s" % (base, name),
        "uploadDate": git_date(full),
        "inLanguage": data["lang"],
    }
    return '<script type="application/ld+json">%s</script>' % json.dumps(payload, ensure_ascii=False)


def person_jsonld(data):
    meta = data["meta"]
    payload = {
        "@context": "https://schema.org",
        "@type": "Person",
        "name": meta["siteName"],
        "alternateName": [
            "Max Darkosadze" if data["lang"] == "ka" else "მაქსი დარკოსაძე",
            meta["nickname"],
        ],
        "description": meta["description"],
        "jobTitle": meta["tagline"].replace(" · ", ", "),
        "nationality": "Georgian",
        "sameAs": [v for v in (meta["links"]["instagram"], meta["links"]["imdb"],
                               meta["links"].get("game")) if v],
        "knowsLanguage": ["ka", "en"],
    }
    if SITE["baseUrl"]:
        payload["url"] = SITE["baseUrl"]
        payload["image"] = SITE["baseUrl"].rstrip("/") + "/assets/img/portrait.jpg"
    website = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": meta["siteName"],
        "alternateName": [meta["nickname"], "Max Darkosadze", "მაქსი დარკოსაძე"],
        "inLanguage": data["lang"],
    }
    if SITE["baseUrl"]:
        base = SITE["baseUrl"].rstrip("/")
        website["url"] = SITE["baseUrl"]
        website["potentialAction"] = {
            "@type": "SearchAction",
            "target": {"@type": "EntryPoint",
                       "urlTemplate": "%s/%s/search.html?q={search_term_string}"
                                      % (base, data["lang"])},
            "query-input": "required name=search_term_string",
        }
    return "".join(
        '<script type="application/ld+json">%s</script>' % json.dumps(p, ensure_ascii=False)
        for p in (payload, website)
    )


def header(data, depth, active, key="home", slug=None):
    """A quiet bar over the hero that gains a surface once the page moves, and
    a full-screen panel on a narrow screen rather than a stack of links."""
    home = link(data["lang"], "home", depth)
    items = []
    for item in data["nav"]:
        target = item.get("anchor")
        if item.get("slug"):
            href = link(data["lang"], "article", depth, item["slug"])
        elif target:
            href = home + "#" + target
        else:
            href = link(data["lang"], item["key"], depth)
        current = (item["key"] == active and not target and not item.get("slug"))
        items.append('<li><a%s href="%s"><span>%s</span></a></li>'
                     % (' class="is-active"' if current else "", esc(href), esc(item["label"])))

    return """
<a class="skip-link" href="#main">%s</a>
<header class="site-header" data-header>
  <div class="header-inner">
    <a class="brand" href="%s" aria-label="%s">
      <img class="brand-mark" src="%s" alt="" width="34" height="34" aria-hidden="true">
      <span class="brand-text">%s</span>
    </a>
    <nav id="site-nav" class="site-nav" aria-label="%s">
      <ul class="nav-list">%s</ul>
      <div class="nav-foot">
        <p class="nav-foot-line">%s</p>
        <ul>%s</ul>
      </div>
    </nav>
    <div class="nav-tools">
      <a class="lang-switch" href="%s" hreflang="%s" lang="%s" title="%s"><span class="lang-long">%s</span><span class="lang-short" aria-hidden="true">%s</span></a>
      <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="site-nav" aria-label="%s">
        <span class="nav-toggle-bars" aria-hidden="true"><i></i><i></i></span>
        <span class="nav-toggle-word">%s</span>
      </button>
    </div>
  </div>
</header>""" % (
        esc(data["ui"]["skip"]),
        esc(home),
        esc(data["meta"]["siteName"]),
        esc(asset("assets/img/favicon.svg", depth)),
        esc(data["meta"]["siteName"]),
        esc(data["ui"]["menu"]),
        "".join(items),
        esc(data["meta"]["tagline"]),
        "".join('<li><a href="%s" rel="me noopener" target="_blank">%s</a></li>'
                % (esc(url), esc(label))
                for label, url in (("Instagram", data["meta"]["links"]["instagram"]),
                                   ("IMDb", data["meta"]["links"]["imdb"]))),
        link(data["other"], key, depth, slug),
        data["other"],
        data["other"],
        esc(data["otherAria"]),
        esc(data["otherLabel"]),
        "EN" if data["other"] == "en" else "ქართ",     # a phone has room for this much
        esc(data["ui"]["menu"]),
        esc(data["ui"]["menu"]),
    )


def footer(data, depth):
    """Minimal: the monogram, the name, the way on, and nothing else."""
    keys = [("about", data["pages"]["about"]["heading"]),
            ("articles", data["pages"]["articles"]["heading"]),
            ("films", data["pages"]["films"]["heading"]),
            ("game", data["pages"]["game"]["heading"]),
            ("gallery", data["pages"]["gallery"]["heading"]),
            ("guestbook", data["pages"]["guestbook"]["heading"]),
            ("booking", data["pages"]["booking"]["heading"]),
            ("faq", data["pages"]["faq"]["heading"]),
            ("press", data["pages"]["press"]["heading"]),
            ("contact", data["pages"]["contact"]["heading"])]
    links = "".join('<li><a href="%s">%s</a></li>'
                    % (link(data["lang"], k, depth), esc(plain(label))) for k, label in keys)
    social = "".join(
        '<li><a href="%s" rel="me noopener" target="_blank">%s</a></li>' % (esc(url), esc(label))
        for label, url in (("Instagram", data["meta"]["links"]["instagram"]),
                           ("IMDb", data["meta"]["links"]["imdb"])))
    return """
<footer class="site-footer">
  <div class="footer-top">
    <img class="footer-mark" src="%s" alt="" width="72" height="72" loading="lazy">
    <p class="footer-name">%s</p>
    <p class="footer-line">%s</p>
  </div>
  <div class="footer-grid">
    <nav class="footer-nav" aria-label="%s"><ul>%s</ul></nav>
    <div class="footer-side">
      <ul class="footer-social">%s</ul>
      <ul class="footer-lang">
        <li><a href="%s" hreflang="en" lang="en">English</a></li>
        <li><a href="%s" hreflang="ka" lang="ka">ქართული</a></li>
      </ul>
    </div>
  </div>
  <div class="footer-bottom">
    <p>&copy; %s %s</p>
    <p class="footer-note">%s</p>
    <a class="to-top" href="#top">%s</a>
  </div>
</footer>""" % (
        asset("assets/img/favicon.svg", depth),
        esc(data["meta"]["siteName"]),
        esc(data["meta"]["tagline"]),
        esc(data["ui"]["menu"]),
        links,
        social,
        link("en", "home", depth),
        link("ka", "home", depth),
        date.today().year,
        esc(data["meta"]["siteName"]),
        esc(data["archive"]["contactBlock"]["closing"]),
        esc(data["ui"]["toTop"]),
    )


def document(data, *, title, description, key, body, depth, active, slug=None, extra_head=""):
    return """<!DOCTYPE html>
<html lang="%s" id="top">
<head>
  %s
  %s
</head>
<body class="lang-%s page-%s">
%s
<main id="main">
%s
</main>
%s
<script src="%s" defer></script>
</body>
</html>
""" % (
        data["htmlLang"],
        head(data, title, description, depth, key, slug),
        extra_head,
        data["lang"],
        active,
        header(data, depth, active, key, slug),
        body,
        footer(data, depth),
        stamped("assets/js/main.js", depth),
    )


# --------------------------------------------------------------------------
# pages
# --------------------------------------------------------------------------

def quote_wall(data, depth, limit=6):
    """Every quotation on the site, gathered from the articles themselves."""
    found = []
    for article in data["articles"]:
        for block in article["blocks"]:
            if block.get("type") == "quote":
                found.append((block["text"], article))
                break
    cards = []
    for text, article in found[:limit]:
        cards.append(
            '<a class="quote-card" href="%s"><p>%s</p><span>%s</span></a>'
            % (link(data["lang"], "article", depth, article["slug"]),
               inline(text), esc(article["title"]))
        )
    return "".join(cards)


def thought_band(data, depth):
    """A thought for the day: one of Mr. Max's own lines, taken from the
    quotations in his articles, with the piece it comes from. Every line is
    in the page; main.js shows the one for today (the same one for everyone
    on a given day) and lets the reader turn to another. Without scripts the
    first line stands."""
    t = data["archive"].get("thought")
    found = []
    for article in data["articles"]:
        for block in article["blocks"]:
            if block.get("type") == "quote":
                found.append((block, article))
                break
    if not t or not found:
        return ""
    items = []
    for i, (block, article) in enumerate(found):
        items.append("""
      <figure class="thought-item" data-thought%s>
        <blockquote><p>%s</p></blockquote>
        <figcaption><span class="thought-cite">%s</span>
          <a href="%s">%s %s</a></figcaption>
      </figure>""" % ("" if i == 0 else " hidden", inline(block["text"]),
                      esc(block.get("cite", data["meta"]["siteName"])),
                      link(data["lang"], "article", depth, article["slug"]),
                      esc(t["from"]), "„%s“" % plain(article["title"]) if data["lang"] == "ka"
                      else "“%s”" % plain(article["title"])))
    return """
<section class="section thought" id="thought" aria-labelledby="thought-label" data-reveal>
  <div class="wrap thought-inner">
    <p class="eyebrow" id="thought-label">%s</p>
    <div class="thought-stage" aria-live="polite">%s
    </div>
    <p class="thought-foot">
      <span class="thought-note">%s</span>
      <button class="thought-next" type="button" hidden>%s <span aria-hidden="true">&#8635;</span></button>
    </p>
  </div>
</section>""" % (esc(t["eyebrow"]), "".join(items), esc(t["note"]), esc(t["next"]))


def archive_head(eyebrow, title, lead=""):
    return """
    <header class="sec-head">
      <p class="eyebrow">%s</p>
      <h2 class="sec-title">%s</h2>
      %s
    </header>""" % (esc(eyebrow), inline(title),
                    ('<p class="sec-lead">%s</p>' % inline(lead)) if lead else "")


def discipline_block(data, depth, key, ident, reverse=False):
    """Surgery, aviation, philosophy — the same editorial shape, mirrored."""
    a = data["archive"][key]
    points = "".join(
        """
        <div class="point">
          <h3>%s</h3>
          <p>%s</p>
        </div>""" % (inline(item["h"]), inline(item["t"]))
        for item in a.get("points", []))

    themes = ""
    if a.get("themes"):
        themes = """
        <div class="themes">
          <p class="themes-title">%s</p>
          <ul>%s</ul>
        </div>""" % (esc(a.get("themesTitle", "")),
                     "".join("<li>%s</li>" % esc(t) for t in a["themes"]))

    cta = ""
    if a.get("page"):                       # the whole list, when there is one
        cta = '<p class="sec-actions"><a class="link-arrow" href="%s">%s</a></p>' % (
            link(data["lang"], a["page"], depth), esc(a.get("cta", "")))
    elif a.get("slug"):
        cta = '<p class="sec-actions"><a class="link-arrow" href="%s">%s</a></p>' % (
            link(data["lang"], "article", depth, a["slug"]), esc(a.get("cta", "")))

    return """
<section class="section discipline%s" id="%s" data-reveal>
  <div class="wrap discipline-grid">
    <div class="discipline-media">
      <div class="media-frame">%s</div>
    </div>
    <div class="discipline-body">
      <p class="eyebrow">%s</p>
      <h2 class="sec-title">%s</h2>
      <blockquote class="statement"><p>%s</p></blockquote>
      <p class="sec-text">%s</p>
      <div class="points">%s</div>
      %s
      %s
    </div>
  </div>
</section>""" % (
        " is-reverse" if reverse else "", ident,
        img_tag(a["image"], plain(a["title"]), depth),
        esc(a["eyebrow"]), inline(a["title"]), inline(a["quote"]), inline(a["text"]),
        points, themes, cta)




def cover_story(data, depth):
    """The first thing a visitor meets: the featured piece as a magazine cover.
    The words come first, on the ink, so the menu above them always reads; the
    photograph follows in its own frame, untouched by any shade. On a wide
    screen the two sit side by side. Which piece it is comes from
    archive.featured, so the cover changes with the content."""
    f = data["archive"].get("featured")
    if not f:
        return ""
    article = next((a for a in data["articles"] if a["slug"] == f["slug"]), None)
    if not article:
        return ""
    href = link(data["lang"], "article", depth, article["slug"])
    return """
<section class="cover" id="featured">
  <div class="wrap cover-grid">
    <div class="cover-text">
      <p class="cover-kicker"><span>%s</span> %s</p>
      <h2 class="cover-title"><a href="%s">%s</a></h2>
      <p class="cover-sub">%s</p>
      <p class="cover-meta">%s <span aria-hidden="true">·</span> %s %s</p>
      <p class="cover-actions">
        <a class="btn btn-primary" href="%s">%s <span aria-hidden="true">&rarr;</span></a>
      </p>
    </div>
    <a class="cover-media" href="%s" tabindex="-1" aria-hidden="true">%s</a>
  </div>
</section>""" % (
        esc(f["kicker"]), esc(article["category"]),
        esc(href), inline(article["title"]), inline(article["subtitle"]),
        date_tag(data["lang"], article.get("date", "")),
        reading_time(article), esc(data["ui"]["readingTime"]),
        esc(href), esc(f["cta"]),
        esc(href),
        img_tag(article["image"], plain(article.get("imageAlt", article["title"])), depth,
                eager=True, extra='fetchpriority="high"',
                sizes="(max-width: 900px) 100vw, 620px"))


def trio_section(data, depth):
    """The three things he does first, side by side: writing, film, philosophy.
    One card each — the picture, the line, the way in."""
    t = data["archive"]["trio"]
    cards = []
    for i, item in enumerate(t["items"], start=1):
        d = data["archive"][item["key"]]
        if item.get("slug"):
            href = link(data["lang"], "article", depth, item["slug"])
        else:
            href = link(data["lang"], item["page"], depth)
        cards.append("""
      <a class="trio-card" href="%s">
        <span class="trio-media">%s</span>
        <span class="trio-body">
          <span class="trio-n">%02d</span>
          <span class="trio-title">%s</span>
          <span class="trio-quote">%s</span>
          <span class="trio-cta">%s <span aria-hidden="true">&rarr;</span></span>
        </span>
      </a>""" % (esc(href), img_tag(d["image"], "", depth,
                                     sizes="(max-width: 900px) 100vw, 380px"),
                 i, inline(d["title"]), inline(d["quote"]), esc(item["cta"])))
    return """
<section class="section trio" id="directions" data-reveal>
  <div class="wrap">%s
    <div class="trio-grid">%s</div>
  </div>
</section>""" % (archive_head(t["eyebrow"], t["title"], t.get("lead", "")), "".join(cards))


def projects_section(data, depth):
    a = data["archive"]

    def project_title(item):
        if item.get("page"):
            return '<a href="%s">%s</a>' % (esc(link(data["lang"], item["page"], depth)),
                                            inline(item["title"]))
        return inline(item["title"])

    rows = "".join("""
      <article class="project">
        <p class="project-n">%s</p>
        <div class="project-body">
          <h3 class="project-title">%s</h3>
          <p class="project-kind">%s</p>
          <p class="project-text">%s</p>
        </div>
        <p class="project-status">%s</p>
      </article>""" % (esc(item["n"]), project_title(item), esc(item["kind"]),
                       inline(item["text"]), inline(item["status"]))
        for item in a["projects"]["items"])
    return """
<section class="section projects" id="projects" data-reveal>
  <div class="wrap">%s
    <div class="project-list">%s</div>
  </div>
</section>""" % (archive_head(a["projects"]["eyebrow"], a["projects"]["title"],
                              a["projects"]["lead"]), rows)


def library_section(data, depth):
    lib = data["archive"]["library"]
    return """
<section class="section library" id="library" data-reveal>
  <div class="library-stars" aria-hidden="true"></div>
  <div class="wrap library-inner">
    <p class="eyebrow">%s</p>
    <h2 class="library-title">%s</h2>
    <p class="library-subtitle">%s</p>
    <p class="library-text">%s</p>
    <ul class="library-tabs">%s</ul>
    <p class="library-note">%s</p>
  </div>
</section>""" % (esc(lib["eyebrow"]), inline(lib["title"]), inline(lib["subtitle"]),
                 inline(lib["text"]),
                 "".join("<li>%s</li>" % esc(t) for t in lib["tabs"]), inline(lib["note"]))


def notes_section(data, depth):
    a = data["archive"]
    notes = "".join('<li class="note-fragment"><p>%s</p></li>' % inline(t)
                    for t in a["notes"]["items"])
    return """
<section class="section notes-band" id="notes" data-reveal>
  <div class="wrap">%s
    <ul class="fragments">%s</ul>
  </div>
</section>""" % (archive_head(a["notes"]["eyebrow"], a["notes"]["title"]), notes)


def render_home(data):
    """Nine rooms, in the order a first-time reader needs them: who he is, the
    piece to read now, the three things he does, a word about him, the latest
    writing, the film, the platform he built, the pictures, the way to reach
    him. Everything else lives on the biography page."""
    depth = 1
    p = data["pages"]["home"]
    a = data["archive"]
    ui = data["ui"]

    # 01 — hero
    hero_lines = "".join("<span>%s</span>" % inline(line) for line in a["hero"]["lines"])
    # the three he leads with, set as their own line with a mark between them
    roles = '<span class="role-dot" aria-hidden="true"></span>'.join(
        "<span>%s</span>" % esc(r) for r in a["hero"]["roles"])
    hero = """
<section class="hero" id="top">
  <div class="hero-inner wrap">
    <div class="hero-text">
      <p class="eyebrow hero-eyebrow">%s</p>
      <h1 class="hero-title">%s</h1>
      <p class="hero-roles">%s</p>
      <p class="hero-statement">%s</p>
      <p class="hero-actions">
        <a class="btn btn-primary" href="%s">%s</a>
        <a class="btn btn-ghost" href="%s">%s</a>
      </p>
      %s
    </div>
    <figure class="hero-figure" data-parallax>
      <span class="hero-glow" aria-hidden="true"></span>
      <div class="hero-media img-slot" data-path="assets/img/portrait.jpg">%s</div>
    </figure>
  </div>
  <p class="hero-place" aria-hidden="true">%s</p>
  <a class="hero-scroll" href="#directions"><span>%s</span></a>
</section>""" % (
        esc(a["hero"]["eyebrow"]), hero_lines, roles, inline(a["hero"]["statement"]),
        link(data["lang"], "articles", depth), esc(p["ctaPrimary"]),
        link(data["lang"], "about", depth), esc(p["ctaSecondary"]),
        "",
        img_tag("assets/img/portrait.jpg", plain(a["hero"]["portraitAlt"]), depth),
        esc(a["hero"]["place"]), esc(a["hero"]["scroll"]))

    # 04 — about, in a paragraph
    about_page = data["pages"]["about"]
    about = """
<section class="section about-band" id="about" data-reveal>
  <div class="wrap about-grid">
    <div class="about-media">
      <div class="media-frame img-slot" data-path="assets/img/gallery/18.jpg">%s</div>
    </div>
    <div class="about-body">
      <p class="eyebrow">%s</p>
      <h2 class="sec-title">%s</h2>
      <p class="sec-text">%s</p>
      <p class="sec-actions"><a class="link-arrow" href="%s">%s</a></p>
    </div>
  </div>
</section>""" % (
        img_tag("assets/img/gallery/18.jpg", plain(data["meta"]["siteName"]), depth),
        esc(about_page["eyebrow"]), inline(about_page["heading"]), inline(about_page["lead"]),
        link(data["lang"], "about", depth), esc(ui["readMore"]))

    # 05 — the latest writing, dated
    entries = []
    for i, article in enumerate(data["articles"][:5], start=1):
        entries.append("""
      <a class="entry" href="%s">
        <span class="entry-n">%02d</span>
        <span class="entry-main">
          <span class="entry-kicker">%s</span>
          <span class="entry-title">%s</span>
          <span class="entry-text">%s</span>
        </span>
        <span class="entry-meta">%s<br>%s %s</span>
        <span class="entry-arrow" aria-hidden="true">&rarr;</span>
      </a>""" % (link(data["lang"], "article", depth, article["slug"]), i,
                 esc(article["category"]), inline(article["title"]), inline(article["summary"]),
                 date_tag(data["lang"], article.get("date", "")),
                 reading_time(article), esc(ui["readingTime"])))
    writing = """
<section class="section writing" id="essays" data-reveal>
  <div class="wrap">%s
    <div class="entry-list">%s</div>
    <p class="sec-actions"><a class="link-arrow" href="%s">%s</a></p>
  </div>
</section>""" % (archive_head(a["essays"]["eyebrow"], a["essays"]["title"], a["essays"]["lead"]),
                 "".join(entries), link(data["lang"], "articles", depth), esc(a["essays"]["cta"]))

    # 08 — the pictures
    tiles = "".join(
        '<a class="strip-item" href="%s">%s</a>' % (
            link(data["lang"], "gallery", depth),
            img_tag(item["src"], plain(item.get("caption", "")), depth,
                    sizes="(max-width: 700px) 60vw, 330px"))
        for item in data["pages"]["gallery"]["items"][:8])
    gallery = """
<section class="section gallery-band" id="gallery" data-reveal>
  <div class="wrap">%s</div>
  <div class="strip">%s</div>
  <div class="wrap"><p class="sec-actions"><a class="link-arrow" href="%s">%s</a></p></div>
</section>""" % (archive_head(a["gallery"]["eyebrow"], a["gallery"]["title"], a["gallery"]["text"]),
                 tiles, link(data["lang"], "gallery", depth), esc(a["gallery"]["cta"]))

    # 09 — the way to reach him
    c = a["contactBlock"]
    contact_page = data["pages"]["contact"]
    email = contact_page.get("email", "")
    contact = """
<section class="section contact-band" id="contact" data-reveal>
  <div class="wrap contact-inner">
    <p class="eyebrow">%s</p>
    <h2 class="contact-title">%s</h2>
    <p class="sec-text">%s</p>
    <div class="contact-rows">
      <div><p class="fact-label">%s</p><p>%s</p></div>
      <div><p class="fact-label">%s</p><p><a href="%s" rel="me noopener" target="_blank">Instagram</a></p></div>
    </div>
    <p class="sec-actions"><a class="link-arrow" href="%s">%s</a></p>
  </div>
</section>""" % (
        esc(c["eyebrow"]), inline(c["title"]), inline(c["text"]),
        esc(c["locationLabel"]), esc(c["location"]),
        esc(c["emailLabel"]) if email else "Instagram",
        esc(data["meta"]["links"]["instagram"]),
        link(data["lang"], "contact", depth), esc(contact_page["heading"]))

    body = (cover_story(data, depth)             # 01 the piece to read now
            + hero                                # 02 who
            + trio_section(data, depth)           # 03 writing · film · philosophy
            + about                               # 04 a word about him
            + thought_band(data, depth)           # 04b a thought for today
            + writing                             # 05 the latest writing
            + film_section(data, depth)           # 06 the film
            + game_band(data, depth)              # 07 Void Mafia
            + gallery                             # 08 the pictures
            + contact)                            # 09 the way to reach him

    return document(
        data,
        title=p["title"],
        description=data["meta"]["description"],
        key="home",
        body=body,
        depth=depth,
        active="home",
        extra_head=cover_preload(data, depth) + person_jsonld(data) + film_jsonld(data),
    )


def cover_preload(data, depth):
    f = data["archive"].get("featured")
    article = next((a for a in data["articles"] if f and a["slug"] == f["slug"]), None)
    return preload_image(article["image"], depth, "(max-width: 900px) 100vw, 620px") if article else ""


def render_about(data):
    depth = 1
    p = data["pages"]["about"]
    timeline = "".join(
        '<li><span class="t-year">%s</span><span class="t-text">%s</span></li>'
        % (inline(row["year"]), inline(row["text"]))
        for row in p["timeline"]
    )
    rows = "".join(
        """
        <li class="honour">
          <span class="honour-year">%s</span>
          <div>
            <h3>%s</h3>
            <p>%s</p>
          </div>
        </li>"""
        % (inline(h["year"]), inline(h["title"]), inline(h["text"]))
        for h in p["honours"]
    )
    # nothing verified to list yet: the section stays away rather than stand empty
    honours = ("""
<section class="section">
  <div class="wrap">
    <header class="section-head">
      <h2>%s</h2>
      <p>%s</p>
    </header>
    <ul class="honours">%s</ul>
  </div>
</section>""" % (esc(p["honoursTitle"]), inline(p["honoursLead"]), rows)) if rows else ""
    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap prose">
    %s
    %s
  </div>
</section>

<section class="section five-band">
  <div class="wrap">
    <header class="section-head"><h2>%s</h2></header>
    <div class="five">%s</div>
  </div>
</section>

%s

<section class="section section-alt">
  <div class="wrap">
    <header class="section-head">
      <h2>%s</h2>
      <p>%s</p>
    </header>
    <ol class="timeline">%s</ol>
  </div>
</section>

%s
%s
%s
%s
""" % (
        esc(p["eyebrow"]),
        inline(p["heading"]),
        inline(p["lead"]),
        editor_note(data, p["blocks"]),
        blocks_html(p["blocks"], depth),
        esc(p["five"]["title"]),
        "".join('<div class="five-item"><h3>%s</h3><p>%s</p></div>'
                % (inline(i["h"]), inline(i["t"])) for i in p["five"]["items"]),
        # the professions the writing and the films draw on
        discipline_block(data, depth, "surgery", "surgery")
        + discipline_block(data, depth, "aviation", "aviation", reverse=True),
        esc(p["timelineTitle"]),
        inline(p["timelineNote"]),
        timeline,
        honours,
        projects_section(data, depth),
        library_section(data, depth),
        notes_section(data, depth),
    )
    return document(
        data,
        title=p["title"],
        description=data["meta"]["description"],
        key="about",
        body=body,
        depth=depth,
        active="about",
        extra_head=person_jsonld(data),
    )


def render_articles_index(data):
    """A magazine's contents page: the newest piece given the room of a cover
    story, then everything else in order, each with its subject, its date and
    how long it takes. The topics above filter the list in place."""
    depth = 1
    p = data["pages"]["articles"]
    ui = data["ui"]
    articles = data["articles"]
    lang = data["lang"]
    topics = p.get("topics", {})

    def meta(article):
        return '<span class="mag-meta">%s <span aria-hidden="true">·</span> %s %s</span>' % (
            date_tag(lang, article.get("date", "")), reading_time(article), esc(ui["readingTime"]))

    lead = articles[0]
    cover = """
    <a class="mag-cover" href="%s" data-topic="%s">
      <span class="mag-cover-media">%s</span>
      <span class="mag-cover-body">
        <span class="mag-kicker"><b>%s</b> %s</span>
        <span class="mag-cover-title">%s</span>
        <span class="mag-cover-sub">%s</span>
        <span class="mag-cover-text">%s</span>
        %s
        <span class="mag-cta">%s <span aria-hidden="true">&rarr;</span></span>
      </span>
    </a>""" % (
        link(lang, "article", depth, lead["slug"]), esc(lead.get("topic", "")),
        img_tag(lead["image"], lead.get("imageAlt", plain(lead["title"])), depth, eager=True,
                sizes="(max-width: 900px) 100vw, 640px"),
        esc(p.get("latest", "")), esc(lead["category"]),
        inline(lead["title"]), inline(lead.get("subtitle", "")), inline(lead["summary"]),
        meta(lead), esc(p.get("read", ui["readMore"])))

    rows = "".join("""
    <a class="mag-item" href="%s" data-topic="%s">
      <span class="mag-thumb">%s</span>
      <span class="mag-body">
        <span class="mag-kicker">%s</span>
        <span class="mag-title">%s</span>
        <span class="mag-text">%s</span>
        %s
      </span>
      <span class="mag-arrow" aria-hidden="true">&rarr;</span>
    </a>""" % (link(lang, "article", depth, a["slug"]), esc(a.get("topic", "")),
               img_tag(a["image"], "", depth, sizes="(max-width: 700px) 30vw, 220px"),
               esc(a["category"]), inline(a["title"]), inline(a["summary"]), meta(a))
        for a in articles[1:])

    present = {a.get("topic") for a in articles}
    chips = "".join(
        '<button type="button" class="chip%s" data-filter="%s" aria-pressed="%s">%s</button>'
        % (" is-on" if key == "all" else "", esc(key), "true" if key == "all" else "false",
           esc(label))
        for key, label in topics.items() if key == "all" or key in present)

    body = """
<section class="page-head mag-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section mag" data-mag>
  <div class="wrap">
    <div class="chips" role="toolbar" aria-label="%s">%s</div>
    %s
    <div class="mag-list">%s</div>
    <p class="mag-empty" hidden>%s</p>
  </div>
</section>
""" % (esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]),
       esc(p.get("filterLabel", "")), chips, cover, rows, esc(p.get("empty", "")))

    listing = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": plain(a["title"]),
             "url": "%s/%s" % (SITE["baseUrl"].rstrip("/"), page_path(lang, "article", a["slug"]))
                    if SITE.get("baseUrl") else page_path(lang, "article", a["slug"])}
            for i, a in enumerate(articles)],
    }
    return document(
        data,
        title=p["title"],
        description=plain(p["lead"]),
        key="articles",
        body=body,
        depth=depth,
        active="articles",
        extra_head='<script type="application/ld+json">%s</script>'
                   % json.dumps(listing, ensure_ascii=False),
    )


def share_row(data, article, depth):
    """Pass it on: the phone's own share sheet where there is one, and the
    three messengers people here actually use, plus a plain link to copy."""
    ui = data["ui"]
    path = page_path(data["lang"], "article", article["slug"])
    base = SITE.get("baseUrl", "").rstrip("/")
    url = "%s/%s" % (base, path) if base else path
    title = plain(article["title"])
    q = urllib.parse.quote
    links = [
        ("whatsapp", "WhatsApp", "https://wa.me/?text=%s" % q("%s %s" % (title, url))),
        ("facebook", "Facebook", "https://www.facebook.com/sharer/sharer.php?u=%s" % q(url)),
        ("telegram", "Telegram", "https://t.me/share/url?url=%s&text=%s" % (q(url), q(title))),
    ]
    items = "".join(
        '<a class="share-btn share-%s" href="%s" target="_blank" rel="noopener">%s</a>'
        % (key, esc(href), esc(label)) for key, label, href in links)
    return """<div class="share" data-share data-url="%s" data-title="%s">
      <p class="share-label">%s</p>
      <div class="share-row">
        <button class="share-btn share-native" type="button" data-share-native hidden>%s</button>
        %s
        <button class="share-btn share-copy" type="button" data-share-copy data-done="%s">%s</button>
      </div>
    </div>""" % (esc(url), esc(title), esc(ui["share"]), esc(ui["shareNative"]), items,
                 esc(ui["copied"]), esc(ui["copyLink"]))


def void_invite(data):
    """After the reading, the doing: the tests on Void Mafia."""
    url = data["meta"]["links"].get("game")
    if not url:
        return ""
    ui = data["ui"]
    return """<a class="invite" href="%s" target="_blank" rel="noopener">
      <img class="invite-mark" src="%s" alt="" width="64" height="64" loading="lazy">
      <span class="invite-body">
        <span class="invite-kicker">%s</span>
        <strong class="invite-title">%s</strong>
        <span class="invite-text">%s</span>
      </span>
      <span class="invite-cta">%s &rarr;</span>
    </a>""" % (esc(url), asset("assets/img/voidmafia.png", 2), esc(ui["inviteKicker"]),
               esc(ui["inviteTitle"]), esc(ui["inviteText"]), esc(ui["inviteCta"]))


def render_article(data, index):
    depth = 2
    ui = data["ui"]
    article = data["articles"][index]
    articles = data["articles"]
    # the list runs newest first: the next piece to read is the older one
    newer = articles[index - 1] if index > 0 else None
    older = articles[index + 1] if index < len(articles) - 1 else None

    def pager_item(other, label, cls):
        return ('<a class="pager-item %s" href="%s"><span>%s</span><strong>%s</strong>'
                '<em>%s</em></a>' % (
                    cls, link(data["lang"], "article", depth, other["slug"]), esc(label),
                    inline(other["title"]), esc(human_date(data["lang"], other.get("date", "")))))

    pager = []
    if newer:
        pager.append(pager_item(newer, ui["newerArticle"], "pager-prev"))
    if older:
        pager.append(pager_item(older, ui["nextArticle"], "pager-next"))

    # what to read after this: the same subject first, then the newest of the rest
    same = [a for a in articles if a["slug"] != article["slug"]
            and a.get("topic") and a.get("topic") == article.get("topic")]
    rest = [a for a in articles if a["slug"] != article["slug"] and a not in same]
    related = "".join(article_card(data, a, depth) for a in (same + rest)[:3])

    share = share_row(data, article, depth)
    invite = void_invite(data)

    body = """
<article class="article">
  <header class="article-head">
    <div class="wrap article-head-inner">
      <p class="eyebrow"><a href="%s">%s</a> <span aria-hidden="true">/</span> %s</p>
      <h1>%s</h1>
      <p class="article-subtitle">%s</p>
      <p class="article-meta">%s<span>%s %s</span></p>
    </div>
  </header>

  <div class="wrap article-hero">
    %s
  </div>

  <div class="wrap article-grid">
    <aside class="article-rail">
      <p class="rail-label">%s</p>
      <nav class="toc" data-toc aria-label="%s"></nav>
    </aside>
    <div class="prose">
      %s
      %s
    </div>
  </div>

  <div class="wrap article-foot">
    %s
    %s
    <a class="btn btn-ghost" href="%s">&larr; %s</a>
  </div>

  <div class="wrap"><nav class="pager" aria-label="%s">%s</nav></div>
</article>

<section class="section section-alt">
  <div class="wrap">
    <header class="section-head"><h2>%s</h2></header>
    <div class="cards">%s</div>
  </div>
</section>
""" % (
        link(data["lang"], "articles", depth),
        esc(data["pages"]["articles"]["heading"]),
        esc(article["category"]),
        inline(article["title"]),
        inline(article["subtitle"]),
        ("<span>%s</span>" % date_tag(data["lang"], article["date"])) if article.get("date") else "",
        reading_time(article),
        esc(ui["readingTime"]),
        figure(
            article.get("imagePortrait") or article["image"],
            article.get("imageAlt", article["title"]),
            article.get("imageCaption"),
            depth,
            classes="fig fig-portrait" if article.get("imagePortrait") else "fig fig-hero",
        ),
        esc(ui["contents"]),
        esc(ui["contents"]),
        editor_note(data, article["blocks"], article.get("subtitle"), article.get("summary")),
        blocks_html(article["blocks"], depth),
        share,
        invite,
        link(data["lang"], "articles", depth),
        esc(ui["backToArticles"]),
        esc(ui["allArticles"]),
        "".join(pager),
        esc(ui["relatedReading"]),
        related,
    )

    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": []}
    if SITE["baseUrl"]:
        base = SITE["baseUrl"].rstrip("/")
        for i, (name, path) in enumerate((
                (data["meta"]["siteName"], page_path(data["lang"], "home")),
                (data["pages"]["articles"]["heading"], page_path(data["lang"], "articles")),
                (plain(article["title"]), page_path(data["lang"], "article", article["slug"])))):
            crumbs["itemListElement"].append(
                {"@type": "ListItem", "position": i + 1, "name": name,
                 "item": "%s/%s" % (base, path)})

    jsonld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": plain(article["title"]),
            "description": plain(article["summary"]),
            "inLanguage": data["lang"],
            "about": data["meta"]["siteName"],
            "author": {"@type": "Person", "name": data["meta"]["siteName"]},
            **({"datePublished": article["date"], "dateModified": article["date"]}
               if article.get("date") else {}),
        },
        ensure_ascii=False,
    )

    return document(
        data,
        title="%s — %s" % (article["title"], data["meta"]["siteName"]),
        description=plain(article["summary"]),
        key="article",
        slug=article["slug"],
        body=body,
        depth=depth,
        active="articles",
        extra_head='<script type="application/ld+json">%s</script>' % jsonld
        + ('<script type="application/ld+json">%s</script>' % json.dumps(crumbs, ensure_ascii=False)
           if crumbs["itemListElement"] else ""),
    )


def render_news(data):
    depth = 1
    p = data["pages"]["news"]
    entries = p.get("entries", [])
    if entries:
        items = "".join(
            """
        <li class="news-item">
          <p class="news-date">%s</p>
          <h2>%s</h2>
          <p>%s</p>%s
        </li>""" % (
                inline(e["date"]),
                inline(e["title"]),
                inline(e["text"]),
                ('<p><a class="news-link" href="%s" target="_blank" rel="noopener">%s <span aria-hidden="true">&rarr;</span></a></p>'
                 % (esc(e["link"]), esc(e.get("linkLabel") or e["link"]))) if e.get("link") else "",
            )
            for e in entries
        )
        body_inner = '<ol class="news">%s</ol>' % items
    else:
        body_inner = '<p class="note">%s</p>' % esc(p["empty"])

    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap prose">%s</div>
</section>
""" % (esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]), body_inner)
    return document(data, title=p["title"], description=plain(p["lead"]), key="news",
                    body=body, depth=depth, active="news")


def render_booking(data):
    """Invitations to lecture. Uses the same server as the guest book, and shows
    the form only when something is there to receive it."""
    depth = 1
    p = data["pages"]["booking"]
    f = p["form"]
    api = SITE.get("guestbookApi", "").strip()
    post_to = ("/api/booking" if api else SITE.get("bookingForm", "").strip())

    if post_to:
        form = """
    <form class="guest-form booking-form" data-booking="%s" novalidate>
      <label>%s<input type="text" name="name" maxlength="80" required autocomplete="name"></label>
      <label>%s<input type="text" name="contact" maxlength="120" required></label>
      <label>%s<input type="text" name="org" maxlength="120" autocomplete="organization"></label>
      <label>%s<input type="text" name="wanted" maxlength="60" placeholder="2026-11-14"></label>
      <label>%s<input type="text" name="audience" maxlength="120"></label>
      <label>%s<input type="text" name="topic" maxlength="160"></label>
      <label class="form-wide">%s<textarea name="message" rows="5" maxlength="900"></textarea></label>
      <p class="form-hp" aria-hidden="true"><label>Leave this field empty<input type="text" name="website" tabindex="-1" autocomplete="off"></label></p>
      <p class="form-actions">
        <button class="btn btn-primary" type="submit">%s</button>
        <span class="muted" data-form-note>%s</span>
      </p>
      <p class="form-status" role="status" aria-live="polite" hidden></p>
    </form>""" % (esc(post_to), esc(f["name"]), esc(f["contact"]), esc(f["org"]), esc(f["wanted"]),
                  esc(f["audience"]), esc(f["topic"]), esc(f["message"]), esc(f["send"]),
                  esc(f["note"]))
    else:
        form = ('<p>%s</p><p><a class="btn btn-primary" href="%s" target="_blank" rel="noopener">%s</a></p>'
                % (inline(p["disabledNote"]), esc(data["meta"]["links"]["instagram"]),
                   esc(p["disabledCta"])))

    topics = "".join("<li>%s</li>" % inline(item) for item in p["aside"])
    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap booking-grid"
       data-msg-sending="%s" data-msg-thanks="%s" data-msg-error="%s"
       data-offline-url="%s" data-offline-cta="%s" data-msg-offline="%s">
    <div class="booking-main">
      <h2>%s</h2>
      %s
    </div>
    <aside class="booking-aside">
      <h2>%s</h2>
      <ul class="rich-list">%s</ul>
      <div class="booking-portrait img-slot" data-path="assets/img/lecture.jpg">%s</div>
    </aside>
  </div>
</section>
""" % (
        esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]),
        esc(f["sending"]), esc(f["thanks"]), esc(f["error"]),
        esc(data["meta"]["links"]["instagram"]), esc(p["disabledCta"]), esc(p["disabledNote"]),
        esc(p["formTitle"]), form,
        esc(p["asideTitle"]), topics,
        img_tag("assets/img/lecture.jpg", p["heading"], depth),
    )
    return document(data, title=p["title"], description=plain(p["lead"]), key="booking",
                    body=body, depth=depth, active="booking")


def render_guestbook(data):
    """Notes left by visitors. Entries that have been read and kept live in the
    content file; if a guest-book API is configured the page also loads the
    live ones and can post new notes to it."""
    depth = 1
    p = data["pages"]["guestbook"]
    f = p["form"]
    api = SITE.get("guestbookApi", "").strip()
    post_to = api or SITE.get("guestbookForm", "").strip()   # own server, or a form service

    kept = "".join(
        """
        <li class="note-card">
          <p class="note-text">%s</p>
          <p class="note-by"><span class="note-name">%s</span>%s</p>
        </li>""" % (
            inline(e["message"]), esc(e["name"]),
            ('<span class="note-place">%s</span>' % esc(e["place"])) if e.get("place") else "",
        )
        for e in p.get("entries", [])
    )

    form = """
    <form class="guest-form" novalidate>
      <label>%s<input type="text" name="name" maxlength="40" required autocomplete="nickname"></label>
      <label>%s<input type="text" name="place" maxlength="80"></label>
      <label class="form-wide">%s<textarea name="message" rows="5" maxlength="700" required></textarea>
        <span class="form-counter"><span data-counter>700</span> %s</span></label>
      <p class="form-hp" aria-hidden="true"><label>Leave this field empty<input type="text" name="website" tabindex="-1" autocomplete="off"></label></p>
      <p class="form-actions">
        <button class="btn btn-primary" type="submit">%s</button>
        <span class="muted" data-form-note>%s</span>
      </p>
      <p class="form-status" role="status" aria-live="polite" hidden></p>
    </form>""" % (esc(f["name"]), esc(f["place"]), esc(f["message"]), esc(f["counter"]),
                  esc(f["send"]), esc(f["note"])) if post_to else (
        """
    <p>%s</p>
    <p><a class="btn btn-primary" href="%s" target="_blank" rel="noopener">%s</a></p>""" % (
            inline(p["disabledNote"]), esc(data["meta"]["links"]["instagram"]),
            esc(p["disabledCta"])))

    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap guest-grid"
       data-guestbook="%s" data-guestbook-post="%s" data-guestbook-mode="%s"
       data-msg-sending="%s" data-msg-thanks="%s" data-msg-published="%s" data-msg-error="%s" data-msg-long="%s"
       data-msg-empty="%s" data-msg-loading="%s" data-msg-offline="%s" data-msg-instant="%s"
       data-msg-soon="%s" data-msg-many="%s" data-msg-links="%s"
       data-offline-url="%s" data-offline-cta="%s">
    <div class="guest-form-wrap">
      <figure class="guest-portrait img-slot" data-path="assets/img/portrait.jpg">
        %s
        <figcaption>%s</figcaption>
      </figure>
      <h2>%s</h2>
      %s
    </div>
    <div class="guest-entries">
      <h2>%s</h2>
      <ul class="notes" data-notes>%s</ul>
      <p class="note guest-empty"%s>%s</p>
    </div>
  </div>
</section>
""" % (
        esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]),
        esc(api),
        esc(post_to),
        "api" if api else ("form" if post_to else "off"),
        esc(f["sending"]), esc(f["thanks"]), esc(f.get("published", f["thanks"])),
        esc(f["error"]), esc(f["tooLong"]),
        esc(p["empty"]), esc(p["loading"]), esc(p["disabledNote"]),
        esc(f.get("noteInstant", "")),
        esc(f.get("tooSoon", "")), esc(f.get("tooMany", "")), esc(f.get("noLinks", "")),
        esc(data["meta"]["links"]["instagram"]), esc(p["disabledCta"]),
        img_tag("assets/img/portrait.jpg", data["meta"]["siteName"], depth),
        inline(p["portraitCaption"]),
        esc(p["formTitle"]), form,
        esc(p["entriesTitle"]), kept,
        "" if not p.get("entries") else " hidden", esc(p["empty"]),
    )
    return document(data, title=p["title"], description=plain(p["lead"]), key="guestbook",
                    body=body, depth=depth, active="guestbook")


def render_legend(data):
    """A magazine-style spread of tall tales — plainly labelled as such."""
    depth = 1
    p = data["pages"]["legend"]

    entries = "".join(
        """
        <article class="tale">
          <p class="tale-tag">%s</p>
          <h2>%s</h2>
          <p>%s</p>
        </article>""" % (esc(e["tag"]), inline(e["title"]), inline(e["text"]))
        for e in p["entries"]
    )
    records = "".join(
        '<li><span class="rec-name">%s</span><span class="rec-value">%s</span></li>'
        % (inline(r["name"]), inline(r["value"]))
        for r in p["records"]
    )

    body = """
<section class="legend-head">
  <div class="wrap">
    <p class="legend-eyebrow">%s</p>
    <p class="legend-masthead">%s</p>
    <h1>%s</h1>
    <p class="legend-strap">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap legend-grid">
    <div class="legend-main">
      <p class="legend-lead">%s</p>
      <blockquote class="legend-quote"><p>%s</p><cite>%s</cite></blockquote>
      <h2 class="legend-section">%s</h2>
      <div class="tales">%s</div>
      <p class="legend-closing">%s</p>
    </div>
    <aside class="legend-side">
      <h2>%s</h2>
      <p class="muted">%s</p>
      <ul class="records">%s</ul>
      <div class="legend-portrait img-slot" data-path="assets/img/gallery/07.jpg">%s</div>
    </aside>
  </div>
</section>
""" % (
        esc(p["eyebrow"]), esc(p["masthead"]), inline(p["heading"]), inline(p["strapline"]),
        inline(p["lead"]), inline(p["quote"]), esc(p["quoteCite"]),
        esc(p["entriesTitle"]), entries, inline(p["closing"]),
        esc(p["recordsTitle"]), inline(p["recordsNote"]), records,
        img_tag("assets/img/gallery/07.jpg", p["heading"], depth),
    )
    return document(data, title=p["title"], description=plain(p["lead"]), key="legend",
                    body=body, depth=depth, active="legend")


def render_press(data):
    depth = 1
    p = data["pages"]["press"]
    facts = "".join("<li>%s</li>" % inline(f) for f in p["facts"])
    archive = "assets/press/max-darkosadze-photos.zip"
    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap prose">
    <h2>%s</h2>
    <p class="copyable">%s</p>
    <h2>%s</h2>
    <p class="copyable">%s</p>
    <h2>%s</h2>
    <ul class="rich-list">%s</ul>
    <h2>%s</h2>
    <p>%s</p>
    <h2>%s</h2>
    <p>%s</p>
    <p><a class="btn btn-primary" href="%s" download>%s</a></p>
    <h2>%s</h2>
    <p>%s</p>
    <ul class="rich-list">%s</ul>
    <h2>%s</h2>
    <p>%s</p>
  </div>
</section>
""" % (
        esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]),
        esc(p["shortTitle"]), inline(p["short"]),
        esc(p["longTitle"]), inline(p["long"]),
        esc(p["factsTitle"]), facts,
        esc(p["namesTitle"]), inline(p["names"]),
        esc(p["downloadsTitle"]), inline(p["downloadsText"]),
        asset(archive, depth), esc(p["downloadLabel"]),
        esc(p["brandTitle"]), inline(p["brandText"]),
        "".join('<li><a href="%s" download>%s</a></li>' % (asset(href, depth), esc(label))
                for label, href in p["brandItems"]),
        esc(p["contactTitle"]), inline(p["contactText"]),
    )
    return document(data, title=p["title"], description=plain(p["short"]), key="press",
                    body=body, depth=depth, active="press")


def render_foundation(data):
    depth = 1
    p = data["pages"]["foundation"]
    programmes = "".join(
        '<li class="programme"><h3>%s</h3><p>%s</p></li>'
        % (inline(item["title"]), inline(item["text"]))
        for item in p["programmes"]
    )
    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap prose">
    %s
    %s
  </div>
</section>

<section class="section section-alt">
  <div class="wrap">
    <header class="section-head"><h2>%s</h2></header>
    <ul class="programmes">%s</ul>
  </div>
</section>

""" % (
        esc(p["eyebrow"]),
        inline(p["heading"]),
        inline(p["lead"]),
        editor_note(data, p["blocks"]),
        blocks_html(p["blocks"], depth),
        esc(p["programmesTitle"]),
        programmes,
    )
    return document(
        data,
        title=p["title"],
        description=plain(p["lead"]),
        key="foundation",
        body=body,
        depth=depth,
        active="foundation",
    )


def render_gallery(data):
    depth = 1
    p = data["pages"]["gallery"]
    lb = p["lightbox"]

    counts = {}
    for item in p["items"]:
        counts[item.get("category", "life")] = counts.get(item.get("category", "life"), 0) + 1

    chips = []
    for i, cat in enumerate(p["categories"]):
        total = len(p["items"]) if cat["key"] == "all" else counts.get(cat["key"], 0)
        if not total:
            continue
        chips.append(
            '<button class="chip%s" type="button" data-filter="%s" aria-pressed="%s">'
            '%s<span class="chip-count">%d</span></button>'
            % (" is-on" if i == 0 else "", esc(cat["key"]), "true" if i == 0 else "false",
               esc(cat["label"]), total)
        )

    tiles = []
    for i, item in enumerate(p["items"]):
        cat = item.get("category", "life")
        label = next((c["label"] for c in p["categories"] if c["key"] == cat), cat)
        caption = item.get("caption") or ""
        tiles.append(
            """
        <figure class="gal-item" data-category="%s" data-index="%d">
          <button class="gal-open" type="button">
            <span class="img-slot" data-path="%s">%s</span>
            <span class="gal-tag">%s</span>
          </button>
          <figcaption>%s</figcaption>
        </figure>""" % (
                esc(cat), i, esc(item["src"]),
                img_tag(item["src"], caption or p["heading"], depth,
                        sizes="(max-width: 560px) 100vw, (max-width: 1000px) 46vw, 380px"),
                esc(label), inline(caption),
            )
        )

    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <div class="chips" role="group" aria-label="%s">%s</div>
    <p class="gal-count"><span data-gallery-count>%d</span> %s</p>
    <div class="gallery" data-lightbox
         data-label-close="%s" data-label-prev="%s" data-label-next="%s">%s</div>
    <p class="note gal-empty" hidden>%s</p>
  </div>
</section>
""" % (
        esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]),
        esc(p["heading"]), "".join(chips),
        len(p["items"]), esc(p["countLabel"]),
        esc(lb["close"]), esc(lb["prev"]), esc(lb["next"]),
        "".join(tiles),
        esc(p["emptyLabel"]),
    )
    body += film_section(data, depth, alt=True)
    return document(data, title=p["title"], description=plain(p["lead"]), key="gallery",
                    body=body, depth=depth, active="gallery")


def contact_form(data, depth):
    """Rendered only when content/site.json carries a form endpoint, so a
    visitor never meets a form that goes nowhere."""
    endpoint = SITE.get("formEndpoint", "").strip()
    if not endpoint:
        return ""
    p = data["pages"]["contact"]
    f = p["form"]
    return """
<section class="section">
  <div class="wrap form-wrap">
    <h2>%s</h2>
    <form class="contact-form" action="%s" method="POST">
      <label>%s<input type="text" name="name" autocomplete="name" required></label>
      <label>%s<input type="email" name="email" autocomplete="email" required></label>
      <label class="form-wide">%s<input type="text" name="subject"></label>
      <label class="form-wide">%s<textarea name="message" rows="6" required></textarea></label>
      <p class="form-actions"><button class="btn btn-primary" type="submit">%s</button>
      <span class="muted">%s</span></p>
    </form>
  </div>
</section>
""" % (esc(p["formTitle"]), esc(endpoint), esc(f["name"]), esc(f["email"]),
       esc(f["subject"]), esc(f["message"]), esc(f["send"]), esc(f["note"]))


def render_contact(data):
    depth = 1
    p = data["pages"]["contact"]
    cards = "".join(
        '<li class="contact-card"><h3>%s</h3>%s</li>'
        % (inline(c["title"]), "".join("<p>%s</p>" % inline(l) for l in c["lines"]))
        for c in p["cards"]
    )
    social = "".join(
        '<li><a href="%s" rel="me noopener" target="_blank">%s</a></li>'
        % (esc(s["url"]), esc(s["label"]))
        for s in p["social"]
        if not s["url"].startswith("[[")
    )
    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap">
    %s
    <ul class="contact-grid">%s</ul>
  </div>
</section>

%s

<section class="section section-alt">
  <div class="wrap split">
    <div class="split-body">
      <h2>%s</h2>
      <ul class="social">%s</ul>
    </div>
    <div class="split-body">
      <h2>%s</h2>
      <p>%s</p>
    </div>
  </div>
</section>
""" % (
        esc(p["eyebrow"]),
        inline(p["heading"]),
        inline(p["lead"]),
        editor_note(data, p["cards"]),
        cards,
        contact_form(data, depth),
        esc(p["socialTitle"]),
        social,
        esc(p["pressTitle"]),
        inline(p["pressText"]),
    )
    return document(
        data,
        title=p["title"],
        description=plain(p["lead"]),
        key="contact",
        body=body,
        depth=depth,
        active="contact",
    )


# --------------------------------------------------------------------------
# root files
# --------------------------------------------------------------------------

def render_root_index(datasets=None):
    """The address people type and link to. It sends readers on to Georgian, but
    it carries the name, a canonical link and the identity record itself, so the
    root of the domain is never an empty doorway to a search engine."""
    base = SITE["baseUrl"].rstrip("/")
    head_extra = ""
    if base:
        head_extra += '<link rel="canonical" href="%s/ka/index.html">\n' % esc(base)
    head_extra += ('<meta name="robots" content="index, follow, max-image-preview:large, '
                   'max-snippet:-1">\n')
    # the root is the address a search engine verifies, so the codes belong here too
    for field, meta in (("googleVerification", "google-site-verification"),
                        ("bingVerification", "msvalidate.01")):
        if SITE.get(field, "").strip():
            head_extra += '<meta name="%s" content="%s">\n' % (meta, esc(SITE[field].strip()))
    if datasets:
        head_extra += person_jsonld(datasets["ka"]) + "\n"
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>მაქსი დარკოსაძე / Max Darkosadze</title>
<meta name="description" content="Max Darkosadze — writer, director and contemporary philosopher. Official site in English and Georgian.">
<link rel="icon" href="favicon.ico" sizes="any">
<link rel="icon" type="image/svg+xml" href="assets/img/favicon.svg">
<link rel="icon" type="image/png" sizes="96x96" href="assets/icons/icon-96.png">
<link rel="apple-touch-icon" href="assets/icons/apple-touch-icon.png">
%s<link rel="alternate" hreflang="ka" href="ka/index.html">
<link rel="alternate" hreflang="en" href="en/index.html">
<link rel="alternate" hreflang="x-default" href="ka/index.html">
<link rel="stylesheet" href="assets/css/style.css?v=%s">
<script>
  /* Georgian is the default language of this site. A reader who chose English
     before is sent back to English; everyone else lands on the Georgian pages. */
  (function () {
    var target = "ka/";
    try {
      if (localStorage.getItem("md-lang") === "en") target = "en/";
    } catch (e) { /* private mode - stay with the default */ }
    location.replace(target);
  })();
</script>
</head>
<body class="choose-lang">
  <main>
    <div class="choose-inner">
      <img class="brand-mark brand-mark-lg" src="assets/img/favicon.svg" alt="" width="64" height="64">
      <h1><span lang="ka">მაქსი დარკოსაძე</span><br>Max Darkosadze</h1>
      <p>Writer · Director · Philosopher</p>
      <p lang="ka">მწერალი · რეჟისორი · ფილოსოფოსი</p>
      <p class="choose-actions">
        <a class="btn btn-primary" href="ka/" lang="ka">ქართული</a>
        <a class="btn btn-ghost" href="en/">English</a>
      </p>
    </div>
  </main>
</body>
</html>
""" % (head_extra, STAMP)


def render_404():
    return """<!DOCTYPE html>
<html lang="ka">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>404 — მაქსი დარკოსაძე</title>
<meta name="robots" content="noindex">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/svg+xml" href="/assets/img/favicon.svg">
<link rel="stylesheet" href="/assets/css/style.css?v=%s">
</head>
<body class="choose-lang">
  <main>
    <div class="choose-inner">
      <img class="brand-mark brand-mark-lg" src="/assets/img/favicon.svg" alt="" width="64" height="64">
      <h1>404</h1>
      <p lang="ka">ეს გვერდი არ არსებობს.<br>
         მისამართი შეამოწმეთ — ჩეკლისტები სწორედ ამისთვისაა.</p>
      <p>This page does not exist.<br>
         Check the address — this is exactly what checklists are for.</p>
      <p class="choose-actions">
        <a class="btn btn-primary" href="/ka/" lang="ka">მთავარი გვერდი</a>
        <a class="btn btn-ghost" href="/en/">Home</a>
      </p>
    </div>
  </main>
</body>
</html>
""" % STAMP


def render_films(data):
    """The filmography: every credit the public record carries, with the facts
    that can be checked beside it and nothing that cannot."""
    depth = 1
    p = data["pages"]["films"]
    labels = p["labels"]
    unknown = p.get("unknown", "")

    def fact(label, value):
        return """
          <div class="credit-fact">
            <p class="fact-label">%s</p>
            <p>%s</p>
          </div>""" % (esc(label), esc(value) if value else '<span class="is-muted">%s</span>'
                       % esc(unknown))

    rows = []
    for i, film in enumerate(p["items"], start=1):
        facts = "".join([
            fact(labels["year"], film.get("year", "")),
            fact(labels["kind"], film.get("kind", "")),
            fact(labels["genre"], film.get("genre", "")),
            fact(labels["country"], film.get("country", "")),
            fact(labels["language"], film.get("language", "")),
        ])
        roles = "".join('<li>%s</li>' % esc(role) for role in film.get("roles", []))
        rows.append("""
      <article class="credit" id="%s">
        <p class="credit-n">%02d</p>
        <div class="credit-body">
          <h2 class="credit-title">%s</h2>
          <ul class="credit-roles">%s</ul>
          <p class="credit-text">%s</p>
          <div class="credit-facts">%s</div>
          <p class="sec-actions">
            <a class="link-arrow" href="%s" rel="noopener" target="_blank">%s &rarr;</a>
          </p>
        </div>
      </article>""" % (esc(film.get("id", "film-%d" % i)), i, esc(film["title"]), roles,
                       inline(film.get("text", "")), facts,
                       esc(film["imdb"]), esc(labels["imdb"])))

    essay = ""
    if any(a["slug"] == "filmmaker" for a in data["articles"]):
        essay = '<a class="btn btn-ghost" href="%s">%s</a>' % (
            link(data["lang"], "article", depth, "filmmaker"), esc(p["essayCta"]))

    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
    <p class="hero-actions">
      <a class="btn btn-primary" href="%s" rel="me noopener" target="_blank">%s</a>
      %s
    </p>
  </div>
</section>

<section class="section">
  <div class="wrap credit-list">%s
    <p class="credit-note">%s</p>
  </div>
</section>
""" % (esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]),
       esc(data["meta"]["links"]["imdb"]), esc(p["profileCta"]), essay,
       "".join(rows), inline(p["note"]))

    # the credits are under the Latin name, whichever language the page is in
    person = {"@type": "Person", "name": "Max Darkosadze",
              "alternateName": plain(data["meta"]["siteName"]),
              "sameAs": data["meta"]["links"]["imdb"]}
    movies = []
    for film in p["items"]:
        movie = {
            "@context": "https://schema.org",
            "@type": "Movie",
            "name": film["title"],
            "sameAs": film["imdb"],
            "inLanguage": "en",
        }
        if film.get("year"):
            movie["datePublished"] = film["year"]
        if film.get("genreSchema") or film.get("genre"):
            movie["genre"] = film.get("genreSchema") or film["genre"]
        roles = [r.lower() for r in film.get("roles", [])]
        for role, field in (("director", "director"), ("writer", "author"),
                            ("producer", "producer"), ("actor", "actor"),
                            ("რეჟისორი", "director"), ("სცენარისტი", "author"),
                            ("პროდიუსერი", "producer"), ("მსახიობი", "actor")):
            if role in roles:
                movie[field] = person
        movies.append(movie)

    return document(data, title=p["title"], description=plain(p["lead"]), key="films",
                    body=body, depth=depth, active="films",
                    extra_head="".join(
                        '<script type="application/ld+json">%s</script>'
                        % json.dumps(m, ensure_ascii=False) for m in movies))


def game_band(data, depth):
    """The game on the home page: the mark, one sentence, and the way in."""
    g = data["pages"].get("game")
    url = data["meta"]["links"].get("game")
    if not g or not url:
        return ""
    return """
<section class="section game-band" id="game" data-reveal>
  <div class="wrap game-inner">
    <div class="game-mark">%s</div>
    <div class="game-body">
      <p class="eyebrow">%s</p>
      <h2 class="game-title">%s</h2>
      <p class="game-tagline">%s</p>
      <p class="sec-text">%s</p>
      <p class="hero-actions">
        <a class="btn btn-primary" href="%s" rel="noopener" target="_blank">%s</a>
        <a class="btn btn-ghost" href="%s">%s</a>
      </p>
    </div>
  </div>
</section>""" % (
        img_tag("assets/img/voidmafia.png", "Void Mafia", depth, sizes="260px"),
        esc(g["eyebrow"]), inline(g["heading"]), inline(g["tagline"]),
        inline(g["lead"]), esc(url), esc(g["cta"]),
        link(data["lang"], "game", depth), esc(data["ui"]["readMore"]))


def render_game(data):
    """Void Mafia: his own game, on his own site — what it is, what is inside,
    and the door to it. The game itself lives at its own address."""
    depth = 1
    g = data["pages"]["game"]
    url = data["meta"]["links"]["game"]

    facts = "".join("""
        <div class="point">
          <h3>%s</h3>
          <p>%s</p>
        </div>""" % (inline(f["h"]), inline(f["t"])) for f in g["facts"])

    body = """
<section class="page-head game-head">
  <div class="wrap game-inner">
    <div class="game-mark">%s</div>
    <div>
      <p class="eyebrow">%s</p>
      <h1>%s</h1>
      <p class="game-tagline">%s</p>
      <p class="page-lead">%s</p>
      <p class="hero-actions">
        <a class="btn btn-primary" href="%s" rel="noopener" target="_blank">%s</a>
      </p>
      <p class="game-note">%s</p>
    </div>
  </div>
</section>

<section class="section">
  <div class="wrap">
    <header class="section-head"><h2>%s</h2></header>
    <div class="points game-points">%s</div>
  </div>
</section>

<section class="section">
  <div class="wrap game-why">
    <h2 class="sec-title">%s</h2>
    <p class="sec-text">%s</p>
    <p class="sec-actions">
      <a class="link-arrow" href="%s" rel="noopener" target="_blank">voidmafia.one &rarr;</a>
    </p>
    <p class="game-note">%s</p>
  </div>
</section>
""" % (img_tag("assets/img/voidmafia.png", "Void Mafia", depth, eager=True, sizes="220px"),
       esc(g["eyebrow"]), inline(g["heading"]), inline(g["tagline"]), inline(g["lead"]),
       esc(url), esc(g["cta"]), inline(g["ctaNote"]),
       inline(g["factsTitle"]), facts,
       inline(g["whyTitle"]), inline(g["why"]), esc(url), inline(g["note"]))

    # it is a game and a place people post in, so it is declared as both
    schema = {
        "@context": "https://schema.org",
        "@type": ["WebApplication", "VideoGame"],
        "name": "Void Mafia",
        "url": url,
        "description": plain(g["tagline"]),
        "genre": "Social deduction",
        "gamePlatform": "Web browser",
        "applicationCategory": "GameApplication",
        "operatingSystem": "Any (web browser)",
        "browserRequirements": "Requires JavaScript",
        "inLanguage": ["ka", "en"],
        "featureList": [plain(f["h"]) for f in g["facts"]],
        "author": {"@type": "Person", "name": "Max Darkosadze",
                   "alternateName": plain(data["meta"]["siteName"]),
                   "sameAs": data["meta"]["links"]["imdb"]},
    }
    return document(data, title=g["title"], description=plain(g["lead"]), key="game",
                    body=body, depth=depth, active="game",
                    extra_head='<script type="application/ld+json">%s</script>'
                               % json.dumps(schema, ensure_ascii=False))


def render_faq(data):
    """The questions people actually ask, answered plainly — and handed to
    Google in the form it reads."""
    depth = 1
    p = data["pages"]["faq"]

    blocks = []
    for item in p["items"]:
        more = ""
        if item.get("link"):
            key = item["link"]
            label = data["ui"]["faqMore"]
            more = '<p class="faq-more"><a href="%s">%s &rarr;</a></p>' % (
                link(data["lang"], key, depth), esc(label))
        blocks.append("""
      <details class="faq-item">
        <summary><span>%s</span></summary>
        <div class="faq-answer"><p>%s</p>%s</div>
      </details>""" % (inline(item["q"]), inline(item["a"]), more))

    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap faq-wrap">%s
  </div>
</section>
""" % (esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]), "".join(blocks))

    schema = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": plain(item["q"]),
             "acceptedAnswer": {"@type": "Answer", "text": plain(item["a"])}}
            for item in p["items"]
        ],
    }
    return document(data, title=p["title"], description=plain(p["lead"]), key="faq",
                    body=body, depth=depth, active="faq",
                    extra_head='<script type="application/ld+json">%s</script>'
                               % json.dumps(schema, ensure_ascii=False))


def search_index(data):
    """What the search box looks through: every page and every article, as
    plain text. Written once at build time, read once in the browser."""
    entries = []

    def add(key, title, lead, text, slug=None):
        words = " ".join(text.split())
        entries.append({
            "t": plain(title),
            "u": page_path(data["lang"], key, slug),
            "s": plain(lead)[:180],
            "x": plain(words).lower()[:2400],
        })

    pages = data["pages"]
    for key in ("home", "about", "articles", "films", "game", "news", "foundation", "gallery",
                "legend", "guestbook", "booking", "faq", "contact", "press"):
        p = pages.get(key)
        if not p:
            continue
        title = p.get("heading") or p.get("heroTitle") or p.get("title", "")
        lead = p.get("lead") or p.get("heroLead") or p.get("description", "")
        bag = [title, lead]
        for value in p.values():
            if isinstance(value, str):
                bag.append(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        bag.append(item)
                    elif isinstance(item, dict):
                        bag.extend(v for v in item.values() if isinstance(v, str))
        add(key, title, lead, " ".join(bag))

    for article in data["articles"]:
        bits = [article["title"], article.get("subtitle", ""), article.get("summary", "")]
        for block in article.get("blocks", []):
            if not isinstance(block, dict):
                continue
            for value in block.values():
                if isinstance(value, str) and value not in ("p", "h2", "lead", "quote", "list"):
                    bits.append(value)
                elif isinstance(value, list):
                    bits.extend(v for v in value if isinstance(v, str))
        add("article", article["title"], article.get("summary", ""),
            " ".join(bits), article["slug"])

    return json.dumps(entries, ensure_ascii=False, separators=(",", ":"))


def render_search(data):
    """A search box with no server behind it: the index is a file, the work
    happens in the visitor's own browser."""
    depth = 1
    p = data["pages"]["search"]
    body = """
<section class="page-head">
  <div class="wrap">
    <p class="eyebrow">%s</p>
    <h1>%s</h1>
    <p class="page-lead">%s</p>
  </div>
</section>

<section class="section">
  <div class="wrap search-wrap" data-search="%s"
       data-msg-empty="%s" data-msg-start="%s"
       data-msg-one="%s" data-msg-many="%s">
    <form class="search-form" role="search" novalidate>
      <label class="sr-only" for="q">%s</label>
      <input id="q" type="search" name="q" autocomplete="off" placeholder="%s" autofocus>
    </form>
    <p class="search-count" role="status" aria-live="polite">%s</p>
    <ul class="search-results" data-results></ul>
    <noscript><p class="note">%s</p></noscript>
  </div>
</section>
""" % (esc(p["eyebrow"]), inline(p["heading"]), inline(p["lead"]),
       esc(asset("assets/search-%s.json" % data["lang"], depth)),
       esc(p["empty"]), esc(p["start"]), esc(p["countOne"]), esc(p["countMany"]),
       esc(p["label"]), esc(p["placeholder"]), esc(p["start"]), esc(p["start"]))
    return document(data, title=p["title"], description=plain(p["lead"]), key="search",
                    body=body, depth=depth, active="search")



def render_manifest(datasets):
    """What a phone reads when the site is kept on the home screen. Georgian is
    the door, as it is everywhere else."""
    ka = datasets["ka"]
    payload = {
        "name": plain(ka["meta"]["siteName"]) + " · " + plain(ka["meta"]["nickname"]),
        "short_name": plain(ka["meta"]["nickname"]),
        "description": plain(ka["meta"]["description"]),
        "lang": "ka",
        "dir": "ltr",
        "start_url": "/ka/index.html",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait-primary",
        "background_color": "#08090b",
        "theme_color": "#08090b",
        "icons": [
            {"src": "/favicon.ico", "sizes": "48x48", "type": "image/x-icon"},
            {"src": "/assets/img/favicon.svg", "sizes": "any", "type": "image/svg+xml"},
            {"src": "/assets/icons/icon-96.png", "sizes": "96x96", "type": "image/png"},
            {"src": "/assets/icons/icon-144.png", "sizes": "144x144", "type": "image/png"},
            {"src": "/assets/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/assets/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/assets/icons/maskable-512.png", "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": plain(ka["pages"]["gallery"]["heading"]), "url": "/ka/gallery.html"},
            {"name": plain(ka["pages"]["guestbook"]["heading"]), "url": "/ka/guestbook.html"},
            {"name": plain(ka["pages"]["booking"]["heading"]), "url": "/ka/booking.html"},
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def render_service_worker():
    """Kept deliberately timid: pages are always fetched from the network first
    and only fall back to the copy in the cache when there is no network, so a
    stale page can never outlive a deploy. Pictures, fonts, the stylesheet and
    the script are served from the cache and refreshed in the background."""
    version = date.today().isoformat() + "-" + STAMP
    shell = [
        "/ka/index.html", "/en/index.html", "/404.html",
        "/assets/css/style.css", "/assets/js/main.js",
        "/assets/fonts/noto-serif-georgian.woff2",
        "/assets/fonts/noto-sans-georgian.woff2",
        "/assets/icons/icon-192.png",
    ]
    return """/* Built by build.py — do not edit by hand. */
var VERSION = %s;
var SHELL = %s;

self.addEventListener("install", function (event) {
  self.skipWaiting();
  event.waitUntil(caches.open(VERSION).then(function (cache) {
    /* one missing file must not sink the whole install */
    return Promise.all(SHELL.map(function (url) {
      return cache.add(new Request(url, { cache: "reload" })).catch(function () {});
    }));
  }));
});

self.addEventListener("activate", function (event) {
  event.waitUntil(caches.keys().then(function (names) {
    return Promise.all(names.map(function (name) {
      return name === VERSION ? null : caches.delete(name);
    }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener("message", function (event) {
  /* an escape hatch: postMessage("unregister") and the worker steps aside */
  if (event.data === "unregister") {
    self.registration.unregister().then(function () {
      return caches.keys().then(function (names) {
        return Promise.all(names.map(function (n) { return caches.delete(n); }));
      });
    });
  }
});

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") return;
  var url = new URL(request.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.indexOf("/api/") === 0 || url.pathname === "/admin") return;

  var wantsPage = request.mode === "navigate" ||
    (request.headers.get("accept") || "").indexOf("text/html") > -1;

  if (wantsPage) {
    event.respondWith(
      fetch(request).then(function (response) {
        var copy = response.clone();
        caches.open(VERSION).then(function (cache) { cache.put(request, copy); });
        return response;
      }).catch(function () {
        return caches.match(request).then(function (hit) {
          return hit || caches.match("/ka/index.html") || caches.match("/404.html");
        });
      })
    );
    return;
  }

  /* the stylesheet and the script describe the markup of one deploy: serving an
     old one with a new page looks broken, so they follow the network first,
     exactly like a page, and fall back to the cache only when there is none. */
  if (/\.(?:css|js|json)$/.test(url.pathname)) {
    event.respondWith(
      fetch(request).then(function (response) {
        if (response && response.status === 200) {
          var fresh = response.clone();
          caches.open(VERSION).then(function (cache) { cache.put(request, fresh); });
        }
        return response;
      }).catch(function () { return caches.match(request); })
    );
    return;
  }

  if (/\.(?:woff2|jpg|jpeg|png|svg|webp|avif|mp4|webm|ico)$/.test(url.pathname)) {
    event.respondWith(
      caches.match(request).then(function (hit) {
        var live = fetch(request).then(function (response) {
          if (response && response.status === 200) {
            var copy = response.clone();
            caches.open(VERSION).then(function (cache) { cache.put(request, copy); });
          }
          return response;
        }).catch(function () { return hit; });
        return hit || live;
      })
    );
  }
});
""" % (json.dumps(version), json.dumps(shell, indent=2))


def render_sitemap(datasets):
    """Every page, in both languages — and the photographs and the film with
    them, so his own pictures can be found in image and video search rather
    than only the text."""
    base = SITE["baseUrl"].rstrip("/")
    # the date the site's words or code last changed, from git — not the day
    # the build happened to run, which would tell search engines every page
    # changed each time
    today = git_date("content", "build.py", "assets/css", "assets/js", "assets/img")

    def full(path):
        return "%s/%s" % (base, path.lstrip("/"))

    entries = []
    for data in datasets.values():
        lang = data["lang"]
        pages = data["pages"]

        pictures = {}
        home_images = [("assets/img/hero.jpg", plain(pages["home"]["heroTitle"])),
                       ("assets/img/portrait.jpg", plain(data["meta"]["siteName"]))]
        pictures[page_path(lang, "home")] = home_images
        pictures[page_path(lang, "gallery")] = [
            (item["src"], plain(item.get("caption", "")))
            for item in pages["gallery"].get("items", [])
        ]
        for article in data["articles"]:
            if article.get("image"):
                pictures[page_path(lang, "article", article["slug"])] = [
                    (article["image"], plain(article.get("imageAlt") or article["title"]))
                ]

        for key in PAGE_KEYS:
            entries.append((page_path(lang, key), pictures.get(page_path(lang, key), [])))
        for article in data["articles"]:
            path = page_path(lang, "article", article["slug"])
            entries.append((path, pictures.get(path, [])))

    film = []
    for data in datasets.values():
        name = "assets/video/showreel-%s.mp4" % data["lang"]
        if os.path.exists(os.path.join(ROOT, name)) and data.get("film"):
            film.append((page_path(data["lang"], "home"), data["film"], name))

    def block(path, images):
        rows = ["\n  <url><loc>%s</loc><lastmod>%s</lastmod>" % (full(path), today)]
        for src, caption in images[:40]:            # Google reads up to 1000; 40 is plenty
            rows.append("\n    <image:image><image:loc>%s</image:loc>%s</image:image>" % (
                full(src),
                "<image:title>%s</image:title>" % esc(caption) if caption else ""))
        for home, f, name in film:
            if home != path:
                continue
            rows.append(
                "\n    <video:video>"
                "<video:thumbnail_loc>%s</video:thumbnail_loc>"
                "<video:title>%s</video:title>"
                "<video:description>%s</video:description>"
                "<video:content_loc>%s</video:content_loc>"
                "<video:family_friendly>yes</video:family_friendly>"
                "</video:video>" % (
                    full("assets/video/showreel-poster.jpg"),
                    esc(plain(f["title"])), esc(plain(f["lead"])), full(name)))
        rows.append("\n  </url>")
        return "".join(rows)

    body = "".join(block(path, images) for path, images in entries)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"\n'
        '        xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">%s\n</urlset>\n'
        % body
    )


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

SITE = {}
STAMP = ""


def main():
    global SITE, STAMP
    STAMP = build_stamp()
    SITE = load("site.json")
    global IMAGES
    IMAGES = load_manifest()
    datasets = {lang: load("%s.json" % lang) for lang in LANGS}

    written = []

    def write(rel, content):
        path = os.path.join(ROOT, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        written.append(rel)

    for lang, data in datasets.items():
        # a stale article page (renamed slug) should not survive a rebuild
        art_dir = os.path.join(ROOT, lang, "articles")
        if os.path.isdir(art_dir):
            shutil.rmtree(art_dir)

        write(page_path(lang, "home"), render_home(data))
        write(page_path(lang, "about"), render_about(data))
        write(page_path(lang, "articles"), render_articles_index(data))
        write(page_path(lang, "films"), render_films(data))
        write(page_path(lang, "game"), render_game(data))
        write(page_path(lang, "news"), render_news(data))
        write(page_path(lang, "legend"), render_legend(data))
        write(page_path(lang, "guestbook"), render_guestbook(data))
        write(page_path(lang, "booking"), render_booking(data))
        write(page_path(lang, "press"), render_press(data))
        write(page_path(lang, "faq"), render_faq(data))
        write(page_path(lang, "search"), render_search(data))
        write("assets/search-%s.json" % lang, search_index(data))
        write(page_path(lang, "foundation"), render_foundation(data))
        write(page_path(lang, "gallery"), render_gallery(data))
        write(page_path(lang, "contact"), render_contact(data))
        for i, article in enumerate(data["articles"]):
            write(page_path(lang, "article", article["slug"]), render_article(data, i))

    write("index.html", render_root_index(datasets))
    if MISSING_IMAGES:
        print("photographs referenced but not supplied (left out of the pages):")
        for src in sorted(MISSING_IMAGES):
            print("  " + src)
    write("manifest.webmanifest", render_manifest(datasets))
    write("sw.js", render_service_worker())
    write("404.html", render_404())
    if SITE["baseUrl"]:
        write("sitemap.xml", render_sitemap(datasets))
        write("robots.txt", "User-agent: *\nAllow: /\nSitemap: %s/sitemap.xml\n" % SITE["baseUrl"].rstrip("/"))
    write(".nojekyll", "")

    print("Built %d files:" % len(written))
    for rel in written:
        print("  " + rel)


if __name__ == "__main__":
    main()
