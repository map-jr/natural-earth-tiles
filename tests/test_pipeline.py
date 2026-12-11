"""Build tiles of a small synthetic world and check them. Run with: python -m unittest discover tests"""

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import from_origin

ROOT = Path(__file__).resolve().parent.parent


def build_row_latitude(row: int, size: int) -> float:
    """The latitude of the center of a row of pixels of a world `size` pixels high (row_latitude of build.py)."""
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (row + 0.5) / size))))
WIDTH, HEIGHT = 720, 360


def world(path: Path) -> None:
    """An RGB image of the world in EPSG:4326 whose colors wrap around: the same on both sides of 180 degrees."""
    lon = np.radians(np.linspace(-180, 180, WIDTH, endpoint=False) + 180 / WIDTH)
    lat = np.radians(np.linspace(90, -90, HEIGHT, endpoint=False) - 90 / HEIGHT)
    lon, lat = np.meshgrid(lon, lat)
    bands = np.stack(
        [
            128 + 100 * np.sin(lon),
            128 + 100 * np.cos(2 * lat),
            128 + 60 * np.sin(3 * lon) * np.cos(lat),
        ]
    ).round().astype(np.uint8)
    with rasterio.open(
        path, 'w', driver='GTiff', width=WIDTH, height=HEIGHT, count=3, dtype='uint8', crs='EPSG:4326',
        transform=from_origin(-180, 90, 360 / WIDTH, 180 / HEIGHT),
    ) as dst:
        dst.write(bands)


