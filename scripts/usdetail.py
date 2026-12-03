"""Make vector tiles of the United States in more detail than Natural Earth, from the public data of the Census Bureau:
the sea, lakes and rivers (the water areas of TIGER/Line), the borders of states and counties (the cartographic
boundary files at 1:500,000), the urban areas, and the primary and secondary roads of TIGER/Line, with the numbers of
their routes. Zooms 7 to 10; a map draws zoom 10 larger above it. All of it is in the public domain.

    python scripts/usdetail.py --source "$(python scripts/fetch.py usdetail work/src/usdetail)" \
        --basemap work/src/basemap --out work/out

Writes, under --out:

    us-detail.pmtiles      the tiles as one PMTiles archive (Mapbox Vector Tiles, gzip)
    us-detail.build.json   the settings, the number of features of each layer, and the versions of the tools

The layers have the names and the properties of the layers of ne-basemap.pmtiles, so that a style draws them with the
layers it has for the base map, and takes the United States from these tiles from zoom 7 (`country` of the base map).
See the README ("The United States in detail").

The water is that of TIGER, and around the United States the sea of Natural Earth less the land of the other
countries (`water`), not the land of the cartographic boundary files, which is cut at the open coast but not around
bays, lagoons and estuaries (Lake Pontchartrain is land in it).

Needs tippecanoe 2.17 or later, and pyogrio and shapely (requirements.txt).
"""

import argparse
import collections
import json
import re
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy
import pyogrio
import pyogrio.raw
import shapely
import shapely.errors
import shapely.geometry

sys.path.insert(0, str(Path(__file__).resolve().parent))
import basemap  # noqa: E402
from basemap import tile  # noqa: E402
from regions import tippecanoe_version  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MINZOOM, MAXZOOM = 7, 10
NAME = 'us-detail'

COUNTIES = 'cb_2025_us_county_500k.zip'
URBAN = 'cb_2020_us_ua20_corrected_500k.zip'
ROADS = 'tl_2026_{}_prisecroads.zip'

# The zoom of Natural Earth of a border, kept as `min_zoom`, so that a style filters these borders as those of the
# base map: the states of the United States are from zoom 2, the counties from 6.5.
STATE_ZOOM, COUNTY_ZOOM = 2, 6.5

# The class of a road, by its MAF/TIGER feature class (S1100 a primary road: limited access) and its route type: an
# Interstate (I), a US route (U), a state route (S), a county road (C), a road with a common name (M) or another (O).
# A limited-access road is a `motorway`; then a US route (and an Interstate business route) is `primary`, a state
# route `secondary`, and the others `minor`. `min_zoom` as Natural Earth's: the style shows a road from it. TIGER has
# many more US and state routes than Natural Earth has major and secondary highways, so they come in a zoom apart, as
# do the minor roads: at zoom 7, where a style takes the roads of the United States from these tiles, there are the
# motorways and the US routes, about as many roads as Natural Earth has there.
RANKS = {'I': 0, 'U': 1, 'S': 2, 'C': 3, 'O': 4, 'M': 5}
MIN_ZOOM = {'motorway': 5, 'primary': 7, 'secondary': 8, 'minor': 9}


# The water: the counties of TIGER/Line (which reach out into the sea, to the limit of the states) and their water
# areas (AREAWATER), with the sea beyond the counties, in the region of the base map (basemap.region) and PAD degrees
# more, so that it is drawn over the edge of the water of the base map.
TIGER_COUNTIES = 'tl_2026_us_county.zip'
# (Of 2026, but for three counties, of 2025, whose files of 2026 the server of the Census refuses to send.)
AREAWATER = 'tl_*_{}_areawater.zip'
PAD = 0.05
# The states of the base map and their files: the 50 states, Washington, D.C. and Puerto Rico; not the island areas.
NOT_STATES = {'60', '66', '69', '78'}
# A body of water is drawn from the zoom where it covers SEEN square pixels (of a tile of 512 pixels), as a lake of the
# base map; one that is not seen by zoom WATER_ZOOM, which a map shows from the tiles of zoom 10, is left out, as is an
# island that small. A body within a state is simplified by TOLERANCE degrees (about 3 m), a tenth of a pixel at zoom
# 12, which makes the input of tippecanoe smaller; the pieces that meet are simplified by tippecanoe, alike.
SEEN, WATER_ZOOM = basemap.SEEN, 11
TOLERANCE = 0.00003
# A body of water in the counties is `ocean` when it touches the sea, `salt` when it is in a salt lake of the base map,
# else `lake`. Near a border on land the counties and the countries of Natural Earth do not meet exactly: between them
# is no water, within BORDER degrees (about 5 km) of the border.
BORDER = 0.05


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--source', required=True, help='The folder of the files of the Census')
    p.add_argument('--basemap', required=True, help='The folder of the files of Natural Earth (fetch.py basemap)')
    p.add_argument('--out', required=True, help='The folder of the archive')
    return p.parse_args(argv)


