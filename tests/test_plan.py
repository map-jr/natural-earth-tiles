"""The plan of a release (scripts/plan.py): which assets are built and which are copied. Run with:
python -m unittest discover tests"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import plan  # noqa: E402

ALL_FILES = {f for asset in plan.ASSETS.values() for f in asset['files']}


def git(root: Path, *args: str) -> None:
    subprocess.run(['git', *args], cwd=root, check=True, capture_output=True)


class Plan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'scripts').mkdir()
        for path in {p for asset in plan.ASSETS.values() for p in asset['scripts']} | set(plan.SHARED):
            (self.root / path).write_text(f'# {path}\n')
        self.sources = {key: {'sha256': key} for asset in plan.ASSETS.values() for key in asset['sources']}
        (self.root / 'sources.json').write_text(json.dumps(self.sources))
        git(self.root, 'init', '-q')
        git(self.root, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '--allow-empty', '-m', 'one')
        git(self.root, 'add', '.')
        git(self.root, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '-m', 'two')
        git(self.root, 'tag', 'v1.0.0')

    def tearDown(self):
        self.tmp.cleanup()

    def built(self, released=ALL_FILES, rebuild=(), reuse=(), previous='v1.0.0'):
        reasons = plan.plan(self.root, previous, set(released), list(rebuild), list(reuse))
        self.assertEqual(set(reasons), set(plan.ASSETS))
        return {name for name, why in reasons.items() if why}

    def test_nothing_changed(self):
        self.assertEqual(self.built(), set())

    def test_a_script(self):
        (self.root / 'scripts/regions.py').write_text('# changed\n')
        self.assertEqual(self.built(), {'regions'})

    def test_a_shared_script(self):
        # usdetail.py imports basemap.py, and build.py makes three tile sets.
        (self.root / 'scripts/basemap.py').write_text('# changed\n')
        self.assertEqual(self.built(), {'basemap', 'usdetail'})
        (self.root / 'scripts/build.py').write_text('# changed\n')
        self.assertEqual(self.built(), {'basemap', 'usdetail', 'ne2sr', 'bluemarble', 'blackmarble'})

    def test_an_entry_of_the_sources(self):
        self.sources['bluemarble']['sha256'] = 'new'
        (self.root / 'sources.json').write_text(json.dumps(self.sources, indent=2))
        self.assertEqual(self.built(), {'bluemarble'})
        self.sources['lsib']['sha256'] = 'new'
        (self.root / 'sources.json').write_text(json.dumps(self.sources))
        self.assertEqual(self.built(), {'bluemarble', 'basemap', 'usdetail'})

    def test_a_new_entry_of_the_sources(self):
        # A release whose sources.json did not have the entry yet.
        entry = self.sources.pop('blackmarble')
        (self.root / 'sources.json').write_text(json.dumps(self.sources))
        git(self.root, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '-a', '-m', 'three')
        git(self.root, 'tag', 'v1.1.0')
        self.sources['blackmarble'] = entry
        (self.root / 'sources.json').write_text(json.dumps(self.sources))
        self.assertEqual(self.built(previous='v1.1.0'), {'blackmarble'})

    def test_the_requirements(self):
        (self.root / 'requirements.txt').write_text('numpy==9\n')
        self.assertEqual(self.built(), set(plan.ASSETS))

    def test_files_that_the_previous_release_lacks(self):
        self.assertEqual(self.built(released=ALL_FILES - {'black-marble.build.json'}), {'blackmarble'})

    def test_no_previous_release(self):
        self.assertEqual(self.built(released=set(), previous=''), set(plan.ASSETS))

    def test_rebuild(self):
        self.assertEqual(self.built(rebuild=['regions', 'basemap']), {'regions', 'basemap'})
        self.assertEqual(self.built(rebuild=['all']), set(plan.ASSETS))

    def test_reuse(self):
        (self.root / 'scripts/build.py').write_text('# changed\n')
        self.assertEqual(self.built(reuse=['ne2sr']), {'bluemarble', 'blackmarble'})

    def test_reuse_of_files_that_the_previous_release_lacks(self):
        with self.assertRaises(SystemExit):
            self.built(released=ALL_FILES - {'blue-marble.pmtiles'}, reuse=['bluemarble'])

    def test_mistakes(self):
        for rebuild, reuse in ((['nope'], []), ([], ['nope']), ([], ['all']), (['regions'], ['regions'])):
            with self.subTest(rebuild=rebuild, reuse=reuse), self.assertRaises(SystemExit):
                self.built(rebuild=rebuild, reuse=reuse)
        with self.assertRaises(SystemExit):
            self.built(previous='v9.9.9')

    def test_names(self):
        self.assertEqual(plan.names(' ne2sr,regions  basemap '), ['ne2sr', 'regions', 'basemap'])
        self.assertEqual(plan.names(''), [])

    def test_sums_and_notes(self):
        sums = self.root / 'SHA256SUMS'
        sums.write_text('aa  ne2sr.pmtiles\nbb *blue-marble.pmtiles\n')
        self.assertEqual(plan.read_sums(sums), {'ne2sr.pmtiles': 'aa', 'blue-marble.pmtiles': 'bb'})
        real = json.loads((Path(plan.__file__).resolve().parent.parent / 'sources.json').read_text())
        text = plan.notes('v1.0.0', ['bluemarble'], sums, real)
        self.assertIn('July 2004', text)
        self.assertEqual(text.count('Built in this release.'), 1)
        self.assertEqual(text.count('The same files as in v1.0.0.'), len(plan.ASSETS) - 1)
        self.assertTrue(text.rstrip().endswith('```'))


if __name__ == '__main__':
    unittest.main()
