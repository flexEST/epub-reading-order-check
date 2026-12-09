import json
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

from make_demo import files, write

ROOT = Path(__file__).resolve().parents[1]


class CLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'test.epub'

    def run_cli(self, *other):
        return subprocess.run([sys.executable, str(ROOT / 'audit.py'), str(self.path), *other],
                              capture_output=True, text=True, timeout=10)

    def find(self, fixture, expected, code=1):
        write(self.path, fixture)
        r = self.run_cli('--strict')
        self.assertEqual(r.returncode, code, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j['finding_counts'], expected)
        return j

    def test_clean_nav_with_anchors_and_omitted_foreword(self):
        j = self.find(files(), {}, 0)
        self.assertEqual(j['toc_shared_order'], ['Text/orchard one.xhtml', 'Text/orchard-two.xhtml'])
        self.assertEqual(j['linear_documents_not_in_toc'], ['Text/front.xhtml'])

    def test_generator_and_order_drift(self):
        subprocess.run([sys.executable, str(ROOT / 'make_demo.py'), str(self.path), '--broken'],
                       check=True, timeout=10)
        r = self.run_cli('--strict')
        self.assertEqual(r.returncode, 1, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(j['finding_counts'], {'missing_manifest_resource': 1,
                                                 'missing_toc_target': 1, 'chapter_order_drift': 1})
        self.assertEqual(j['findings'][-1]['expected'], 'Text/orchard one.xhtml')

    def test_escape_and_external_links_are_rejected_and_never_requested(self):
        f = files()
        f['Text/toc.xhtml'] = f['Text/toc.xhtml'].replace('orchard-two.xhtml', 'https://example.invalid/a')
        f['Text/book.opf'] = f['Text/book.opf'].replace('orchard-two.xhtml', '../../outside.xhtml')
        self.find(f, {'invalid_manifest_href': 1, 'invalid_spine_reference': 1, 'invalid_toc_href': 1})

    def test_duplicate_and_unknown_spine_id(self):
        f = files()
        f['Text/book.opf'] = f['Text/book.opf'].replace('</spine>', '<itemref idref="first"/><itemref idref="none"/></spine>')
        self.find(f, {'duplicate_spine_reference': 1, 'invalid_spine_reference': 1})

    def test_non_linear_target_not_a_drift(self):
        f = files()
        f['Text/book.opf'] = f['Text/book.opf'].replace('idref="first"', 'idref="first" linear="no"')
        j = self.find(f, {}, 0)
        self.assertEqual(j['toc_shared_order'], ['Text/orchard-two.xhtml'])

    def test_non_strict_still_reports(self):
        write(self.path, files(True))
        r = self.run_cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)['findings']), 3)

    def test_xml_limits_and_dtd(self):
        for s, msg in [('<!DOCTYPE test><x/>', 'DTD'), ('x' * (2 * 1024**2 + 1), '2 MiB')]:
            with self.subTest(msg=msg):
                f = files()
                f['Text/toc.xhtml'] = s
                write(self.path, f)
                r = self.run_cli()
                self.path.unlink()
                self.assertEqual(r.returncode, 2)
                self.assertIn(msg, r.stderr)
                self.assertFalse(r.stdout)

    def test_duplicate_zip_path_and_invalid_zip(self):
        write(self.path, files())
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            with zipfile.ZipFile(self.path, 'a') as z:
                z.writestr('Text/toc.xhtml', '<x/>')
        self.assertIn('duplicate ZIP member', self.run_cli().stderr)
        self.path.write_bytes(b'invalid')
        self.assertEqual(self.run_cli().returncode, 2)

    def test_missing_navigation_and_unmanifested_target(self):
        f = files()
        f['Text/toc.xhtml'] = f['Text/toc.xhtml'].replace('orchard-two.xhtml', 'extra.xhtml')
        f['Text/extra.xhtml'] = '<x/>'
        self.find(f, {'unmanifested_toc_target': 1})
        self.path.unlink()
        del f['Text/toc.xhtml']
        self.find(f, {'missing_manifest_resource': 1})

if __name__ == '__main__':
    unittest.main()
