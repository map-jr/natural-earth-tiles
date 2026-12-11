"""Make raster tiles of a raster of the whole world: Web Mercator, a full pyramid from zoom 0 to --maxzoom.

    python scripts/build.py --source work/src/NE2_HR_LC_SR_W_DR.tif --out work/out
    python scripts/build.py --source work/src/blackmarble/*.tif --out work/out --name black-marble --maxzoom 7 --no-png

Writes, under --out:

    ofm/<name>/{z}/{x}/{y}.webp   lossy WebP, in the layout of the natural_earth asset of OpenFreeMap
    ofm/<name>/{z}/{x}/{y}.png    the WebP tiles decoded, as PNG (not with --no-png)
    <name>.pmtiles                the WebP tiles as one PMTiles archive
    <name>.build.json             the settings and the versions of the tools

The source is one GeoTIFF in EPSG:4326 from -180 to 180, or several that tile the world between them (the eight pieces
of NASA's Black Marble): the build joins them in a GDAL VRT and reads them as one image. The source is read in windows
while it is warped, not as a whole, so a source of 86,400 x 43,200 pixels needs no more memory than a small one.

How the edge of the world is kept whole: the source is an image in longitude and latitude from -180 to 180. A warp to
Web Mercator that reads it as it is has nothing to read past +-180: the resampling kernel at the edge sees only one
side, and a tool can leave the last column empty (the tiles of OpenFreeMap have such a column at 180 degrees). So the
source is first padded with --pad columns from its other side (the image wraps around the world), and the warp reads
real pixels on both sides of the antimeridian. A band of 255 is warped with the image: the build stops when any pixel
of the result has less than full coverage. scripts/check.py then checks the tiles themselves.

The PNG tiles have the pixels of the WebP tiles, as in the asset of OpenFreeMap (whose PNG tiles are its lossy WebP
tiles decoded): a map has the same tiles in either format, and the PNG tiles are about the size of those of
OpenFreeMap, about half the size of lossless PNG tiles of the warp. --lossless-png makes the PNG tiles of the warp
itself, without the WebP step. WebP quality 70 gives tiles of about the size of
those of OpenFreeMap.

The highest zoom is warped from the source (cubic). Each lower zoom is the average of 2 x 2 pixels of the zoom above,
over the whole world, so a tile at a lower zoom is the same as the four tiles under it, without seams. A lower zoom is
written one row of tiles at a time, as soon as the rows of the highest zoom above that row are warped.

The poles: Web Mercator ends at 85.05 degrees, and a globe (MapLibre GL JS, Map Jr. GL) draws the cap past it by
stretching each pixel of the outermost row of tiles to the pole. A row that varies, as the shaded floor of the Arctic
Ocean in Blue Marble does, becomes the spokes of a wheel. --pole-feather 84 blends the rows past 84 degrees, north and
south, into the average color of the outermost row (smoothstep), so the cap has one color.
"""

import argparse
import io
import json
import math
import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
import oxipng
import PIL
import rasterio
from PIL import Image
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject

# Half the width of the world in Web Mercator (EPSG:3857), in meters.
EXTENT = 20037508.342789244
MAX_LAT = math.degrees(math.atan(math.sinh(math.pi)))


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--source', required=True, nargs='+',
                   help='GeoTIFF in EPSG:4326 that covers the whole world, or several that tile it between them')
    p.add_argument('--out', required=True, help='output folder')
    p.add_argument('--name', default='ne2sr', help='name of the tile set (default: ne2sr)')
    p.add_argument('--title', default='Natural Earth II with Shaded Relief')
    p.add_argument('--description', help='the description of the PMTiles archive (default: one for Natural Earth)')
    p.add_argument('--attribution', help='the credit that a map shows, as HTML, in the metadata of the PMTiles archive '
                   '(default: none, as Natural Earth is in the public domain)')
    p.add_argument('--maxzoom', type=int, default=6)
    p.add_argument('--tile-size', type=int, default=512)
    p.add_argument('--pad', type=int, default=16, help='columns of the source wrapped around each side')
    p.add_argument('--webp-quality', type=int, default=70)
    p.add_argument('--lossless-png', action='store_true', help='PNG tiles of the warp itself, not of the WebP tiles')
    p.add_argument('--no-png', action='store_true', help='WebP tiles only, for a tile set that is published as PMTiles only')
    p.add_argument('--pole-feather', type=float, metavar='DEGREES',
                   help='blend the rows nearer a pole than this latitude into one color, the average of the outermost row')
    p.add_argument('--workers', type=int, default=os.cpu_count())
    return p.parse_args(argv)


