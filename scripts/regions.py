"""Make vector tiles of the names of the physical regions of Natural Earth: one point for each region, zooms 0 to 5.

    python scripts/regions.py --source work/src/ne_10m_geography_regions_polys.geojson --out work/out

Writes, under --out:

    ne-regions.pmtiles      the tiles as one PMTiles archive (Mapbox Vector Tiles, gzip), with the layer `regions`
    ne-regions.build.json   the settings and the versions of the tools

The source is the polygons of the regions (`ne_10m_geography_regions_polys`): mountain ranges, deserts, plateaus,
plains, basins and others. A map labels a region at one point, so each region becomes one point, inside its largest
polygon and as far as can be from its edges (`label_point`). tippecanoe makes the label points of polygons from the
polygons as it simplifies them for each zoom, and a long, thin region such as the Rocky Mountains has none at low
zooms, so the points are made here.

Each point has these properties:

    name             the English name, in the case of the other names ("Rocky Mountains", where the source has
                     "ROCKY MOUNTAINS" for the largest regions)
    name:<language>  the names of Natural Earth in 25 languages, by the keys of OpenMapTiles (name:de, name:ja ...)
    class            range, desert, plateau, plain, basin, delta, valley, lowland, tundra, depression, peninsula,
                     wetland, gorge, foothills, isthmus or region
    rank             the scalerank of Natural Earth: 0 is the largest
    min_label        the zoom from which Natural Earth labels the region; a style filters on it

Each point is in every zoom. (A tippecanoe `minzoom` on the features makes tippecanoe 2.49 leave out most of the points
of the layer, so the style filters on `min_label` instead.) Islands, coasts and continents are left out, as the
OpenMapTiles schema names them, and so are capes and subcontinents, whose names are those of countries. A name is kept
once, for the largest of the regions that have it.

Needs tippecanoe 2.17 or later on the PATH (`apt-get install tippecanoe` on Ubuntu 24.04).
"""

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAXZOOM = 5
# The kinds of region that are named, by the FEATURECLA of Natural Earth.
CLASSES = {
    'Range/mtn': 'range', 'Desert': 'desert', 'Plateau': 'plateau', 'Plain': 'plain', 'Basin': 'basin', 'Delta': 'delta',
    'Valley': 'valley', 'Lowland': 'lowland', 'Tundra': 'tundra', 'Depression': 'depression', 'Peninsula': 'peninsula',
    'Wetlands': 'wetland', 'Gorge': 'gorge', 'Foothills': 'foothills', 'Isthmus': 'isthmus', 'Geoarea': 'region',
}
LANGUAGES = ['ar', 'bn', 'de', 'el', 'en', 'es', 'fa', 'fr', 'he', 'hi', 'hu', 'id', 'it', 'ja', 'ko', 'nl', 'pl', 'pt',
             'ru', 'sv', 'tr', 'uk', 'ur', 'vi', 'zh']
# The regions of a scalerank above this are left out: they are too small to name at zoom 5.
MAX_RANK = 7


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--source', required=True, help='ne_10m_geography_regions_polys.geojson')
    p.add_argument('--out', required=True, help='The folder of the archive')
    return p.parse_args(argv)


def cased(name: str) -> str:
    """A name in capitals in the case of the other names: "ROCKY MOUNTAINS" is "Rocky Mountains"."""
    if name != name.upper():
        return name
    s = re.sub(r'(^|[\s-])(\w)', lambda m: m.group(1) + m.group(2).upper(), name.lower())
    s = re.sub(r'\b(Of|The|And|De|Du|La)\b', lambda m: m.group(1).lower(), s)
    return s[:1].upper() + s[1:]


def ring_area(ring) -> float:
    """The area of a ring in square degrees; its sign is its direction."""
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1])) / 2


def polygons(geometry) -> list:
    return [geometry['coordinates']] if geometry['type'] == 'Polygon' else geometry['coordinates']


def size(geometry) -> float:
    return sum(abs(ring_area(p[0])) for p in polygons(geometry))