def read(path: Path, columns=()):
    """The geometries (shapely, in NAD83, which is WGS 84 within about a metre) and the properties of a shapefile."""
    meta, _, geometry, fields = pyogrio.raw.read(f'zip://{path}', columns=list(columns))
    rows = [dict(zip(meta['fields'], values)) for values in zip(*fields)] if len(meta['fields']) else [{} for _ in geometry]
    return list(shapely.from_wkb(geometry)), rows


def feature(geometry, properties: dict, minzoom: int = MINZOOM) -> dict:
    return {'type': 'Feature', 'geometry': shapely.geometry.mapping(geometry) if not isinstance(geometry, dict) else geometry,
            'tippecanoe': {'minzoom': minzoom}, 'properties': {k: v for k, v in properties.items() if v is not None}}


def edges(geometries, keys):
    """The edges of polygons (pairs of points), each with the keys of the polygons that have it."""
    owners = {}
    for g, key in zip(geometries, keys):
        for polygon in getattr(g, 'geoms', [g]):
            for ring in (polygon.exterior, *polygon.interiors):
                c = ring.coords
                for a, b in zip(c, c[1:]):
                    if a != b:
                        owners.setdefault((min(a, b), max(a, b)), []).append(key)
    return owners


def boundary(counties, rows):
    """
    The borders of states and of counties, from the counties of the Census: an edge of two counties of two states is a
    border of states, of one state a border of counties, and an edge of one county is the coast or a border of the
    country, which the base map has. The counties of the Census share their edges exactly.
    """
    owners = edges(counties, [r['STATEFP'] for r in rows])
    states, within = [], []
    for edge, o in owners.items():
        if len(o) == 2:
            (states if o[0] != o[1] else within).append(edge)
    for group, level, mz in ((states, 4, STATE_ZOOM), (within, 6, COUNTY_ZOOM)):
        merged = shapely.line_merge(shapely.MultiLineString(group)) if group else shapely.MultiLineString()
        for line in getattr(merged, 'geoms', [merged]):
            yield feature(line, {'admin_level': level, 'min_zoom': mz, 'country': 'USA'})


def route(name: str, kind: str, state: str):
    """The network of a road, by the names of the road shields of OSM Americana, and its number: `I- 76` is
    (`US:I`, `76`), `US Hwy 1` (`US:US`, `1`), `State Rte 309` of Pennsylvania (`US:PA`, `309`). A business route,
    a bypass or another variant of a route has its number and no network."""
    if not name:
        return None, None
    m = re.fullmatch(r'I-\s*(\d+[A-Z]?)(\s+.*)?', name)
    if m:
        return ('US:I' if not m.group(2) else None), m.group(1)
    m = re.fullmatch(r'US (?:Hwy|Rte|Highway|Route) (\d+[A-Z]?)(\s+.*)?', name)
    if m:
        return ('US:US' if not m.group(2) else None), m.group(1)
    m = re.fullmatch(r'(?:State|St) (?:Rte|Hwy|Highway|Route|Rd|Road) (\d+[A-Z]?)(\s+.*)?', name)
    if m and kind == 'S':
        return (f'US:{state}' if not m.group(2) else None), m.group(1)
    return None, None


def transportation(files, states: dict):
    """
    The primary and secondary roads of TIGER, by state. A road of two routes is in TIGER once for each (I-76 and
    US 1): it is kept once, with the first route (an Interstate, then a US route, then a state route). The parts of a
    road of one route are joined into lines.
    """
    for path in files:
        state = states.get(re.search(r'_(\d\d)_', path.name).group(1))
        yield from roads(*read(path, ['FULLNAME', 'RTTYP', 'MTFCC']), state)


def roads(geometries, rows, state: str):
    """The roads of one state (`state`: its postal code), as features."""
    best = {}
    for g, r in zip(geometries, rows):
        key = g.wkb
        rank = RANKS.get(r['RTTYP'], 6) - (10 if r['MTFCC'] == 'S1100' else 0)
        if key not in best or rank < best[key][0]:
            best[key] = (rank, g, r)
    groups = {}
    for _, g, r in best.values():
        kind = r['RTTYP'] or 'M'
        cls = 'motorway' if r['MTFCC'] == 'S1100' else 'primary' if kind in ('U', 'I') else 'secondary' if kind == 'S' else 'minor'
        network, ref = route((r['FULLNAME'] or '').strip(), kind, state)
        groups.setdefault((cls, network, ref), []).append(g)
    for (cls, network, ref), parts in groups.items():
        merged = shapely.line_merge(shapely.union_all(parts)) if len(parts) > 1 else parts[0]
        for line in getattr(merged, 'geoms', [merged]):
            yield feature(line, {'class': cls, 'network': network, 'ref': ref, 'ref_length': len(ref) if ref else None,
                                 'min_zoom': MIN_ZOOM[cls], 'country': 'USA'}, max(MINZOOM, MIN_ZOOM[cls]))


