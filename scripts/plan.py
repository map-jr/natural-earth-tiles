"""Plan a release: which assets to build, and which to copy from the previous release (.github/workflows/release.yml).

    python scripts/plan.py plan --previous v1.3.0 --sums work/previous/SHA256SUMS --rebuild "" --reuse "" \
        --out "$GITHUB_OUTPUT" --verify work/previous/reuse.sha256
    python scripts/plan.py notes --previous v1.3.0 --built "ne2sr bluemarble" --sums work/release/SHA256SUMS
    python scripts/plan.py files

An asset is built again when one of its inputs changed since the previous release: one of its scripts, its entries of
sources.json, or requirements.txt (the versions of the tools). It is also built when the previous release does not
have its files, when it is named in --rebuild ("all" names every asset), or when there is no previous release. Each
other asset is copied from the previous release: its files are the same bytes, which the workflow checks against the
SHA256SUMS of that release. --reuse names an asset to copy although its inputs changed, for a change that does not
change its files (check that first: build it with the old and the new script and compare).

The plan does not see a change of the arguments of a build in the workflow itself: name the asset in --rebuild then.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Each asset: the files that the release has of it, the scripts that make it, and its entries of sources.json.
ASSETS = {
    'ne2sr': {
        'files': ['ne2sr.pmtiles', 'ne2sr-ofm.tar.gz', 'ne2sr.build.json'],
        'scripts': ['scripts/build.py'],
        'sources': ['ne2sr'],
    },
    'regions': {
        'files': ['ne-regions.pmtiles', 'ne-regions.build.json'],
        'scripts': ['scripts/regions.py'],
        'sources': ['regions'],
    },
    'basemap': {
        'files': ['ne-basemap.pmtiles', 'ne-basemap.build.json'],
        'scripts': ['scripts/basemap.py'],
        'sources': ['basemap', 'lsib'],
    },
    'usdetail': {
        'files': ['us-detail.pmtiles', 'us-detail.build.json'],
        # (usdetail.py imports basemap.py, and reads the files of the base map for the sea around the United States.)
        'scripts': ['scripts/usdetail.py', 'scripts/basemap.py'],
        'sources': ['usdetail', 'basemap', 'lsib'],
    },
    'bluemarble': {
        'files': ['blue-marble.pmtiles', 'blue-marble.build.json'],
        'scripts': ['scripts/build.py'],
        'sources': ['bluemarble'],
    },
    'blackmarble': {
        'files': ['black-marble.pmtiles', 'black-marble.build.json'],
        'scripts': ['scripts/build.py'],
        'sources': ['blackmarble'],
    },
}
# An input of every asset.
SHARED = ['requirements.txt']


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(['git', *args], cwd=root, capture_output=True, text=True)


def names(text: str) -> list[str]:
    """The asset names of an input of the workflow, separated by spaces or commas."""
    return [n for n in text.replace(',', ' ').split() if n]


def plan(root: Path, previous: str, released: set[str], rebuild: list[str], reuse: list[str]) -> dict[str, str]:
    """For each asset, why it is built, or '' to copy it from the previous release."""
    for name in rebuild + reuse:
        if name not in ASSETS and not (name == 'all' and name in rebuild):
            sys.exit(f'{name}: no such asset; the assets are {", ".join(ASSETS)}')
    if 'all' in rebuild:
        rebuild = list(ASSETS)
    if both := set(rebuild) & set(reuse):
        sys.exit(f'{", ".join(sorted(both))}: named in both rebuild and reuse')

    if not previous:
        return dict.fromkeys(ASSETS, 'there is no previous release')
    if git(root, 'rev-parse', '--verify', '--quiet', f'{previous}^{{commit}}').returncode:
        sys.exit(f'{previous}: not a tag or commit of this repository (the workflow checks out all of its history)')
    shown = git(root, 'show', f'{previous}:sources.json')
    then = json.loads(shown.stdout) if shown.returncode == 0 else {}
    now = json.loads((root / 'sources.json').read_text())

    reasons = {}
    for name, asset in ASSETS.items():
        missing = [f for f in asset['files'] if f not in released]
        changed = [path for path in asset['scripts'] + SHARED if git(root, 'diff', '--quiet', previous, '--', path).returncode]
        changed += [f'sources.json "{key}"' for key in asset['sources'] if then.get(key) != now.get(key)]
        if missing:
            if name in reuse:
                sys.exit(f'{name}: {previous} does not have {", ".join(missing)}, so it cannot be copied')
            reasons[name] = f'{previous} does not have {", ".join(missing)}'
        elif name in rebuild:
            reasons[name] = 'named in rebuild'
        elif changed and name not in reuse:
            reasons[name] = f'changed since {previous}: {", ".join(changed)}'
        else:
            reasons[name] = ''
    return reasons


def read_sums(path: Path) -> dict[str, str]:
    """The SHA-256 of each file of a SHA256SUMS file: the lines of `sha256sum`, a digest, a space, a space or a `*`
    (binary mode), and the name."""
    sums = {}
    for line in path.read_text().splitlines():
        digest, _, rest = line.partition(' ')
        if rest[:1] in (' ', '*') and rest[1:]:
            sums[rest[1:]] = digest
    return sums


def notes(previous: str, built: list[str], sums: Path, sources: dict) -> str:
    """The notes of the release: what each asset is and where it comes from, whether it was built or copied, and the
    SHA256SUMS."""
    s = sources
    text = {
        'ne2sr': f"Natural Earth II with Shaded Relief (1:10m) as Web Mercator tiles of 512 pixels, zooms 0 to 6 "
                 f"(`ne2sr.pmtiles`, `ne2sr-ofm.tar.gz`). Source: `{s['ne2sr']['url']}` (Natural Earth raster "
                 f"{s['ne2sr']['version']}), SHA-256 `{s['ne2sr']['sha256']}`.",
        'regions': f"The names of the physical regions of Natural Earth as vector tiles, zooms 0 to 5 (`ne-regions.pmtiles`). "
                   f"Source: `{s['regions']['url']}` (Natural Earth {s['regions']['version']}), SHA-256 `{s['regions']['sha256']}`.",
        'basemap': f"A base map from the vector data of Natural Earth at 1:10m as vector tiles, zooms 0 to 7 "
                   f"(`ne-basemap.pmtiles`). Source: the GeoJSON files of `{s['basemap']['url']}` (Natural Earth "
                   f"{s['basemap']['version']}) listed in `sources.json`, each checked by its SHA-256; the borders of "
                   f"countries of the Large Scale International Boundaries of the Department of State, `{s['lsib']['url']}` "
                   f"({s['lsib']['version']}), SHA-256 `{s['lsib']['sha256']}`.",
        'usdetail': f"The United States in detail as vector tiles, zooms 7 to 10 (`us-detail.pmtiles`): the borders of states "
                    f"and counties and the urban areas of the Census Bureau at 1:500,000, and the water and the primary and "
                    f"secondary roads of TIGER/Line, in the layers of the base map. Source: the files of "
                    f"`{s['usdetail']['url']}` ({s['usdetail']['version']}) listed in `sources.json`, each checked by its SHA-256.",
        'bluemarble': f"NASA's Blue Marble Next Generation with topography and bathymetry, {s['bluemarble']['version']}, as Web "
                      f"Mercator tiles of 512 pixels, zooms 0 to 6 (`blue-marble.pmtiles`). Credit: NASA. Source: "
                      f"`{s['bluemarble']['url']}`, SHA-256 `{s['bluemarble']['sha256']}`.",
        'blackmarble': f"NASA's Black Marble {s['blackmarble']['version']} (the Earth at night, in color) as Web Mercator tiles of "
                       f"512 pixels, zooms 0 to 7 (`black-marble.pmtiles`). Credit: NASA. Source: the eight files of "
                       f"`{s['blackmarble']['url']}` listed in `sources.json`, each checked by its SHA-256.",
    }
    lines = []
    for name in ASSETS:
        how = 'Built in this release.' if name in built else f'The same files as in {previous}.'
        lines += [f'{text[name]} {how}', '']
    lines += ['```', sums.read_text().rstrip('\n'), '```', '']
    return '\n'.join(lines)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    a = sub.add_parser('plan')
    a.add_argument('--previous', default='', help='the tag of the previous release ("" for none)')
    a.add_argument('--sums', help='the SHA256SUMS of the previous release: the files that it has')
    a.add_argument('--rebuild', default='', help='assets to build although their inputs did not change, or "all"')
    a.add_argument('--reuse', default='', help='assets to copy although their inputs changed')
    a.add_argument('--out', help='append the plan here, as outputs of a step of GitHub Actions')
    a.add_argument('--verify', help='write here the lines of the SHA256SUMS of the previous release for the files to copy')
    n = sub.add_parser('notes')
    n.add_argument('--previous', default='')
    n.add_argument('--built', default='', help='the assets that this release built')
    n.add_argument('--sums', required=True, help='the SHA256SUMS of this release')
    sub.add_parser('files', help='print the name of each file that a release has, but SHA256SUMS')
    args = p.parse_args(argv)

    if args.command == 'files':
        print('\n'.join(file for asset in ASSETS.values() for file in asset['files']))
        return

    if args.command == 'notes':
        sources = json.loads((ROOT / 'sources.json').read_text())
        sys.stdout.write(notes(args.previous, names(args.built), Path(args.sums), sources))
        return

    sums = read_sums(Path(args.sums)) if args.previous else {}
    reasons = plan(ROOT, args.previous, set(sums), names(args.rebuild), names(args.reuse))
    built = [name for name, why in reasons.items() if why]
    copied = [name for name, why in reasons.items() if not why]
    if not built:
        sys.exit(f'No asset changed since {args.previous}: a release would be the same as it. '
                 'Name the assets to build again in "rebuild" (or "all").')
    for name, why in reasons.items():
        print(f'{name}: {"build (" + why + ")" if why else "copy from " + args.previous}', file=sys.stderr)
    if args.out:
        with open(args.out, 'a') as f:
            f.write(f'build={" ".join(built)}\n')
            f.write(f'copy={" ".join(copied)}\n')
            f.write(f'copy_files={" ".join(file for name in copied for file in ASSETS[name]["files"])}\n')
            for name in ASSETS:
                f.write(f'{name}={"true" if name in built else "false"}\n')
    if args.verify:
        files = [file for name in copied for file in ASSETS[name]['files']]
        Path(args.verify).write_text(''.join(f'{sums[file]}  {file}\n' for file in files))


if __name__ == '__main__':
    main()
