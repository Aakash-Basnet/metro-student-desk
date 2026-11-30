"""HTML to clean text: keep the page's own content (headings, paragraphs, lists, tables), drop the menus, footers, cookie
banners and scripts. The result keeps its structure as sections, so chunks can follow the headings."""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urldefrag

VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}
DROP = {'script', 'style', 'noscript', 'svg', 'template', 'iframe', 'form', 'button', 'select', 'canvas'}
DROP_OUTSIDE_ROOT = {'nav', 'header', 'footer', 'aside'}
BLOCK = {'p', 'div', 'li', 'tr', 'section', 'article', 'table', 'ul', 'ol', 'dl', 'dt', 'dd', 'blockquote', 'pre', 'br',
         'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'main', 'td', 'th', 'figcaption', 'details', 'summary'}
HEADINGS = {'h1': 1, 'h2': 2, 'h3': 3, 'h4': 4, 'h5': 5, 'h6': 6}
# page chrome found by its class or id, inside the content too
CHROME = re.compile(r'cookie|breadcrumb|skip-link|visually-hidden|sr-only|share|social|pager|pagination|feedback-form|'
                    r'page-metadata|likes-and-labels|comment|blog|author|profile|s-lg-guide-header|s-lib-footer|navigation', re.I)
# the element that holds the page's own content, by site: Drupal (Student's Guide), Confluence (wiki), LibGuides
ROOT = re.compile(r'^(main-content|content|s-lg-guide-main|s-lg-col-\d+|wiki-content)$', re.I)


class _Parser(HTMLParser):
    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base = base_url
        self.stack = []            # (tag, dropping, is_root)
        self.drop = 0
        self.root = 0
        self.blocks = []           # (in_root, heading_level or 0, is_item, text)
        self.buf = []
        self.heading = 0
        self.item = False
        self.links = []
        self.title = ''
        self.in_title = False
        self.lang = ''

    def _flush(self):
        text = re.sub(r'\s+', ' ', ''.join(self.buf)).strip()
        self.buf = []
        if text:
            self.blocks.append((self.root > 0, self.heading, self.item, text))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'html' and a.get('lang'):
            self.lang = a['lang'][:2].lower()
        if tag == 'title':
            self.in_title = True
        if tag == 'a' and a.get('href'):
            self.links.append(urldefrag(urljoin(self.base, a['href']))[0])
        if tag in BLOCK:
            self._flush()
        if tag in VOID:
            return
        marker = f"{a.get('id', '')} {a.get('class', '')}"
        is_root = tag == 'main' or bool(ROOT.match(a.get('id', '') or '')) or 'wiki-content' in (a.get('class') or '')
        dropping = (tag in DROP or (tag in DROP_OUTSIDE_ROOT and not self.root) or (tag in ('nav', 'aside'))
                    or bool(CHROME.search(marker)) or a.get('aria-hidden') == 'true' or 'hidden' in a)
        self.stack.append((tag, dropping, is_root))
        self.drop += dropping
        self.root += is_root
        if tag in HEADINGS:
            self.heading = HEADINGS[tag]
        if tag == 'li':
            self.item = True

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False
        if tag in VOID or not any(t == tag for t, _, _ in self.stack):
            return
        if tag in BLOCK:
            self._flush()
        while self.stack:
            t, dropping, is_root = self.stack.pop()
            self.drop -= dropping
            self.root -= is_root
            if t in HEADINGS:
                self.heading = 0
            if t == 'li':
                self.item = False
            if t == tag:
                break

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.drop:
            self.buf.append(data)


def parse(html, url):
    """{'title', 'lang', 'sections': [(heading, [paragraph, ...])], 'links': [...], 'text'}."""
    p = _Parser(url)
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001 - a broken page gives what was read so far
        pass
    p._flush()
    blocks = [b for b in p.blocks if b[0]] or p.blocks   # the content root when the page has one
    title = next((t for _, lvl, _, t in blocks if lvl == 1), '') or re.split(r'\s+[|–-]\s+', p.title.strip())[0]
    sections = [['', []]]
    for _, level, item, text in blocks:
        if level:
            if level == 1 and text == title:
                continue
            sections.append([text, []])
        else:
            sections[-1][1].append(('- ' if item else '') + text)
    sections = [(h, _dedupe(ps)) for h, ps in sections if ps]
    return {'title': title.strip()[:200] or url, 'lang': p.lang or 'en', 'sections': sections, 'links': p.links,
            'text': to_text(sections)}


def _dedupe(paras):
    seen, out = set(), []
    for x in paras:
        if x not in seen and len(x) > 1:
            seen.add(x)
            out.append(x)
    return out


def to_text(sections):
    return '\n\n'.join((f'## {h}\n' if h else '') + '\n'.join(ps) for h, ps in sections).strip()


def from_text(text):
    """Sections back from the stored text (the '## ' lines are the headings)."""
    sections = [['', []]]
    for line in text.splitlines():
        if line.startswith('## '):
            sections.append([line[3:].strip(), []])
        elif line.strip():
            sections[-1][1].append(line.strip())
    return [(h, ps) for h, ps in sections if ps]
