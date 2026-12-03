"""Make vector tiles of a base map from the vector data of Natural Earth at 1:10m: the sea and the lakes, rivers,
glaciers, built-up areas, borders (of countries, states and the counties of the United States), roads, railways,
airports, peaks, and the names of countries, states, counties, cities, seas and lakes. Zooms 0 to 7; a map draws zoom 7 larger above it. All of it is in the public domain.

    python scripts/basemap.py --source "$(python scripts/fetch.py basemap work/src)" --out work/out

Writes, under --out:

    ne-basemap.pmtiles      the tiles as one PMTiles archive (Mapbox Vector Tiles, gzip)
    ne-basemap.build.json   the settings, the number of features of each layer, and the versions of the tools

The layers and their properties are in the README ("The base map"). A feature is in the tiles from the zoom where
Natural Earth shows it (its `min_zoom`, as a whole zoom); the points also keep the zoom of their name (`min_label`),
which a style filters on.

The names are those of Natural Earth: `name` (in the Latin script), `name_en`, and `name:<language>` in the languages
of LANGUAGES, the keys of the names of `ne-regions.pmtiles`.

Needs tippecanoe 2.17 or later on the PATH (`apt-get install tippecanoe` on Ubuntu 24.04).
"""

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pyogrio.raw
import shapely
import shapely.geometry
import shapely.prepared

sys.path.insert(0, str(Path(__file__).resolve().parent))
from regions import LANGUAGES, cased, label_point, tippecanoe_version  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAXZOOM = 7
NAME = 'ne-basemap'

# The kinds of lake, by the featurecla of Natural Earth.
LAKES = {'Lake': 'lake', 'Reservoir': 'reservoir', 'Alkaline Lake': 'salt'}
# The kinds of road, by the type of Natural Earth. An expressway is a `motorway`, whatever its type.
ROADS = {'Major Highway': 'primary', 'Beltway': 'primary', 'Bypass': 'primary', 'Secondary Highway': 'secondary',
         'Road': 'minor', 'Unknown': 'minor', 'Track': 'minor', 'Ferry Route': 'ferry', 'Ferry, seasonal': 'ferry'}
# The zoom of a railway by its scalerank, which is its only measure of importance.
RAIL_ZOOM = {4: 4, 5: 5, 6: 5, 7: 6, 8: 6, 9: 7, 10: 7}
# The kinds of sea, by the featurecla of Natural Earth; the others are a `sea`.
SEAS = {'ocean', 'sea', 'gulf', 'bay', 'strait', 'sound', 'channel', 'lagoon', 'fjord', 'inlet'}
# The borders of countries are those of the Large Scale International Boundaries (LSIB) of the Department of State of
# the United States, at about 1:250,000 and in the public domain, where Natural Earth's are at 1:10m. A line of rank 1 (an
# international boundary) is settled, of rank 2 (another line of separation: a line of control, a claim) `disputed`;
# those of rank 3 (a special line: a demilitarized zone, a naval base) are not borders, and are left out.
LSIB = 'LSIB.zip'
LSIB_LAYER = 'DoS_LSIB_v11_4_24Feb2025.zip/data/DoS_LSIB_v11_4_24Feb2025.shp'
LSIB_RANKS = {'1': 0, '2': 1}
# The lines of the LSIB are simplified by LSIB_TOLERANCE degrees (about 20 m), a pixel at zoom 13: in the Alps a line
# has a bend every few metres, which a map draws as a smudge.
LSIB_TOLERANCE = 0.0002
# The LSIB follows the policy of the United States: it has no line where the United States sees none (around Western
# Sahara, Crimea, Abkhazia, South Ossetia, Northern Cyprus, Somaliland). There a line of Natural Earth, which shows
# who holds what, is kept as `disputed`: the parts of its borders that are farther than NEAR (in degrees, about 15 km:
# the two lines of a border are up to about 9 km apart, between Libya and Chad) from a line of the LSIB, and are at
# least SHORTEST long (about 5 km). Not the limits of a lease or of a demilitarized zone, which are not borders.
NEAR, SHORTEST = 0.15, 0.05
NOT_BORDERS = {'Lease limit', 'Overlay limit'}
# The borders of states and provinces, by the featurecla of Natural Earth. Each part of a border has one class: a
# `statistical boundary` is a border of states that is also one of a group of them (a division of the census of the
# United States, a federal district of Russia), a `statistical meta bounds` one of a larger group (a region of the
# census), and a `boundary indicator` a border across water (the Potomac, the Delaware). All of them are borders of
# states: without them a third of the borders of the states of the United States are missing. Only the lines that
# Natural Earth does not recognize are left out.
STATE_LINES = {'Admin-1 boundary', 'Admin-1 region boundary', 'Admin-1 statistical boundary',
               'Admin-1 statistical meta bounds', 'Admin-1 boundary indicator'}
