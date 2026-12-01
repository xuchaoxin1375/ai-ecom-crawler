# CodeMirror Source Workbench

`source-workbench.js` is the source for an IIFE bundle built from the exact
package versions in this directory's `package-lock.json`. The generated bundle
is loaded only from this repository's static assets, never from a public CDN.

Included runtime packages are distributed under the MIT license:

- `@codemirror/autocomplete` 6.20.3
- `@codemirror/commands` 6.11.0
- `@codemirror/language` 6.12.4
- `@codemirror/legacy-modes` 6.5.3
- `@codemirror/search` 6.7.1
- `@codemirror/state` 6.7.1
- `@codemirror/view` 6.43.9
- the bundled CodeMirror language packages and Lezer parsers

The upstream MIT text is retained in `LICENSE`. `esbuild` is a build-time tool
only and is not included in the browser bundle.

The tree-shaken Lucide icon definitions are included from `lucide` 0.468.0
under the ISC license. Its notice is retained in `LUCIDE_LICENSE`.

Complete license and copyright texts for the installed dependencies, including
transitive dependencies, are retained in `THIRD_PARTY_LICENSES.md`.
