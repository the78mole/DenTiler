---
name: dentiler
description: How to use the KiCad auto-placer DenTiler and prepare a board for it - keep-out areas, placement rule areas for sheets or groups, height areas on DT.MaxH.Top/DT.MaxH.Bot, the footprint fields DT_Height and DT_Side, flipping and the preferred side. Use when someone places footprints with DenTiler or asks why it put (or did not put) a footprint somewhere.
---

# DenTiler

DenTiler is a KiCad plugin (KiCad 9 and 10, IPC API) that places footprints
directly in the PCB editor. It reads the board through the IPC API, lets its
Rust core `dentiler-core` compute positions and moves the footprints in **one
commit**, so a single **Undo** (Ctrl+Z) reverts the whole placement.
It complements the autorouter DiggerRouter and the MCP server KopperDigger.
Repository: https://github.com/the78mole/DenTiler

When you help someone with DenTiler, check the board against the rules below
before blaming the placer: almost every "it put the part in the wrong place"
or "found no room" comes from an area, a missing height or the outline.

## 1. Install and enable

1. KiCad: **Preferences > Plugins > Enable KiCad API** must be on.
2. Plugin and Content Manager > **Manage...** > add the repository
   `https://the78mole.github.io/KiCAD-Mole-Library/repository.json`
   (all the78mole plugins) or `https://the78mole.github.io/DenTiler/pcm/repository.json`
   (DenTiler only), select it, install **DenTiler**, apply.
3. In the PCB editor the toolbar shows three buttons: **DenTiler** (version,
   footprint count, language in use), **Place footprints** and **Footprint
   list**.

## 2. Place footprints

**Place footprints** first asks for the scope:

| Scope | Placed footprints |
| --- | --- |
| Selected footprints | the current selection (default if something is selected) |
| Footprints not yet placed | courtyard completely outside every board outline (default otherwise) |
| All unlocked footprints | every unlocked footprint |
| All unlocked footprints, each on its own board | as above, a footprint already on one of several boards stays on it |

Always kept where they are (and treated as obstacles):