# The places that are drawn: not a scientific station, a weather station or a historic place.
PLACES = {'Populated place', 'Populated Place', 'Admin-0 capital', 'Admin-0 capital alt', 'Admin-0 region capital',
          'Admin-1 capital', 'Admin-1 region capital'}
CAPITALS = {'Admin-0 capital': 2, 'Admin-0 capital alt': 2, 'Admin-1 capital': 4, 'Admin-1 region capital': 4}

# The files of Natural Earth that each layer is made from (the `files` of `basemap` in sources.json).
FILES = {
    'water': ['ne_10m_ocean', 'ne_10m_lakes', 'ne_10m_lakes_europe', 'ne_10m_lakes_north_america'],
    'land': ['ne_10m_minor_islands'],
    'landcover': ['ne_10m_glaciated_areas', 'ne_10m_antarctic_ice_shelves_polys', 'ne_10m_playas', 'ne_10m_urban_areas'],
    'waterway': ['ne_10m_rivers_lake_centerlines', 'ne_10m_rivers_europe', 'ne_10m_rivers_north_america'],
    'boundary': ['ne_10m_admin_0_boundary_lines_land', 'ne_10m_admin_0_boundary_lines_disputed_areas',
                 'ne_10m_admin_1_states_provinces_lines', 'ne_10m_admin_2_counties_lakes'],
    'transportation': ['ne_10m_roads', 'ne_10m_railroads'],
    'place': ['ne_10m_geography_regions_polys', 'ne_10m_admin_0_countries', 'ne_10m_admin_1_states_provinces',
              'ne_10m_admin_2_label_points_details', 'ne_10m_populated_places'],
    'water_name': ['ne_10m_geography_marine_polys', 'ne_10m_lakes', 'ne_10m_lakes_europe', 'ne_10m_lakes_north_america'],
    'airport': ['ne_10m_airports'],
    'peak': ['ne_10m_geography_regions_elevation_points'],
}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--source', required=True, help='The folder of the GeoJSON files of Natural Earth')
    p.add_argument('--out', required=True, help='The folder of the archive')
    return p.parse_args(argv)


def get(p: dict, key: str):
    """A property by its name in either case, as Natural Earth writes some files in capitals: None when it is empty."""
    v = p.get(key, p.get(key.upper()))
    return None if v is None or (isinstance(v, str) and not v.strip()) else v


def number(v, default=None):
    try:
        return default if v is None or math.isnan(float(v)) else float(v)
    except (TypeError, ValueError):
        return default


def whole(v):
    """A number as an int when it is one, as `min_label` and the ranks are written."""
    return int(v) if v is not None and float(v).is_integer() else (round(v, 1) if v is not None else None)


def zoom(v, default=0) -> int:
    """The first zoom of the tiles that has a feature of Natural Earth's `min_zoom` (5.7 is in zoom 5 and above)."""
    return max(0, min(MAXZOOM, int(math.floor(number(v, default)))))


# The smallest polygon worth drawing, in square pixels of a tile of 512 pixels: a lake, a glacier or an island is in
# the tiles from the zoom where Natural Earth shows it, or from the first zoom where it is at least this large, if that
# is sooner. The zooms of Natural Earth come late for tiles of 512 pixels: by them alone there would be no lake at
# zoom 0 (not the Caspian Sea), and 1,480 of the 3,284 lakes would come in a zoom after they are 8 by 8 pixels. A
# built-up area needs 8 by 8 pixels: there are 11,878 of them, and most are small towns.
SEEN = 16
SEEN_URBAN = 64
EARTH = 2 * math.pi * 6378137


