"""Offline HTML analysis and page checks."""
from html.parser import HTMLParser
import json
import re
from urllib.parse import urljoin, urlsplit

from .models import Finding

SOFT_404_TITLE_RE = re.compile(r"^(?:404|page not found|resource not found)\b", re.I)
SOFT_404_BODY_RE = re.compile(
    r"\b(?:this page (?:has been removed|does not exist|is no longer available)|"
    r"page not found|resource not found|error\s*404|404\s*(?:error|not found)|"
    r"content you are looking for (?:could not|cannot) be found)\b",
    re.I,
)
EMPTY_BODY_RE = re.compile(r"\s+")
VOID_TAGS = frozenset("area base br col embed hr img input link meta param source track wbr".split())


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.capture = None
        self.hidden = None
        self.fields = {}
        self.body = []
        self.excluded = []
        self.headings = []
        self.heading_texts = []
        self.hidden_raw = []
        self.prose = []
        self._cur_heading = None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if self.hidden:
            return
        if tag not in VOID_TAGS:
            if self.excluded or a.get("aria-hidden") == "true" or "hidden" in a:
                self.excluded.append(tag)
        if re.fullmatch("h[1-6]", tag) and not self.excluded:
            self.headings.append(int(tag[1]))
            self._cur_heading = ""
        if tag in ("script", "style", "template", "noscript"):
            self.hidden = tag
            if a.get("type") == "application/ld+json":
                self.capture = "schema"
        elif tag == "title" or (tag == "h1" and not self.excluded):
            self.capture = tag
        self.tags.append((tag, a))
        if self.capture in (tag, "schema"):
            self.fields.setdefault(self.capture, []).append("")

    def handle_endtag(self, tag):
        if self.excluded and self.excluded[-1] == tag:
            self.excluded.pop()
        if tag == self.hidden:
            self.hidden = None
            self.capture = None
        if tag == self.capture:
            self.capture = None
        if re.fullmatch("h[1-6]", tag) and self._cur_heading is not None:
            self.heading_texts.append(EMPTY_BODY_RE.sub(" ", self._cur_heading).strip())
            self._cur_heading = None

    def handle_data(self, data):
        if self.capture:
            self.fields[self.capture][-1] += data
        if self._cur_heading is not None and not self.hidden:
            self._cur_heading += data
        if self.excluded and not self.hidden and data.strip():
            self.hidden_raw.append(data.strip())
        if not self.hidden and self.capture != "title" and data.strip():
            self.body.append(data.strip())
            if self.capture != "h1":
                self.prose.append(data.strip())


