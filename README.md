# natural-earth-tiles

The shaded relief of [Natural Earth](https://www.naturalearthdata.com/) as Web Mercator raster tiles, whole at the
antimeridian, built and checked by a GitHub Action and published as GitHub releases:

- **`ne2sr.pmtiles`**: one [PMTiles](https://github.com/protomaps/PMTiles) archive of WebP tiles, to host yourself.
- **`ne2sr-ofm.tar.gz`**: the same tiles as files, as PNG and WebP, in the layout of the `natural_earth` asset of
  [OpenFreeMap](https://openfreemap.org/), and made the same way, so that it can take the place of that asset as it is.

The releases also have the names of the physical regions of Natural Earth (mountain ranges, deserts, plateaus,
basins) as vector tiles:

- **`ne-regions.pmtiles`**: one point for each region, where its name goes, in a PMTiles archive of vector tiles. See
  [The region names](#the-region-names).

And a base map from the vector data of Natural Earth, for a map that needs no credit:

- **`ne-basemap.pmtiles`**: the sea, lakes, rivers, glaciers, built-up areas, borders (of countries, from the LSIB of
  the Department of State), roads, railways, airports, peaks, and the names of continents, countries, states, counties (of the United States), cities, seas and lakes, as
  vector tiles of zooms 0 to 7. See [The base map](#the-base-map).

And the United States in more detail, from the Census Bureau, also in the public domain:

- **`us-detail.pmtiles`**: the sea, lakes and rivers, the borders of states and counties, the urban areas and the
  primary and secondary roads, in the layers of the base map, as vector tiles of zooms 7 to 10, for a map to draw from zoom 7 in place of those of
  the base map. See [The United States in detail](#the-united-states-in-detail).

And NASA's pictures of the whole Earth by day and by night, for a globe. A map that shows them credits NASA:

- **`blue-marble.pmtiles`**: Blue Marble Next Generation, July 2004, with topography and bathymetry: the Earth without
  clouds, the sea blue with the shape of its floor, as WebP tiles of zooms 0 to 6.
- **`black-marble.pmtiles`**: Black Marble 2016, the lights of the Earth at night, as WebP tiles of zooms 0 to 7.

See [Blue Marble and Black Marble](#blue-marble-and-black-marble).

The tiles of OpenFreeMap (`https://tiles.openfreemap.org/natural_earth/ne2sr/{z}/{x}/{y}.png`) have a column of
transparent pixels at 180 degrees, at zooms 0, 1, 3 and 5, and a transparent last row at about 85° S at zooms 4 and 6.
These tiles are made from the source again, and a check (`scripts/check.py`) stops a release that has such pixels.

## Download

The files of the latest release:

| File | What it is |
|---|---|
| [`ne2sr.pmtiles`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/ne2sr.pmtiles) | The WebP tiles in one PMTiles archive |
| [`ne2sr-ofm.tar.gz`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/ne2sr-ofm.tar.gz) | `ofm/ne2sr/{z}/{x}/{y}.png` and `.webp` |
| [`ne2sr.build.json`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/ne2sr.build.json) | The settings of the build and the versions of the tools |
| [`ne-regions.pmtiles`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/ne-regions.pmtiles) | The names of the physical regions as vector tiles |
| [`ne-regions.build.json`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/ne-regions.build.json) | The settings of the build of the regions and the versions of the tools |
| [`ne-basemap.pmtiles`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/ne-basemap.pmtiles) | The base map as vector tiles |
| [`ne-basemap.build.json`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/ne-basemap.build.json) | The settings of the build of the base map, the number of features of each layer and the versions of the tools |
| [`us-detail.pmtiles`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/us-detail.pmtiles) | The United States in detail as vector tiles |
| [`us-detail.build.json`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/us-detail.build.json) | The settings of its build, the number of features of each layer and the versions of the tools |
| [`blue-marble.pmtiles`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/blue-marble.pmtiles) | NASA's Blue Marble as WebP tiles |
| [`blue-marble.build.json`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/blue-marble.build.json) | The settings of its build and the versions of the tools |
| [`black-marble.pmtiles`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/black-marble.pmtiles) | NASA's Black Marble as WebP tiles |
| [`black-marble.build.json`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/black-marble.build.json) | The settings of its build and the versions of the tools |
| [`SHA256SUMS`](https://github.com/map-jr/natural-earth-tiles/releases/latest/download/SHA256SUMS) | The SHA-256 of each file |

A release is a file to download, not a tile server: host the files where a map can read them (a bucket, a static web
server or a PMTiles server).

## The tiles

| | |
|---|---|
| Source | [Natural Earth II with Shaded Relief](https://www.naturalearthdata.com/downloads/10m-raster-data/10m-natural-earth-2/), 1:10m (`NE2_HR_LC_SR.tif`, 21,600 x 10,800 pixels, version 2.0.0). Land cover and relief; the water is white, for a map that draws its own water on top. |
| Projection | Web Mercator (EPSG:3857), 85.0511° N to 85.0511° S, the usual XYZ tile scheme |
| Zooms | 0 to 6: 5,461 tiles |
| Tile size | 512 x 512 pixels |
| WebP | Lossy RGB, quality 70 |
| PNG | RGB: the WebP tiles decoded, so a map gets the same pixels from either format |
| PMTiles | The WebP tiles |
| Sizes | `ne2sr.pmtiles` 19 MB; `ne2sr-ofm.tar.gz` 308 MB (289 MB of PNG, 20 MB of WebP), where the asset of OpenFreeMap has 328 MB (314 MB and 20 MB) |

The PNG and WebP tiles are made as those of OpenFreeMap are: its `.webp` tiles are lossy WebP, and its `.png` tiles
have exactly their pixels. At WebP quality 70 the WebP tiles here are about the size of those of OpenFreeMap. Each PNG
tile is compressed again by [oxipng](https://github.com/oxipng/oxipng) (level 4), without a change of a pixel, so the
PNG tiles are about 8% smaller than those of OpenFreeMap. PNG tiles of the warp itself, without the losses of WebP, are
about twice the size: `build.py --lossless-png` makes them.

Zoom 6 is warped from the source with cubic resampling. At 512 pixels a tile of zoom 6 has about 1.2 km per pixel at
the equator, a little finer than the source (about 1.85 km), so a higher zoom would add no detail: a map draws zoom 6
larger above it. Each lower zoom is the average of 2 x 2 pixels of the zoom above.

## The region names

| | |
|---|---|
| Source | The regions of Natural Earth 5.1.2 at 1:10m (`ne_10m_geography_regions_polys`), from the GeoJSON of the tag `v5.1.2` of [natural-earth-vector](https://github.com/nvkelso/natural-earth-vector), checked by its SHA-256 in `sources.json` |
| What | 482 regions: mountain ranges, deserts, plateaus, plains, basins, deltas, valleys, lowlands, tundra, depressions, peninsulas, wetlands, gorges, foothills, isthmuses and other named areas, of a scalerank of 7 or less. Islands, coasts and continents are left out, as the schema of OpenMapTiles names them, and so are capes and subcontinents. |
| Tiles | Mapbox Vector Tiles, zooms 0 to 5, one layer `regions` of points. Each point is in every zoom. |
| Size | About 1.1 MB |

Each region is one point, inside its largest polygon and as far as can be from its edges. tippecanoe makes the label
points of polygons from the polygons that it simplifies for each zoom, so a long, thin region such as the Rocky
Mountains would have none at low zooms; `scripts/regions.py` makes the points itself. A name is kept once, for the
largest of the regions that have it.

| Property | What it is |
|---|---|
| `name` | The English name, in the case of the other names: `Rocky Mountains`, where the source has `ROCKY MOUNTAINS` for the largest regions |
| `name:<language>` | The names of Natural Earth in 25 languages, by the keys of OpenMapTiles: `name:de`, `name:ja`, ... |
| `class` | `range`, `desert`, `plateau`, `plain`, `basin`, `delta`, `valley`, `lowland`, `tundra`, `depression`, `peninsula`, `wetland`, `gorge`, `foothills`, `isthmus` or `region` |
| `rank` | The scalerank of Natural Earth: 0 is the largest |
| `min_label` | The zoom from which Natural Earth labels the region |

A style chooses the zoom of each name with a filter on `min_label`, as
[map-jr-styles](https://github.com/map-jr/map-jr-styles) does from one zoom before it:

```json
{
  "id": "region_label",
  "type": "symbol",
  "source": "regions",
  "source-layer": "regions",
  "maxzoom": 10,
  "filter": ["<=", ["get", "min_label"], ["+", ["zoom"], 1]],
  "layout": {"text-field": ["get", "name"], "text-transform": "uppercase", "symbol-sort-key": ["get", "rank"]}
}
```

## The base map

| | |
|---|---|
| Source | 26 files of Natural Earth 5.1.2 at 1:10m, from the GeoJSON of the tag `v5.1.2` of [natural-earth-vector](https://github.com/nvkelso/natural-earth-vector), each checked by its SHA-256 in `sources.json` (`basemap`), and the LSIB 11.4 of the Department of State for the borders of countries (`lsib`) |
| Tiles | Mapbox Vector Tiles, zooms 0 to 7, in the layers below. A map draws zoom 7 larger above it: Natural Earth at 1:10m has no more detail. Zoom 7 has the shapes as they are, not simplified, on a grid of 8192 (38 m): a line is within about 25 m of the source, where its points are 0.2 to 4.5 km apart. |
| Size | About 36 MB; a tile is at most about 110 KB |

Each feature is in the tiles from the zoom where Natural Earth shows it (its `min_zoom`, as a whole zoom: 5.7 is in
zoom 5), and every feature of a zoom is kept: none is dropped to make a tile smaller. The points of a name have that
zoom from the zoom before their `min_label`, which they keep, so that a style can show a name from the zoom it
chooses. So do the borders of states, the capitals of countries and the cities of rank 0 to 3, by their `min_zoom`.
A railway has no `min_zoom` in Natural Earth: it is in the tiles by its `scalerank`, from zoom 4 (4) to zoom 7 (9 and
10).

The zooms of Natural Earth come late for tiles of 512 pixels, so a lake, a glacier, a playa or a small island is also
in the tiles from the first zoom where it covers 16 square pixels (4 by 4), if that is sooner, and a built-up area from
the first where it covers 64 (8 by 8). By the zooms of Natural Earth alone there would be no lake at zoom 0, not the
Caspian Sea, and 1,480 of the 3,284 lakes would come in a zoom after they are 8 by 8 pixels.

tippecanoe 2.49 leaves out most of the features that have a zoom of their own (of the 19 countries of zoom 0 it kept
one), so `scripts/basemap.py` makes each zoom on its own, from the features of that zoom, and joins the zooms with
`tile-join`.

| Layer | Features | Properties |
|---|---|---|
| `water` | The sea (`ne_10m_ocean`) and the lakes (`ne_10m_lakes`, and the more detailed lakes of Europe and North America) | `class`: `ocean`, `lake`, `reservoir` or `salt` (an alkaline lake); `country`: `USA` (of the part of the sea or of a lake within about 20 km of the United States or Puerto Rico, below) |
| `land` | The small islands (`ne_10m_minor_islands`), from zoom 6, which the polygon of the sea covers: a style draws them in the color of the land | `class`: `island`; `country`: `USA` (of one within about 20 km of the United States or Puerto Rico) |
| `landcover` | Glaciers, the ice shelves of Antarctica, playas and built-up areas | `class`: `ice`, `ice_shelf`, `playa` or `urban`; `country`: `USA` (of a built-up area in the United States or Puerto Rico) |
| `waterway` | Rivers and canals, of the world and the more detailed ones of Europe and North America, without the lines through the lakes | `class`: `river` or `canal`; `intermittent`: 1; `rank` (the scalerank: 0 to 12, 0 is the largest); `min_label`; the names |
| `boundary` | The borders of countries on land (of the LSIB, below), the borders of states and provinces (all but the lines that Natural Earth does not recognize), and the borders of the counties of the United States (below) | `admin_level`: 2, 4 or 6 (a county); `disputed`: 0 or 1 (of a country); `min_zoom` (of a state or a county); `country` (of a state, by the ADM0_A3 of Natural Earth: `USA` for the United States and Puerto Rico; of a county, `USA`) |
| `transportation` | Roads (`ne_10m_roads`), ferries and railways | `class`: `motorway` (an expressway), `primary` (a major highway), `secondary`, `minor`, `ferry` or `rail`; `network`, `ref` and `ref_length` (below); `toll`: 1; `min_zoom`; `rank` (of a railway); `country`: `USA` (of a road in the United States or Puerto Rico) |
| `place` | Continents (zooms 0 and 1), countries, states and the counties of the United States at the point of their name, and cities, towns and capitals (not scientific stations or historic places) | `class`: `continent`, `country`, `state`, `county` or `city`; `rank` (the labelrank of a country or a state, the scalerank of a city: 0 is the largest); `min_label` (of a country or a state); `min_zoom` (of a city); `capital`: 2 (of a country) or 4 (of a state); `population`; `iso_a2` (of a country); `abbrev` and `country` (of a state); `state` (of a county: `WA`) and `country`; the names |
| `water_name` | Oceans, seas, gulfs, bays, straits and other waters (`ne_10m_geography_marine_polys`), and lakes, at the point of their name | `class`: `ocean`, `sea`, `gulf`, `bay`, `strait`, `sound`, `channel`, `lagoon`, `fjord`, `inlet` or `lake`; `rank` (the scalerank); `min_label`; the names |
| `airport` | Airports (`ne_10m_airports`) | `class`: `major`, `minor`, `military` or `spaceport`; `iata`; `rank` (the scalerank); the names |
| `peak` | The named mountains and passes (`ne_10m_geography_regions_elevation_points`), not the spot heights | `class`: `peak` or `pass`; `ele` (metres) and `ele_ft` (feet); `rank` (the scalerank); the names |

The admin-2 of Natural Earth is the counties of the United States (3,224, with the municipios of Puerto Rico), as
polygons (`ne_10m_admin_2_counties_lakes`, without the lakes) and points of their names
(`ne_10m_admin_2_label_points_details`). `scripts/basemap.py` makes the borders of counties from the polygons: an edge
of two counties of one state is a border of counties, from the earlier zoom of the two. An edge of one county is a
coast or the shore of a lake, and an edge of two states is in the borders of states, so neither is drawn twice. The
borders are in the tiles from zoom 5 (their `min_zoom` is 6.5 or 6.6), and the names from zoom 6 (`min_label` 7) or 7
(8).

The borders of countries are those of the [Large Scale International Boundaries](https://geodata.state.gov/) (LSIB)
of the Department of State of the United States (`lsib` in `sources.json`), at about 1:250,000 and in the public
domain, where Natural Earth's are at 1:10m. They are simplified by about 20 m (from 4.3 million points to 745,000): in
the Alps a line of the LSIB bends every few metres, which a map draws as a smudge. An international boundary (rank 1)
has `disputed` 0; another line of separation (rank 2: a line of control, a line of actual control, a claim) has
`disputed` 1. The special lines (rank 3: a demilitarized zone, a naval base) are not borders, and are left out.

The LSIB follows the policy of the United States, and has no line where the United States sees none: around Western
Sahara, Crimea, Abkhazia, South Ossetia, Transnistria, Northern Cyprus or Somaliland. Natural Earth shows who holds
what, so there its lines are kept, as `disputed`: the parts of its borders on land and of the lines of its disputed
areas that are more than about 15 km from a line of the LSIB, and at least 5 km long (78 of them). The limits of a
lease (Baikonur, Guantánamo Bay) and of a demilitarized zone are left out, as in the LSIB.

The names are those of Natural Earth: `name`, in the Latin script and in the case of the other names (`Indian Ocean`
where the source has `INDIAN OCEAN`), `name_en`, and `name:<language>` in the 25 languages of the region names.

The number of a road is its `ref`. `network` names the network of the shield of a road, by the names of
[OSM Americana](https://github.com/osm-americana/openstreetmap-americana): `US:I` (an Interstate), `US:US` (a US
Highway), `MX:MX` (a federal highway of Mexico) and `e-road` (a European route, whose `ref` is `E25`). Natural Earth
does not say which state a state route is in, so such a road has a `ref` and no `network`.

## The United States in detail

| | |
|---|---|
| Source | The [cartographic boundary files](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html) of the Census Bureau at 1:500,000 (the counties of 2025 and the urban areas of 2020), and the counties, the water areas (`AREAWATER`, by county) and the primary and secondary roads of [TIGER/Line](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html) 2026, of each state, Washington, D.C. and Puerto Rico: 3,277 files (1.6 GB) from `https://www2.census.gov/geo/tiger/`, each checked by its SHA-256 in `sources.json` (`usdetail`). For the water around the United States, the files of the base map. |
| Tiles | Mapbox Vector Tiles, zooms 7 to 10, in the layers `water`, `boundary`, `landcover` and `transportation` of the base map, with the same properties. Zoom 10 is on a grid of 8192 (5 m), and its shapes are simplified by about a point of it. |
| Size | About 105 MB; a tile is at most about 155 KB (the marshes of Louisiana and the sounds of North Carolina) |

Natural Earth at 1:10m has a point every 3 to 4.5 km on a border or a road; around Philadelphia the borders of the
Census have one every 340 to 360 m, and the roads of TIGER one every 33 to 55 m. A map draws the base map to zoom 7,
and then these tiles in its place for the United States: each of these features has `country` `USA`, as have the
borders, roads and built-up areas of the United States in the base map, and its sea, lakes and small islands within
about 20 km of the United States, so a style shows those of the base map below zoom 7 or elsewhere
(`["any", ["<", ["zoom"], 7], ["!=", ["get", "country"], "USA"]]`), and draws these with the same layers from zoom 7.

| Layer | Features | Properties |
|---|---|---|
| `water` | The sea, bays, lakes, reservoirs and the wider rivers: the water areas of TIGER, and the sea beyond the counties, within about 25 km of the United States and Puerto Rico (below) | `class`: `ocean` (the sea and the water that meets it), `salt` (in a salt lake of the base map) or `lake`; `country`: `USA` |
| `boundary` | The borders of states and of counties: an edge of two counties of the Census of two states is a border of states, of one state a border of counties (an edge of one county is the coast or a border of the country, which the base map has) | `admin_level`: 4 or 6; `min_zoom`: 2 (a state) or 6.5 (a county), as in the base map; `country`: `USA` |
| `landcover` | The urban areas of the Census of 2020 | `class`: `urban`; `country`: `USA` |
| `transportation` | The primary and secondary roads of TIGER: a road of limited access (S1100) is a `motorway`; then a US route or an Interstate business route `primary`, a state route `secondary`, the others (named roads, county roads) `minor` | `class`; `network` and `ref`, as in the base map, and `US:<state>` for a state route (`US:PA`, `309`); `ref_length`; `min_zoom`: 5 (motorway), 7 (primary), 8 (secondary) or 9 (minor); `country`: `USA` |

TIGER has a road of two routes once for each (I-76 and US 1 on one road): it is kept once, with the first route (an
Interstate, then a US route, then a state route). The parts of a road of one route are joined into lines.

The water is that of TIGER, which has the shores of bays, estuaries and rivers (the Delaware at Philadelphia, which
Natural Earth draws as a wedge of the sea 2 km wide), and not the land of the cartographic boundary files, which is cut
at the open coast but not around bays (Lake Pontchartrain is land in it). The counties of TIGER reach out into the sea
to the limit of their states, and their water areas cover the water in them; beyond them is the sea of the region
(`basemap.region`): within 0.25 degree of the United States in Natural Earth, less the land of the other countries in
Natural Earth. The region is 0.05 degree wider than the part of the base map that gives way to it, so that the two
overlap at its edge. The water areas of a county are joined, then those that meet across the border of two counties;
those that meet at the border of two states, and the sea, are kept as pieces, and drawn from the zoom where they are
seen together. A body of water is in the tiles from the zoom where it covers 16 square pixels, as a lake of the base
map, and one not seen by zoom 11 is left out (a pond of about a hectare), as is an island that small.

What the water lacks: a river on the border with Canada or Mexico (the Detroit, the St. Lawrence, the Rio Grande) has
only its half in the United States, as the other has no water areas in the public domain; and the rivers that are
drawn as lines are those of Natural Earth, which can run beside the water of TIGER by a few hundred metres. The Census
refuses to send its files of 2026 for three counties (28139, 55135, 72063), so they are of 2025. It also refuses others at
times, for a while (it sends a page "Request Rejected" in their place): `fetch.py` tries those again after the others,
for about half an hour, and the workflow **Release** keeps the files it has in its cache, so that a run that stopped
on them can be run again.

## Blue Marble and Black Marble

| | `blue-marble.pmtiles` | `black-marble.pmtiles` |
|---|---|---|
| What | The Earth by day without clouds, July 2004, with the relief of the land and the floor of the sea | The lights of the Earth at night, 2016, in color |
| Source | [Blue Marble Next Generation with topography and bathymetry](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/) of NASA Earth Observatory, July (`world.topo.bathy.200407.3x21600x10800_geo.tif`, 21,600 x 10,800 pixels, about 1.85 km per pixel at the equator) | [Black Marble 2016](https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps/) of NASA Earth Observatory, in color, at 500 m: eight GeoTIFFs of 21,600 x 21,600 pixels (`BlackMarble_2016_A1_geo.tif` to `D2`), 86,400 x 43,200 pixels together |
| Zooms | 0 to 6: 5,461 tiles | 0 to 7: 21,845 tiles |
| Tiles | 512 x 512 pixels, lossy WebP of quality 70, as those of `ne2sr.pmtiles` | The same |
| Size | About 29 MB | About 44 MB |
| Credit | `<a href="https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/">NASA</a>`, in the `attribution` of the metadata | `<a href="https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps/">NASA</a>` |

Each source is checked by its SHA-256 in `sources.json` (`bluemarble`, `blackmarble`). The tiles are made by
`build.py`, as those of Natural Earth are: a warp of the highest zoom with cubic resampling and the 2 x 2 average for
each lower zoom. At 512 pixels a tile of zoom 6 has about 1.2 km per pixel at the equator, and a tile of zoom 7 about
0.6 km: each highest zoom is the first that is as fine as its source, so a higher one would add no detail. There are no
PNG tiles of these: a release has them as PMTiles only.

The rows of Blue Marble past 84 degrees, north and south, blend into the average color of the outermost row
(`--pole-feather 84`). A globe in MapLibre GL JS or Map Jr. GL draws the cap past 85.05 degrees by stretching each
pixel of that row to the pole, and the shaded floor of the Arctic Ocean turned into the spokes of a wheel there. The
northernmost land is at 83.7 degrees, so no land is blended (from 80 degrees the north of Greenland faded to the sea). Black
Marble needs no blend: its outermost rows are dark and almost one color.

The credit is the one that NASA asks for: its [guidelines for images and media](https://www.nasa.gov/nasa-brand-center/images-and-media/)
say that NASA content is generally not subject to copyright in the United States, and that NASA should be acknowledged as
the source of the material. A map must not use the insignia of NASA, or suggest that NASA endorses it.

## Use

### MapLibre GL JS with PMTiles

```js
import {Protocol} from 'pmtiles';
maplibregl.addProtocol('pmtiles', new Protocol().tile);
```

```json
"natural_earth_shaded_relief": {
  "type": "raster",
  "url": "pmtiles://https://example.com/ne2sr.pmtiles",
  "tileSize": 256
}
```

A `tileSize` of 256 draws the 512-pixel tiles at twice the pixel density of an ordinary screen, as the styles of
OpenFreeMap do. With 512, the map loads a tile one zoom lower for each place, and draws it at the density of the
screen.

### In place of the asset of OpenFreeMap

`ne2sr-ofm.tar.gz` has the paths of `https://assets.openfreemap.com/natural_earth/ofm.tar.gz`: `ofm/ne2sr/{z}/{x}/{y}.png`
and `.webp`, the same zooms and tile size. A server of OpenFreeMap downloads that archive in
`linux_host/linux_host_lib/assets.py` and serves the folder at `/natural_earth/`; this archive can be put in its place,
or that script can download it from a release here.

## Build

With Python 3.13 and GDAL in the wheels of rasterio:

```bash
pip install -r requirements.txt
```

```bash
python scripts/fetch.py ne2sr work/src
```

```bash
python scripts/build.py --source work/src/NE2_HR_LC_SR.tif --out work/out
```

```bash
python scripts/check.py --out work/out
```

For the region names, with tippecanoe 2.17 or later on the PATH (`apt-get install tippecanoe` on Ubuntu 24.04):

```bash
python scripts/regions.py --source "$(python scripts/fetch.py regions work/src)" --out work/out
```

For the base map, with tippecanoe and tile-join (about 3 minutes on 4 cores):

```bash
python scripts/fetch.py lsib work/src/basemap
```

```bash
python scripts/basemap.py --source "$(python scripts/fetch.py basemap work/src/basemap)" --out work/out
```

For the United States in detail, after the base map (about 1.6 GB to download, then 15 minutes on 4 cores):

```bash
python scripts/usdetail.py --source "$(python scripts/fetch.py usdetail work/src/usdetail)" --basemap work/src/basemap --out work/out
```

For Blue Marble (256 MB to download, then about 1.5 minutes on 4 cores) and Black Marble (2.4 GB to download, then
about 10 minutes on 4 cores), as the workflow **Release** builds them. They go to `work/nasa`, apart from
`work/out/ofm`, which is the content of `ne2sr-ofm.tar.gz`:

```bash
python scripts/build.py --source "$(python scripts/fetch.py bluemarble work/src/bluemarble)" --out work/nasa \
  --name blue-marble --title 'Blue Marble Next Generation' --maxzoom 6 --no-png --pole-feather 84 \
  --description "NASA's Blue Marble Next Generation with topography and bathymetry, July 2004, from NASA Earth Observatory. Tiles of 512 pixels." \
  --attribution '<a href="https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/">NASA</a>'
```

```bash
python scripts/build.py --source "$(python scripts/fetch.py blackmarble work/src/blackmarble)"/*.tif --out work/nasa \
  --name black-marble --title 'Black Marble 2016' --maxzoom 7 --no-png \
  --description "NASA's Black Marble 2016, the Earth at night, from NASA Earth Observatory. Tiles of 512 pixels." \
  --attribution '<a href="https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps/">NASA</a>'
```

```bash
python scripts/check.py --out work/nasa --name blue-marble --ext webp
```

`fetch.py` downloads the zip of Natural Earth, stops when its SHA-256 is not the one in `sources.json`, and unzips the
GeoTIFF (for the regions, it downloads the GeoJSON; for the base map, each GeoJSON file into the folder). `build.py` writes `work/out/ofm/ne2sr/`, `ne2sr.pmtiles` and `ne2sr.build.json`; it takes about 25 minutes
on 4 cores, most of it in encoding the tiles. `check.py` checks every tile: each is there, is 512 x 512 pixels and
opaque, each PNG tile has the pixels of its WebP tile, and the PMTiles archive holds the WebP tiles. It also checks any
folder of tiles in the same layout:

```bash
python scripts/check.py --folder path/to/ofm/ne2sr --maxzoom 6 --no-pmtiles
```

The tests build tiles of a small synthetic world, check them, and test that they have no seam at 180 degrees. They
also test the points and the names of the regions and the layers of the base map, and build an archive of a few
regions and one of a few features of the base map when tippecanoe is on the PATH:

```bash
python -m unittest discover tests -v
```

### How the edge of the world is kept whole

The source spans -180 to 180 degrees. Before the warp, `build.py` adds 16 columns from each side of the source to the
other side, so the resampling at 180 degrees reads the pixels that are really there and not only one side. A band of
255 is warped with the image, and the build stops when any pixel of zoom 6 is not covered by the source. Each pixel of
a lower zoom is the average of 2 x 2 pixels of the zoom above, which are whole rows of the world, so the lower zooms have
no edges of their own. A source in several pieces (Black Marble) is joined in a GDAL VRT first, and the 16 columns come
from the pieces at the other side.

The source itself is not seamless at 180 degrees: its two sides differ at about 72° N, 10° to 20° S (around Fiji,
where the land east of 180 degrees is in coarse blocks) and 83° S. The tiles keep those differences, as the tiles of
OpenFreeMap do.

## Release

Run the workflow **Release** from the Actions tab, on `main`, with a version such as `1.0.0`. It tests, builds the
assets that need it, checks them, and makes the release `v<version>` with all of the files above. Two builds of the
archive of the regions from the same source were not the same bytes, so a site that copies it checks it by the
`SHA256SUMS` of its release. A new version is for a new source, a change of the tiles, or a fix.

A release builds only the assets that changed. `scripts/plan.py` compares each asset with the previous release: it is
built again when one of its scripts, its entries of `sources.json` or `requirements.txt` changed, or when the previous
release does not have its files. Every other asset is copied from the previous release, and its files are checked
against the `SHA256SUMS` of that release, so that each release has every file and the links to
`releases/latest/download/` keep working. The step **Plan** of the run says, for each asset, whether it is built and
why, and the notes of the release say which files are the same as in the previous release.

| Asset | Its files | Built again when one of these changed |
|---|---|---|
| `ne2sr` | `ne2sr.pmtiles`, `ne2sr-ofm.tar.gz`, `ne2sr.build.json` | `scripts/build.py`, `sources.json` `ne2sr` |
| `regions` | `ne-regions.pmtiles`, `ne-regions.build.json` | `scripts/regions.py`, `sources.json` `regions` |
| `basemap` | `ne-basemap.pmtiles`, `ne-basemap.build.json` | `scripts/basemap.py`, `sources.json` `basemap` and `lsib` |
| `usdetail` | `us-detail.pmtiles`, `us-detail.build.json` | `scripts/usdetail.py`, `scripts/basemap.py`, `sources.json` `usdetail`, `basemap` and `lsib` |
| `bluemarble` | `blue-marble.pmtiles`, `blue-marble.build.json` | `scripts/build.py`, `sources.json` `bluemarble` |
| `blackmarble` | `black-marble.pmtiles`, `black-marble.build.json` | `scripts/build.py`, `sources.json` `blackmarble` |

`requirements.txt` is an input of every asset. Two inputs of the workflow change the plan, each a list of assets
separated by spaces or commas:

- **rebuild**: assets to build although their inputs did not change, or `all`. Name an asset here after a change of the
  arguments of its build in `.github/workflows/release.yml`, which the plan does not see, or after an update of
  tippecanoe, which is not pinned.
- **reuse**: assets to copy although their inputs changed. Use it only when the change keeps their files the same:
  build the asset with the old and the new script and compare the files first.

A run in which no asset needs a build stops, as its release would be the same as the previous one.

Natural Earth has not changed its rasters in years, so the tiles are not built on a schedule. The workflow **Check
source** runs once a month: it downloads the sources and fails when the SHA-256 of one is no longer the one in
`sources.json`. Then check the new file, update `sources.json`, and make a release.

## License

The code is under the MIT license ([LICENSE](LICENSE)). Natural Earth is in the public domain, and so are the tiles.
The files of the Census Bureau and the LSIB of the Department of State are works of the United States government, in
the public domain too.
A map needs no credit for them, so the PMTiles archives of Natural Earth and the Census have no `attribution` in their
metadata, and a map that reads them shows none.

Blue Marble and Black Marble are NASA's. NASA content is generally not subject to copyright in the United States, and
NASA asks to be credited as its source, so `blue-marble.pmtiles` and `black-marble.pmtiles` have the `attribution`
`NASA`, with a link to the page of the source, and a map that reads them shows it.
