"""Tests of scripts/basemap.py: the features of each layer from small sources, and an archive of a few of them.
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
import basemap  # noqa: E402

SQUARE = {'type': 'Polygon', 'coordinates': [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]}
LINE = {'type': 'LineString', 'coordinates': [[0, 0], [10, 10]]}


def f(geometry, **properties):
    return {'type': 'Feature', 'geometry': geometry, 'properties': properties}


def point(x, y, **properties):
    return f({'type': 'Point', 'coordinates': [x, y]}, **properties)


# One small source for each file that a test reads; the others are empty.
SOURCES = {
    'ne_10m_ocean': [f(SQUARE, featurecla='Ocean', min_zoom=0)],
    'ne_10m_lakes': [f(SQUARE, featurecla='Reservoir', name='Lake Mead', name_de='Lake Mead', min_zoom=4.7, min_label=6, scalerank=5)],
    'ne_10m_roads': [
        f(LINE, type='Major Highway', expressway=1, level='Interstate', sov_a3='USA', name='95', min_zoom=3),
        f(LINE, type='Secondary Highway', expressway=0, level='E', sov_a3=None, name='25', min_zoom=5.7),
        f(LINE, type='Road', expressway=0, level=None, name=None, min_zoom=7.6),
        f(LINE, type='Ferry Route', expressway=1, level='Ferry', name=None, min_zoom=6),
    ],
    'ne_10m_railroads': [f(LINE, featurecla='Railroad', scalerank=7), f(LINE, featurecla='Railroad ferry', scalerank=4)],
    'ne_10m_admin_0_boundary_lines_land': [f(LINE, FEATURECLA='International boundary (verify)', MIN_ZOOM=0),
                                           f(LINE, FEATURECLA='Line of control (please verify)', MIN_ZOOM=3.6)],
    'ne_10m_admin_1_states_provinces_lines': [f(LINE, FEATURECLA='Admin-1 boundary', MIN_ZOOM=2),
                                              f(LINE, FEATURECLA='Admin-1 statistical boundary', MIN_ZOOM=2)],
    'ne_10m_admin_0_countries': [f(SQUARE, NAME='France', NAME_EN='France', NAME_DE='Frankreich', LABEL_X=2.5, LABEL_Y=46.5,
                                   MIN_LABEL=1.7, LABELRANK=2, ISO_A2='FR', ISO_A2_EH='FR')],
    'ne_10m_populated_places': [
        point(2.35, 48.86, NAME='Paris', NAME_EN='Paris', NAME_JA='パリ', FEATURECLA='Admin-0 capital', SCALERANK=0, MIN_ZOOM=1.7, POP_MAX=11000000),
        point(-110, -80, NAME='McMurdo', FEATURECLA='Scientific station', SCALERANK=8, MIN_ZOOM=6),
    ],
    'ne_10m_geography_regions_polys': [f(SQUARE, FEATURECLA='Continent', NAME='EUROPE', NAME_EN='Europe')],
    'ne_10m_geography_regions_elevation_points': [point(86.9, 28, name='Mount Everest', featurecla='mountain', elevation=8848, scalerank=1, min_zoom=4),
                                                  point(0, 0, name=None, featurecla='spot elevation', elevation=100, min_zoom=7)],
    'ne_10m_geography_marine_polys': [f(SQUARE, featurecla='sea', name='Mediterranean Sea', min_label=2, scalerank=1),
                                      f(SQUARE, featurecla='reef', name='A Reef', min_label=7, scalerank=8)],
}


def read(name):
    return SOURCES.get(name, [])


def props(features):
    return [x['properties'] for x in features]


class Layers(unittest.TestCase):
    def test_the_sea_and_the_lakes(self):
        out = list(basemap.water(read))
        self.assertEqual([(x['properties']['class'], x['tippecanoe']['minzoom']) for x in out], [('ocean', 0), ('reservoir', 4)])

    def test_roads_have_a_class_and_a_shield(self):
        out = list(basemap.transportation(read))
        self.assertEqual([p['class'] for p in props(out)], ['motorway', 'secondary', 'minor', 'ferry', 'rail'])
        interstate, e25 = out[0]['properties'], out[1]['properties']
        self.assertEqual((interstate['network'], interstate['ref'], interstate['ref_length']), ('US:I', '95', 2))
        self.assertEqual((e25['network'], e25['ref'], e25['min_zoom']), ('e-road', 'E25', 5.7))
        self.assertNotIn('ref', out[2]['properties'])
        # (A road from zoom 7.6 is in the last zoom of the tiles; a railway ferry is no railway.)
        self.assertEqual([x['tippecanoe']['minzoom'] for x in out], [3, 5, 7, 6, 6])

    def test_borders(self):
        out = props(basemap.boundary(read))
        self.assertEqual([(p['admin_level'], p.get('disputed')) for p in out], [(2, 0), (2, 1), (4, None)])

    def test_places_have_their_names_and_zooms(self):
        out = list(basemap.place(read))
        europe, france, paris = out
        self.assertEqual((europe['properties']['class'], europe['properties']['name'], europe['tippecanoe']), ('continent', 'Europe', {'minzoom': 0, 'maxzoom': 1}))
        self.assertEqual(france['geometry']['coordinates'], [2.5, 46.5])
        self.assertEqual((france['properties']['name:de'], france['properties']['min_label'], france['tippecanoe']['minzoom']), ('Frankreich', 1.7, 0))
        self.assertEqual((paris['properties']['capital'], paris['properties']['rank'], paris['properties']['name:ja']), (2, 0, 'パリ'))

    def test_named_peaks_with_their_height(self):
        out = list(basemap.peak(read))
        self.assertEqual(len(out), 1)
        self.assertEqual({k: out[0]['properties'][k] for k in ('class', 'name', 'ele', 'ele_ft')}, {'class': 'peak', 'name': 'Mount Everest', 'ele': 8848, 'ele_ft': 29029})
        self.assertEqual(out[0]['tippecanoe']['minzoom'], 4)

    def test_the_names_of_seas_and_lakes(self):
        out = props(basemap.water_name(read))
        self.assertEqual([(p['class'], p['name']) for p in out], [('sea', 'Mediterranean Sea'), ('lake', 'Lake Mead')])


@unittest.skipUnless(shutil.which('tippecanoe') and shutil.which('tile-join'), 'tippecanoe is not on the PATH')
class Archive(unittest.TestCase):
    def test_each_feature_is_in_the_zooms_from_its_own(self):
        from pmtiles.reader import MmapSource, Reader

        layers = {'place': list(basemap.place(read)), 'transportation': list(basemap.transportation(read))}
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / 'basemap.pmtiles'
            basemap.tile(layers, archive, Path(tmp), maxzoom=4)
            with open(archive, 'rb') as file:
                reader = Reader(MmapSource(file))
                header = reader.header()
                self.assertEqual((header['min_zoom'], header['max_zoom']), (0, 4))
                # (No credit, which a map would show: Natural Earth is in the public domain.)
                self.assertNotIn('attribution', reader.metadata())
                world = gzip.decompress(reader.get(0, 0, 0))
                # (France from zoom 0, Paris (1.7) from zoom 1; Europe only to zoom 1; the Interstate from zoom 3.)
                for name in (b'France', b'Europe'):
                    self.assertIn(name, world)
                self.assertNotIn(b'Paris', world)
                self.assertNotIn(b'US:I', world)
                self.assertIn(b'Paris', gzip.decompress(reader.get(1, 1, 0)))
                z4 = gzip.decompress(reader.get(4, 8, 7))
                self.assertIn(b'US:I', z4)
                self.assertNotIn(b'Europe', z4)


if __name__ == '__main__':
    unittest.main()