def area(geometry) -> float:
    """The area of a polygon or multipolygon in Web Mercator, in square metres (its holes taken out)."""
    def ring(r):
        xy = [(math.radians(x) * 6378137, 6378137 * math.log(math.tan(math.pi / 4 + math.radians(max(-85.0511, min(85.0511, y))) / 2)))
              for x, y, *_ in r]
        return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(xy, xy[1:] + xy[:1]))) / 2
    polygons = [geometry['coordinates']] if geometry['type'] == 'Polygon' else geometry['coordinates'] if geometry['type'] == 'MultiPolygon' else []
    return sum(max(0.0, ring(rings[0]) - sum(ring(h) for h in rings[1:])) for rings in polygons if rings)


def seen(geometry, z: int, pixels: float = SEEN) -> int:
    """The zoom of a polygon: `z`, or the first zoom where it covers `pixels` square pixels, if that is sooner."""
    a = area(geometry)
    for first in range(z):
        if a / (EARTH / (512 * 2 ** first)) ** 2 >= pixels:
            return first
    return z


# The countries that us-detail.pmtiles has in more detail (by the ADM0_A3 of Natural Earth): a border of states or
# counties, a road and a built-up area in them have `country` "USA", so that a style can take them from that archive
# from the zoom where it has them.
DETAILED = {'USA', 'PRI'}
_detailed = {}
# The sea, the lakes and the small islands of Natural Earth within REGION degrees (about 20 km) of the United States
# have `country` "USA" too: us-detail.pmtiles has the water of the region in detail, a little beyond it (`region`).
REGION = 0.2
_region = {}


def region(read, pad: float = 0):
    """The area around the United States and Puerto Rico (in Natural Earth) that us-detail.pmtiles has the water of:
    within REGION degrees of them, and `pad` more."""
    key = (id(read), pad)
    if key not in _region:
        polygons = [shapely.geometry.shape(f['geometry']) for f in read('ne_10m_admin_0_countries') if get(f['properties'], 'adm0_a3') in DETAILED]
        area = shapely.buffer(shapely.simplify(shapely.union_all(polygons), 0.01), REGION + pad, quad_segs=4)
        _region[key] = shapely.intersection(area, shapely.box(-180, -90, 180, 90))
    return _region[key]


def split(read, geometry):
    """A polygon as its part out of the region of us-detail.pmtiles, and its part in it, as GeoJSON (or None)."""
    g, r = shapely.geometry.shape(geometry), region(read)
    if r.is_empty or not shapely.intersects(g, r):
        return geometry, None
    if shapely.within(g, r):
        return None, geometry
    out, within = shapely.difference(g, r), shapely.intersection(g, r)
    return tuple(shapely.geometry.mapping(x) if not x.is_empty else None for x in (out, within))


def detailed(read, geometry) -> bool:
    """Whether a road or a built-up area is in the United States (or Puerto Rico): a point of it is in their polygons."""
    if id(read) not in _detailed:
        polygons = [shapely.geometry.shape(f['geometry']) for f in read('ne_10m_admin_0_countries') if get(f['properties'], 'adm0_a3') in DETAILED]
        _detailed[id(read)] = shapely.prepared.prep(shapely.union_all(polygons)) if polygons else None
    area = _detailed[id(read)]
    if area is None:
        return False
    g = shapely.geometry.shape(geometry)
    return area.contains(g.interpolate(0.5, normalized=True) if 'Line' in g.geom_type else g.point_on_surface())


def names(p: dict) -> dict:
    """`name`, `name_en` and `name:<language>`, from a feature of Natural Earth."""
    out = {}
    name = get(p, 'name')
    if name:
        out['name'] = cased(name)
    if get(p, 'name_en'):
        out['name_en'] = cased(get(p, 'name_en'))
    for l in LANGUAGES:
        v = get(p, f'name_{l}')
        if v:
            out[f'name:{l}'] = v
    if 'name' not in out and 'name_en' in out:
        out['name'] = out['name_en']
    return out