def mercator_area(geometries):
    """The areas of polygons in square metres of Web Mercator, by their latitude (close enough to find what a map
    shows)."""
    lat = numpy.radians(shapely.get_y(shapely.centroid(geometries)))
    return shapely.area(geometries) * (basemap.EARTH / 360) ** 2 / numpy.cos(lat)


def first_zoom(areas):
    """The zoom from which a polygon covers SEEN square pixels, by its area in square metres of Web Mercator."""
    return numpy.ceil(numpy.log2(numpy.sqrt(numpy.maximum(areas, 1e-9) / SEEN) ** -1 * basemap.EARTH / 512)).astype(int)


def union(geometries):
    """The union of polygons: as a coverage when they are one (fast), else as any polygons."""
    array = numpy.array(geometries, dtype=object)
    try:
        return shapely.coverage_union_all(array)
    except shapely.errors.GEOSException:
        return shapely.union_all(array)


def state_water(job):
    """The water of one state: the water areas of each county joined; then those that reach the border of their county
    (that are not within it) joined across the state. Of these, those that reach the edge of the state are joined
    with those of the next state (and the sea) later; the others are kept if a map would show them."""
    counties = job
    alone, meet = [], []
    for county, path in counties:
        geometry = read(path)[0] if path else []
        if not geometry:
            continue
        pieces = shapely.get_parts(union(geometry))
        shapely.prepare(county)
        within = shapely.contains_properly(county, pieces)
        alone.extend(pieces[within])
        meet.extend(pieces[~within])
    state = shapely.coverage_union_all(numpy.array([c for c, _ in counties], dtype=object))
    shapely.prepare(state)
    met = shapely.get_parts(shapely.union_all(numpy.array(meet, dtype=object))) if meet else numpy.array([], dtype=object)
    water = numpy.concatenate([numpy.array(alone, dtype=object), met])
    inner = shapely.contains_properly(state, water)
    kept = water[inner]
    return list(kept[first_zoom(mercator_area(kept)) <= WATER_ZOOM]), list(water[~inner])


def water(src: Path, ne):
    """
    The sea, lakes and rivers of the United States and of the region around it (basemap.region, and PAD degrees more):
    the water areas of the counties of TIGER, and beyond the counties the region less the land of the other
    countries of Natural Earth. Each body of water with the zoom from which a map shows it.
    """
    region = basemap.region(ne, PAD)
    shape = shapely.geometry.shape
    sea = [shape(f['geometry']) for f in ne('ne_10m_ocean')]
    lakes = [(shape(f['geometry']), basemap.get(f['properties'], 'featurecla'))
             for name in ('ne_10m_lakes', 'ne_10m_lakes_europe', 'ne_10m_lakes_north_america') for f in ne(name)]
    shapely.prepare(region)
    lakes = [(g, cla) for g, cla in lakes if shapely.intersects(region, g)]
    ne_water = shapely.intersection(shapely.union_all(sea + [g for g, _ in lakes]), region)
    ne_land = shapely.difference(region, ne_water)
    us = shapely.union_all([shape(f['geometry']) for f in ne('ne_10m_admin_0_countries') if basemap.get(f['properties'], 'adm0_a3') in basemap.DETAILED])
    others = shapely.difference(ne_land, us)
    borders = [shape(f['geometry']) for f in ne('ne_10m_admin_0_boundary_lines_land')
               if {basemap.get(f['properties'], 'adm0_a3_l'), basemap.get(f['properties'], 'adm0_a3_r')} & basemap.DETAILED]
    near_border = shapely.intersection(shapely.buffer(shapely.union_all(borders), BORDER), ne_land) if borders else shapely.Polygon()

    geometry, rows = read(src / TIGER_COUNTIES, ['STATEFP', 'GEOID'])
    counties = collections.defaultdict(list)
    for g, r in zip(geometry, rows):
        if r['STATEFP'] not in NOT_STATES:
            path = max(src.glob(AREAWATER.format(r['GEOID'])), default=None)
            counties[r['STATEFP']].append((g, path))
    inner, edge = [], []
    # (The largest states first, so that the work is spread over the processes.)
    states = sorted(counties, key=lambda s: -len(counties[s]))
    with ProcessPoolExecutor() as pool:
        for i, e in pool.map(state_water, [counties[s] for s in states]):
            inner += i
            edge += e
    log(f'water: {len(inner):,} bodies within a state, {len(edge):,} at the edge of one')
    land = shapely.coverage_union_all(numpy.array([g for c in counties.values() for g, _ in c], dtype=object))
    beyond = shapely.get_parts(shapely.difference(shapely.difference(shapely.difference(region, land), others), near_border))
    log('water: the sea beyond the counties')
    # (The pieces at the edge of a state are not joined into one polygon, which takes long for the sea and its bays:
    # each is a feature, and the pieces that meet are a group, which is drawn from the zoom where the group is seen.
    # Their shared edges are the same, so they are drawn without a seam, and simplified alike (--detect-shared-borders).)
    edge = numpy.array(edge + list(beyond), dtype=object)
    group = groups(edge)
    areas = mercator_area(edge)
    total = numpy.bincount(group, weights=areas)
    sea = numpy.zeros(len(total), dtype=bool)
    sea[group[len(edge) - len(beyond):]] = True
    salt = shapely.union_all([g for g, cla in lakes if cla == 'Alkaline Lake'])
    shapely.prepare(salt)
    inner = shapely.simplify(numpy.array(inner, dtype=object), TOLERANCE)
    bodies = [(g, z, False) for g, z in zip(inner, first_zoom(mercator_area(inner)))]
    bodies += [(g, z, sea[k]) for g, z, k in zip(edge, first_zoom(total[group]), group)]
    for g, z, at_sea in bodies:
        if z > WATER_ZOOM or g.is_empty:
            continue
        cls = 'ocean' if at_sea else 'salt' if shapely.intersects(salt, g) else 'lake'
        # (Islands too small to see are taken out of the water.)
        yield feature(fill(g), {'class': cls, 'country': 'USA'}, int(max(MINZOOM, z)))