def label_point(geometry, grid: int = 40) -> list:
    """
    The point where the name of a polygon goes: inside its largest part and as far as can be from the edges of that
    part, found on a grid of the box of the part and then on a finer grid around the best point of the first. The
    distances are in degrees, with the longitude scaled by the cosine of the middle latitude of the part.
    """
    part = max(polygons(geometry), key=lambda p: abs(ring_area(p[0])))
    xs = [p[0] for p in part[0]]
    ys = [p[1] for p in part[0]]
    k = math.cos(math.radians((min(ys) + max(ys)) / 2))

    def inside(x, y):
        c = False
        for ring in part:
            for (ax, ay), (bx, by) in zip(ring, ring[-1:] + ring[:-1]):
                if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                    c = not c
        return c

    def edge(x, y):
        d = math.inf
        for ring in part:
            for (ax, ay), (bx, by) in zip(ring[-1:] + ring[:-1], ring):
                dx, dy, px, py = (bx - ax) * k, by - ay, (x - ax) * k, y - ay
                t = max(0.0, min(1.0, (px * dx + py * dy) / (dx * dx + dy * dy or 1)))
                d = min(d, math.hypot(px - t * dx, py - t * dy))
        return d

    def search(x0, x1, y0, y1, n):
        best = None
        for i in range(n + 1):
            for j in range(n + 1):
                x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * j / n
                if inside(x, y):
                    d = edge(x, y)
                    if best is None or d > best[2]:
                        best = (x, y, d)
        return best

    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    coarse = search(x0, x1, y0, y1, grid)
    if coarse is None:
        return list(part[0][0])
    w, h = (x1 - x0) / grid, (y1 - y0) / grid
    fine = search(coarse[0] - w, coarse[0] + w, coarse[1] - h, coarse[1] + h, 10) or coarse
    return [round(fine[0], 4), round(fine[1], 4)]


def points(source: dict) -> dict:
    """The points of the regions to name, as a GeoJSON FeatureCollection, from the largest region to the smallest."""
    regions = [f for f in source['features'] if f['properties'].get('FEATURECLA') in CLASSES and f['properties']['SCALERANK'] <= MAX_RANK]
    regions.sort(key=lambda f: -size(f['geometry']))
    seen, out = set(), []
    for f in regions:
        p = f['properties']
        if p['NAME'] in seen:
            continue
        seen.add(p['NAME'])
        names = {f'name:{l}': p[f'NAME_{l.upper()}'] for l in LANGUAGES if p.get(f'NAME_{l.upper()}')}
        out.append({
            'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': label_point(f['geometry'])},
            'properties': {'name': cased(p.get('NAME_EN') or p['NAME']), **names, 'class': CLASSES[p['FEATURECLA']],
                           'rank': p['SCALERANK'], 'min_label': p['MIN_LABEL']},
        })
    return {'type': 'FeatureCollection', 'features': out}


def tippecanoe_version() -> str:
    return subprocess.run(['tippecanoe', '--version'], capture_output=True, text=True).stderr.strip() or 'unknown'


def build(args) -> Path:
    if not shutil.which('tippecanoe'):
        sys.exit('tippecanoe is not on the PATH: install it (apt-get install tippecanoe on Ubuntu 24.04).')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    collection = points(json.loads(Path(args.source).read_text()))
    archive = out / 'ne-regions.pmtiles'
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'regions.geojson'
        path.write_text(json.dumps(collection, ensure_ascii=False))
        # (-r1: every point in every zoom, as tippecanoe thins points at low zooms by default. No --attribution: Natural
        # Earth is in the public domain, and a map that shows the names needs no credit.)
        subprocess.run(['tippecanoe', '-o', str(archive), '--force', '--quiet', '-l', 'regions', '-Z0', f'-z{MAXZOOM}', '-r1',
                        '--no-feature-limit', '--no-tile-size-limit',
                        '--name=Natural Earth regions', '--description=The names of the physical regions of Natural Earth, 1:10m, as points.',
                        str(path)], check=True)
    sources = json.loads((ROOT / 'sources.json').read_text())
    (out / 'ne-regions.build.json').write_text(json.dumps({
        'source': sources['regions'], 'regions': len(collection['features']), 'maxzoom': MAXZOOM,
        'max_rank': MAX_RANK, 'tippecanoe': tippecanoe_version(), 'python': sys.version.split()[0],
    }, indent=2) + '\n')
    print(f'{archive}: {len(collection["features"])} regions, {archive.stat().st_size:,} bytes', file=sys.stderr)
    return archive


if __name__ == '__main__':
    build(parse_args())
