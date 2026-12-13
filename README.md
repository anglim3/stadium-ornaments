# MLB Stadium Ornaments

3D-printable ornaments for all 30 MLB ballparks. Each one is an 80 mm disc with a hanging loop, the stadium name,
the shape of the field, the team logo and a date of your choice: a first game, a wedding, a trip to remember.

![All 30 ornaments](overview.png)

## Make yours

**[Open the ornament maker](https://anglim3.github.io/stadium-ornaments/)**, on a phone or a computer.

1. Pick a ballpark.
2. Type your date. The preview updates as you type.
3. Press **Download 3D print file (.3mf)**.
4. Open the file in your slicer and print it.

There is nothing to install, and what you type stays on your device. No 3D printer? Send the downloaded file to a
friend or a print shop that has one.

## Optional: make files from a terminal

Useful for making one date for all 30 teams at once. It needs [Python 3](https://www.python.org/downloads/) and
[SolidCraft](https://github.com/tangency-labs/solidcraft), a free, open-source CAD app, with `solidcraft-cli` on your
`PATH`. Tested on Linux with SolidCraft 0.63.0, not on macOS or Windows.

Download this repository, open a terminal in its folder and run:

    python3 set-date yankees "7/4/27"
    python3 set-date all "7/4/27"      # all 30
    python3 set-date                   # asks you instead

The new file is saved in the team's folder, for example
`new-york-yankees-yankee-stadium/ornament-7-4-27.3mf`. Type any part of a folder name that matches only one team:
`sox` matches two, so use `red-sox` or `white-sox`.

## Printing

Each file is one object made of seven parts: `Base`, `Rim`, `FieldFence`, `Infield`, `Logo`, `StadiumName` and
`VisitDate`. Give each part its own filament colour in your slicer, or print it all in one.

- Size: 80 mm across (87.5 mm including the loop), 4.2 mm thick
- The raised details stand 1.2 mm above the disc, and the flat back goes on the bed
- Some logos and lettering are fine detail: check the slicer preview before printing

These designs have been checked in software but not yet test-printed.

## What is in each team folder

| File | What it is |
|---|---|
| `ornament.3mf` | Ready to slice |
| `ornament.sc` | The editable SolidCraft design |
| `fence.svg`, `fence-infield.svg` (and `.png`) | Flat drawings of the field |
| `logo.svg`, `logo.png` | The team logo used as reference |
| `dimensions.txt` | Outfield distances and the source of the drawing |

## Accuracy

Field shapes come from MLB's Gameday field drawings, checked against the distances MLB lists for each park (2026
season). They are artwork, not survey data:

- In many ornaments the outfield corners are turned slightly outward, by up to about 10 degrees, so the foul lines
  meet the outfield wall on a part this small.
- Logos are simplified to a single colour.
- The flat `.svg` drawings do not include the corner adjustment.

## License

Do whatever you like with this project: it is released into the public domain ([Unlicense](LICENSE)). That covers the
original work here, not the team names, logos, field artwork or font listed below.

## Disclaimer

This is an unofficial fan project. It is not affiliated with, endorsed by or sponsored by Major League Baseball or any
of its clubs. Team names, logos, ballpark names and field artwork belong to their respective owners. The letter shapes
used by the web page come from Liberation Sans (SIL Open Font License). The files are provided as is, without warranty.
