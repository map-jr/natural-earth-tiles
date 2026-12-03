"""Download a source named in sources.json, check its SHA-256, and unzip it when it is a zip.

    python scripts/fetch.py ne2sr work/src
    python scripts/fetch.py regions work/src
    python scripts/fetch.py basemap work/src/basemap
    python scripts/fetch.py lsib work/src/basemap
    python scripts/fetch.py usdetail work/src/usdetail

Prints the path of the file to build from: the GeoTIFF of the zip (`tif`), or the downloaded file itself. A source
of several files (`files`, each at `url` and its name) is downloaded into the folder, which is printed. Stops when
the file on the server differs from the one in sources.json: the source has published a new version, and
sources.json needs the new hash (and a new release of the tiles).
"""

import hashlib
import json
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def download(url: str, path: Path, size: int, sha256: str) -> bool:
    """Download a file unless it is there with its size, and stop when its SHA-256 is not the one given. False when the
    server sent something else than the file (another size): the server of the Census at times sends a page "Request
    Rejected" in its place, with the status 200, for one file and not the next."""
    if not path.is_file() or path.stat().st_size != size:
        print(f'Downloading {url}', file=sys.stderr)
        request = urllib.request.Request(url, headers={'User-Agent': 'natural-earth-tiles'})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=120) as response, open(path, 'wb') as f:
                    while chunk := response.read(1 << 20):
                        f.write(chunk)
                break
            except OSError as e:
                if attempt == 3:
                    raise
                print(f'{url}: {e}; again', file=sys.stderr)
                time.sleep(10 * (attempt + 1))
        if path.stat().st_size != size:
            print(f'{url}: {path.stat().st_size} bytes, not {size}: refused', file=sys.stderr)
            path.unlink()
            return False

    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    if digest.hexdigest() != sha256:
        sys.exit(
            f'{path.name}: SHA-256 is {digest.hexdigest()}, and sources.json has {sha256}. '
            'The source has changed the file: check it, then update sources.json.'
        )
    return True


# The waits, in seconds, before each new try of the files that were refused (about half an hour in all).
WAITS = (60, 120, 240, 480, 960)


def main(name: str, out_dir: str) -> None:
    source = json.loads((ROOT / 'sources.json').read_text())[name]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if 'files' in source:
        # (A file is named by its path under `url`, and saved by its name; four at a time, for the thousands of files
        # of the Census.)
        # A file that is refused is tried again after the others, and again after each wait.
        files = list(source['files'].items())
        for wait in (*WAITS, None):
            with ThreadPoolExecutor(4) as pool:
                got = list(pool.map(lambda item: download(source['url'] + item[0], out / Path(item[0]).name, item[1]['size'], item[1]['sha256']), files))
            files = [item for item, ok in zip(files, got) if not ok]
            if not files:
                break
            if wait is None:
                sys.exit(f'Refused: {", ".join(Path(f).name for f, _ in files)}. Run again later: the files that are there are kept.')
            print(f'{len(files)} files refused; again in {wait} s', file=sys.stderr)
            time.sleep(wait)
        print(out)
        return

    archive = out / Path(source['url']).name
    for wait in (*WAITS, None):
        if download(source['url'], archive, source['size'], source['sha256']):
            break
        if wait is None:
            sys.exit(f'Refused: {source["url"]}. Run again later.')
        time.sleep(wait)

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
