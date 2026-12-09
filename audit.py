"""Read-only EPUB 3 package and navigation consistency audit."""
import argparse
import json
import os
import posixpath
import re
import sys
import zipfile
from collections import Counter
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

LIMIT = 2 * 1024 * 1024
CONTAINER = '{urn:oasis:names:tc:opendocument:xmlns:container}'
OPF = '{http://www.idpf.org/2007/opf}'
XHTML = '{http://www.w3.org/1999/xhtml}'
EPUB = '{http://www.idpf.org/2007/ops}'


def target(base, href):
    u = urlsplit(href)
    if (u.scheme or u.netloc or u.query or
            re.search(r'%(?![0-9a-fA-F]{2})', u.path + u.fragment)):
        raise ValueError('not a supported local URL')
    p = unquote(u.path, errors='strict')
    if any(ord(c) < 32 for c in p) or p.startswith('/') or '\\' in p:
        raise ValueError('invalid local path')
    path = posixpath.normpath(posixpath.join(posixpath.dirname(base), p)) if p else base
    if path in ('', '.', '..') or path.startswith('../'):
        raise ValueError('path escapes the archive')
    return path, unquote(u.fragment, errors='strict')


def xml(z, path):
    m = z.getinfo(path)
    if m.file_size > LIMIT:
        raise ValueError('XML exceeds 2 MiB: ' + path)
    with z.open(m) as f:
        raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('XML exceeds 2 MiB: ' + path)
    data = raw.decode('utf-8-sig')
    if re.search(r'<!\s*(DOCTYPE|ENTITY)\b', data, re.I):
        raise ValueError('DTD or entity declaration is not supported: ' + path)
    return ET.fromstring(data)


def audit(path):
    if os.path.getsize(path) > 256 * 1024**2:
        raise ValueError("archive exceeds 256 MiB on disk")
    with zipfile.ZipFile(path) as z:
        members = z.infolist()
        if len(members) > 10000 or sum(m.file_size for m in members) > 512 * 1024**2:
            raise ValueError('archive exceeds entry or declared-size limit')
        names = {m.filename for m in members if not m.is_dir()}
        if len(set(m.filename for m in members)) != len(members):
            raise ValueError('duplicate ZIP member')
        root = xml(z, 'META-INF/container.xml')
        roots = root.findall(f'{CONTAINER}rootfiles/{CONTAINER}rootfile')
        if len(roots) != 1:
            raise ValueError('expected exactly one EPUB package')
        opf_name = roots[0].get('full-path', '')
        if target('', opf_name) != (opf_name, ''):
            raise ValueError('invalid package path')
        opf = xml(z, opf_name)
        if opf.tag != OPF + 'package' or not re.fullmatch(r'3(?:\.\d+)?', opf.get('version', '')):
            raise ValueError('only EPUB 3 packages are supported')
        findings = []

        def flag(code, **details):
            findings.append(dict(code=code, **details))

        by_id = {}
        by_path = {}
        navs = []
        for item in opf.findall(f'{OPF}manifest/{OPF}item'):
            ident, href = item.get('id'), item.get('href')
            if not ident or ident in by_id:
                flag('duplicate_or_empty_manifest_id', id=ident)
                continue
            by_id[ident] = None
            try:
                if not href:
                    raise ValueError('empty href')
                name, frag = target(opf_name, href)
                if frag:
                    raise ValueError('manifest href has a fragment')
            except ValueError:
                flag('invalid_manifest_href', id=ident, href=href)
                continue
            by_id[ident] = name
            if name in by_path:
                flag('duplicate_manifest_path', path=name)
            by_path[name] = ident
            if name not in names:
                flag('missing_manifest_resource', path=name)
            if 'nav' in item.get('properties', '').split():
                navs.append(name)
                if item.get('media-type') != 'application/xhtml+xml':
                    flag('invalid_navigation_media_type', path=name)

        spine = []
        seen = set()
        for ref in opf.findall(f'{OPF}spine/{OPF}itemref'):
            ident = ref.get('idref')
            name = by_id.get(ident)
            if not name:
                flag('invalid_spine_reference', id=ident)
            elif name in seen:
                flag('duplicate_spine_reference', path=name)
            else:
                seen.add(name)
                if ref.get('linear', 'yes') != 'no':
                    spine.append(name)
        if not spine:
            flag('empty_linear_spine')
        toc = []
        if len(navs) != 1:
            flag('expected_one_navigation_document', count=len(navs))
        elif navs[0] in names:
            nav = xml(z, navs[0])
            tocs = [node for node in nav.iter(XHTML + 'nav') if 'toc' in node.get(EPUB + 'type', '').split()]
            if len(tocs) != 1:
                flag('expected_one_toc', count=len(tocs))
            else:
                for a in tocs[0].iter(XHTML + 'a'):
                    href = a.get('href')
                    try:
                        if not href:
                            raise ValueError('empty href')
                        name, frag = target(navs[0], href)
                    except ValueError:
                        flag('invalid_toc_href', href=href)
                        continue
                    if name not in names:
                        flag('missing_toc_target', path=name)
                    elif name not in by_path:
                        flag('unmanifested_toc_target', path=name)
                    elif name not in seen:
                        flag('toc_target_outside_spine', path=name)
                    toc.append(name)
                if not toc:
                    flag('empty_toc')

        # Repeated anchors in the same XHTML chapter are normal. Compare first
        # appearances of shared linear documents; a TOC needn't list every page.
        linear = set(spine)
        actual = list(dict.fromkeys(n for n in toc if n in linear))
        linked = set(actual)
        expected = [n for n in spine if n in linked]
        for i, (exp, got) in enumerate(zip(expected, actual), 1):
            if exp != got:
                flag('chapter_order_drift', shared_position=i, expected=exp, actual=got)
                break
        return dict(package=opf_name, linear_spine=spine, toc_shared_order=actual,
                    linear_documents_not_in_toc=[n for n in spine if n not in linked],
                    finding_counts=dict(sorted(Counter(f['code'] for f in findings).items())),
                    findings=findings)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('epub')
    parser.add_argument('--strict', action='store_true', help='exit 1 on audit findings')
    args = parser.parse_args(argv)
    try:
        report = audit(args.epub)
    except (OSError, ValueError, KeyError, RuntimeError, NotImplementedError,
            zipfile.BadZipFile, ET.ParseError) as exc:
        print(f'epub audit: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=True))
    return int(args.strict and bool(report['findings']))


if __name__ == '__main__':
    sys.exit(main())