def split(path: Path, folder: Path) -> list[Path]:
    """The image cut into four GeoTIFFs of a quarter of the world each."""
    with rasterio.open(path) as src:
        data = src.read()
    height, width = data.shape[1:]
    pieces = []
    for row in range(2):
        for col in range(2):
            piece = folder / f'piece-{row}{col}.tif'
            with rasterio.open(
                piece, 'w', driver='GTiff', width=width // 2, height=height // 2, count=3, dtype='uint8', crs='EPSG:4326',
                transform=from_origin(-180 + 180 * col, 90 - 90 * row, 360 / width, 180 / height),
            ) as dst:
                dst.write(data[:, row * height // 2 : (row + 1) * height // 2, col * width // 2 : (col + 1) * width // 2])
            pieces.append(piece)
    return pieces


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        world(cls.dir / 'world.tif')
        cls.out = cls.dir / 'out'
        cls.build = run('scripts/build.py', '--source', str(cls.dir / 'world.tif'), '--out', str(cls.out),
                        '--maxzoom', '2', '--tile-size', '256', '--workers', '2')
        # PNG tiles of the warp itself, without the losses of WebP, for the test of the seam.
        cls.lossless = cls.dir / 'lossless'
        cls.build_lossless = run('scripts/build.py', '--source', str(cls.dir / 'world.tif'), '--out', str(cls.lossless),
                                 '--maxzoom', '2', '--tile-size', '256', '--workers', '2', '--lossless-png')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, *extra: str) -> subprocess.CompletedProcess:
        return run('scripts/check.py', '--out', str(self.out), '--tile-size', '256', *extra)

    def test_build_and_check(self):
        self.assertEqual(self.build.returncode, 0, self.build.stderr)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('21 .png tiles', result.stderr)
        self.assertIn('21 .webp tiles', result.stderr)

    def test_the_archive_has_no_attribution(self):
        # (No credit, which a map would show: Natural Earth is in the public domain.)
        from pmtiles.reader import MmapSource, Reader
        with open(self.out / 'ne2sr.pmtiles', 'rb') as f:
            metadata = Reader(MmapSource(f)).metadata()
        self.assertNotIn('attribution', metadata)

    def test_png_is_the_webp_decoded(self):
        for z, x, y in ((0, 0, 0), (2, 3, 1)):
            tile = self.out / 'ofm/ne2sr' / str(z) / str(x)
            png = np.asarray(Image.open(tile / f'{y}.png').convert('RGB'))
            webp = np.asarray(Image.open(tile / f'{y}.webp').convert('RGB'))
            self.assertTrue(np.array_equal(png, webp), f'{z}/{x}/{y}')

    def test_lossless_build(self):
        self.assertEqual(self.build_lossless.returncode, 0, self.build_lossless.stderr)
        result = run('scripts/check.py', '--out', str(self.lossless), '--tile-size', '256', '--lossless-png')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_seam_at_180_degrees(self):
        # The synthetic world has no seam at 180 degrees, so the tiles must have none: the last column of the last tile
        # of a row and the first column of its first tile differ no more than the columns next to them. (The rasters of
        # Natural Earth have seams of their own at 180 degrees, so this is a test of the build, not a check of a release.)
        for z in range(3):
            n = 1 << z
            for y in range(n):
                tile = lambda x: np.asarray(Image.open(self.lossless / 'ofm/ne2sr' / str(z) / str(x) / f'{y}.png')).astype(int)
                last, first = tile(n - 1), tile(0)
                across = np.abs(last[:, -1] - first[:, 0]).mean()
                beside = max(np.abs(last[:, -1] - last[:, -2]).mean(), np.abs(first[:, 1] - first[:, 0]).mean())
                self.assertLess(across, 2 * beside + 1, f'zoom {z}, row {y}')

    def test_pieces_make_the_same_tiles(self):
        # The world cut into four pieces (as NASA's Black Marble is cut into eight): the tiles are those of the whole.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            pieces = split(self.dir / 'world.tif', tmp)
            result = run('scripts/build.py', '--source', *map(str, pieces), '--out', str(tmp / 'out'),
                         '--maxzoom', '2', '--tile-size', '256', '--workers', '2')
            self.assertEqual(result.returncode, 0, result.stderr)
            for z in range(3):
                for x in range(1 << z):
                    for y in range(1 << z):
                        for ext in ('webp', 'png'):
                            tile = Path('ofm/ne2sr') / str(z) / str(x) / f'{y}.{ext}'
                            self.assertEqual((tmp / 'out' / tile).read_bytes(), (self.out / tile).read_bytes(), tile)

    def test_pieces_with_a_gap_or_an_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            pieces = split(self.dir / 'world.tif', tmp)
            for given, message in ((pieces[:3], 'the pieces cover'), ([*pieces, pieces[0]], 'overlap')):
                result = run('scripts/build.py', '--source', *map(str, given), '--out', str(tmp / 'out'),
                             '--maxzoom', '1', '--tile-size', '256', '--workers', '2')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_webp_only_with_a_credit(self):
        # The tile sets of NASA: WebP in a PMTiles archive, with the credit that a map shows.
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            credit = '<a href="https://science.nasa.gov/">NASA</a>'
            result = run('scripts/build.py', '--source', str(self.dir / 'world.tif'), '--out', str(out), '--name', 'night',
                         '--maxzoom', '1', '--tile-size', '256', '--workers', '2', '--no-png', '--attribution', credit,
                         '--description', 'A test.')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list((out / 'ofm/night').rglob('*.png')), [])
            result = run('scripts/check.py', '--out', str(out), '--name', 'night', '--tile-size', '256', '--ext', 'webp')
            self.assertEqual(result.returncode, 0, result.stderr)
            from pmtiles.reader import MmapSource, Reader
            with open(out / 'night.pmtiles', 'rb') as f:
                metadata = Reader(MmapSource(f)).metadata()
            self.assertEqual(metadata['attribution'], credit)
            self.assertEqual(metadata['description'], 'A test.')

    def test_pole_feather(self):
        # The rows past the latitude blend into one color for each pole, so a globe that stretches the outermost row
        # to the pole draws one color there; the rows nearer the equator are those of the build without it.
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = run('scripts/build.py', '--source', str(self.dir / 'world.tif'), '--out', str(out),
                         '--maxzoom', '2', '--tile-size', '256', '--workers', '2', '--lossless-png', '--pole-feather', '60')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('pole_feather', json.loads((out / 'ne2sr.build.json').read_text()))
            for z in range(3):
                n = 1 << z
                row = lambda root, y: np.concatenate([np.asarray(Image.open(root / 'ofm/ne2sr' / str(z) / str(x) / f'{y}.png').convert('RGB'))
                                                      for x in range(n)], axis=1).astype(int)
                top, bottom = row(out, 0)[0], row(out, n - 1)[-1]
                self.assertLessEqual(np.ptp(top, axis=0).max(), 1, f'zoom {z}: the top row varies')
                self.assertLessEqual(np.ptp(bottom, axis=0).max(), 1, f'zoom {z}: the bottom row varies')
                plain = row(self.lossless, 0)[0]
                self.assertGreater(np.ptp(plain, axis=0).max(), 1, f'zoom {z}: the test world has a varied top row')
            # Zoom 2 has 1024 rows: the middle tile rows (y 1 and 2, below 66.5 degrees) are those of the plain build.
            for x in range(4):
                for y in (1, 2):
                    tile = Path('ofm/ne2sr/2') / str(x) / f'{y}.png'
                    a = np.asarray(Image.open(out / tile)).astype(int)
                    b = np.asarray(Image.open(self.lossless / tile)).astype(int)
                    lat = [build_row_latitude(y * 256 + i, 1024) for i in range(256)]
                    keep = np.abs(np.array(lat)) < 60
                    self.assertTrue(np.array_equal(a[keep], b[keep]), tile)

    def test_check_finds_a_clear_column(self):
        # A tile with a transparent last column, as in the tiles of OpenFreeMap: the check must fail.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for z in range(2):
                for x in range(1 << z):
                    for y in range(1 << z):
                        tile = folder / str(z) / str(x)
                        tile.mkdir(parents=True, exist_ok=True)
                        rgba = np.full((256, 256, 4), 200, dtype=np.uint8)
                        rgba[:, :, 3] = 255
                        if x == (1 << z) - 1:
                            rgba[:, -1, 3] = 0
                        Image.fromarray(rgba, 'RGBA').save(tile / f'{y}.png')
            result = run('scripts/check.py', '--folder', str(folder), '--maxzoom', '1', '--tile-size', '256',
                         '--ext', 'png')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('0/0/0.png: 256 pixels are not opaque (rows 0 to 255, column 255)', result.stderr)


if __name__ == '__main__':
    unittest.main()
