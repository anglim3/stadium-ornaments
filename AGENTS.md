# Guide for AI agents

3D-printable ornaments for the 30 MLB ballparks plus George M. Steinbrenner Field, plus a static web page that puts a custom date on them.
Live at https://stadium-ornaments.janglim.cloud (Cloudflare Workers Static Assets, deployed with `cf deploy .`).

## Layout

| Path | What it is |
|---|---|
| `<team-park>/ornament.sc` | SolidCraft design (a zip holding `document.json`) |
| `<team-park>/ornament-color.3mf` | Full-color version, built from `ornament.3mf` and `logo.svg` by `.tool/colorlogos.py` |
| `<team-park>/ornament-flush-color.3mf` | Face-down flush multi-color version (3.0 mm thick, 0.8 mm flush inlay at z=0, mirrored in X), built by `.tool/flush3mf.py` |
| `<team-park>/ornament.3mf` | Exported print file; the web page uses it as its template |
| `<team-park>/dimensions.txt` | First line is `Team - Park`, then distances and the drawing's source |
| `<team-park>/fence*.svg`, `logo.*` | Reference art, 1 SVG unit = 1 m. Not used to build the print files at run time |
| `index.html`, `web/ornament.js` | The web page. Plain ES modules, no build step, no dependencies |
| `web/glyphs.json` | Pre-triangulated letters: advance `a`, vertices `v`, triangles `t`, outline edges `e`, in capital heights |
| `web/teams.json` | The dropdown list |
| `set-date`, `.tool/merge3mf.py`, `.tool/flushdate.py` | Command-line route (Python 3 standard library; raised mode uses `solidcraft-cli`, `--flush` uses `web/glyphs.json`) |
| `suggest/` | Separate Worker behind the page's "Suggest a stadium" form: it turns each submission into an issue titled "Stadium suggestion: ...". Deploy with `npx wrangler deploy` from this folder; the GitHub token is its `GITHUB_TOKEN` secret |
| `overview.png` | Preview of all 31, used in the README |
| `cloudflare.config.ts`, `.assetsignore` | Cloudflare Workers Static Assets config and asset filter (`cf deploy .`) |

## Common tasks

Run the page locally (it needs a server, not `file://`):

    python3 -m http.server 8765

Make dated files from the terminal:

    python3 set-date <part-of-folder-name|all> "<date>"

After changing any `ornament.3mf` or `logo.svg`, rebuild the color and flush files (needs `rsvg-convert`, numpy,
opencv-python-headless, shapely, mapbox-earcut):

    python3 .tool/colorlogos.py [folder-name ...]
    python3 .tool/flush3mf.py [folder-name ...]

## Facts to keep true

- Ornament: disc 80 mm across and 3 mm thick, hanging loop, rim; raised parts from z = 3 to 4.2.
- Each 3MF is one assembly with parts named `Base`, `Rim`, `FieldFence`, `Infield`, `Logo`, `StadiumName`,
  `VisitDate`. The web page replaces the mesh of the object named `VisitDate`, so keep that name.
- The date sits on an arc of radius 33 mm centered at 270 degrees. Capital height is `min(5, 55 / total advance)` mm and
  below 2.8 mm the text is rejected. `set-date` and `web/ornament.js` both apply this rule: change them together.
- Extending either infield foul line must reach the outfield corner without touching the side wall. To arrange this,
  some fence corners are turned outward from the real park's shape.
- `ornament.3mf` carries the placeholder date `00/00/00`.
- Dated files (`ornament-*.3mf`) are git-ignored.

## Checking a change

There is no test suite, and the script that generated the original 30 designs from MLB's drawings is not in this repository.
After changing geometry or the web page:

- Export a file and confirm a slicer reports it as manifold (for example `orca-slicer --info file.3mf`).
- In SolidCraft, run an interference check on the edited `ornament.sc`; it should report zero.
- Open the page, pick a park, type a date and download the file.

## Rights

The original work is public domain (`LICENSE`). Team names, logos, ballpark names and field artwork belong to their
owners. Keep the disclaimer at the bottom of `README.md`.
