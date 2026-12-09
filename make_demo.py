"""Create a synthetic EPUB fixture; no text from existing books."""
import argparse
import zipfile
from pathlib import Path

CONTAINER = """<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="Text/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>"""
OPF = """<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/" version="3.0" unique-identifier="id">
<metadata><dc:identifier id="id">urn:example:orchard</dc:identifier><dc:title>Synthetic Orchard Notes</dc:title><dc:language>en</dc:language><meta property="dcterms:modified">2026-12-09T00:00:00Z</meta></metadata>
<manifest><item id="nav" href="toc.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="front" href="front.xhtml" media-type="application/xhtml+xml"/>
<item id="first" href="orchard%20one.xhtml" media-type="application/xhtml+xml"/>
<item id="second" href="orchard-two.xhtml" media-type="application/xhtml+xml"/>{extra}</manifest>
<spine><itemref idref="front"/><itemref idref="first"/><itemref idref="second"/></spine>
</package>"""


def page(title, body):
    return f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>{title}</title></head><body>{body}</body></html>'


def files(broken=False):
    links = [('orchard%20one.xhtml#start', 'Plot one'), ('orchard%20one.xhtml#notes', 'Notes'),
             ('orchard-two.xhtml', 'Plot two')]
    extra = ''
    if broken:
        links = links[2:] + links[:2] + [('missing.xhtml', 'Missing appendix')]
        extra = '<item id="appendix" href="missing.xhtml" media-type="application/xhtml+xml"/>'
    toc = '<nav epub:type="toc" id="toc"><h1>Contents</h1><ol>' + ''.join(
        f'<li><a href="{href}">{name}</a></li>' for href, name in links) + '</ol></nav>'
    return {'mimetype': 'application/epub+zip', 'META-INF/container.xml': CONTAINER,
            'Text/book.opf': OPF.format(extra=extra), 'Text/toc.xhtml': page('Contents', toc),
            'Text/front.xhtml': page('Foreword', '<p>Synthetic fixture.</p>'),
            'Text/orchard one.xhtml': page('First plot', '<h1 id="start">Trees</h1><p id="notes">Two fictional apples.</p>'),
            'Text/orchard-two.xhtml': page('Second plot', '<h1>More trees</h1>')}


def write(path, data):
    with zipfile.ZipFile(path, 'x') as z:
        for name, content in data.items():
            kind = zipfile.ZIP_STORED if name == 'mimetype' else zipfile.ZIP_DEFLATED
            z.writestr(name, content, compress_type=kind)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('file', type=Path)
    p.add_argument('--broken', action='store_true')
    args = p.parse_args()
    write(args.file, files(args.broken))
