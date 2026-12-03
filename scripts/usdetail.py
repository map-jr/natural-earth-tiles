"""Make vector tiles of the United States in more detail than Natural Earth, from the public data of the Census Bureau:
the borders of states and counties (the cartographic boundary files at 1:500,000), the urban areas, and
the primary and secondary roads of TIGER/Line, with the numbers of their routes. Zooms 7 to 10; a map draws zoom 10
larger above it. All of it is in the public domain.

    python scripts/usdetail.py --source "$(python scripts/fetch.py usdetail work/src/usdetail)" --out work/out

Writes, under --out:

    us-detail.pmtiles      the tiles as one PMTiles archive (Mapbox Vector Tiles, gzip)
    us-detail.build.json   the settings, the number of features of each layer, and the versions of the tools

The layers have the names and the properties of the layers of ne-basemap.pmtiles, so that a style draws them with the
layers it has for the base map, and takes the United States from these tiles from zoom 7 (`country` of the base map).
See the README ("The United States in detail").

The coast stays that of the base map, Natural Earth's: the land of the cartographic boundary files is cut at the open
coast but not around bays, lagoons and estuaries (Lake Pontchartrain, the bays of Texas and Florida are land in
them), so it cannot stand for the coast.

Needs tippecanoe 2.17 or later, and pyogrio and shapely (requirements.txt).
"""

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pyogrio
import pyogrio.raw
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parent))
from basemap import tile  # noqa: E402
from regions import tippecanoe_version  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MINZOOM, MAXZOOM = 7, 10
NAME = 'us-detail'

COUNTIES = 'cb_2024_us_county_500k.zip'
URBAN = 'cb_2020_us_ua20_corrected_500k.zip'
ROADS = 'tl_2024_{}_prisecroads.zip'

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


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--source', required=True, help='The folder of the files of the Census')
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
    layers = {'landcover': list(landcover(src / URBAN))}
    layers['boundary'] = list(boundary(counties, rows))
    layers['transportation'] = list(transportation(sorted(src.glob(ROADS.format('*'))), states))
    counts = {layer: len(features) for layer, features in layers.items()}
    archive = out / f'{NAME}.pmtiles'
    with tempfile.TemporaryDirectory() as tmp:
        tile(layers, archive, Path(tmp), maxzoom=MAXZOOM, minzoom=MINZOOM, name='The United States in detail',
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