def feature(geometry, properties, minzoom=0, maxzoom=None) -> dict:
    t = {'minzoom': minzoom}
    if maxzoom is not None:
        t['maxzoom'] = maxzoom
    return {'type': 'Feature', 'geometry': geometry, 'tippecanoe': t,
            'properties': {k: v for k, v in properties.items() if v is not None}}


def water(read):
    """The sea and the lakes. The part of one in the region of us-detail.pmtiles (`region`) is a feature of its own,
    with `country` "USA"."""
    for f in read('ne_10m_ocean'):
        for g, country in zip(split(read, f['geometry']), (None, 'USA')):
            if g:
                yield feature(g, {'class': 'ocean', 'country': country})
    for source in ('ne_10m_lakes', 'ne_10m_lakes_europe', 'ne_10m_lakes_north_america'):
        for f in read(source):
            p = f['properties']
            mz = seen(f['geometry'], zoom(get(p, 'min_zoom'), MAXZOOM))
            for g, country in zip(split(read, f['geometry']), (None, 'USA')):
                if g:
                    yield feature(g, {'class': LAKES.get(get(p, 'featurecla'), 'lake'), 'country': country}, mz)


def land(read):
    """The small islands, which the polygon of the ocean covers: a style draws them in the color of the land. One in
    the region of us-detail.pmtiles has `country` "USA": that archive has it in the shape of its water."""
    r = region(read)
    for f in read('ne_10m_minor_islands'):
        g = shapely.geometry.shape(f['geometry'])
        yield feature(f['geometry'], {'class': 'island', 'country': 'USA' if shapely.contains(r, g.point_on_surface()) else None},
                      seen(f['geometry'], zoom(get(f['properties'], 'min_zoom'), MAXZOOM)))


def landcover(read):
    for f in read('ne_10m_glaciated_areas'):
        yield feature(f['geometry'], {'class': 'ice'}, seen(f['geometry'], zoom(get(f['properties'], 'min_zoom'))))
    for f in read('ne_10m_antarctic_ice_shelves_polys'):
        yield feature(f['geometry'], {'class': 'ice_shelf'})
    for f in read('ne_10m_playas'):
        yield feature(f['geometry'], {'class': 'playa'}, seen(f['geometry'], zoom(get(f['properties'], 'min_zoom'), MAXZOOM)))
    for f in read('ne_10m_urban_areas'):
        yield feature(f['geometry'], {'class': 'urban', 'country': 'USA' if detailed(read, f['geometry']) else None}, seen(f['geometry'], zoom(get(f['properties'], 'min_zoom'), MAXZOOM), SEEN_URBAN))


def waterway(read):
    """The rivers and canals, without the lines through the lakes (`Lake Centerline`)."""
    for source in FILES['waterway']:
        for f in read(source):
            p = f['properties']
            cla = get(p, 'featurecla') or ''
            if cla == 'Lake Centerline':
                continue
            yield feature(f['geometry'], {
                'class': 'canal' if cla == 'Canal' else 'river', 'intermittent': 1 if 'Intermittent' in cla else None,
                'rank': whole(number(get(p, 'scalerank'))), 'min_label': whole(number(get(p, 'min_label'))), **names(p),
            }, zoom(get(p, 'min_zoom'), MAXZOOM))


def boundary(read):
    yield from countries(read)
    for f in read('ne_10m_admin_1_states_provinces_lines'):
        p = f['properties']
        if get(p, 'featurecla') not in STATE_LINES:
            continue
        # (From the zoom before its own, as a name: a style shows the borders of states from the zoom it chooses.)
        mz = number(get(p, 'min_zoom'), MAXZOOM)
        country = get(p, 'adm0_a3')
        yield feature(f['geometry'], {'admin_level': 4, 'min_zoom': whole(mz), 'country': 'USA' if country in DETAILED else country}, zoom(mz - 1))
    for coordinates, mz in county_lines(read('ne_10m_admin_2_counties_lakes')):
        yield feature({'type': 'LineString', 'coordinates': coordinates}, {'admin_level': 6, 'min_zoom': whole(mz), 'country': 'USA'}, zoom(mz - 1))


