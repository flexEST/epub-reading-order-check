# EPUB Reading Order Check

Find packaging mistakes that make an ebook reader display chapters in a different order than its table of contents. This offline tool reads an EPUB 3 ZIP directly; it does not extract files, change the book, or follow external links.

## Try it

Python 3.9 or later, standard library only:

```sh
python3 make_demo.py /tmp/orchard-clean.epub
python3 audit.py /tmp/orchard-clean.epub --strict
python3 make_demo.py /tmp/orchard-broken.epub --broken
python3 audit.py /tmp/orchard-broken.epub --strict
python3 -m unittest discover -s tests -v
```

The original synthetic clean book omits a foreword from the TOC and lists two anchors within its first chapter. The broken variant puts the second chapter first and references an absent appendix in both the manifest and TOC. The report identifies all three findings and gives the first mismatched chapter position.

## What it checks

1. Resolve the single package from `META-INF/container.xml`; read its manifest and spine by their EPUB namespaces.
2. Flag duplicate IDs and paths, unresolved spine IDs, missing manifest members, and missing or malformed navigation metadata. Report TOC targets outside the spine or absent from the manifest.
3. Compare the first occurrence of each shared linear document in the EPUB 3 TOC against the spine. Multiple links to the same document are fine. Non-linear documents are not part of the comparison; unlinked linear documents are reported for visibility, not automatically rejected.

Percent-encoded local paths are decoded; traversal outside the archive and external, absolute, or query-bearing URLs are rejected. Fragments are ignored for ordering and not checked against element IDs. The tool does not validate EPUB 2/NCX, EPUBs with multiple renditions, XHTML renderability, navigation outside the TOC, DRM, CSS embeds, or external resources. Use EPUBCheck for full specification validation.

Input limits: 256 MiB on disk, 10,000 ZIP members, 512 MiB total declared uncompressed sizes, 2 MiB per parsed XML document, and UTF-8 XML without DTD/entity declarations. Only the container, package document, and TOC are decompressed; other members are checked by name.

JSON goes to stdout. Exit 0 means a report was produced; with `--strict`, findings exit 1. Exit 2 means the archive or one of its required XML files could not be read or is unsupported. No original ebook content is included. MIT licensed.