def source_vrt(paths: list[str], pad: int, folder: Path) -> Path:
    """A GDAL VRT of the source, the pieces joined, with `pad` columns of the other side of the world on each side and a
    fourth band of 255 wherever there is a pixel of the source. Stops when the pieces are not RGB in EPSG:4326, differ in
    their pixel size, or do not cover -180 to 180 without a gap or an overlap."""
    pieces = []
    for path in paths:
        with rasterio.open(path) as src:
            if src.count < 3:
                sys.exit(f'{path}: {src.count} bands; an RGB image is needed')
            if src.crs is None or src.crs.to_epsg() != 4326:
                sys.exit(f'{path}: the CRS is {src.crs}; EPSG:4326 is needed')
            pieces.append((str(Path(path).resolve()), src.width, src.height, src.bounds))

    left = min(b.left for _, _, _, b in pieces)
    right = max(b.right for _, _, _, b in pieces)
    top = max(b.top for _, _, _, b in pieces)
    bottom = min(b.bottom for _, _, _, b in pieces)
    # The pixel size of the first piece. The GeoTIFFs of Natural Earth round it (0.01666666666667), and the edges of
    # those of NASA can be a millionth of a degree off: the edges must be within half a pixel of a whole world, and the
    # build uses the exact pixel size of a whole world.
    _, width0, height0, b0 = pieces[0]
    res_x0, res_y0 = (b0.right - b0.left) / width0, (b0.top - b0.bottom) / height0
    if abs(left + 180) > res_x0 / 2 or abs(right - 180) > res_x0 / 2:
        sys.exit(f'{", ".join(paths)}: spans {left} to {right}; -180 to 180 is needed')
    width = round(360 / res_x0)
    height = round((top - bottom) / res_y0)
    res_x, res_y = 360 / width, (top - bottom) / height

    # Where each piece goes, in pixels of the whole: its edges must fall on the grid of the first piece.
    placed = []
    for path, w, h, b in pieces:
        col, row = (b.left + 180) / res_x, (top - b.top) / res_y
        if abs(col - round(col)) > 0.5 or abs(row - round(row)) > 0.5 or abs((b.right - b.left) / w - res_x0) > res_x0 * 1e-6:
            sys.exit(f'{path}: its pixels are not on the grid of {pieces[0][0]}')
        placed.append((path, round(col), round(row), w, h))
    if len(placed) > 1:
        # (Not with a mask of the world, which would be 3.7 GB for 86,400 x 43,200 pixels: the pieces are compared two
        # by two, and their areas add up to the world.)
        area = sum(w * h for _, _, _, w, h in placed)
        for i, (p1, c1, r1, w1, h1) in enumerate(placed):
            if c1 < 0 or r1 < 0 or c1 + w1 > width or r1 + h1 > height:
                sys.exit(f'{p1}: outside of the world')
            for p2, c2, r2, w2, h2 in placed[i + 1 :]:
                if c1 < c2 + w2 and c2 < c1 + w1 and r1 < r2 + h2 and r2 < r1 + h1:
                    sys.exit(f'{p1} and {p2} overlap')
        if area != width * height:
            sys.exit(f'{", ".join(paths)}: the pieces cover {area} pixels of the {width * height} of the world')

    # Each rectangle of a piece, and where it goes in the VRT: the piece itself, then the columns of the other side of
    # the world that pad it (the last `pad` columns at the left, the first `pad` at the right).
    rects = []
    for path, col, row, w, h in placed:
        rects.append((path, 0, 0, w, h, pad + col, row))
        lo = max(col, width - pad)
        if lo < col + w:
            rects.append((path, lo - col, 0, col + w - lo, h, lo - (width - pad), row))
        hi = min(col + w, pad)
        if col < hi:
            rects.append((path, 0, 0, hi - col, h, pad + width + col, row))

    def sources(band: int, alpha: bool) -> str:
        kind = 'ComplexSource' if alpha else 'SimpleSource'
        scale = '<ScaleOffset>255</ScaleOffset><ScaleRatio>0</ScaleRatio>' if alpha else ''
        return ''.join(
            f'<{kind}><SourceFilename relativeToVRT="0">{escape(path)}</SourceFilename><SourceBand>{band}</SourceBand>'
            f'<SrcRect xOff="{sx}" yOff="{sy}" xSize="{sw}" ySize="{sh}"/><DstRect xOff="{dx}" yOff="{dy}" xSize="{sw}" ySize="{sh}"/>'
            f'{scale}</{kind}>'
            for path, sx, sy, sw, sh, dx, dy in rects
        )

    bands = ''.join(
        f'<VRTRasterBand dataType="Byte" band="{band}"><ColorInterp>{interp}</ColorInterp>'
        f'{sources(1 if band == 4 else band, band == 4)}</VRTRasterBand>'
        for band, interp in ((1, 'Red'), (2, 'Green'), (3, 'Blue'), (4, 'Alpha'))
    )
    vrt = folder / 'source.vrt'
    vrt.write_text(
        f'<VRTDataset rasterXSize="{width + 2 * pad}" rasterYSize="{height}"><SRS>EPSG:4326</SRS>'
        f'<GeoTransform>{-180 - pad * res_x!r}, {res_x!r}, 0, {top!r}, 0, {-res_y!r}</GeoTransform>{bands}</VRTDataset>\n'
    )
    return vrt


