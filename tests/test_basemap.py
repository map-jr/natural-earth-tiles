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
# (A square of 0.1 degree at the equator: 5 square pixels of a tile of 512 pixels at zoom 4, 21 at 5 and 83 at 6.)
SMALL = {'type': 'Polygon', 'coordinates': [[[0, 0], [0.1, 0], [0.1, 0.1], [0, 0.1], [0, 0]]]}
LINE = {'type': 'LineString', 'coordinates': [[0, 0], [10, 10]]}
NEAR_LINE = {'type': 'LineString', 'coordinates': [[0, 0.1], [10, 10.1]]}
FAR = {'type': 'LineString', 'coordinates': [[20, 0], [30, 0]]}
AWAY = {'type': 'LineString', 'coordinates': [[0, 20], [0, 30]]}


def f(geometry, **properties):
    return {'type': 'Feature', 'geometry': geometry, 'properties': properties}


def point(x, y, **properties):
    return f({'type': 'Point', 'coordinates': [x, y]}, **properties)


# One small source for each file that a test reads; the others are empty.
SOURCES = {
    'ne_10m_ocean': [f(SQUARE, featurecla='Ocean', min_zoom=0)],
    'ne_10m_lakes': [f(SQUARE, featurecla='Reservoir', name='Lake Mead', name_de='Lake Mead', min_zoom=4.7, min_label=6, scalerank=5),
                     f(SMALL, featurecla='Lake', min_zoom=6), f(SMALL, featurecla='Lake', min_zoom=3)],
    'ne_10m_urban_areas': [f(SMALL, min_zoom=7), f(SQUARE, min_zoom=7)],
    'ne_10m_roads': [
        f(LINE, type='Major Highway', expressway=1, level='Interstate', sov_a3='USA', name='95', min_zoom=3),
        f(LINE, type='Secondary Highway', expressway=0, level='E', sov_a3=None, name='25', min_zoom=5.7),
        f(LINE, type='Road', expressway=0, level=None, name=None, min_zoom=7.6),
        f(LINE, type='Ferry Route', expressway=1, level='Ferry', name=None, min_zoom=6),
    ],
    'ne_10m_railroads': [f(LINE, featurecla='Railroad', scalerank=7), f(LINE, featurecla='Railroad ferry', scalerank=4)],
    # (The borders of the LSIB: an international boundary, a line of control, and a special line, left out.)
    'lsib': [f(LINE, RANK='1'), f(FAR, RANK='2'), f(FAR, RANK='3')],
    # (Of Natural Earth: one along a line of the LSIB, left out; one away from them, kept as disputed; the limit of a
    # lease, left out.)
    'ne_10m_admin_0_boundary_lines_land': [f(NEAR_LINE, FEATURECLA='International boundary (verify)', MIN_ZOOM=0),
                                           f(AWAY, FEATURECLA='International boundary (verify)', MIN_ZOOM=3.6),
                                           f(AWAY, FEATURECLA='Lease limit', MIN_ZOOM=0)],
    'ne_10m_admin_1_states_provinces_lines': [f(LINE, FEATURECLA='Admin-1 boundary', MIN_ZOOM=2),
                                              f(LINE, FEATURECLA='Admin-1 statistical boundary', MIN_ZOOM=2),
                                              f(LINE, FEATURECLA='Admin-1 statistical meta bounds', MIN_ZOOM=4.6),
                                              f(LINE, FEATURECLA='Admin-1 boundary indicator', MIN_ZOOM=2),
                                              f(LINE, FEATURECLA='Unrecognized Admin-1 boundary', MIN_ZOOM=7.7)],
    'ne_10m_admin_0_countries': [f(SQUARE, NAME='France', NAME_EN='France', NAME_DE='Frankreich', LABEL_X=2.5, LABEL_Y=46.5,
                                   MIN_LABEL=1.7, LABELRANK=2, ISO_A2='FR', ISO_A2_EH='FR')],
    'ne_10m_populated_places': [
        point(2.35, 48.86, NAME='Paris', NAME_EN='Paris', NAME_JA='パリ', FEATURECLA='Admin-0 capital', SCALERANK=0, MIN_ZOOM=1.7, POP_MAX=11000000),
        point(-110, -80, NAME='McMurdo', FEATURECLA='Scientific station', SCALERANK=8, MIN_ZOOM=6),
        point(4.9, 52.4, NAME='Haarlem', FEATURECLA='Populated place', SCALERANK=6, MIN_ZOOM=1.7),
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
        # (A lake is in the tiles from its zoom in Natural Earth or from the zoom where it is 16 square pixels, if
        # that is sooner: a large one from zoom 0, the small one from zoom 5, or 3, its own.)
        self.assertEqual([(x['properties']['class'], x['tippecanoe']['minzoom']) for x in out],
                         [('ocean', 0), ('reservoir', 0), ('lake', 5), ('lake', 3)])

    def test_built_up_areas_need_64_square_pixels(self):
        out = [x['tippecanoe']['minzoom'] for x in basemap.landcover(read)]
        self.assertEqual(out, [6, 0])

    def test_the_area_of_a_polygon(self):
        # (A degree of latitude at the equator, in Web Mercator, is 111,325 m; a hole takes its area out.)
        self.assertAlmostEqual(basemap.area(SMALL) / 11132.5 ** 2, 1, places=3)
        holed = {'type': 'Polygon', 'coordinates': SQUARE['coordinates'] + SMALL['coordinates']}
        self.assertAlmostEqual(basemap.area(holed), basemap.area(SQUARE) - basemap.area(SMALL), delta=1)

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
        out = list(basemap.boundary(read))
        self.assertEqual([(p['admin_level'], p.get('disputed')) for p in props(out)], [(2, 0), (2, 1), (2, 1), (4, None), (4, None), (4, None), (4, None)])
        self.assertEqual([json.loads(json.dumps(x['geometry'])) for x in out[:3]], [LINE, FAR, AWAY])
        self.assertEqual(out[2]['tippecanoe']['minzoom'], 3)

    def test_the_water_around_the_united_states(self):
        # (The United States is the square of 1 degree at 4, 4 in the sea: the sea within REGION of it is a
        # feature of its own, as is a lake there, and an island there has its `country`.)
        us = {'type': 'Polygon', 'coordinates': [[[4, 4], [5, 4], [5, 5], [4, 5], [4, 4]]]}
        lake = {'type': 'Polygon', 'coordinates': [[[5.1, 4], [6, 4], [6, 5], [5.1, 5], [5.1, 4]]]}
        sources = {**SOURCES, 'ne_10m_admin_0_countries': [f(us, ADM0_A3='USA')], 'ne_10m_lakes': [f(lake, featurecla='Lake', min_zoom=0)],
                   'ne_10m_minor_islands': [f(SMALL, min_zoom=0), f({'type': 'Polygon', 'coordinates': [[[5.05, 4.5], [5.06, 4.5], [5.06, 4.51], [5.05, 4.5]]]}, min_zoom=0)]}
        read = lambda name: sources.get(name, [])  # noqa: E731
        out = list(basemap.water(read))
        self.assertEqual([(x['properties']['class'], x['properties'].get('country')) for x in out],
                         [('ocean', None), ('ocean', 'USA'), ('lake', None), ('lake', 'USA')])
        import shapely.geometry
        sea = shapely.geometry.shape(out[1]['geometry'])
        self.assertAlmostEqual(sea.bounds[0], 4 - basemap.REGION, places=2)
        self.assertEqual([x['properties'].get('country') for x in basemap.land(read)], [None, 'USA'])

    def test_the_borders_of_states_that_are_also_of_regions(self):
        # (A border of states that is also one of a region of the census, or that crosses water, is a border of states.)
        out = props(basemap.boundary(read))
        self.assertEqual([p['min_zoom'] for p in out if p['admin_level'] == 4], [2, 2, 4.6, 2])
        # (From the zoom before their own, for a style that shows them from there.)
        self.assertEqual([x['tippecanoe']['minzoom'] for x in basemap.boundary(read)][3:], [1, 1, 3, 1])

    def test_the_borders_of_counties_within_a_state(self):
        # (Counties A and B of one state and C of another, side by side: the edge of A and B is a border of counties,
        # from the zoom before the earlier of the two; the edge of B and C is a border of states, and the others are
        # coasts.)
        def county(x, state, mz):
            return f({'type': 'Polygon', 'coordinates': [[[x, 0], [x + 1, 0], [x + 1, 0.5], [x + 1, 1], [x, 1], [x, 0]]]},
                     REGION=state, MIN_ZOOM=mz)
        a, b, c = county(0, 'WA', 6.6), county(1, 'WA', 6.5), county(2, 'OR', 6.5)
        b['geometry']['coordinates'][0] = [[1, 0], [2, 0], [2, 1], [1, 1], [1, 0.5], [1, 0]]
        lines = list(basemap.county_lines([a, b, c]))
        self.assertEqual(len(lines), 1)
        line, mz = lines[0]
        self.assertEqual((sorted(map(tuple, line)), mz), ([(1, 0), (1, 0.5), (1, 1)], 6.5))
        out = list(basemap.boundary(lambda name: [a, b, c] if name == 'ne_10m_admin_2_counties_lakes' else []))
        self.assertEqual([(x['properties'], x['tippecanoe']['minzoom']) for x in out], [({'admin_level': 6, 'min_zoom': 6.5, 'country': 'USA'}, 5)])

    def test_the_names_of_counties(self):
        source = {'ne_10m_admin_2_label_points_details': [point(0, 0, NAME='Whatcom', NAME_JA='ワットコム郡', REGION='WA', ADM0_A3='USA',
                                                                MIN_LABEL=7, longitude=-121.7, latitude=48.8)]}
        (out,) = basemap.place(lambda name: source.get(name, []))
        self.assertEqual(out['geometry']['coordinates'], [-121.7, 48.8])
        self.assertEqual({k: out['properties'][k] for k in ('class', 'name', 'name:ja', 'state', 'min_label')},
                         {'class': 'county', 'name': 'Whatcom', 'name:ja': 'ワットコム郡', 'state': 'WA', 'min_label': 7})
        self.assertEqual(out['tippecanoe']['minzoom'], 6)

    def test_places_have_their_names_and_zooms(self):
        out = list(basemap.place(read))
        europe, france, paris, haarlem = out
        self.assertEqual((europe['properties']['class'], europe['properties']['name'], europe['tippecanoe']), ('continent', 'Europe', {'minzoom': 0, 'maxzoom': 1}))
        self.assertEqual(france['geometry']['coordinates'], [2.5, 46.5])
        self.assertEqual((france['properties']['name:de'], france['properties']['min_label'], france['tippecanoe']['minzoom']), ('Frankreich', 1.7, 0))
        self.assertEqual((paris['properties']['capital'], paris['properties']['rank'], paris['properties']['name:ja']), (2, 0, 'パリ'))
        # (A capital from the zoom before its own (1.7), as a style shows it; another city from its own.)
        self.assertEqual((paris['tippecanoe']['minzoom'], paris['properties']['min_zoom'], haarlem['tippecanoe']['minzoom']), (0, 1.7, 1))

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
                # (France from zoom 0, Haarlem (1.7) from zoom 1; Europe only to zoom 1; the Interstate from zoom 3.)
                for name in (b'France', b'Europe'):
                    self.assertIn(name, world)
                self.assertNotIn(b'Haarlem', world)
                self.assertNotIn(b'US:I', world)
                self.assertIn(b'Haarlem', gzip.decompress(reader.get(1, 1, 0)))
                z4 = gzip.decompress(reader.get(4, 8, 7))
                self.assertIn(b'US:I', z4)
                self.assertNotIn(b'Europe', z4)


if __name__ == '__main__':
    unittest.main()
