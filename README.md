# MLB Stadium Ornaments

3D-printable ornaments for all 30 MLB ballparks, plus George M. Steinbrenner Field. Each one is an 80 mm disc with a hanging loop, the stadium name,
the shape of the field, the team logo and a date of your choice: a first game, a wedding, a trip to remember.

![All 31 ornaments](overview.png)

*Shown with the full-color logos. A single-color version of each is included too.*

## Make yours

**[Open the ornament maker](https://stadium-ornaments.janglim.cloud/)**, on a phone or a computer.

1. Pick a ballpark.
2. Type your date. The preview updates as you type.
3. Choose **Face up (raised)** or **Face down (flush)** (recommended for multi-color printers; for face up, tick **Full-color logo** for team colors).
4. Press **Download 3D print file (.3mf)**.
5. Open the file in your slicer and print it.

There is nothing to install, and what you type stays on your device. No 3D printer? Send the downloaded file to a
friend or a print shop that has one.

## Suggest a stadium

Missing a ballpark? Use the **Suggest a stadium** link on the ornament maker, or
[open the form directly](https://github.com/anglim3/stadium-ornaments/issues/new?template=stadium-suggestion.yml).
It creates a GitHub issue, so you need a free GitHub account. Only the stadium name is required; a link to a field
drawing or the outfield distances helps most.

## Optional: make files from a terminal

Useful for making one date for all 31 ballparks at once. It needs [Python 3](https://www.python.org/downloads/) and
[SolidCraft](https://github.com/tangency-labs/solidcraft), a free, open-source CAD app, with `solidcraft-cli` on your
`PATH`. Tested on Linux with SolidCraft 0.63.0, not on macOS or Windows.

Download this repository, open a terminal in its folder and run:

    python3 set-date yankee-stadium "7/4/27"
    python3 set-date all "7/4/27"               # all 31
    python3 set-date                            # asks you instead
    python3 set-date --color yankee-stadium "7/4/27"   # full-color logo, raised
    python3 set-date --flush yankee-stadium "7/4/27"   # full-color logo, flush face-down (flat back)

The new file is saved in the team's folder, for example
`new-york-yankees-yankee-stadium/ornament-7-4-27.3mf`. Type any part of a folder name that matches only one ballpark:
`sox` or `yankees` matches two, so use `red-sox` or `white-sox` (or `yankee-stadium` or `steinbrenner`).

## Printing

There are three versions of every ornament:

- **`ornament.3mf`:** a single-color logo. Seven parts (`Base`, `Rim`, `FieldFence`, `Infield`, `Logo`,
  `StadiumName`, `VisitDate`). Print it in one color, or give each part its own.
- **`ornament-color.3mf`:** the logo in team colors, one part per color (named with its color code). For an AMS, MMU,
  tool changer or other multi-color printer. It uses 2 to 6 filaments depending on the team; the base is filament 1 and
  the rim, field and lettering share filament 2. Load your closest colors in that order, or reassign the parts in your
  slicer.
- **`ornament-flush-color.3mf`:** face-down flush multi-color alternate. The rim, field, logo, stadium name and date are
  inlaid flush into the bottom face (`z = 0` to `0.8 mm`, mirrored so they read right-side-up when flipped over) with a
  completely flat solid back on top (`3.0 mm` total thickness).

- Size: 80 mm across (87.5 mm including the loop), 4.2 mm thick (raised, 1.2 mm details) or 3.0 mm thick (flush, 0.8 mm inlay)
- **Recommended orientation:** print the flush face-down version (`ornament-flush-color.3mf`) so the front prints flush on the build plate with a flat solid back (already oriented face down—no need to flip in your slicer)
- Some logos and lettering are fine detail: check the slicer preview before printing

These designs have been checked in software but not yet test-printed.

## What is in each team folder

| File | What it is |
|---|---|
| `ornament.3mf` | Ready to slice |
| `ornament-color.3mf` | Ready to slice, full-color logo (raised) |
| `ornament-flush-color.3mf` | Ready to slice, full-color flush face-down (flat back) |
| `ornament.sc` | The editable SolidCraft design |
| `fence.svg`, `fence-infield.svg` (and `.png`) | Flat drawings of the field |
| `logo.svg`, `logo.png` | The team logo used as reference |
| `dimensions.txt` | Outfield distances and the source of the drawing |

## Accuracy

Field shapes come from MLB's Gameday field drawings, checked against the distances MLB lists for each park (2026
season). They are artwork, not survey data:

- In many ornaments the outfield corners are turned slightly outward, by up to about 10 degrees, so the foul lines
  meet the outfield wall on a part this small.
- Logos in `ornament.3mf` are simplified to a single color.
- The flat `.svg` drawings do not include the corner adjustment.

## License

Do whatever you like with this project: it is released into the public domain ([Unlicense](LICENSE)). That covers the
original work here, not the team names, logos, field artwork or font listed below.

## Disclaimer

This is an unofficial fan project. It is not affiliated with, endorsed by or sponsored by Major League Baseball or any
of its clubs. Team names, logos, ballpark names and field artwork belong to their respective owners. The letter shapes
used by the web page come from Liberation Sans (SIL Open Font License). The files are provided as is, without warranty.