def groups(polygons):
    """The group of each polygon: those that meet (touch or overlap) are in one group, numbered from 0."""
    parent = numpy.arange(len(polygons))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    a, b = shapely.STRtree(polygons).query(polygons, predicate='intersects')
    for i, j in zip(a, b):
        ri, rj = root(i), root(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    roots = numpy.array([root(i) for i in range(len(polygons))])
    return numpy.unique(roots, return_inverse=True)[1]


def log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def fill(polygon):
    """A polygon without the holes that a map would not show."""
    if not len(polygon.interiors):
        return polygon
    rings = numpy.array([shapely.Polygon(h) for h in polygon.interiors], dtype=object)
    seen = first_zoom(mercator_area(rings)) <= WATER_ZOOM
    return polygon if seen.all() else shapely.Polygon(polygon.exterior, [h for h, k in zip(polygon.interiors, seen) if k])


def landcover(path: Path):
    for g in read(path)[0]:
        yield feature(g, {'class': 'urban', 'country': 'USA'})


def build(args) -> Path:
    if not shutil.which('tippecanoe') or not shutil.which('tile-join'):
        sys.exit('tippecanoe is not on the PATH: install it (apt-get install tippecanoe on Ubuntu 24.04).')
    src, out = Path(args.source), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    counties, rows = read(src / COUNTIES, ['STATEFP', 'STUSPS'])
    states = {r['STATEFP']: r['STUSPS'] for r in rows}
    layers = {'water': list(water(src, basemap.reader(Path(args.basemap))))}
    log(f'water: {len(layers["water"]):,} features')
    layers['landcover'] = list(landcover(src / URBAN))
    layers['boundary'] = list(boundary(counties, rows))
    layers['transportation'] = list(transportation(sorted(src.glob(ROADS.format('*'))), states))
    counts = {layer: len(features) for layer, features in layers.items()}
    archive = out / f'{NAME}.pmtiles'
    with tempfile.TemporaryDirectory() as tmp:
        tile(layers, archive, Path(tmp), maxzoom=MAXZOOM, minzoom=MINZOOM, simplify=True, name='The United States in detail',
             description='Borders, urban areas and roads of the United States, from the Census Bureau. Public domain.')
    sources = json.loads((ROOT / 'sources.json').read_text())
    (out / f'{NAME}.build.json').write_text(json.dumps({
        'source': {k: v for k, v in sources['usdetail'].items() if k != 'files'}, 'files': sorted(Path(f).name for f in sources['usdetail']['files']),
        'features': counts, 'minzoom': MINZOOM, 'maxzoom': MAXZOOM, 'tippecanoe': tippecanoe_version(),
        'pyogrio': pyogrio.__version__, 'shapely': shapely.__version__, 'python': sys.version.split()[0],
    }, indent=2) + '\n')
    print(f'{archive}: {sum(counts.values()):,} features, {archive.stat().st_size:,} bytes', file=sys.stderr)
    return archive


if __name__ == '__main__':
    build(parse_args())