def countries(read):
    """The borders of countries: the lines of the LSIB (`lsib`), and the parts of the lines of Natural Earth that are
    far from them, as `disputed` (see LSIB and NEAR)."""
    lines = []
    for f in read('lsib'):
        disputed = LSIB_RANKS.get(str(get(f['properties'], 'rank')))
        if disputed is not None:
            line = shapely.simplify(shapely.geometry.shape(f['geometry']), LSIB_TOLERANCE)
            lines.append(line)
            yield feature(shapely.geometry.mapping(line), {'admin_level': 2, 'disputed': disputed})
    near = shapely.buffer(shapely.simplify(shapely.union_all(lines), NEAR / 20), NEAR, quad_segs=4) if lines else shapely.Polygon()
    shapely.prepare(near)
    # (The lines of the areas that are claimed by more than one country, and of the countries that broke away, are in
    # a file of their own, which repeats some of the others.)
    seen_lines = set()
    for source in ('ne_10m_admin_0_boundary_lines_land', 'ne_10m_admin_0_boundary_lines_disputed_areas'):
        for f in read(source):
            g = shapely.geometry.shape(f['geometry'])
            if get(f['properties'], 'featurecla') in NOT_BORDERS or shapely.within(g, near):
                continue
            rest = shapely.line_merge(shapely.difference(g, near)) if not near.is_empty else g
            for part in shapely.get_parts(rest):
                key = shapely.normalize(part).wkb
                if part.length >= SHORTEST and key not in seen_lines:
                    seen_lines.add(key)
                    yield feature(shapely.geometry.mapping(part), {'admin_level': 2, 'disputed': 1}, zoom(get(f['properties'], 'min_zoom')))


def county_lines(counties):
    """
    The borders between the counties of a state, as lines, with the zoom of the earlier of the two counties: Natural
    Earth has the counties of the United States (its only admin-2) as polygons, and no lines. An edge of two counties
    of one state is a border of counties; an edge of one county is a coast or the shore of a lake, and an edge of two
    states is a border of states, which `admin_level` 4 has. The counties of Natural Earth share their edges exactly,
    so the edges are matched by their points. The edges are joined into lines, each of one zoom.
    """
    owners = {}
    for f in counties:
        p, g = f['properties'], f['geometry']
        mz, state = number(get(p, 'min_zoom'), MAXZOOM), get(p, 'region')
        for polygon in [g['coordinates']] if g['type'] == 'Polygon' else g['coordinates']:
            for ring in polygon:
                for a, b in zip(ring, ring[1:]):
                    a, b = tuple(a[:2]), tuple(b[:2])
                    if a != b:
                        owners.setdefault((min(a, b), max(a, b)), []).append((state, mz))
    edges = {}
    for edge, o in owners.items():
        if len(o) == 2 and o[0][0] == o[1][0]:
            edges.setdefault(min(o[0][1], o[1][1]), []).append(edge)
    for mz, group in sorted(edges.items()):
        for line in chains(group):
            yield [list(c) for c in line], mz


def chains(edges):
    """Join edges (pairs of points) into lines, which end where three or more edges meet, or at a loose end."""
    at = {}
    for i, (a, b) in enumerate(edges):
        at.setdefault(a, []).append(i)
        at.setdefault(b, []).append(i)
    used = [False] * len(edges)

    def walk(start, i):
        line, here = [start], start
        while True:
            used[i] = True
            a, b = edges[i]
            here = b if here == a else a
            line.append(here)
            if len(at[here]) != 2:
                return line
            i = next((j for j in at[here] if not used[j]), None)
            if i is None:
                return line
    for node in at:
        if len(at[node]) != 2:
            for i in at[node]:
                if not used[i]:
                    yield walk(node, i)
    for i, (a, b) in enumerate(edges):  # (Rings, as an island of one state that has two counties.)
        if not used[i]:
            yield walk(a, i)


