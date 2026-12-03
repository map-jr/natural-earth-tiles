"""Download a Natural Earth source named in sources.json, check its SHA-256, and unzip it when it is a zip.

    python scripts/fetch.py ne2sr work/src
    python scripts/fetch.py regions work/src
    python scripts/fetch.py basemap work/src/basemap

Prints the path of the file to build from: the GeoTIFF of the zip (`tif`), or the downloaded file itself. A source
of several files (`files`, each at `url` and its name) is downloaded into the folder, which is printed. Stops when the file on the server differs from the one in sources.json: Natural Earth
has published a new version, and sources.json needs the new hash (and a new release of the tiles).
"""

import hashlib
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def download(url: str, path: Path, size: int, sha256: str) -> None:
    """Download a file unless it is there with its size, and stop when its SHA-256 is not the one given."""
    if not path.is_file() or path.stat().st_size != size:
        print(f'Downloading {url}', file=sys.stderr)
        request = urllib.request.Request(url, headers={'User-Agent': 'natural-earth-tiles'})
        with urllib.request.urlopen(request) as response, open(path, 'wb') as f:
            while chunk := response.read(1 << 20):
                f.write(chunk)

    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    if digest.hexdigest() != sha256:
        sys.exit(
            f'{path.name}: SHA-256 is {digest.hexdigest()}, and sources.json has {sha256}. '
            'Natural Earth has changed the file: check it, then update sources.json.'
        )


def main(name: str, out_dir: str) -> None:
    source = json.loads((ROOT / 'sources.json').read_text())[name]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if 'files' in source:
        for file, f in source['files'].items():
            # (A file is named by its path under `url`, and saved by its name.)
            download(source['url'] + file, out / Path(file).name, f['size'], f['sha256'])
        print(out)
        return

    archive = out / Path(source['url']).name
    download(source['url'], archive, source['size'], source['sha256'])

    if 'tif' not in source:
        print(archive)
        return
    tif = out / source['tif']
    if not tif.is_file():
        with zipfile.ZipFile(archive) as z:
            z.extract(source['tif'], out)
    print(tif)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