- **Locked** footprints (lock them to pin connectors, mounting holes, LEDs...).
- Footprints outside the chosen scope.
- Footprints with **tracks or vias ending at their pads** (reported as "Left
  in place because tracks end at their pads"). Delete those tracks and vias to
  let them move.

Only the footprints DenTiler moves are checked against the rules below.
Kept footprints are not moved and not validated, even if they already break
an area rule.

What the placement respects:

- The board outline on **Edge.Cuts** must be closed. Several closed outlines
  = several boards; a footprint on one board stays on it.
- Courtyards (F/B.CrtYd) of footprints on the **same side** never overlap and
  keep the free **spacing**; a top and a bottom SMD footprint may lie on top of
  each other. **Through-hole** footprints occupy both sides. Without a
  courtyard the footprint's bounding box is used. Draw courtyards!
- Origins snap to the **grid**. Rotations are the current angle plus
  multiples of the **rotation step** (a part at 45 degrees with step 90 can
  end at 45, 135, 225 or 315 degrees).
- Goals: short weighted ratsnest (wire length) and, as a preference,
  footprints of the same sheet / group close together. Nets on copper zones
  (e.g. GND) count less. Ratsnest crossings are only reported, not optimized.

Afterwards DenTiler reports: moved footprints, "Flipped to the other side: ...",
"Found no room for: ...",
"Time limit reached before these were placed: ...", kept footprints,
wire length and ratsnest crossings before and after. While the core runs, a progress window shows the phase ("Finding a first
place: n of m", then "Optimising") and the elapsed time. **Cancel** stops
the core; nothing is changed on the board. KiCad stays usable, but do not
move footprints of the scope meanwhile: the result is applied to the state
read at the start. Not yet implemented: trial run with DiggerRouter.

### Footprint list

**Footprint list** shows every footprint: reference, value, side, locked,
through-hole, allowed side, height (`DT_Height`), sheet. "(settings)" after
the allowed side means no `DT_Side` is set and the flip switch decides. On
boards with height areas, unlocked footprints without `DT_Height` are red.
Select rows (filter box helps), then:

- **Allowed side of the selected footprints** + **Apply**: writes `DT_Side`
  (`As in the settings` removes it) in one undo step.
- **Place by hand** / double click: the footprint hangs at the mouse pointer
  in the PCB editor (click drops, Escape cancels; needs KiCad 10).
- **Place selected**: places exactly those footprints (scope "selected").
- Right click: the same commands.

## 3. Sides and flipping

By default **every footprint stays on its side**. Flipping only happens if
the user allows it:

- Settings window, group **Sides**: **Allow flipping SMD footprints to the
  other side** (`"flip": true`) lets every SMD footprint of the scope change
  sides. Off by default.
- **Preferred side** (`"preferred_side"`: `top` (default), `bottom` or
  `none`): footprints that may lie on both sides go there. Each footprint on
  the other side costs `weights.side` (default 10, in mm of wire length), so
  it only goes there if it saves more than that or finds no room otherwise.
- Footprint field **`DT_Side`** (`top`, `bottom` or `both`; also `front`,
  `back`, `F.Cu`, `B.Cu`, `oben`, `unten`, `beide`) fixes the side of one
  footprint and wins over the switch. `DT_Side = bottom` moves a footprint of
  the scope to the bottom side even with flipping switched off. Set it like
  `DT_Height`: in the footprint properties or, better, on the symbol and
  then Update PCB from Schematic.
- **Through-hole footprints never flip** with the switch alone, only with
  their own `DT_Side` (`bottom` or `both`).
- Flipping needs **KiCad 10.0.6 or later** (the API command FlipItems). On
  older versions everything stays on its side and DenTiler says so, also for
  footprints whose `DT_Side` asks for the other side.

A flipped footprint is mirrored by KiCad (left/right) and then moved and
rotated, all in the same undo step. Locked footprints and footprints outside
the scope never change sides, whatever `DT_Side` says.

## 4. Settings

The button **Settings...** in the scope window of **Place footprints**, or
the action **DenTiler settings** (Tools > External Plugins), opens the
settings window. It writes `dentiler.json` in the KiCad
configuration directory, next to the version folder:

- Linux: `~/.config/kicad/dentiler.json` (Flatpak: `~/.var/app/org.kicad.KiCad/config/kicad/dentiler.json`)
- Windows: `%APPDATA%\kicad\dentiler.json`
- macOS: `~/Library/Preferences/kicad/dentiler.json`

All entries are optional; missing or invalid values get the default:

```json
{
  "language": "auto",
  "placement": {
    "grid": 0.5,
    "rotation_step": 90,
    "spacing": 0.5,
    "time_limit": 10,
    "seed": 1,
    "weights": {"wirelength": 1, "grouping": 0.3, "side": 10},
    "zone_net_weight": 0.2,
    "flip": false,
    "preferred_side": "top",
    "lead_length": 1.5
  }
}
```

`grid` and `spacing` in mm, `rotation_step` in degrees (`0` forbids
rotating), `time_limit` in seconds, same `seed` + same board gives the same result as long as the run finishes
before the time limit (the limit is wall-clock time).
`flip`, `preferred_side` and `weights.side`: see section 3. `lead_length`:
how far THT leads stick out on the other side, in mm (see section 7).
`language`: `auto` (follow KiCad / OS), `en`, `de`; the environment variable
`DENTILER_LANGUAGE` overrides it. A new language applies at the next start
of a DenTiler action.

## 5. Keep-out areas (footprints must stay out)

1. **Place > Add Rule Area** (Ctrl+Shift+K), draw the polygon.
2. In the rule area properties choose the **layers**: `F.Cu` keeps top-side
   footprints out, `B.Cu` bottom-side ones, both for both sides. Inner layers
   do not count. Through-hole footprints are kept out of every keep-out area,
   whatever its layers.
3. Tick **Keep out footprints**. Other keep-out ticks (tracks, vias, pads,
   copper pours) do not matter to DenTiler.

The courtyard of a placed footprint must not overlap the area; touching
its edge is allowed.

## 6. Placement rule areas (put a sheet or group here)

KiCad 9+ rule areas can carry a placement rule:

1. **Place > Add Rule Area**, draw the polygon, choose the layers (`F.Cu`/`B.Cu`).
2. In the properties, **Placement** section: tick **Enable placement rule**
   and choose the source:
   - **Sheet name**: the hierarchical sheet, e.g. `/Power/` or just `Power`
     (matches the full path or the last sheet name).
   - **Group**: the name of a PCB group (select footprints, Ctrl+G, give the
     group a name in its properties). Needs KiCad 10: the KiCad 9 API does
     not report groups, so group rules are ignored there.
   - Component class and design block are **not supported yet**; DenTiler
     reports "Rule area ...: component classes and design blocks are not
     supported yet."
3. Every footprint of that source must then lie **completely inside one** of
   the matching areas (several areas for the same source: any one is enough).
   The area's layers are **not** taken into account for this: footprints of
   the source on both sides are bound to it.

A placement rule area does **not** keep other footprints out. Add **Keep out
footprints** to the same area only if nothing else may go there, but then
also its own footprints are kept out; better use a separate keep-out area
around it. If the area is too small for its footprints they end up in
"Found no room for".

Sheets are normally resolved from the `.kicad_sch` next to the board (same
name as the board, in the project folder). Without it DenTiler falls back to
the sheet path KiCad stores in the footprint, which may be empty in some
KiCad versions.

## 7. Height restrictions

Heights need two things: areas with a maximum height and footprints that
know their height.

### Height areas on DT.MaxH.Top / DT.MaxH.Bot

1. **File > Board Setup > Board Editor Layers**: enable two user layers
   (e.g. `User.1`, `User.2`) and **rename** them exactly to `DT.MaxH.Top`
   (limits top-side footprints) and `DT.MaxH.Bot` (bottom side). The names
   are case-sensitive.
2. On that layer draw a **closed shape**: rectangle, circle or polygon. Open
   lines and arcs are ignored.
3. Put a **text on the same layer inside the shape** with the maximum height:
   `3mm`, `3,2 mm`, `120mil`, `0.1in` or just `4` (= mm). Several texts in one
   shape: the smallest height wins.
   Alternative: a rule area on that layer whose **name** is the height (`3mm`).

The area's height is the room above the board surface on that side.

### Footprint height DT_Height

Each footprint that may enter a height area needs the field **`DT_Height`**
with its height above the mounting surface, same units as above (`2.5mm`):

- In the PCB: footprint properties > Fields > **+** > name `DT_Height`, value `2.5mm`.
- Better in the schematic: add the field `DT_Height` to the symbol (or with
  the Symbol Fields Table for many at once), then **Update PCB from
  Schematic**; the field goes into the footprint. In the `.kicad_pcb` it
  appears as `(property "DT_Height" "2.5mm" ...)`.
- There is no separate height for the far side. The leads of a
  **through-hole** footprint must fit under the height areas of the **other**
  side: they count with the setting `lead_length` (default 1.5 mm).

Rules:

- A footprint with `DT_Height` <= the area's height may overlap the area.
- A footprint **without** `DT_Height` (or with an unreadable value) is kept
  **out of every height area** on its side. "Found no room" in a board full
  of height areas usually means missing `DT_Height` fields.
- Only areas of the footprint's own side are checked, plus, for through-hole
  footprints, the lead length against the areas of the other side.

## 8. Troubleshooting

| Symptom | Check |
| --- | --- |
| Buttons missing / "board cannot be read" | KiCad API enabled? PCB editor open? Restart KiCad after installing. |
| Error `no_board_outline` | Edge.Cuts outline closed? Arcs and lines must meet end to end. |
| "Found no room for" | Courtyards too big for the room left, keep-out/height areas, missing `DT_Height`, placement rule area too small, spacing too large. |
| "Time limit reached" | Raise `time_limit`. |
| Footprint not moved | Locked? Outside scope? Tracks at its pads? |
| Sheet rule ignored | Sheet name spelled as in the schematic? `.kicad_sch` next to the board with the same name? |
| Group rule ignored | KiCad 10? Group named exactly like the rule's source? |
| Footprint not flipped | Flipping switched on? THT needs `DT_Side`. KiCad 10.0.6+? Preferred side and `weights.side`: the other side must save more than that. Locked / outside scope? |
| Footprint flipped unexpectedly | Flipping on and the other side cheaper, or `DT_Side` set. Raise `weights.side` or switch flipping off. |
| "Found no room" for THT parts near a low area on the other side | `lead_length` larger than that area's height. |
| Wrong language | `language` in `dentiler.json` or `DENTILER_LANGUAGE`. |

Undo the whole placement with a single Ctrl+Z. For development a self-built
core can be used with the environment variable `DENTILER_CORE=/path/to/dentiler-core`.
