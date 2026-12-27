"""Public catalogue only; authenticated playback is handled separately."""
import concurrent.futures
import datetime as dt
import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError

HOME = "https://m.bild.de/sport/mehr-sport/wrestling/home-45315290.bildMobile.html"
ACCOUNT = "https://meinkonto.bild.de/"
OVERVIEW = "https://www.bild.de/bild-plus/sport/mehr-sport/wrestling/wwe-hier-einloggen-um-raw-und-smackdown-bei-bild-zu-erleben-86857056.bild.html"
HOSTS = {"www.bild.de", "m.bild.de", "bild.de"}
SHOWS = {"raw": "WWE RAW", "smackdown": "WWE SmackDown", "nxt": "WWE NXT", "aaa": "AAA Wrestling"}
MAX_BYTES = 5_000_000
TIMEOUT = 8
MONTHS = dict(zip(("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"), range(1, 13)))

def clean(text):
    return re.sub(r"\s+:", ":", " ".join((text or "").split())).strip()

def page_url(url, base=HOME):
    if not url:
        return ""
    try:
        p = urlsplit(urljoin(base, url))
        if p.scheme != "https" or p.netloc.lower() not in HOSTS:
            return ""
        if not re.fullmatch(r"/[A-Za-z0-9._/-]+", p.path):
            return ""
        # Canonical desktop host, same content as mobile. Remove tracking parameters.
        return urlunsplit(("https", "www.bild.de", p.path, "", ""))
    except (ValueError, TypeError):
        return ""

def image_url(url, base=HOME):
    try:
        p = urlsplit(urljoin(base, url or ""))
        if p.scheme == "https" and p.netloc == "images.bild.de" and p.path:
            return p.geturl()
    except (ValueError, TypeError):
        pass
    return ""

def show_id(title):
    # The first show name in the teaser heading is the programme, not an
    # incidental mention of a rival brand elsewhere in the headline.
    title = clean(title)
    match = re.match(r'^\s*(?:WWE\s*[:–-]?\s*)?["„“»«]?\s*(RAW|SmackDown|NXT|AAA)\b', title, re.I)
    if not match:
        match = re.match(r'^WWE\s*:\s*Hier (?:gibt es|sehen Sie)\s+(?:die neue Folge (?:von )?)?["„“»«]?\s*(RAW|SmackDown|NXT|AAA)\b', title, re.I)
    return match.group(1).lower() if match else ""

def duration_seconds(value):
    if not value:
        return 0
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", value, re.I)
    if m:
        return int(int(m.group(1) or 0)*3600 + int(m.group(2) or 0)*60 + float(m.group(3) or 0))
    if re.fullmatch(r"\d{1,3}:\d{2}(?::\d{2})?", value):
        result = 0
        for part in value.split(":"):
            result = 60 * result + int(part)
        return result
    return 0

def date_from_title(title, now=None):
    now = now or dt.date.today()
    m = re.search(r"\bvom\s+(\d{1,2})\.\s*([A-Za-zäöüÄÖÜ]+)(?:\s+(\d{4}))?", title, re.I)
    if m and m.group(2).lower() in MONTHS:
        try:
            year = int(m.group(3) or now.year)
            date = dt.date(year, MONTHS[m.group(2).lower()], int(m.group(1)))
            if not m.group(3) and date > now + dt.timedelta(days=2):
                date = date.replace(year=year-1)
            return date.isoformat()
        except ValueError:
            pass
    return ""

def date_from_metadata(value):
    try:
        return dt.date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return ""

