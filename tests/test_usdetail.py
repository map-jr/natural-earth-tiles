"""Tests of scripts/usdetail.py: the borders of states and counties, and the roads of TIGER, from small shapes.
Run with: python -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

import shapely
from shapely.geometry import LineString, box

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import usdetail  # noqa: E402


class Borders(unittest.TestCase):
    def test_states_and_counties_from_the_edges_of_counties(self):
        # (Counties A and B of state 42 and C of state 34, side by side: the edge of A and B is a border of counties,
        # that of B and C a border of states; the others are the coast.)
        counties = [box(0, 0, 1, 1), box(1, 0, 2, 1), box(2, 0, 3, 1)]
        out = list(usdetail.boundary(counties, [{'STATEFP': '42'}, {'STATEFP': '42'}, {'STATEFP': '34'}]))
        lines = {(f['properties']['admin_level'], f['properties']['min_zoom']): shapely.geometry.shape(f['geometry']) for f in out}
        self.assertEqual(set(lines), {(4, 2), (6, 6.5)})
        self.assertTrue(lines[(4, 2)].equals(LineString([(2, 0), (2, 1)])))
        self.assertTrue(lines[(6, 6.5)].equals(LineString([(1, 0), (1, 1)])))
        self.assertEqual({f['properties']['country'] for f in out}, {'USA'})


class Roads(unittest.TestCase):
    def test_the_network_and_number_of_a_route(self):
        self.assertEqual(usdetail.route('I- 76', 'I', 'PA'), ('US:I', '76'))
        self.assertEqual(usdetail.route('US Hwy 1', 'U', 'PA'), ('US:US', '1'))
        self.assertEqual(usdetail.route('US Rte 9', 'U', 'NJ'), ('US:US', '9'))
        self.assertEqual(usdetail.route('State Rte 309', 'S', 'PA'), ('US:PA', '309'))
        # (A business route has its number and no shield; a street has neither.)
        self.assertEqual(usdetail.route('I- 83 Bus', 'I', 'PA'), (None, '83'))
        self.assertEqual(usdetail.route('Main St', 'M', 'PA'), (None, None))

    def test_a_road_of_two_routes_is_kept_once_with_the_first(self):
        a, b = LineString([(0, 0), (1, 0)]), LineString([(1, 0), (2, 0)])
        rows = [{'FULLNAME': 'US Hwy 1', 'RTTYP': 'U', 'MTFCC': 'S1200'}, {'FULLNAME': 'I- 95', 'RTTYP': 'I', 'MTFCC': 'S1100'},
                {'FULLNAME': 'US Hwy 1', 'RTTYP': 'U', 'MTFCC': 'S1200'}, {'FULLNAME': 'Main St', 'RTTYP': 'M', 'MTFCC': 'S1200'}]
        out = list(usdetail.roads([a, a, b, LineString([(0, 1), (1, 1)])], rows, 'PA'))
        props = sorted((f['properties']['class'], f['properties'].get('network'), f['properties'].get('ref')) for f in out)
        self.assertEqual(props, [('minor', None, None), ('motorway', 'US:I', '95'), ('primary', 'US:US', '1')])
        # (A road is in the tiles from its min_zoom, and from zoom 7 at least, the first of the tiles.)
        self.assertEqual({f['properties']['class']: f['tippecanoe']['minzoom'] for f in out}, {'minor': 9, 'motorway': 7, 'primary': 7})


class Water(unittest.TestCase):
    def test_the_zoom_where_a_body_of_water_is_seen(self):
        # (As the lakes of the base map: a square of 0.1 degree at the equator covers 16 square pixels at zoom 5.)
        import numpy
        squares = numpy.array([box(0, 0, 0.1, 0.1), box(0, 0, 0.001, 0.001)], dtype=object)
        self.assertEqual(list(usdetail.first_zoom(usdetail.mercator_area(squares))), [5, 12])

    def test_pieces_that_meet_are_one_group(self):
        import numpy
        pieces = numpy.array([box(0, 0, 1, 1), box(1, 0, 2, 1), box(5, 5, 6, 6), box(1.5, 0.5, 3, 3)], dtype=object)
        self.assertEqual(list(usdetail.groups(pieces)), [0, 0, 1, 0])

    def test_islands_too_small_to_see_are_water(self):
        lake = box(0, 0, 1, 1).difference(box(0.5, 0.5, 0.50001, 0.50001)).difference(box(0.1, 0.1, 0.3, 0.3))
        self.assertEqual(len(usdetail.fill(lake).interiors), 1)


if __name__ == '__main__':
    unittest.main()
