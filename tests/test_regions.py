"""Tests of scripts/regions.py: the names, the points of the regions, and an archive of a small set of regions.
Run with: python -m unittest discover tests"""

import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import regions  # noqa: E402


def region(name, cls, rank, coords, kind='Polygon', **names):
    return {'type': 'Feature', 'geometry': {'type': kind, 'coordinates': coords},
            'properties': {'NAME': name, 'FEATURECLA': cls, 'SCALERANK': rank, 'MIN_LABEL': rank + 1.0, **names}}


# A long, thin range (as the Rocky Mountains are), an L-shaped plain, and a basin with a lake in it.
RANGE = [[[0, 0], [20, 30], [21, 29], [1, -1], [0, 0]]]
L_SHAPE = [[[0, 0], [10, 0], [10, 2], [2, 2], [2, 10], [0, 10], [0, 0]]]
WITH_HOLE = [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]], [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]]]


def contains(polygon, x, y):
    c = False
    for ring in polygon:
        for (ax, ay), (bx, by) in zip(ring, ring[-1:] + ring[:-1]):
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                c = not c
    return c


class Names(unittest.TestCase):
    def test_capitals_take_the_case_of_other_names(self):
        self.assertEqual(regions.cased('ROCKY MOUNTAINS'), 'Rocky Mountains')
        self.assertEqual(regions.cased('PLATEAU OF TIBET'), 'Plateau of Tibet')
        self.assertEqual(regions.cased('SIERRA MADRE DEL SUR'), 'Sierra Madre Del Sur')
        self.assertEqual(regions.cased('ALPES-MARITIMES'), 'Alpes-Maritimes')

    def test_a_name_in_its_case_stays(self):
        self.assertEqual(regions.cased('Great Basin'), 'Great Basin')
        self.assertEqual(regions.cased('Plateau of the Ozarks'), 'Plateau of the Ozarks')


class Points(unittest.TestCase):
    def test_the_point_is_inside_and_away_from_the_edges(self):
        for polygon in (RANGE, L_SHAPE, WITH_HOLE):
            x, y = regions.label_point({'type': 'Polygon', 'coordinates': polygon})
            self.assertTrue(contains(polygon, x, y), (polygon, x, y))
        # (The middle of the box of the L and the middle of the square with the hole are outside: the point is not.)
        x, y = regions.label_point({'type': 'Polygon', 'coordinates': WITH_HOLE})
        self.assertFalse(2 < x < 8 and 2 < y < 8)

    def test_the_point_is_in_the_largest_part(self):
        small = [[[50, 50], [51, 50], [51, 51], [50, 51], [50, 50]]]
        x, y = regions.label_point({'type': 'MultiPolygon', 'coordinates': [small, L_SHAPE]})
        self.assertTrue(contains(L_SHAPE, x, y))

    def test_the_regions_are_filtered_and_named_once(self):
        source = {'type': 'FeatureCollection', 'features': [
            region('ANDES', 'Range/mtn', 1, L_SHAPE, NAME_EN='ANDES', NAME_DE='Anden'),
            region('Brazilian Highlands', 'Plateau', 3, [[[0, 0], [1, 0], [1, 1], [0, 0]]]),
            region('Brazilian Highlands', 'Plateau', 3, WITH_HOLE),
            region('Madagascar', 'Island', 1, L_SHAPE),
            region('Tiny Basin', 'Basin', 9, L_SHAPE),
        ]}
        out = regions.points(source)['features']
        self.assertEqual([f['properties']['name'] for f in out], ['Brazilian Highlands', 'Andes'])
        andes = out[1]['properties']
        self.assertEqual(andes['class'], 'range')
        self.assertEqual(andes['name:de'], 'Anden')
        self.assertEqual((andes['rank'], andes['min_label']), (1, 2.0))
        # (The larger of the two Brazilian Highlands: its point is in the square with the hole.)
        self.assertTrue(contains(WITH_HOLE, *out[0]['geometry']['coordinates']))


@unittest.skipUnless(shutil.which('tippecanoe'), 'tippecanoe is not on the PATH')
class Archive(unittest.TestCase):
    def test_each_region_is_in_each_zoom(self):
        from pmtiles.reader import MmapSource, Reader
        from pmtiles.tile import TileType

        source = {'type': 'FeatureCollection', 'features': [
            region(f'Range {i}', 'Range/mtn', 1, [[[x, y] for x, y in ring] for ring in RANGE]) for i in range(1)
        ] + [region('Great Plain', 'Plain', 2, [[[-100, 30], [-90, 30], [-90, 45], [-100, 45], [-100, 30]]])]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'regions.geojson'
            path.write_text(json.dumps(source))
            subprocess.run([sys.executable, str(ROOT / 'scripts' / 'regions.py'), '--source', str(path), '--out', tmp], check=True)
            with open(Path(tmp) / 'ne-regions.pmtiles', 'rb') as f:
                reader = Reader(MmapSource(f))
                header = reader.header()
                self.assertEqual(header['tile_type'], TileType.MVT)
                self.assertEqual((header['min_zoom'], header['max_zoom']), (0, regions.MAXZOOM))
                # (No credit, which a map would show: Natural Earth is in the public domain.)
                self.assertNotIn('attribution', reader.metadata())
                # (Both names are in the tile of zoom 0, and the tile of zoom 5 under the plain has its name.)
                world = gzip.decompress(reader.get(0, 0, 0))
                self.assertIn(b'Great Plain', world)
                self.assertIn(b'Range 0', world)
                self.assertIn(b'Great Plain', gzip.decompress(reader.get(5, 7, 12)))
            build = json.loads((Path(tmp) / 'ne-regions.build.json').read_text())
            self.assertEqual(build['regions'], 2)


if __name__ == '__main__':
    unittest.main()