def analyse(html: str, url: str, cfg: dict) -> dict:
    """Parse raw HTML and extract technical, metadata, link, schema and text signals."""
    doc = Document()
    doc.feed(html)

    def attrs(name):
        return [a for tag, a in doc.tags if tag == name]

    meta = {a.get("name", "").lower(): a.get("content", "") for a in attrs("meta")}
    og = {
        a["property"]: a.get("content", "")
        for a in attrs("meta")
        if a.get("property", "").startswith("og:")
    }
    hreflang = [
        {"lang": a.get("hreflang", ""), "href": a.get("href", "")}
        for a in attrs("link")
        if "alternate" in a.get("rel", "").lower().split() and a.get("hreflang")
    ]
    types = []
    site_entities = []
    schema_errors = []
    schema_nodes = []
    for raw in doc.fields.get("schema", []):
        try:
            obj = json.loads(raw)
            nodes = obj if isinstance(obj, list) else obj.get("@graph", [obj]) if isinstance(obj, dict) else []
            for node in nodes:
                if not isinstance(node, dict) or "@type" not in node:
                    schema_errors.append("JSON-LD node missing @type")
                    types.append("invalid")
                    continue
                node_type = node["@type"]
                type_list = node_type if isinstance(node_type, list) else [node_type]
                schema_nodes.append(node)
                for t in type_list:
                    types.append(str(t))
                if "WebSite" in type_list:
                    site_entities.append(
                        {
                            "name": node.get("name"),
                            "url": node.get("url"),
                            "context": node.get("@context")
                            or (obj.get("@context") if isinstance(obj, dict) else None),
                        }
                    )
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            types.append("invalid")
            schema_errors.append(str(exc))

    links, cta = set(), set()
    host_netloc = urlsplit(url).netloc
    for a in attrs("a"):
        try:
            dest = urlsplit(urljoin(url, a.get("href", "")))
        except ValueError:
            continue
        if dest.netloc == host_netloc:
            links.add(dest.path or "/")
        elif dest.hostname not in cfg.get("hosts", []):
            continue
        if dest.path in cfg.get("conversion", []):
            cta.add(dest.path)

    body = " ".join(doc.body)
    target = cfg.get("targets", {}).get(urlsplit(url).path, "")
    titles = doc.fields.get("title", [])
    return dict(
        title=" ".join(titles).strip(),
        titleCount=len(titles),
        releaseSignal=next((a["src"].split("?")[0] for a in attrs("script")
                            if a.get("src", "").startswith("/_next/static/")), None),
        description=meta.get("description", "").strip(),
        canonical=[
            a.get("href", "")
            for a in attrs("link")
            if "canonical" in a.get("rel", "").lower().split()
        ],
        robots=meta.get("robots", ""),
        hreflang=hreflang,
        h1=[EMPTY_BODY_RE.sub(" ", h).strip() for h in doc.fields.get("h1", [])],
        headingSkip=any(b > a + 1 for a, b in zip(doc.headings, doc.headings[1:])),
        headings=doc.heading_texts,
        lang=any(a.get("lang") for a in attrs("html")),
        images=len(attrs("img")),
        missingAlt=sum("alt" not in a for a in attrs("img")),
        schema=types,
        schemaErrors=schema_errors,
        schemaNodes=schema_nodes,
        siteEntities=site_entities,
        sharing=og,
        twitter={k: v for k, v in meta.items() if k.startswith("twitter:")},
        parameterLinks=sum("?" in a.get("href", "") for a in attrs("a")),
        responsiveImages=sum(bool(a.get("srcset")) for a in attrs("img")),
        sizedImages=sum(bool(a.get("width") and a.get("height")) for a in attrs("img")),
        words=len(body.split()),
        bodyText=body,
        proseText=" ".join(doc.prose),
        hiddenText=" ".join(doc.hidden_raw),
        links=sorted(links),
        conversion=sorted(cta),
        target=target,
        missingTerms=sorted(
            set(target.lower().split()) - set(re.findall(r"\w+", body.lower()))
        ),
    )