def transportation(read):
    for f in read('ne_10m_roads'):
        p = f['properties']
        cls = ROADS.get(get(p, 'type'), 'minor')
        if get(p, 'expressway') == 1 and cls != 'ferry':
            cls = 'motorway'
        network, ref = shield(p)
        mz = number(get(p, 'min_zoom'), MAXZOOM)
        yield feature(f['geometry'], {
            'class': cls, 'network': network, 'ref': ref, 'ref_length': len(ref) if ref else None,
            'toll': 1 if get(p, 'toll') == 1 else None, 'min_zoom': whole(mz),
            'country': 'USA' if detailed(read, f['geometry']) else None,
        }, zoom(mz))
    for f in read('ne_10m_railroads'):
        p = f['properties']
        if get(p, 'featurecla') != 'Railroad':
            continue
        rank = int(number(get(p, 'scalerank'), 10))
        yield feature(f['geometry'], {'class': 'rail', 'rank': rank}, RAIL_ZOOM.get(rank, MAXZOOM))


def shield(p: dict):
    """The network of a road, by the names of the road shields of OSM Americana, and its number."""
    level, country, ref = get(p, 'level'), get(p, 'sov_a3'), get(p, 'name')
    if not ref or not level or len(str(ref)) > 6:
        return None, None
    ref = str(ref).strip()
    if level == 'E':
        return 'e-road', f'E{ref}' if not ref.startswith('E') else ref
    network = {('USA', 'Interstate'): 'US:I', ('USA', 'Federal'): 'US:US', ('MEX', 'Federal'): 'MX:MX'}.get((country, level))
    return network, ref


def place(read):
    # Continents, at their point (zooms 0 and 1).
    for f in read('ne_10m_geography_regions_polys'):
        p = f['properties']
        if get(p, 'featurecla') != 'Continent':
            continue
        yield feature({'type': 'Point', 'coordinates': label_point(f['geometry'], 20)}, {'class': 'continent', **names(p)}, 0, 1)
    for f in read('ne_10m_admin_0_countries'):
        p = f['properties']
        x, y, ml = number(get(p, 'label_x')), number(get(p, 'label_y')), number(get(p, 'min_label'), 5)
        if x is None or y is None:
            continue
        yield feature({'type': 'Point', 'coordinates': [round(x, 4), round(y, 4)]}, {
            'class': 'country', 'rank': int(number(get(p, 'labelrank'), 6)), 'min_label': whole(ml),
            'iso_a2': get(p, 'iso_a2_eh') or get(p, 'iso_a2'), **names(p),
        }, zoom(ml - 1))
    for f in read('ne_10m_admin_1_states_provinces'):
        p = f['properties']
        x, y, ml = number(get(p, 'longitude')), number(get(p, 'latitude')), number(get(p, 'min_label'), 11)
        if x is None or y is None or ml > 10:
            continue
        yield feature({'type': 'Point', 'coordinates': [round(x, 4), round(y, 4)]}, {
            'class': 'state', 'rank': int(number(get(p, 'labelrank'), 9)), 'min_label': whole(ml),
            'abbrev': get(p, 'abbrev'), 'country': get(p, 'adm0_a3'), **names(p),
        }, zoom(ml - 1))
    # (The counties of the United States, the only admin-2 of Natural Earth, from the zoom before their name.)
    for f in read('ne_10m_admin_2_label_points_details'):
        p = f['properties']
        x, y, ml = number(get(p, 'longitude')), number(get(p, 'latitude')), number(get(p, 'min_label'), 8)
        if x is None or y is None:
            continue
        yield feature({'type': 'Point', 'coordinates': [round(x, 4), round(y, 4)]}, {
            'class': 'county', 'min_label': whole(ml), 'state': get(p, 'region'), 'country': get(p, 'adm0_a3'), **names(p),
        }, zoom(ml - 1))
    for f in read('ne_10m_populated_places'):
        p = f['properties']
        cla = get(p, 'featurecla')
        if cla not in PLACES:
            continue
        # (A capital of a country and a city of rank 0 to 3 from the zoom before their own, which a style can choose,
        # as it chooses the zoom of a name; the other cities from their own.)
        mz, rank, capital = number(get(p, 'min_zoom'), MAXZOOM), int(number(get(p, 'scalerank'), 10)), CAPITALS.get(cla)
        yield feature(f['geometry'], {
            'class': 'city', 'rank': rank, 'capital': capital,
            'population': int(number(get(p, 'pop_max'), 0)) or None, 'min_zoom': whole(mz), **names(p),
        }, zoom(mz - 1 if capital == 2 or rank < 4 else mz))