class TeaserParser(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.current = None
        self.in_heading = False
        self.heading_tag = None
        self.items = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "a":
            if self.current is not None:
                self.finish()
            if "video-teaser__anchor" in cls:
                u = page_url(a.get("href") or "", self.base)
                if u:
                    self.current = {"url": u, "parts": [], "alt": "", "thumb": "", "premium": False, "duration": 0}
            return
        if self.current is None:
            return
        if tag in {"h2", "h3", "h4"} or "teaser__title" in cls:
            self.in_heading = True
            self.heading_tag = tag
        if tag == "img":
            self.current["alt"] = a.get("alt") or self.current["alt"]
            src = image_url(a.get("src"), self.base)
            if src:
                self.current["thumb"] = src
        if any("premium" in c.lower() for c in cls):
            self.current["premium"] = True
        if tag == "time":
            self.current["duration"] = duration_seconds(a.get("datetime") or "")

    def handle_data(self, data):
        if self.current is not None and self.in_heading:
            self.current["parts"].append(data)

    def handle_endtag(self, tag):
        if self.current is None:
            return
        if tag == self.heading_tag:
            self.in_heading = False
        if tag == "a":
            self.finish()

    def finish(self):
        item = self.current
        self.current = None
        self.in_heading = False
        self.heading_tag = None
        if not item:
            return
        title = clean(" ".join(item.pop("parts"))) or clean(item.pop("alt"))
        item.pop("alt", None)
        show = show_id(title)
        if not show:
            return
        duration = item["duration"]
        # A known short clip is not a full show. On the front page duration
        # can be absent, so retain the editorial episode teaser.
        if duration and duration < 25 * 60:
            return
        item.update(title=title, show=show, date=date_from_title(title))
        self.items.append(item)

def parse_teasers(html, base=HOME):
    parser = TeaserParser(base)
    parser.feed(html)
    parser.close()
    parser.finish()
    return merge_items(parser.items)

def merge_items(*groups):
    merged = {}
    for group in groups:
        for item in group:
            key = item.get("url")
            if not key:
                continue
            if key not in merged:
                merged[key] = dict(item)
            else:
                old = merged[key]
                for field in ("thumb", "duration", "date"):
                    if not old.get(field) and item.get(field):
                        old[field] = item[field]
                old["premium"] = bool(old.get("premium") or item.get("premium"))
    return list(merged.values())

class MetadataParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.parts = []
        self.objects = []
        self.unavailable = False
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and a.get("type") == "application/ld+json":
            self.active = True
            self.parts = []
    def handle_data(self, data):
        if self.active:
            self.parts.append(data)
    def handle_endtag(self, tag):
        if tag == "script" and self.active:
            self.active = False
            try:
                self.objects.append(json.loads("".join(self.parts)))
            except (ValueError, TypeError):
                pass

def objects(value):
    if isinstance(value, dict):
        yield value
        for k in ("@graph", "mainEntity"):
            if k in value:
                yield from objects(value[k])
    elif isinstance(value, list):
        for v in value:
            yield from objects(v)

def parse_metadata(html):
    parser = MetadataParser()
    parser.feed(html)
    for data in parser.objects:
        for obj in objects(data):
            typ = obj.get("@type", [])
            if "VideoObject" not in ([typ] if isinstance(typ, str) else typ or []):
                continue
            thumbnail = obj.get("thumbnailUrl")
            if isinstance(thumbnail, list):
                thumbnail = next((v for v in thumbnail if isinstance(v, str)), "")
            return {
                "date": date_from_metadata(obj.get("uploadDate") or obj.get("datePublished")),
                "duration": duration_seconds(str(obj.get("duration") or "")),
                "thumb": image_url(thumbnail if isinstance(thumbnail, str) else ""),
            }
    return {}

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not page_url(newurl):
            raise URLError("Weiterleitung außerhalb von BILD.de")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch(url, timeout=TIMEOUT):
    if not page_url(url):
        raise ValueError("Keine zulässige BILD-Adresse")
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; WrestlingCatalogue/0.3.0; Kodi)",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "de-DE,de;q=0.9",
        "Accept-Encoding": "identity",
    })
    with build_opener(SafeRedirect()).open(req, timeout=timeout) as response:
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("HTML-Seite ist zu groß")
        if "html" not in response.headers.get("Content-Type", "").lower():
            raise ValueError("Unerwartetes Antwortformat")
        return raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace")

def update_metadata(item, html):
    data = parse_metadata(html)
    item = dict(item)
    # Prefer the editorial episode date over a later upload date.
    if data.get("date") and not item.get("date"):
        item["date"] = data["date"]
    for k in ("duration", "thumb"):
        if data.get(k):
            item[k] = data[k]
    if data:
        item["metadata_checked"] = True
    return item

def enrich(items, getter=fetch, workers=4):
    def work(item):
        try:
            return update_metadata(item, getter(item["url"]))
        except Exception:
            return dict(item)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(work, items))

def sort_items(items):
    return sorted(items, key=lambda item: item.get("date") or "", reverse=True)

def archive(start, show, getter=fetch, max_pages=20, cancel=lambda: False, progress=lambda count, total: None):
    """Follow only same-show public video recommendations, with a request cap."""
    merged = {item["url"]: dict(item) for item in start if item.get("show") == show}
    queue = list(merged)
    visited = set()
    errors = 0
    while queue and len(visited) < max_pages and not cancel():
        batch = []
        while queue and len(batch) < 4 and len(visited) < max_pages:
            url = queue.pop(0)
            if url not in visited:
                visited.add(url)
                batch.append(url)
        if not batch:
            break
        def work(url):
            try:
                return url, getter(url)
            except Exception:
                return url, None
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for url, html in pool.map(work, batch):
                if html is None:
                    errors += 1
                    continue
                merged[url] = update_metadata(merged[url], html)
                for item in parse_teasers(html, url):
                    if item["show"] != show:
                        continue
                    u = item["url"]
                    if u not in merged:
                        merged[u] = item
                        queue.append(u)
        progress(len(visited), max_pages)
    return sort_items([v for v in merged.values() if not v.get("duration") or v["duration"] >= 25*60]), errors