def pole_colors(src, size: int, res: float, workers: int) -> tuple[np.ndarray, np.ndarray]:
    """The average color of the top row and of the bottom row of the highest zoom, as warped."""
    colors = []
    for row in (0, size - 1):
        dst = np.zeros((3, 1, size), dtype=np.uint8)
        reproject(source=rasterio.band(src, [1, 2, 3]), destination=dst,
                  dst_transform=from_origin(-EXTENT, EXTENT - row * res, res, res), dst_crs='EPSG:3857',
                  resampling=Resampling.cubic, num_threads=workers)
        colors.append(dst[:, 0].mean(axis=1))
    return colors[0], colors[1]


def row_latitude(row: float, size: int) -> float:
    """The latitude of the center of a row of pixels of a world `size` pixels high."""
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (row + 0.5) / size))))


def feather(image: np.ndarray, row0: int, size: int, start: float, north: np.ndarray, south: np.ndarray) -> np.ndarray:
    """Blend the rows of `image` (rows row0 on of the highest zoom) nearer a pole than `start` degrees into the color of
    that pole, so that the outermost row is that color alone: a globe draws the cap past 85.05 degrees by stretching
    each pixel of that row to the pole, which turns a varied row into the spokes of a wheel."""
    edge = row_latitude(0, size)
    lat = np.array([row_latitude(row0 + i, size) for i in range(image.shape[0])])
    t = np.clip((np.abs(lat) - start) / (edge - start), 0, 1)
    if not t.any():
        return image
    t = t * t * (3 - 2 * t)
    color = np.where((lat > 0)[:, None], north, south)[:, None, :]
    out = image * (1 - t[:, None, None]) + color * t[:, None, None]
    return np.rint(out).astype(np.uint8)


def halve(a: np.ndarray) -> np.ndarray:
    """(h, w, 3) -> (h/2, w/2, 3): the rounded average of each 2 x 2 pixels."""
    s = a.astype(np.uint16)
    s = s[0::2, 0::2] + s[1::2, 0::2] + s[0::2, 1::2] + s[1::2, 1::2]
    return ((s + 2) >> 2).astype(np.uint8)


def write_tile(folder: str, z: int, x: int, y: int, rgb: np.ndarray, webp_quality: int, lossless_png: bool, png: bool) -> None:
    d = Path(folder) / str(z) / str(x)
    d.mkdir(parents=True, exist_ok=True)
    webp = io.BytesIO()
    Image.fromarray(rgb, 'RGB').save(webp, 'WEBP', quality=webp_quality, method=6)
    (d / f'{y}.webp').write_bytes(webp.getvalue())
    if not png:
        return
    if lossless_png:
        image = Image.fromarray(rgb, 'RGB')
    else:
        with Image.open(webp) as decoded:
            image = decoded.convert('RGB')
    # oxipng compresses the PNG again without changing a pixel: about 13% smaller than zlib at level 9 of Pillow.
    data = io.BytesIO()
    image.save(data, 'PNG', compress_level=1)
    (d / f'{y}.png').write_bytes(oxipng.optimize_from_memory(data.getvalue(), level=4))


