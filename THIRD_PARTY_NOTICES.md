# Third-party notices

The files of this repository are under the MIT licence (`LICENSE`), except the files listed in
section 1. Section 2 names a dependency that is installed, not copied.

## 1. Aggregation pipelines of Espona et al. (copied into this repository)

| | |
|---|---|
| Source | https://github.com/pier4all/auto-index, folder `data/input/pipelines/tpch/{s2,s3}` |
| Commit | `84a3fca635679172fe1097da3f7cc667569d28b7` (12 Feb 2023) |
| Author named upstream | Lucia de Espona (`author` in `package.json`) |
| Licence declared upstream | ISC (`license` in `package.json`) |
| Paper | L. de Espona Pernas et al., "Automatic Indexing for MongoDB," ADBIS 2023, doi 10.1007/978-3-031-42941-5_46 |

Files in this repository:

| Path | State |
|---|---|
| `workloads/espona/` | unchanged copies |
| `workloads/espona_fixed/` | copies; date literals changed in 6 files (listed in its README) |
| `workloads/frozen/<design>/`: `q1`, `q3v1`, `q3v2`, `q4`, `q12`, `q13`, `q22` | copies of the files in `workloads/espona_fixed/` |

The upstream repository has no licence file and no copyright line. The ISC licence text below is
the standard text, with the author as named upstream.

```
ISC License

Copyright (c) Lucia de Espona

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY
AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM
LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
PERFORMANCE OF THIS SOFTWARE.
```

## 2. Index generator (npm dependency, not copied)

| | |
|---|---|
| Package | `mongodb-auto-index` 1.1.0 |
| Source | https://github.com/pier4all/mongodb-auto-index |
| Licence | MIT, "Copyright (c) 2023 pier4all AG (Ltd.)" |
| Use | `require`d by `generator/*.js`; installed by `npm ci` into `generator/node_modules/` (not committed), with its own `LICENSE` file |

The `license` field in `generator/package.json` is the `npm init` default and is not the licence of
this repository; `LICENSE` is.