def water_name(read):
    for f in read('ne_10m_geography_marine_polys'):
        p = f['properties']
        cla = get(p, 'featurecla')
        if cla not in SEAS and cla != 'generic' or not get(p, 'name'):
            continue
        ml = number(get(p, 'min_label'), 6)
        yield feature({'type': 'Point', 'coordinates': label_point(f['geometry'], 24)}, {
            'class': cla if cla in SEAS else 'sea', 'rank': int(number(get(p, 'scalerank'), 9)), 'min_label': whole(ml), **names(p),
        }, zoom(ml - 1))
    for source in ('ne_10m_lakes', 'ne_10m_lakes_europe', 'ne_10m_lakes_north_america'):
        for f in read(source):
            p = f['properties']
            if not get(p, 'name'):
                continue
            ml = number(get(p, 'min_label'), 8)
            yield feature({'type': 'Point', 'coordinates': label_point(f['geometry'], 12)}, {
                'class': 'lake', 'rank': int(number(get(p, 'scalerank'), 12)), 'min_label': whole(ml), **names(p),
            }, zoom(ml - 1))


def airport(read):
    for f in read('ne_10m_airports'):
        p = f['properties']
        kind = get(p, 'type') or ''
        yield feature(f['geometry'], {
            'class': 'military' if kind.startswith('military') or kind == 'military' else 'spaceport' if kind == 'spaceport'
            else 'major' if 'major' in kind else 'minor',
            'iata': get(p, 'iata_code'), 'rank': int(number(get(p, 'scalerank'), 9)), **names(p),
        }, zoom(number(get(p, 'scalerank'), 9) - 1))


# The kinds of point of elevation that are drawn, by the featurecla of Natural Earth: not the spot heights, plateaus,
# depressions and capes, which have few names.
PEAKS = {'mountain': 'peak', 'pass': 'pass'}


def peak(read):
    """The named mountains and passes, with their height in metres (`ele`) and in feet (`ele_ft`)."""
    for f in read('ne_10m_geography_regions_elevation_points'):
        p = f['properties']
        cls, ele = PEAKS.get(get(p, 'featurecla')), number(get(p, 'elevation'))
        if not cls or not get(p, 'name'):
            continue
        yield feature(f['geometry'], {
            'class': cls, 'ele': int(ele) if ele else None, 'ele_ft': round(ele * 3.28084) if ele else None,
            'rank': int(number(get(p, 'scalerank'), 9)), **names(p),
        }, zoom(get(p, 'min_zoom'), MAXZOOM))


LAYERS = {'water': water, 'land': land, 'landcover': landcover, 'waterway': waterway, 'boundary': boundary,
          'transportation': transportation, 'place': place, 'water_name': water_name, 'airport': airport, 'peak': peak}


def reader(folder: Path):
    """The features of a file of the source (`ne_10m_ocean`), or of the LSIB (`lsib`), as GeoJSON."""
    cache = {}

    def read(name):
        if name not in cache:
            if name == 'lsib':
                meta, _, geometry, fields = pyogrio.raw.read(f'/vsizip//vsizip/{folder / LSIB}/{LSIB_LAYER}', columns=['RANK'])
                cache[name] = [{'type': 'Feature', 'geometry': shapely.geometry.mapping(g), 'properties': {'RANK': r}}
                               for g, r in zip(shapely.from_wkb(geometry), fields[0])]
            else:
                cache[name] = [f for f in json.loads((folder / f'{name}.geojson').read_text())['features'] if f.get('geometry')]
        return cache[name]
    return read