def write_tiles(pool, folder, z, row0, image, args):
    """Write each tile of `image`, a band of rows of zoom z whose first tile row is row0."""
    ts = args.tile_size
    futures = []
    for ty in range(image.shape[0] // ts):
        for tx in range(image.shape[1] // ts):
            tile = image[ty * ts : (ty + 1) * ts, tx * ts : (tx + 1) * ts]
            futures.append(pool.submit(write_tile, folder, z, tx, row0 + ty, np.ascontiguousarray(tile), args.webp_quality,
                                       args.lossless_png, not args.no_png))
    for f in futures:
        f.result()


def build(args) -> None:
    out = Path(args.out)
    folder = out / 'ofm' / args.name
    ts = args.tile_size
    if (1 << args.maxzoom) > ts:
        sys.exit(f'--maxzoom {args.maxzoom} is too high for tiles of {ts} pixels')
    size = ts << args.maxzoom
    res = 2 * EXTENT / size

    # The rows of each zoom below the highest, filled as the highest is warped: one row of tiles at a time.
    strips = {z: np.empty((ts, ts << z, 3), dtype=np.uint8) for z in range(args.maxzoom)}
    filled = dict.fromkeys(strips, 0)

    # Bands of rows, each a whole number of tile rows of every zoom down to the one that has a single row.
    band_rows = ts
    with tempfile.TemporaryDirectory() as tmp, rasterio.Env(GDAL_CACHEMAX=1024), \
            ProcessPoolExecutor(max_workers=args.workers) as pool:
        print(f'Reading {", ".join(args.source)}', file=sys.stderr)
        with rasterio.open(source_vrt(args.source, args.pad, Path(tmp))) as src:
            if args.pole_feather is not None:
                north, south = pole_colors(src, size, res, args.workers)
                print(f'  poles from {args.pole_feather} degrees: north {north.round().astype(int).tolist()}, '
                      f'south {south.round().astype(int).tolist()}', file=sys.stderr)
            for row0 in range(0, size, band_rows):
                dst = np.zeros((4, band_rows, size), dtype=np.uint8)
                reproject(
                    source=rasterio.band(src, [1, 2, 3, 4]),
                    destination=dst,
                    dst_transform=from_origin(-EXTENT, EXTENT - row0 * res, res, res),
                    dst_crs='EPSG:3857',
                    resampling=Resampling.cubic,
                    num_threads=args.workers,
                )
                uncovered = int(np.count_nonzero(dst[3] != 255))
                if uncovered:
                    sys.exit(f'Rows {row0} to {row0 + band_rows} of zoom {args.maxzoom}: {uncovered} pixels are not covered by the source')

                image = np.ascontiguousarray(np.moveaxis(dst[:3], 0, -1))
                if args.pole_feather is not None:
                    image = feather(image, row0, size, args.pole_feather, north, south)
                write_tiles(pool, folder, args.maxzoom, row0 // ts, image, args)

                z, r = args.maxzoom, row0
                while z > 0:
                    image = halve(image)
                    z, r = z - 1, r // 2
                    strips[z][filled[z] : filled[z] + image.shape[0]] = image
                    filled[z] += image.shape[0]
                    if filled[z] == ts:
                        write_tiles(pool, folder, z, r // ts, strips[z], args)
                        filled[z] = 0
                print(f'  zoom {args.maxzoom}: tile row {row0 // ts + 1} of {size // ts}', file=sys.stderr)

    write_pmtiles(args, folder, out / f'{args.name}.pmtiles')

    (out / f'{args.name}.build.json').write_text(
        json.dumps(
            {
                'name': args.name,
                'source': Path(args.source[0]).name if len(args.source) == 1 else sorted(Path(p).name for p in args.source),
                'minzoom': 0,
                'maxzoom': args.maxzoom,
                'tile_size': ts,
                'pad': args.pad,
                'resampling': 'cubic warp to the highest zoom, 2x2 average for each lower zoom',
                'webp_quality': args.webp_quality,
                'png': 'none' if args.no_png else 'lossless' if args.lossless_png else 'the WebP tiles decoded',
                **({'attribution': args.attribution} if args.attribution else {}),
                **({'pole_feather': f'the rows past {args.pole_feather} degrees blend into the average of the outermost row'}
                   if args.pole_feather is not None else {}),
                'tools': {
                    'rasterio': rasterio.__version__,
                    'gdal': rasterio.__gdal_version__,
                    'pillow': PIL.__version__,
                    'numpy': np.__version__,
                    'oxipng': 'level 4',
                },
            },
            indent=2,
        )
        + '\n'
    )


def write_pmtiles(args, folder: Path, path: Path) -> None:
    from pmtiles.tile import Compression, TileType, zxy_to_tileid
    from pmtiles.writer import Writer

    print(f'Writing {path}', file=sys.stderr)
    tiles = sorted(
        (zxy_to_tileid(z, x, y), z, x, y) for z in range(args.maxzoom + 1) for x in range(1 << z) for y in range(1 << z)
    )
    with open(path, 'wb') as f:
        writer = Writer(f)
        for tile_id, z, x, y in tiles:
            writer.write_tile(tile_id, (folder / str(z) / str(x) / f'{y}.webp').read_bytes())
        writer.finalize(
            {
                'tile_type': TileType.WEBP,
                'tile_compression': Compression.NONE,
                'min_lon_e7': -1800000000,
                'min_lat_e7': int(-MAX_LAT * 1e7),
                'max_lon_e7': 1800000000,
                'max_lat_e7': int(MAX_LAT * 1e7),
                'center_zoom': 0,
                'center_lon_e7': 0,
                'center_lat_e7': 0,
            },
            {
                'name': args.title,
                # (No attribution by default: Natural Earth is in the public domain, and a map that shows its tiles needs
                # no credit.)
                'description': args.description or f'{args.title}, 1:10m, from Natural Earth. Tiles of {args.tile_size} pixels.',
                **({'attribution': args.attribution} if args.attribution else {}),
                'type': 'baselayer',
                'format': 'webp',
                'tileSize': args.tile_size,
            },
        )


if __name__ == '__main__':
    build(parse_args())
