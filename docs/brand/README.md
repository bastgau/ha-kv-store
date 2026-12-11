# Brand assets

Sources and tooling for the integration's brand images. The images Home Assistant
serves live in `custom_components/kv_store/brand/` (PNG only); the SVG sources
of the chosen design live in `docs/brand/source/`.

- `render.cjs` — SVG → PNG set (`NODE_PATH=$(npm root -g) node render.cjs <dir>`, needs Playwright).
- `preview.py` — light/dark comparison sheet of several proposals (needs Pillow).

Produced by the `ha-webdesigner` agent (`.claude/agents/ha-webdesigner.md`), which creates
`docs/brand/source/` for the design the user picks.

## Design

A card box: a drawer of index cards, the lime card being the key looked up (namespace, key, value). Flat Home Assistant blue, no gradient.

| Element                      | Colour                                                  |
| ---------------------------- | ------------------------------------------------------- |
| Icon background              | `#009AC7` (Home Assistant primary colour, `primary-40`) |
| Box and back card            | `#FFFFFF`                                               |
| Front card                   | `#A3E635`                                               |
| Drawer slot, light logo text | `#004156` (`primary-20`)                                |
| Dark logo text               | `#FFFFFF`                                               |

- Sources in `source/`: `icon.svg` (viewBox `0 0 512 512`), `logo.svg` and `logo-dark.svg` (viewBox `0 0 825 240`). The wordmark is Inter, "KV" ExtraBold and "Store" Regular.
- Images in `custom_components/kv_store/brand/`: `icon`, `logo` and `dark_logo`, each with its `@2x` (icon 256 and 512 px, logo 240 and 480 px high). There is no `dark_icon`: the icon has a solid background and reads on dark themes; Home Assistant is assumed to fall back to the light icon, which its documentation does not state.
- The primary colour comes from the Home Assistant frontend (`src/resources/theme/color/core.globals.ts`, `--ha-color-primary-40`). The images contain no Home Assistant logo.
- At 32 px the white back card and the lime card merge into one mass; the drawer shape stays recognisable.

To regenerate the PNG set after editing a source: copy `source/*.svg` to a temporary folder and run `NODE_PATH=$(npm root -g) node render.cjs <folder>`.