def tile(layers: dict, archive: Path, tmp: Path, maxzoom: int = MAXZOOM, minzoom: int = 0, simplify: bool = False,
         name: str = 'Natural Earth base map', description: str = 'A base map from the vector data of Natural Earth at 1:10m. Public domain.') -> None:
    """
    Write the features of each layer (`{layer: [feature]}`) as tiles of zooms 0 to `maxzoom`, each feature from its
    zoom (`tippecanoe.minzoom`) to its last (`tippecanoe.maxzoom`, or the last of all).

    tippecanoe 2.49 leaves out most features that have a `minzoom` of their own (of 19 countries at zoom 0 it keeps 1),
    so each zoom is made on its own, from the features of that zoom without a zoom of their own, and tile-join puts the
    zooms together. In each zoom no feature is dropped to make a tile smaller (-r1 and no limits), and the shapes are
    simplified for the zoom, as tippecanoe does, but in the last. No --attribution: Natural Earth is in the public
    domain, and a map that shows the tiles needs no credit.
    """
    parts = []
    for z in range(minzoom, maxzoom + 1):
        args = []
        for layer, features in layers.items():
            path = tmp / f'{layer}-{z}.geojsonl'
            with open(path, 'w') as f:
                for x in features:
                    t = x['tippecanoe']
                    if t['minzoom'] <= z <= t.get('maxzoom', maxzoom):
                        f.write(json.dumps({k: v for k, v in x.items() if k != 'tippecanoe'}, ensure_ascii=False) + '\n')
            args += ['-L', json.dumps({'file': str(path), 'layer': layer})]
        part = tmp / f'z{z}.pmtiles'
        # (The last zoom, which a map draws larger above it, has the shapes of Natural Earth as they are: not
        # simplified, on a grid of 8192 (38 m at zoom 7, where 4096 is 76 m), the grid of MapLibre GL JS.)
        # (`simplify`: the shapes of the last zoom are simplified too, by about a point of the grid, for sources more
        # detailed than that.)
        last = ['-d13', *([] if simplify else ['--no-line-simplification'])] if z == maxzoom else []
        subprocess.run(['tippecanoe', '-o', str(part), '--force', '--quiet', f'-Z{z}', f'-z{z}', *last, '-r1', '--no-feature-limit',
                        '--no-tile-size-limit', '--no-tiny-polygon-reduction', '--detect-shared-borders', *args], check=True)
        parts.append(str(part))
    # (tile-join warns that the parts have other zooms, which is the point of it.)
    subprocess.run(['tile-join', '-o', str(archive), '--force', '--quiet', '--no-tile-size-limit', '-n', name,
                    '-N', description, *parts],
                   check=True, stderr=subprocess.DEVNULL)


def build(args) -> Path:
    if not shutil.which('tippecanoe') or not shutil.which('tile-join'):
        sys.exit('tippecanoe is not on the PATH: install it (apt-get install tippecanoe on Ubuntu 24.04).')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    read = reader(Path(args.source))
    layers = {layer: list(make(read)) for layer, make in LAYERS.items()}
    counts = {layer: len(features) for layer, features in layers.items()}
    archive = out / f'{NAME}.pmtiles'
    with tempfile.TemporaryDirectory() as tmp:
        tile(layers, archive, Path(tmp))
    sources = json.loads((ROOT / 'sources.json').read_text())
    (out / f'{NAME}.build.json').write_text(json.dumps({
        'source': {k: v for k, v in sources['basemap'].items() if k != 'files'}, 'files': sorted(set(sum(FILES.values(), []))),
        'features': counts, 'maxzoom': MAXZOOM, 'tippecanoe': tippecanoe_version(), 'python': sys.version.split()[0],
    }, indent=2) + '\n')
    print(f'{archive}: {sum(counts.values()):,} features, {archive.stat().st_size:,} bytes', file=sys.stderr)
    return archive


if __name__ == '__main__':
    build(parse_args())