def run_technical_checks(pages: list[dict], cfg: dict, excluded_paths: set[str]) -> list[Finding]:
    """Run deterministic technical SEO checks across fetched responses."""
    out: list[Finding] = []
    seen: dict[tuple[str, str], str] = {}
    origin = cfg.get("canonicalOrigin", cfg["origin"]).rstrip("/")
    locations = next((p.get("locations") for p in pages if p["path"] == "/sitemap.xml"), None)
    linked: set[str] = set()
    failed = {p["path"] for p in pages if p.get("status", 0) >= 400 and p["path"] in cfg.get("paths", [])}

    for page in pages:
        path = page["path"]
        status = page.get("status", 0)
        if "error" in page or status != 200:
            prio = 2 if path == "/robots.txt" and status == 404 else 1
            reason = f"error={page['error']}" if "error" in page else f"HTTP {status}"
            out.append(
                Finding(
                    path=path,
                    rule="fetch",
                    priority=prio,
                    dimension="technical",
                    module="technical",
                    evidence="essentials",
                    summary=f"{path} did not return HTTP 200",
                    observed=reason,
                    expected="HTTP 200 response without transport error",
                    reason="Crawlers cannot reliably index or read discovery files that fail to load.",
                    fix=f"Ensure {origin}{path} serves HTTP 200 with valid content (check routing, deployment and robots rules).",
                    verify=f"GET {origin}{path} and confirm HTTP 200 with zero errors.",
                )
            )
            continue

        if path == "/robots.txt":
            expected_sm = origin + "/sitemap.xml"
            if expected_sm not in page.get("sitemaps", []):
                out.append(
                    Finding(
                        path=path,
                        rule="sitemap-pointer",
                        priority=2,
                        dimension="technical",
                        module="technical",
                        evidence="map",
                        summary="robots.txt does not declare sitemap.xml",
                        observed=f"Sitemaps: {page.get('sitemaps', [])}",
                        expected=f"Sitemap: {expected_sm}",
                        reason="Declaring the sitemap URL in robots.txt helps search engines discover canonical URLs.",
                        fix=f"Add `Sitemap: {expected_sm}` to robots.txt.",
                        verify=f"Fetch {origin}/robots.txt and verify the Sitemap line matches {expected_sm}.",
                    )
                )
            continue

        if path == "/sitemap.xml":
            if page.get("privateCount"):
                out.append(
                    Finding(
                        path=path,
                        rule="private-sitemap-entry",
                        priority=1,
                        dimension="indexing",
                        module="technical",
                        evidence="map",
                        summary="Sitemap includes private/excluded route(s)",
                        observed=f"{page['privateCount']} private URL(s) detected",
                        expected="0 private URLs in sitemap.xml",
                        reason="Private, auth and account URLs must never be advertised to crawlers.",
                        fix="Filter private prefixes out of sitemap generation and return only active public routes.",
                        verify="Fetch /sitemap.xml and confirm zero private paths appear.",
                    )
                )
            locs = locations or []
            if len(set(locs)) != len(locs) or any(not x.startswith(origin + "/") for x in locs):
                out.append(
                    Finding(
                        path=path,
                        rule="duplicate-or-foreign-url",
                        priority=1,
                        dimension="indexing",
                        module="technical",
                        evidence="map",
                        summary="Sitemap contains duplicate or foreign-origin URLs",
                        observed=f"{len(locs)} entries ({len(set(locs))} unique)",
                        expected=f"Unique absolute URLs starting with {origin}/",
                        reason="Duplicate or cross-origin sitemap URLs send conflicting canonical signals.",
                        fix=f"Deduplicate sitemap URLs and generate them exclusively from {origin}.",
                        verify="Parse /sitemap.xml and confirm uniqueness and origin match.",
                    )
                )
            continue

        # Skip public indexability checks on routes intentionally excluded (handled by indexing_parity).
        is_excluded = path in excluded_paths
        robots_val = f"{page.get('robots', '')} {page.get('headerRobots', '')}"
        has_noindex = bool(re.search(r"\b(noindex|none)\b", robots_val, re.I))
        if is_excluded or has_noindex:
            continue

        linked.update(set(page.get("links", [])) - {path})
        broken = sorted(failed.intersection(page.get("links", [])))
        if broken:
            out.append(
                Finding(
                    path=path,
                    rule="broken-internal-links",
                    priority=2,
                    dimension="technical",
                    module="technical",
                    evidence="essentials",
                    summary=f"{path} links to broken internal route(s)",
                    observed=", ".join(broken),
                    expected="All internal links resolve to HTTP 200",
                    reason="Broken internal links waste crawl budget and break learner navigation.",
                    fix=f"Update or remove links on {path} pointing to: {', '.join(broken)}.",
                    verify=f"Re-crawl {path} and confirm every internal target returns HTTP 200.",
                    extra={"destinations": broken},
                )
            )

        if locations is not None and (origin + path) not in locations:
            out.append(
                Finding(
                    path=path,
                    rule="omitted",
                    priority=2,
                    dimension="indexing",
                    module="technical",
                    evidence="map",
                    summary=f"Indexable route {path} is omitted from sitemap.xml",
                    observed="Not listed in /sitemap.xml",
                    expected=f"{origin}{path} present in /sitemap.xml",
                    reason="Canonical public routes should appear in the sitemap for discovery.",
                    fix=f"Add {origin}{path} to sitemap generation.",
                    verify=f"Fetch /sitemap.xml and confirm <loc>{origin}{path}</loc> is present.",
                )
            )

        expected_canonical = origin + path
        canon = page.get("canonical", [])
        if canon != [expected_canonical] and not (path == "/" and canon == [origin]):
            out.append(
                Finding(
                    path=path,
                    rule="canonical",
                    priority=1 if canon and not canon[0].startswith(origin) else 2,
                    dimension="technical",
                    module="technical",
                    evidence="canonical",
                    summary=f"Canonical URL mismatch on {path}",
                    observed=str(canon or "missing"),
                    expected=f"[{expected_canonical}]",
                    reason="A missing, relative or cross-origin canonical directs search engines away from the preferred URL.",
                    fix=f'Set `<link rel="canonical" href="{expected_canonical}">` on {path}.',
                    verify=f"Inspect HTML for {path} and confirm one absolute canonical matching {expected_canonical}.",
                )
            )

        title = page.get("title", "").strip()
        if not title or page.get("titleCount", 1) != 1:
            out.append(
                Finding(
                    path=path,
                    rule="title",
                    priority=2,
                    dimension="on-page",
                    module="technical",
                    evidence="essentials",
                    summary=f"Missing or duplicate <title> tag on {path}",
                    observed=f"title={title!r} (count={page.get('titleCount', 0)})",
                    expected="Exactly one descriptive <title> element",
                    reason="Search engines require a clear, unique title tag to understand and display the page.",
                    fix=f"Add one concise, topic-specific <title> element to {path} reflecting its primary user intent.",
                    verify=f"Check raw HTML for {path} and confirm exactly one non-empty <title>.",
                )
            )
        else:
            key = ("title", title.casefold())
            if key in seen:
                out.append(
                    Finding(
                        path=path,
                        rule="duplicate-title",
                        priority=2,
                        dimension="on-page",
                        module="technical",
                        evidence="essentials",
                        summary=f"Duplicate title shared with {seen[key]}",
                        observed=f"title={title!r} also used on {seen[key]}",
                        expected="Unique <title> per indexable route",
                        reason="Duplicate titles reduce differentiation in search results and cause keyword cannibalisation.",
                        fix=f"Write a distinct <title> for {path} that differentiates it from {seen[key]}.",
                        verify="Re-audit and confirm duplicate-title is cleared.",
                    )
                )
            seen[key] = path

        desc = page.get("description", "").strip()
        if not desc:
            out.append(
                Finding(
                    path=path,
                    rule="description",
                    priority=2,
                    dimension="on-page",
                    module="technical",
                    evidence="essentials",
                    summary=f"Missing meta description on {path}",
                    observed="empty or absent <meta name=\"description\">",
                    expected="Concise, unique meta description describing page value",
                    reason="A missing meta description leaves snippets entirely to automatic extraction.",
                    fix=f"Add `<meta name=\"description\" content=\"...\">` on {path} summarising the task and audience.",
                    verify=f"Inspect raw HTML for {path} and confirm non-empty meta description.",
                )
            )
        else:
            key = ("description", desc.casefold())
            if key in seen:
                out.append(
                    Finding(
                        path=path,
                        rule="duplicate-description",
                        priority=2,
                        dimension="on-page",
                        module="technical",
                        evidence="essentials",
                        summary=f"Duplicate meta description shared with {seen[key]}",
                        observed=f"description matches {seen[key]}",
                        expected="Unique meta description per indexable route",
                        reason="Duplicate descriptions weaken snippet relevance for distinct pages.",
                        fix=f"Write a unique meta description for {path} tailored to its specific content.",
                        verify="Re-audit and confirm duplicate-description is cleared.",
                    )
                )
            seen[key] = path

        h1s = page.get("h1", [])
        if len(h1s) != 1 or not any(h.strip() for h in h1s) or page.get("headingSkip"):
            out.append(
                Finding(
                    path=path,
                    rule="review-headings",
                    priority=3,
                    dimension="on-page",
                    module="technical",
                    evidence="wcag",
                    summary=f"Heading structure issue on {path}",
                    observed=f"h1Count={len(h1s)}, headingSkip={page.get('headingSkip', False)}",
                    expected="Exactly one non-empty H1 and sequential heading levels",
                    reason="Clear heading hierarchy aids accessibility and semantic topic extraction.",
                    fix=f"Ensure {path} renders exactly one visible H1 in initial HTML without skipped heading levels.",
                    verify=f"Inspect initial HTML and rendered DOM headings on {path}.",
                )
            )

        if page.get("missingAlt") or not page.get("lang"):
            out.append(
                Finding(
                    path=path,
                    rule="accessibility",
                    priority=2,
                    dimension="image-seo",
                    module="technical",
                    evidence="wcag",
                    summary=f"Missing image alt or html lang on {path}",
                    observed=f"missingAlt={page.get('missingAlt', 0)}, hasLang={page.get('lang', False)}",
                    expected="missingAlt=0 and <html lang=\"en-GB\">",
                    reason="Images need alt attributes and documents need a language declaration for accessibility and search.",
                    fix=f"Add descriptive alt text (or alt=\"\" for decorative images) and a lang attribute on {path}.",
                    verify=f"Re-audit {path} and confirm missingAlt=0 and lang=true.",
                )
            )

        if cfg.get("requireSharing"):
            og = page.get("sharing", {})
            missing_og = [k for k in ("title", "description", "type", "image", "url") if not og.get("og:" + k)]
            bad_url = og.get("og:url", "").rstrip("/") != expected_canonical.rstrip("/")
            bad_img = not og.get("og:image", "").startswith(origin + "/")
            if missing_og or bad_url or bad_img:
                out.append(
                    Finding(
                        path=path,
                        rule="sharing",
                        priority=2,
                        dimension="on-page",
                        module="technical",
                        evidence="sharing",
                        summary=f"Incomplete or mismatched Open Graph metadata on {path}",
                        observed=f"missing={missing_og}, og:url={og.get('og:url', '')!r}",
                        expected=f"Complete og:title/description/type/image/url matching {expected_canonical}",
                        reason="Open Graph tags control link previews and reinforce canonical/site identity.",
                        fix=f"Populate all required Open Graph properties on {path} using origin {origin}.",
                        verify=f"Inspect og:* meta tags on {path} and confirm exact URL and image origin match.",
                    )
                )

        body_text = page.get("bodyText", "")
        if SOFT_404_TITLE_RE.search(title) or SOFT_404_BODY_RE.search(body_text):
            out.append(
                Finding(
                    path=path,
                    rule="possible-soft-404",
                    priority=2,
                    dimension="technical",
                    module="technical",
                    evidence="essentials",
                    summary=f"Possible soft 404 detected on {path}",
                    observed=f"title={title!r}; matched error/removed language in document",
                    expected="HTTP 404/410 status for missing or removed content",
                    reason="Returning HTTP 200 for missing/removed pages wastes crawl budget and confuses indexers.",
                    fix=f"Return real HTTP 404/410 (or Next.js notFound()) for {path} if the resource no longer exists.",
                    verify=f"GET {origin}{path} and confirm HTTP 404/410 status or genuine live content.",
                )
            )

        if "invalid" in page.get("schema", []):
            errs = "; ".join(page.get("schemaErrors", [])) or "invalid JSON syntax"
            out.append(
                Finding(
                    path=path,
                    rule="schema",
                    priority=2,
                    dimension="structured-data",
                    module="technical",
                    evidence="structured",
                    summary=f"Invalid JSON-LD structured data on {path}",
                    observed=errs,
                    expected="Valid JSON-LD syntax with @context and @type on every node",
                    reason="Malformed JSON-LD prevents search engines from parsing entity and rich-result signals.",
                    fix=f"Repair the JSON-LD script block on {path} ({errs}) and validate with json.loads / Rich Results Test.",
                    verify=f"Re-parse all application/ld+json blocks on {path} with zero errors.",
                )
            )

        if path == "/" and cfg.get("brand") and "WebSite" in page.get("schema", []):
            entities = page.get("siteEntities", [])
            if (
                len(entities) != 1
                or entities[0].get("context") != "https://schema.org"
                or entities[0].get("name") != cfg["brand"]
                or entities[0].get("url") not in (origin, origin + "/")
            ):
                out.append(
                    Finding(
                        path=path,
                        rule="site-identity",
                        priority=2,
                        dimension="entity",
                        module="technical",
                        evidence="site-name",
                        summary="WebSite JSON-LD site identity mismatch on homepage",
                        observed=f"siteEntities={entities}",
                        expected=f"Single WebSite node with @context=https://schema.org, name={cfg['brand']!r}, url={origin}",
                        reason="Inconsistent WebSite schema weakens site-name preference in search results.",
                        fix=f"Emit one WebSite JSON-LD node on / with name={cfg['brand']!r} and url={origin!r}.",
                        verify="Inspect JSON-LD on / and confirm single matching WebSite node.",
                    )
                )

        if path == "/" and "WebSite" not in page.get("schema", []):
            out.append(
                Finding(
                    path=path,
                    rule="site-entity",
                    priority=3,
                    dimension="entity",
                    module="technical",
                    evidence="entity",
                    summary="Missing WebSite JSON-LD on homepage",
                    observed="No WebSite node in JSON-LD",
                    expected=f"WebSite node naming {cfg.get('brand', 'site')}",
                    reason="Google uses homepage WebSite structured data to inform displayed site names.",
                    fix=f"Add a CSP-nonced WebSite JSON-LD block to / with name={cfg.get('brand', 'Brand')!r} and url={origin!r}.",
                    verify="Fetch / and confirm WebSite JSON-LD parses cleanly.",
                )
            )

        if page.get("bytes", 0) > cfg.get("htmlBudget", 500000):
            out.append(
                Finding(
                    path=path,
                    rule="html-budget",
                    priority=3,
                    dimension="performance",
                    module="technical",
                    evidence="vitals",
                    summary=f"HTML payload exceeds budget on {path}",
                    observed=f"{page.get('bytes', 0)} bytes",
                    expected=f"<= {cfg.get('htmlBudget', 500000)} bytes",
                    reason="Oversized HTML slows parsing and Time to First Byte on mobile networks.",
                    fix=f"Trim inline payloads or server-side bloat on {path}.",
                    verify=f"Re-measure raw HTML byte count on {path}.",
                )
            )

        if not page.get("words", 0):
            out.append(
                Finding(
                    path=path,
                    rule="empty-html",
                    priority=1,
                    dimension="technical",
                    module="technical",
                    evidence="js",
                    summary=f"No visible text in initial HTML for {path}",
                    observed="0 extracted body words",
                    expected="Meaningful server-rendered text in initial HTML",
                    reason="Empty initial HTML risks rendering failures and delayed indexing.",
                    fix=f"Server-render primary content and headings for {path}.",
                    verify=f"GET {path} without JavaScript and confirm body copy renders.",
                )
            )

    # Orphan page check: indexable non-root routes with zero inbound links.
    expected_paths = set(cfg.get("paths", [])) - excluded_paths - {"/"}
    all_loaded = (
        len(pages) == len(cfg.get("paths", [])) + 2
        and all("title" in item for item in pages[2:])
    )
    if all_loaded:
        for path in sorted(expected_paths - linked):
            target_page = next((p for p in pages if p["path"] == path), None)
            if not target_page:
                continue
            robots_val = f"{target_page.get('robots', '')} {target_page.get('headerRobots', '')}"
            if re.search(r"\b(noindex|none)\b", robots_val, re.I):
                continue
            out.append(
                Finding(
                    path=path,
                    rule="check-inbound-links",
                    priority=2,
                    dimension="internal-linking",
                    module="technical",
                    evidence="essentials",
                    summary=f"Orphan page: no internal links point to {path}",
                    observed="0 inbound internal links detected in crawl",
                    expected="At least 1 navigable internal link from a relevant hub/page",
                    reason="Isolated URLs are harder for crawlers and learners to discover and pass less internal authority.",
                    fix=f"Add a descriptive contextual link to {path} from navigation or a related hub page.",
                    verify=f"Re-crawl site and confirm inbound link count for {path} >= 1.",
                )
            )
    return out
