"""One-way Android text paste. Never load resources referenced by copied HTML."""
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit


MAX_TEXT = 64 * 1024
MAX_HTML = 256 * 1024
_TAGS = frozenset((
    'p div span br hr strong b i em u s strike del ins sup sub small big mark font '
    'blockquote pre code kbd samp tt a ul ol li dl dt dd h1 h2 h3 h4 h5 h6 '
    'table thead tbody tfoot tr th td caption'
).split())
_SKIP = frozenset('head title style script template iframe object svg math noscript'.split())
_COLOR = r'(?:#[0-9a-f]{3,8}|[a-z]{1,24}|rgba?\([0-9.,% ]{5,48}\))'
_FONT = r"""[\w\s,'"-]{1,120}"""
_LENGTH = r'(?:0|[0-9]{1,3}(?:\.[0-9]{1,3})?(?:px|pt|em|rem|%))'
_STYLES = {
    'font-family': _FONT, 'color': _COLOR, 'background-color': _COLOR,
    'font-size': _LENGTH, 'font-weight': r'normal|bold|bolder|lighter|[1-9]00',
    'font-style': r'normal|italic|oblique', 'text-align': r'left|right|center|justify',
    'text-decoration': r'none|(?:underline|line-through)(?: (?:underline|line-through))?',
    'white-space': r'normal|pre|pre-wrap|pre-line|break-spaces',
    'vertical-align': r'baseline|sub|super|top|middle|bottom',
    'margin-left': _LENGTH, 'padding-left': _LENGTH, 'text-indent': _LENGTH,
    'line-height': _LENGTH, 'list-style-type': r'disc|circle|square|decimal|lower-alpha|upper-alpha'
}


def _styles(raw):
    styles = []
    for rule in raw.split(';'):
        key, _, value = rule.partition(':')
        key, value = key.strip().lower(), value.strip()
        if key in _STYLES and re.fullmatch(_STYLES[key], value, re.I):
            styles.append(key + ':' + value)
    return ';'.join(styles)


def _attrs(tag, attrs):
    for name, value in attrs:
        if not value or len(value) > 4096 or '\0' in value:
            continue
        if name == 'style':
            value = _styles(value)
        elif name == 'dir' and value in ('ltr', 'rtl', 'auto'):
            pass
        elif name == 'align' and value in ('left', 'right', 'center', 'justify'):
            pass
        elif name == 'href' and tag == 'a':
            if re.search(r'[\x00-\x20\\\x7f]', value):
                continue
            try:
                url = urlsplit(value)
                if url.scheme not in ('http', 'https') or not url.hostname or url.username is not None:
                    continue
            except ValueError:
                continue
        elif tag == 'font' and name in ('color', 'face', 'size'):
            if not re.fullmatch({'face': _FONT, 'color': _COLOR, 'size': r'[1-7]'}[name], value, re.I):
                continue
        elif ((tag in ('th', 'td') and name in ('rowspan', 'colspan')) or
              (tag == 'ol' and name == 'start') or (tag == 'table' and name == 'border')):
            if not re.fullmatch('[1-9][0-9]{0,2}', value):
                continue
        else:
            continue
        if value:
            yield f' {name}="{escape(value)}"'


class _Fragment(HTMLParser):
    """Rebuild a bounded subset of text markup, including inline Android styles."""
    def __init__(self):
        super().__init__()
        self.out, self.stack = [], []
        self.skip = None
        self.has_text = False

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        if tag in _SKIP:
            self.skip = tag
        elif tag in _TAGS:
            if len(self.stack) >= 96 or len(attrs) > 128:
                raise ValueError('Excessive nesting')
            self.out.append('<' + tag + ''.join(_attrs(tag, attrs)) + '>')
            if tag not in ('br', 'hr'):
                self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip == tag:
                self.skip = None
        elif tag in self.stack:
            while self.stack:
                top = self.stack.pop()
                self.out.append('</' + top + '>')
                if top == tag:
                    break

    def handle_data(self, data):
        if not self.skip:
            self.has_text |= bool(data.strip())
            self.out.append(escape(data, quote=False))

    def fragment(self):
        self.close()
        if not self.has_text:
            return ''
        return ''.join(self.out) + ''.join('</' + tag + '>' for tag in reversed(self.stack))


def html_clipboard(fragment):
    # Windows HTML Format uses absolute UTF-8 BYTE offsets, excluding the final NUL.
    template = (b'Version:1.0\r\nStartHTML:%010d\r\nEndHTML:%010d\r\n'
                b'StartFragment:%010d\r\nEndFragment:%010d\r\n')
    prefix = b'<html><head><meta charset="utf-8"></head><body><!--StartFragment-->'
    suffix = b'<!--EndFragment--></body></html>'
    body = fragment.encode('utf-8')
    start = len(template % (0, 0, 0, 0))
    first = start + len(prefix)
    last = first + len(body)
    return template % (start, last + len(suffix), first, last) + prefix + body + suffix + b'\0'


@dataclass(frozen=True)
class Paste:
    unicode: bytes
    html: bytes | None


def windows_unicode(text):
    """CF_UNICODETEXT wants CRLF. Convert only here, after byte and style checks."""
    local = re.sub(r'\r\n?|\n', '\r\n', text)
    return (local + '\0').encode('utf-16-le')


def prepare(plain, markup):
    if not 0 < len(plain) <= MAX_TEXT or len(markup) > MAX_HTML:
        raise ValueError('Invalid paste size')
    text = plain.decode('utf-8')
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', text):
        raise ValueError('Invalid paste text')
    rich = None
    if markup and b'\0' not in markup:
        parser = _Fragment()
        try:
            parser.feed(markup.decode('utf-8'))
            fragment = parser.fragment()
            if fragment:
                rich = html_clipboard(fragment)
        except (ValueError, AssertionError):
            # A malformed optional representation must not destroy the plain text.
            pass
    return Paste(windows_unicode(text), rich)
