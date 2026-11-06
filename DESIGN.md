---
name: Agent sandbox
description: A disruption simulator for a small Kuala Lumpur town, drawn as a street under works and signed like a Malaysian road.
colors:
  guide-navy: "#102A4C"
  guide-navy-hover: "#1B3A63"
  guide-navy-ink: "#C9D6E8"
  roadworks-orange: "#F28C00"
  diversion-yellow: "#FFD200"
  closure-red: "#D3202F"
  ended-grey: "#9AA3AF"
  run-navy: "#102A4C"
  run-green: "#0B6B47"
  run-brown: "#8A5A2B"
  run-slate: "#5E6E86"
  map-ground: "#EDF0F2"
  road-surface: "#D4D9DF"
  lane-white: "#FFFFFF"
  paper: "#FFFFFF"
  ink: "#1A1A1A"
  ink-secondary: "#4A5260"
  ink-tertiary: "#6B7280"
  hairline: "rgba(16,42,76,.14)"
  board-edge: "rgba(16,42,76,.20)"
  field-border: "rgba(16,42,76,.30)"
  wash: "#EEF2F7"
  wash-strong: "#E9EEF5"
  wash-soft: "#F7F9FC"
  row-selected: "#F2F5FA"
  divider: "#E6EAF0"
  skeleton: "#E6EAF0"
  building-home: "#E3E7EB"
  building-work: "#DADFE7"
  building-shop: "#E8E2D9"
  building-public: "#DCE3EE"
  building-park: "#D3E4D0"
  building-tree: "#B9D3B4"
  upset-1: "#F3CBD3"
  upset-2: "#EAA9BD"
  upset-3: "#DD88AC"
  upset-4: "#CA699D"
  upset-5: "#B14D8E"
  upset-6: "#91357D"
  upset-7: "#6C2167"
typography:
  brand:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "19px"
    fontWeight: 650
    lineHeight: 1
    letterSpacing: "-0.005em"
  page-title:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 650
    lineHeight: 1.1
    letterSpacing: "-0.01em"
  sign-value:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "24px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.01em"
    fontFeature: "tnum"
  verdict:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.005em"
  state-title:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "19px"
    fontWeight: 650
    lineHeight: 1.25
  headline:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 650
    lineHeight: 1.25
    letterSpacing: "-0.005em"
  title:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 650
    lineHeight: 1.2
  body:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
  body-small:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  button:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 600
    lineHeight: 1
  label:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.1
  hint:
    fontFamily: "Familjen Grotesk, Segoe UI, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.4
  readout:
    fontFamily: "Fragment Mono, ui-monospace, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.3
    fontFeature: "tnum"
  readout-small:
    fontFamily: "Fragment Mono, ui-monospace, Consolas, monospace"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1
  voice:
    fontFamily: "Brygada 1918, Georgia, serif"
    fontSize: "19px"
    fontWeight: 400
    lineHeight: 1.38
rounded:
  xs: "4px"
  sm: "6px"
  md: "8px"
  lg: "12px"
  pill: "999px"
spacing:
  xs: "6px"
  sm: "12px"
  md: "16px"
  lg: "18px"
  xl: "24px"
components:
  sign-navy:
    backgroundColor: "{colors.guide-navy}"
    textColor: "{colors.lane-white}"
    rounded: "{rounded.lg}"
    padding: "9px 16px"
  sign-white:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "9px 12px 9px 14px"
  sign-verdict:
    backgroundColor: "{colors.guide-navy}"
    textColor: "{colors.lane-white}"
    typography: "{typography.verdict}"
    rounded: "{rounded.lg}"
    padding: "14px 18px"
  guide-sign-link:
    backgroundColor: "{colors.guide-navy}"
    textColor: "{colors.lane-white}"
    rounded: "{rounded.lg}"
    padding: "12px 18px"
  guide-sign-link-hover:
    backgroundColor: "{colors.guide-navy-hover}"
  card-quiet:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "16px 18px"
  button-primary:
    backgroundColor: "{colors.guide-navy}"
    textColor: "{colors.lane-white}"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0 18px"
    height: "40px"
  button-primary-hover:
    backgroundColor: "{colors.guide-navy-hover}"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0 14px"
    height: "36px"
  button-secondary-hover:
    backgroundColor: "{colors.wash}"
  button-small:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "30px"
  button-quiet:
    textColor: "{colors.guide-navy}"
    typography: "{typography.button}"
    rounded: "{rounded.sm}"
    padding: "0 6px"
  button-play:
    backgroundColor: "{colors.guide-navy}"
    textColor: "{colors.lane-white}"
    rounded: "{rounded.pill}"
    size: "54px"
  button-play-hover:
    backgroundColor: "{colors.guide-navy-hover}"
  button-step:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    size: "38px"
  button-outline:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "8px 10px"
    height: "30px"
  button-outline-pressed:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.lane-white}"
  button-on-navy:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.guide-navy}"
    rounded: "7px"
    padding: "10px 14px"
  button-on-navy-hover:
    backgroundColor: "{colors.wash-strong}"
  icon-button:
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.sm}"
    size: "32px"
  chip-jump:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "5px 10px 5px 6px"
    height: "28px"
  chip-jump-hover:
    textColor: "{colors.guide-navy}"
  nav-item:
    textColor: "{colors.guide-navy-ink}"
    rounded: "{rounded.sm}"
    padding: "9px 10px"
  nav-item-active:
    textColor: "{colors.lane-white}"
  text-field:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "38px"
  number-stepper:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.readout}"
    rounded: "{rounded.sm}"
    height: "38px"
  select-field:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "7px 28px 7px 10px"
    height: "32px"
  segmented-choice:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "9px 11px"
    height: "34px"
  segmented-choice-pressed:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.lane-white}"
  radio-card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "12px 14px"
  radio-card-selected:
    backgroundColor: "{colors.wash-soft}"
  note-info:
    backgroundColor: "{colors.wash-soft}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "12px 14px"
  note-warning:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "12px 14px"
  status-complete:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.guide-navy}"
    rounded: "{rounded.pill}"
    padding: "5px 9px"
  status-running:
    backgroundColor: "{colors.guide-navy}"
    textColor: "{colors.lane-white}"
    rounded: "{rounded.pill}"
    padding: "5px 9px"
  status-stopped:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "5px 9px"
  status-failed:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.lane-white}"
    rounded: "{rounded.pill}"
    padding: "5px 9px"
  table-row-selected:
    backgroundColor: "{colors.row-selected}"
  tooltip:
    backgroundColor: "{colors.guide-navy}"
    textColor: "{colors.lane-white}"
    rounded: "{rounded.md}"
    padding: "7px 10px"
  toast:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.lane-white}"
    rounded: "{rounded.md}"
    padding: "10px 14px"
  badge:
    textColor: "{colors.ink-secondary}"
    typography: "{typography.readout-small}"
    rounded: "{rounded.xs}"
    padding: "3px 5px"
---

# Design System: Agent sandbox

## Overview

**Creative North Star: "The Street Under Works"**

The screen reads like a Malaysian street with roadworks on it. The town map fills the screen and is the loudest thing on it. The information the planner needs most sits on road signs laid over the map: deep navy guide-sign plates with a white inset keyline for the town's current state, and a white regulatory-style sign for time and speed. Disruptions are drawn the way real works are signed: an orange diamond, a red closure roundel, yellow-and-black barrier boards, chevron strips. Everything else (the residents panel, the time bar) is a quiet white card, so the map and its signs carry the colour.

The system is light only. It is built for a laptop, a projector and printed report screenshots, so contrast comes from navy on white and from a cool pale ground, never from a dark theme. The layout is dense but calm: one map, a row of signs along the top, one side panel, one time bar. The words on screen are plain and everyday, and every number shown is one the simulation computed.

Three typefaces each have one job. Familjen Grotesk runs the interface. Fragment Mono is kept for readouts and measurements (times, steps, counts, keys). Brygada 1918 italic is kept for residents' own words, so a quote always looks like a person talking.

The owner rejected big condensed display numbers as "comic". Numbers on signs are set in the interface face at a modest size (24 to 26px, weight 600).

The same world now runs four pages: Runs (a table of every run), New run (one screen: the map editor plus a settings panel), the run viewer (now also live while a run is going) and Compare. Map pages keep the full-screen stage; list pages sit on the same pale ground in white cards under the same navy band.

Owner decisions recorded on 6 Nov 2026:
- **Laptop only.** Design and review at about 1280 to 1440px wide and on a projector. Narrow and phone widths are out of scope.
- **Runs home is a table, not cards.** Tick 2 to 4 finished runs to compare, rename in place, reuse a run's settings.
- **New run is one screen.** The map editor fills the stage, the settings sit in the right panel, and Run sits at the bottom of that panel.
- **Live run.** While a run is going, the viewer shows a live map that fills in as each quarter-day finishes. Stop sits apart from the other controls. Stopped runs can be replayed but not compared.
- **Run identity on Compare uses the road-sign set:** navy, expressway green, tourist-sign brown and slate, each always paired with a line style (solid, dashed, dotted, dash-dot) and a direct label.
- **Errors keep the Works-Only Rule.** They are ink, a 2px ink edge and an alert icon with words that say what went wrong and how to fix it, never roadworks red. "Working" states use navy chevrons, not orange.
- The dashed "Prototype · show state" box on some prototype pages is a testing tool, not part of the design.

**Key Characteristics:**
- The map owns the screen; the information panels never compete with it.
- Navy guide-sign plates with a white inset keyline carry the headline state.
- Roadworks colours (orange, yellow, red) appear only on disruptions.
- Upset is always the 7-step magenta scale, from calm pink to very-upset plum.
- Three typefaces, one job each: interface, readout, resident voice.
- Light only. Soft, navy-tinted lift under floating pieces; no dark mode.
- Errors and warnings speak in ink; work in progress moves in navy chevrons.
- Compared runs wear real road-sign colours, always with a line style and a name beside the line.

## Colors

A cool, pale road-map ground with navy signage, a strictly fenced roadworks set, a single magenta scale for how upset people are, and four road-sign colours kept for telling compared runs apart.

### Primary
- **Guide-Sign Navy** (guide-navy): the colour of Malaysian expressway guide signs. Used for the header band, the distance sign (town state), the play button, the primary button, the Compare verdict sign, the guide-sign link in empty states, the "Running" status, progress chevrons, checked boxes and switches, the selected-resident label and ring on the map, the selected route, tooltips, the timeline playhead and the "worst moment" chip. It is also the focus-ring colour and the text selection colour. Hover deepens it to guide-navy-hover.
- **Sign Ink Blue** (guide-navy-ink): secondary text on navy, such as sign labels, "of 100" units, the verdict's label and footnote, the run settings line and inactive nav items.

### Secondary (disruptions only)
- **Roadworks Orange** (roadworks-orange): construction. The diamond sign, the tint on a building under works, the slowed-road area around it in the map editor (20%, with the site itself at 45%), and the construction strip on the timeline (with black chevrons).
- **Diversion Yellow** (diversion-yellow): road closure. The barrier boards at each end of a closed road (yellow with black chevrons), a 38% yellow tint over the closed road tiles (the viewer adds faint ink hatching while the closure is on), and the closure strip on the timeline. Closed roads are never tinted orange: orange is construction only.
- **Closure Red** (closure-red): the no-entry roundel in the middle of a closed road, the red-on-white stripes of a roadblock board, and the roadblock strip on the timeline.
- **Ended Grey** (ended-grey): the roundel ring once a closure has ended.
- On charts (the Compare chart, a resident's upset chart) the time a disruption was on may be shaded in its own works colour at 8 to 10% opacity. On Compare this only happens when every picked run has the same disruptions; otherwise a line says why there is no shading.

### Tertiary (upset scale)
- **Upset 1 to 7** (upset-1 to upset-7): the CARTO Magenta sequential scale. Residents' dots and home tiles are coloured by interpolating along it; the map-key ramp shows all seven steps from "Calm" to "Very upset". Upset-4 tints the area under the index line on the timeline (16% opacity) and is the sample swatch for homes in the map key; upset-6 draws a single resident's upset line.

### Run identity (Compare only)
Each picked run takes the next slot in this order, and each slot is fixed to a line style:
- **Run Navy** (run-navy), solid line: the guide-sign navy.
- **Expressway Green** (run-green), dashed line (7 on, 4 off).
- **Tourist-Sign Brown** (run-brown), dotted line (2 on, 3 off).
- **Sign Slate** (run-slate), dash-dot line (9, 3, 2, 3).

These four colours are used for run lines, their direct labels and leader lines, the line-key swatch next to a picked run, and the swatches in the chart tooltip. Nowhere else.

### Neutral
- **Map Ground** (map-ground): the page and map background, a cool pale grey.
- **Road Surface** (road-surface): road tiles on the map, the empty part of a strength slider and an off switch.
- **Lane White** (lane-white): the dashed lane markings down the middle of every road, and the inset keyline on navy signs.
- **Paper** (paper): the white sign, the side panel, the time bar, cards, fields, popovers.
- **Ink** (ink): main text, the white sign's keyline, outline and secondary buttons, the pressed speed or choice button, the toast, the failed status, error edges and messages, and the black edges and chevrons of disruption signs.
- **Ink Secondary** (ink-secondary) and **Ink Tertiary** (ink-tertiary): explanations, meta lines, hints, timestamps and axis labels, in that order of importance.
- **Hairline** (hairline): a navy-tinted line for panel dividers, chip borders, the info note's edge and the edge of popovers.
- **Board Edge** (board-edge): the 1px edge of a flat board (the cards on Runs and Compare, the New run settings panel, and the viewer's side panel and time bar). Stronger than a hairline so a board holds its shape without a shadow, weaker than a field border so it never reads as a control.
- **Field Border** (field-border): a stronger navy-tinted line for text fields, steppers, selects, radio cards and disruption items, so things you can type into or pick read as controls. Hover takes it to navy at 50%.
- **Wash** (wash): the hover fill on secondary buttons, icon buttons, stepper buttons and step buttons, and the background of inline code.
- **Wash Strong** (wash-strong): the hover fill on the white on-navy button.
- **Wash Soft** (wash-soft): the info note, a selected radio card, the empty disruption list, and table row hover.
- **Row Selected** (row-selected): a row ticked for comparison in the runs table.
- **Divider** (divider): lines between table rows and picker items, and the empty track of a progress bar.
- **Skeleton** (skeleton): loading placeholders, shimmering towards a lighter #F1F3F6.
- **Building tints** (building-home, building-work, building-shop, building-public, building-park, building-tree): near-neutral tile colours for the kinds of building, kept pale so upset shading and disruption signs stand out.

### Named Rules
**The Works-Only Rule.** Orange, yellow and red mean a disruption, and nothing else. Never use them for buttons, warnings, errors, progress, emphasis or decoration.

**The Ink Alarm Rule.** Errors and warnings are drawn in ink: a 2px ink edge on the field (or a 1.5px ink keyline on a note), an alert icon, and words that say what went wrong and how to fix it. Work in progress is navy chevrons. Neither ever borrows a roadworks colour.

**The One Scale for Upset Rule.** Upset is always shown on the 7-step magenta scale. Never show upset with a traffic-light scale or with the roadworks colours.

**The Road-Sign Run Rule.** On Compare, runs are told apart by navy, green, brown and slate in that order, and each colour always comes with its line style and a direct label at the line's end. Colour is never the only clue, and these colours never mean anything else.

**The Quiet Card Rule.** Panels, the time bar, cards and popovers are white and quiet: cards, the New run panel and the viewer's panel and time bar with a board edge, popovers with a hairline edge. Navy plates are kept for the header, the headline state (the town-state sign, the Compare verdict) and the one way forward in an empty state, so the map stays the loudest thing on screen.

## Typography

**Interface Font:** Familjen Grotesk (with Segoe UI, system-ui, sans-serif)
**Readout Font:** Fragment Mono (with ui-monospace, Consolas, monospace)
**Voice Font:** Brygada 1918 italic (with Georgia, serif)

**Character:** A friendly, slightly narrow grotesk that sits naturally on a road sign, a plain monospace for anything measured, and a warm book serif in italic that makes each quote sound like a person rather than the app.

### Hierarchy
- **Brand** (650, 19px, line-height 1): the product name in the header band, after a 28px white-outlined mark.
- **Page title** (650, 26px, 1.1): the title of a list page ("Runs", "Compare runs"), followed by a mono count ("9 runs", "4 picked").
- **Sign value** (600, 24px, line-height 1, tabular figures): the numbers on the distance sign. The day on the white sign uses the same style at 26px. Values have a fixed minimum width so the sign does not jump as numbers change; the unit follows in 12px regular ("of 100").
- **Verdict** (600, 20px, 1.3): the one-sentence result on the Compare verdict sign, up to 60 characters a line.
- **State title** (650, 19px, 1.25): the heading of an empty state ("No runs yet").
- **Headline** (650, 17px, 1.25): panel and card titles ("What residents decided", "New run", "Side by side").
- **Title** (650, 14px, 1.2): sub-sections inside a panel ("How upset they were", "The town", "Developer options"). Popover titles use 650 at 15px.
- **Body** (400, 15px, 1.45): the page default and text typed into fields.
- **Body small** (400, 13px, 1.45): the explanation under a quote, map-key entries, memory text, radio-card descriptions.
- **Button** (600, 14px): buttons; small buttons use 13px.
- **Label** (500, 13px): field labels, sign labels, chips, segmented choices, the resident finder; buttons on the white sign use 600 at 13px. Table headings and status badges use 500 at 12px.
- **Hint** (400, 12px, 1.4, ink-tertiary): the line under a field; error messages replace it at 600, 13px in ink.
- **Resident name** (600, 14px, 1.25): the "Resident N does X" line on each decision; run names in the picker use the same.
- **Readout** (Fragment Mono 400, 12px, tabular): timestamps ("Day 6, morning"), the quarter-day and step readout, run settings lines, the New run summary, the live run line, the "made" time, speed buttons, counts next to titles, stepper values (14px).
- **Readout small** (Fragment Mono 400, 11px): chart axis labels (10px), keyboard keys, badges, the settings line under a run name, the map-key ramp ends. Uppercase with 0.05 to 0.1em tracking is used only on data labels in mono: the part of day ("MORNING"), memory types ("NOTICED"), resident trait names, and the "Made-up residents" tag.
- **Voice** (Brygada 1918 italic 400, 19px, 1.38): residents' own words, always inside curly quotes.

### Named Rules
**The Three Voices Rule.** Familjen Grotesk speaks for the app, Fragment Mono for measurements, Brygada 1918 italic only for residents. Never set app copy, headings or numbers in Brygada, and never set a resident's words in the grotesk.

**The Modest Number Rule.** Numbers stay at sign size (no larger than about 26px) in the interface face. Never use big condensed display numerals.

## Layout

Design target: a laptop screen about 1280 to 1440px wide, and a projector. Every page is designed and reviewed at those widths. Narrow and phone widths are not a requirement.

Every page sits under the same 64px navy header band: the brand on the left, then nav links (Runs, New run, Viewer, Compare), and the "Made-up residents" tag on the far right when the backend uses made-up residents. The Viewer link appears once a run has been opened.

**Map pages (run viewer, New run).** A full-screen stage under the band. The map is a canvas filling the stage behind everything else; the map grid is scaled to fit the space left between the top row of signs, the side panel and (in the viewer) the time bar, and centred in it. Floating pieces sit 16px in from the stage edges. The top row is laid out left to right with a 12px gap. The side panel is 448px wide on the right, running from 16px below the band to 16px from the bottom (in the viewer it starts 12px below the signs); the viewer's time bar runs along the bottom from 16px on the left to the panel's edge.

**New run.** The top row holds the tool sign and the hint line. The settings panel is a white card with three parts: a header (title and one-line purpose), a scrolling middle (name, who decides, the town, disruptions, developer options, with 18px between sections and 12px inside them) and a fixed footer with the mono summary line and a full-width Run button (46px tall, 15px text). Paired fields sit two to a row with a 12px gap.

**List pages (Runs, Compare).** A centred column up to 1240px wide with 28px top, 24px side and 64px bottom padding, and 18px between blocks. The page head lines up the page title, its mono count and, on the right, the page's actions. Compare splits into a 340px picker on the left and the results column on the right, 18px apart, with 14px between results blocks.

Inside cards the padding is 16 to 18px; card headers have 12px below them and a hairline rule; table cells have 12px padding; decision entries are separated by 14px of padding and a light divider; chips sit 6px apart. Spacing values in use are 6, 12, 16, 18 and 24px, with smaller one-off gaps inside components.

The React build has no narrow layouts (the prototype's collapse at 1120px was not carried over). The side panel is `clamp(384px, 30vw, 448px)` wide, so the map keeps its room at 1280px.

## Elevation & Depth

Two kinds of surface. Signs are plates mounted over the street: rounded, keylined and lifted on a soft, navy-tinted shadow. Boards are laid flat on the ground: the cards on Runs and Compare, the New run settings panel, and the viewer's side panel and time bar have no shadow at all, only a 1px board edge and a tight 6px corner, so the page reads as worked-on sheets rather than floating tiles, and the signs are the only things that stand up. Nothing stacks more than one level, except popovers, the tooltip and the toast which use the same lift. Notes, fields, radio cards and disruption items inside a board are flat and drawn with keylines only.

### Shadow Vocabulary
- **Lift** (`box-shadow: 0 1px 2px rgba(16,42,76,.10), 0 8px 22px rgba(16,42,76,.12)`): every floating piece: signs, the simulator-off banner, the map key and other popovers, tooltip and toast. Never on a board.
- **Hairline edge** (`box-shadow: inset 0 0 0 1px rgba(16,42,76,.14)`): combined with Lift on popovers (the map key, run details, the resident finder) to give them a crisp edge.
- **Board edge** (`border: 1px solid rgba(16,42,76,.20)`, no shadow): the cards on Runs and Compare, the New run settings panel, and the viewer's side panel and time bar.
- **Sign keyline** (`box-shadow: inset 0 0 0 2px #fff` inside a 4px navy border): the white inset keyline of a guide sign, the verdict sign and the guide-sign link. The white sign (and the simulator-off banner) uses the reverse, a 1.5px ink keyline inside a 4px white border.
- **Primary keyline** (`box-shadow: inset 0 0 0 2px navy, inset 0 0 0 3.5px #fff, 0 2px 6px rgba(16,42,76,.22)`): the primary button's white keyline and small drop.
- **Play ring** (`box-shadow: inset 0 0 0 3px navy, inset 0 0 0 5px #fff, 0 2px 6px rgba(16,42,76,.25)`): the play button's keyline and small drop.
- **Map plate shadow** (canvas: rgba(16,42,76,.28), blur 4, offset 1.5px down): under disruption signs, number tags and the selected-resident label on the map; removed when a disruption has not started yet.

### Named Rules
**The Mounted Plate Rule.** Shadows are always soft and navy-tinted. A sign, or a popover floating over everything, gets Lift; a board resting on the ground gets none, only its edge. Nothing gets a hard or offset shadow.

## Shapes

Corners are gently rounded, and the corner says what kind of thing it is: 4px for keys, badges, checkboxes, skeleton blocks, number tags on the map and focus rings; 6px, the working corner, for everything on or inside a board: the boards themselves (cards, the New run panel, the viewer's panel and time bar), popovers, all buttons including the primary and icon buttons, fields, steppers, selects, segmented choices, radio cards, notes, disruption items, the inline confirm, the hint line, nav items, the speed switch and the disruption number, so nothing inside a board is rounder than the board; 8px for the run plate, tooltips and toasts; 12px for road signs only (the guide signs, the white sign, the verdict, the guide-sign link, the simulator-off banner). The jump from 6px to 12px is what tells a sign from a board. Chips, status badges, switches and the play and step buttons are fully round.

Edges are drawn with keylines rather than heavy borders: a 2px white line inside navy plates (and a 2px white rule along the bottom of the header band), a 1.5px ink line on outline and secondary buttons, segmented choices, checkboxes, the white sign and warning notes, a 1px field border on controls you type into or pick, a 1px board edge on cards and the side panels and time bar, and a 1px navy-tinted hairline on chips. A selected thing gets a 2px navy edge; a thing with an error gets a 2px ink edge. Disruption signs on the map follow real sign shapes: a rotated square diamond with a double ink border, a circular roundel with a bar, and a rounded rectangular board with diagonal stripes. An ended disruption turns white and gets a black diagonal slash; one that has not started is drawn faded at 45%.

Diagonal hatching means "not there yet": the 45° navy hatch on the part of the timeline that has not run, and the light grey hatch inside the Waiting and Invalid status badges.

## Components

### Signs (signature component)
Road signs laid over the map. They are the system's main way to show headline state.
- **Navy guide sign:** navy fill, 4px navy border with a 2px white inset keyline, 12px radius, Lift. Holds the town state as label-and-value rows divided by thin white rules (35% opacity), with the magenta ramp at the end.
- **White sign:** white fill, 4px white border with a 1.5px ink inset keyline, 12px radius, Lift. Holds the day and part of day and the map key button in the viewer, and the tool picker in the map editor. (The speed switch moved to the time bar, next to play.)
- **Run plate:** in the header band, a 2px white outline at 8px radius holding the run name (600, 15px) and its settings in readout type. It is a button: it opens the run details popover. An unnamed run is already called after its setup, so its second line gives its length, residents and map instead.
- **Run details popover:** a white popover under the run plate, 440px wide: the run name with a small Rename button (which turns into a name field and Save name), then label-and-value pairs in two columns (residents and their source, seeds, length, who decided and the model, each disruption with its timing and strength, the AI replies line for runs with a decider, the run ID in mono), and small Reuse settings and Compare with another run buttons under a divider. Esc closes it and puts focus back on the plate; a click outside also closes it.
- **Worst-block label:** at the peak (and after "Worst moment"), a dashed navy outline (6 on, 4 off, 2.5px) round the block whose residents are most upset on average, with a small navy sign label above it naming the nearest disruption ("Most upset: homes near the road closure"). Blocks where two or more residents live are preferred, so one person does not decide it.
- **Verdict sign (Compare):** a navy guide sign at full column width: a Sign Ink Blue label ("Disruption index, averaged over the run"), the verdict sentence in the verdict style naming the worst and calmest run with their averages, and a one-line Sign Ink Blue footnote saying what the index means.
- **Guide-sign link (empty states):** a navy guide sign that is a link: a 26px turn-arrow icon and a short destination in 600 at 18px ("Set up your first run"). Hover deepens the navy. It is the single way forward from an empty page.

### Buttons
- **Primary:** navy fill, white text (600, 14px), 6px radius, at least 40px tall, 18px side padding, with a white inset keyline (the primary keyline shadow). Hover deepens to guide-navy-hover with the same keyline. One per screen: "New run" on Runs, "Run" at the foot of the New run panel (full width, 46px). Disabled stays navy at 45% opacity; while working it says what it is doing ("Starting the run…") with a progress cursor.
- **Secondary:** white, 1.5px ink inset line, 6px radius, at least 36px tall, 600 14px ink text; hover fills with wash. Used for "Compare", "Try again", "Clear search". A link styled as a button that is not available yet uses aria-disabled at 45% opacity and explains itself in a toast when pressed.
- **Small:** the secondary button at 30px tall, 10px padding and 13px text, often with a 15px icon: "Open", "Watch", "Move", "Remove", "Save", "Change and clear".
- **Quiet:** navy, underlined text with a 3px offset, no box, 600 weight; hover gives a wash fill. For the softer of two choices ("Cancel", "Keep the current town") or a fix inside a message ("Use 40").
- **Stop:** a secondary button with a filled ink square icon ("Stop run"). It always stands apart from other controls (at least 28px from its neighbours) so it is never pressed by mistake.
- **Play:** a 54px navy circle with a white inset ring; hover deepens the navy. The icon swaps between play and pause.
- **Step back and forward:** 38px circles with a 1.5px ink ring; hover fills with wash.
- **Outline button** (on white surfaces): 1.5px ink border, 6px radius, at least 30px tall. When pressed or expanded it fills with ink and the text turns white.
- **Speed switch:** a segmented group of outline buttons in readout type with shared borders; the selected speed is filled with ink. It sits right after step forward in the time bar, so play and speed are found together. Keys 1 to 4 set it from anywhere on the page, the timeline included.
- **On-navy button** ("Export data"): white fill, navy text and icon, 600 at 14px; hover goes to wash-strong.
- **Icon button:** a 32px square with 6px radius, ink-secondary icon; hover gives a wash fill and ink icon. Always has a label for screen readers and a tooltip title ("Rename", "Reuse these settings").
- **Text link button:** navy, 600 at 13px, underlined with a 3px offset ("Show 16 later reactions", "Follow live").
- **Focus:** a 2px navy outline offset by 2px on every control; on navy surfaces the outline turns white.

### Chips
- **Jump chip:** a white pill with a hairline border, a 16px disruption sign icon and a label ("Construction · day 3"). Hover turns the border and text navy. The "Worst moment" chip is navy-outlined at rest, and only appears once a run is complete.
- **Made-up residents tag:** a white pill on the navy band with navy uppercase readout text. It marks that the backend is using made-up test residents, not ones copied from the survey.
- **Badge:** a small outlined rectangle in readout type (4px radius) for facts about a decision ("AI needed 2 tries"). A navy-outlined variant marks a "Later" reaction.

### Run status badges
A pill (500, 12px, 5px 9px) with a 12px icon and a word, sometimes with a mono count. Each status has one look, and a "why" line underneath (400, 12px, ink-secondary, up to 34 characters wide) when there is something to explain.
- **Waiting:** a light grey hatch inside a 1px ink-tertiary edge, clock icon. "Starts when the run before it finishes."
- **Running:** navy fill, white text, clock icon, the count in mono ("37 of 120"), with a small chevron progress bar beside it.
- **Complete:** white with a 1.5px navy edge and navy text, tick icon.
- **Stopped:** white with a 1.5px ink edge, slashed-circle icon, "after 52 of 120". "Can be replayed, can't be compared."
- **Failed:** ink fill, white text, alert icon, with the plain reason underneath.
- **Invalid:** a light grey hatch inside a 1.5px ink edge, alert icon, with the reason it is left out of comparisons.

### Progress chevrons
Work in progress is a navy bar with moving white chevron stripes (white at 28%, 6px gaps and 3px stripes at 120°, sliding 24px every 1.2s) on a divider-coloured track with a hairline edge. Sizes: 12px tall with 6px radius by default, 6px by 90px beside a Running badge, 8px in the live run row. The width grows with a 0.3 to 0.4s ease-out. The motion stops under reduced-motion settings; the bar still shows how far along it is.

### Loading skeletons
While a list loads, the real table frame and its headings are drawn, and each cell holds a skeleton block in the shape of what will arrive (a name and settings line, a pill for the status, short bars for numbers), 4px radius, shimmering from skeleton to #F1F3F6 over 1.4s. The count reads "Loading runs…" and the table is marked busy. The shimmer stops under reduced-motion settings.

### Cards / Containers
- **Corner Style:** 6px (cards, the New run panel, the viewer's panel and time bar).
- **Background:** white.
- **Shadow Strategy:** none. A card is a board laid flat on the ground (see Elevation & Depth).
- **Border:** a 1px board edge; inside, sections are divided by 1px hairlines.
- **Internal Padding:** 16px top, 18px sides and 12px bottom for headers (with a hairline under them); 16 to 18px for bodies.

### Decision entry
One button per resident decision in the side panel: the resident's dot (their current upset colour with a navy ring), "Resident N does X" (600, 14px), the quote in the voice style, a plain explanation in body small ink-secondary, and a meta line ("Upset 3 of 10 · after a disruption started") in 12px ink-tertiary with middle-dot separators. Hover underlines the resident line in navy. The resident view reuses the same parts as reaction rows, with the timestamp in readout type on the right.

### Inputs / Fields
Every field is a label (500, 13px, ink) above the control and, where useful, a hint below it (400, 12px, ink-tertiary), 6px apart. Optional fields say so in the label ("Name (optional)").
- **Text input:** white, 1px field border, 6px radius, 38px tall, 15px body text, 10px side padding. Hover darkens the border; focus gives a 2px navy outline 1px out and a navy border. A meaningful placeholder may show the default that will be used (the auto name).
- **Number stepper:** a 38px box with the field border: a 36px minus button, the value centred in mono 14px with tabular figures, and a 36px plus button, separated by hairlines. Buttons hover to wash. Focus inside the box outlines the whole stepper. Units and ranges go in the hint ("1 to 200", "120 quarter-days").
- **Select:** the text-input shape with a drawn ink-secondary chevron on the right.
- **Resident finder:** a small 32px button with a field border ("Choose…" or "Resident 6") and its label before it, opening a listbox popover (190px wide, up to 300px tall). Arrow keys only move the highlight (wash fill, navy text); Enter, Space or a click picks, so the map never jumps while someone is still looking. The resident on show is in 650 weight with a navy tick.
- **Range (strength):** a 6px track, navy up to the value and road surface after it, with a 20px white thumb ringed in 2px navy. The value sits to the right in mono 13px with a word ("0.80 · severe"), and the same word is read to screen readers.
- **Segmented choice:** a row of buttons inside a 1.5px ink border at 6px radius, separated by 1.5px ink lines, 500 13px, at least 34px tall; the chosen one fills with ink. A small mono suffix may follow the word at 75% opacity ("Standard 41×31").
- **Radio cards ("Who decides"):** stacked 6px-radius cards with a 1px field border, 8px apart. Each has an 18px ring, a title (600, 14px), a description (13px, ink-secondary) and a cost line in mono 12px ink-tertiary ("Instant · free", "About 1½ to 3 minutes · a few cents"). Hover turns the edge navy; the chosen card gets a 2px navy edge, a wash-soft fill and a navy dot in its ring. Arrow keys move between cards. An unavailable card fades to 50% and says why inside it in bold, with how to fix it.
- **Checkbox:** an 18px square, 4px radius, 1.5px ink edge; ticked it fills navy with a white tick. Disabled at 40%, with the reason given nearby or in its title.
- **Switch:** a 38 by 22px pill track, road surface when off and navy when on, with a 16px white knob that slides in 0.15s. The label (500, 14px) sits on the left with a 12px ink-tertiary explanation under it.
- **Disclosure:** a hairline rule above, then a summary in 650 14px with a small ink-secondary chevron that turns from right to down, and a quiet note after it ("for testing the app, not for studies"). Used for Developer options, kept closed by default.
- **Error:** the control's edge becomes a 2px ink line. The hint is replaced by the message: a 15px alert icon, then what went wrong in 600 13px ink, then how to fix it in 400 ink-secondary, sometimes with a quiet fix button ("Use 40"). Pressing Run with a problem moves focus to the first bad field and a toast says "Fix the marked field before running."

### Inline confirm
When a change would throw work away (changing the map seed or size clears the placed disruptions), a box appears in place under the control instead of a dialog: 6px radius, a 1.5px ink keyline, the consequence in bold ("Changing the map size clears your 3 disruptions.") with the reason after it, then a small button for the change ("Change and clear") and a quiet button to back out ("Keep the current town"). Focus moves to it.

### Notes
- **Info note:** wash-soft fill, hairline edge, 6px radius, 12px 14px padding, a 20px info icon then 14px text. For advice ("Before trusting a small difference, repeat each run with two or three other residents seeds…").
- **Warning note:** white with a 1.5px ink keyline, an alert icon, a bold first sentence that names the problem and plain text after it that says what it means. For "These runs differ in more than their disruptions", and the simulator-off message inside the New run panel.

### Simulator-off banner
Shown at the top of a list page when the backend cannot be reached: a white sign (4px white border, 1.5px ink keyline, Lift, 12px radius) with a 26px plug icon, a bold title ("Can't reach the simulator"), a plain sentence saying how to start it and that the user's runs are safe, and a "Try again" secondary button on the right. Trying again shows "Trying…" and a toast if it still fails. On New run the same message is a warning note in the panel, the set-up is kept, and Run is disabled.

### Empty states
Centred in the card with 56px padding: a state title, one or two plain sentences (ink-secondary, up to 52 characters a line) saying why there is nothing and what to do, and, when there is one obvious next step, the guide-sign link. A search with no match names the search and offers a "Clear search" secondary button. On Compare with fewer than two runs ticked, the results column says "Pick at least two finished runs" with no link. An empty disruption list is a wash-soft box with a sentence that also says a run with none is a useful baseline.

### Toast
An ink box at 8px radius, white 500 text at 14px, near the bottom centre; fades in and out over 0.2s and stays 2.8 to 3.2s. A toast that offers Undo ("Construction removed." then an underlined white "Undo") stays 5s. Toasts confirm what just happened ("Renamed to …", "Construction 3 placed. Set its strength and timing on the right.") and explain refused actions ("You can compare up to 4 runs at once.").

### Tooltip
A navy box at 8px radius, white label with a Sign Ink Blue readout line underneath. In the map editor it explains a refused spot ("Can't place here" then the reason) and may wrap to 340px. On the Compare chart it lists each run's value at that moment with its colour swatch.

### Navigation
Header nav links are Sign Ink Blue text (500, 15px) at 6px radius. Hover goes white with an 8% white wash. The current page is white with a 2px white underline drawn inside the item. The brand (mark and name) links to Runs.

### Runs table (Runs home)
One card holding a toolbar and the table.
- **Toolbar:** a 280px search field ("Find a run by name") on the left; on the right a tiny hint that changes as runs are ticked ("Tick 2 to 4 finished runs to compare them", "Tick one more finished run", "3 picked") and the Compare button, which reads "Compare 3 runs" once 2 to 4 are ticked.
- **Columns:** tick box, Run, Status, Decided by, Disruptions, Worst, Made, actions. Headings are 500 12px ink-secondary, sticky, with sortable ones (Run, Worst, Made) carrying a small up, down or both-ways chevron; the sorted one turns ink.
- **Rows:** 12px cell padding with divider lines. The run name is 600 15px ink and a link (navy and underlined on hover) with its settings line in mono 11px ink-tertiary beneath. Disruptions are shown as their 16px signs (or "None"). Worst is right-aligned with tabular figures and a tiny "of 100"; a dash when there is no finished result. Made is mono 12px. Hover fills the row wash-soft; a ticked row is row-selected.
- **Picking:** only complete runs can be ticked; the others' boxes are disabled with the reason as their title. A fifth tick is refused with a toast.
- **Actions:** a small "Open" button ("Watch" for a running run, which opens the live viewer), an icon button to rename and an icon button to reuse the settings in New run.
- **Rename in place:** the name turns into a 34px text field with a small Save and a quiet Cancel. Enter saves, Escape cancels, and a toast confirms the new name.

### Map editor (New run)
- **Tool sign:** a white sign with the word "Place" (600, 13px) and a segmented group of four tools, each with its icon: Select (pointer), Roadblock, Road closure and Construction (their own 16px signs). The chosen tool fills with ink.
- **Hint line:** beside the tool sign, a translucent white box (6px radius, hairline edge, up to 520px) set in the interface face (400, 13px, ink-secondary; it is instructions, not a readout), with a bold lead ("Road closure:") and the next step ("now click where it ends, on the same straight road. Esc to cancel."). When a click is refused it switches to a white box with a 1.5px ink keyline and says why and what to do instead. It is announced to screen readers.
- **Placement outlines:** under the pointer (or the keyboard cursor), a spot that would work gets a 2px solid navy square; a refused spot gets a 2px dashed ink square, a not-allowed cursor and the tooltip with the reason. While drawing a closure, the tiles between its start and the pointer show as small navy squares when the line is allowed and grey (#8A919C) squares when it is not, and the start tile keeps a navy outline. The keyboard cursor is a 2.5px navy square just outside the tile; arrow keys move it (Shift moves five) and Enter places.
- **Number tags:** each placed disruption gets a 15px navy rounded square (4px) with its number in white mono 10px, up and to the right of its sign, with the map plate shadow. The same number appears on its item in the panel.
- **Selected disruption:** a dashed navy rectangle (5 on, 4 off) drawn around all its tiles.
- **Slowed-road area around construction:** the road tiles within a diamond-shaped reach of the building are tinted roadworks orange at 20%, and the building itself at 45%. The reach grows with strength (1 to 4 tiles, plus one), so the strength slider visibly widens it.
- **Disruption list:** in the panel, one 6px-radius item per disruption with a 1px field border. Its head shows the number on a 22px navy square (6px radius, mono 12px white), the sign, the name (600, 14px, with a tile count for closures), when it starts and how long it lasts (12px ink-secondary) and its strength word (mono 11px ink-tertiary). The selected item has a 2px navy edge; an item with a problem has a 2px ink edge. Clicking a sign on the map selects its item, and the reverse.
- **Disruption editor:** opening an item reveals, under a divider, the strength range, "Starts on day" (stepper) with "At" (part of day select) side by side, "Lasts (days)" (stepper, with the end time as its hint or an ink error if it runs past the end of the run), then small Move and Remove buttons at opposite ends. Move hands back to the map with the hint line explaining the next click. Remove shows a toast with Undo.

### Compare page
- **Picker:** a card listing every run. Each item has a tick box, the run name (600, 14px), a mono settings line (11px ink-tertiary) and, once picked, its line key on the right: a 34 by 12px sample of its colour and line style. Runs that cannot be compared are shown at 55% opacity with their box disabled and the reason in place of the settings line. A fifth pick is refused with a toast.
- **Verdict sign:** see Signs.
- **Warnings:** a warning note when the runs differ in more than their disruptions (different seeds, maps, lengths, sources or deciders), naming each difference; an info note reminding the reader to repeat runs before trusting a small gap.
- **Chart:** a card holding a 300px-tall line chart of the disruption index over the run. Faint navy gridlines (10%) with mono 10px axis numbers and day labels; one 2.4px line per run in its colour and line style. Each line is labelled directly at its right end, in a 190px gutter: the run name in 600 12.5px in the run's colour (cut short with an ellipsis past 24 characters) and "average N" in mono 10.5px ink-secondary under it, joined to the line's end by a thin leader line in the run's colour at 50%. Labels are nudged at least 30px apart so they never overlap. Hovering shows a navy guide line and the tooltip with every run's value. The card's header says whether disruption periods are shaded.
- **Side-by-side table:** the runs table style with a line key and name, average, highest, when it was highest (mono), the difference (only for two runs), who decided, residents seed and a small Open button.

### Time bar
A quiet white card along the bottom. Left: step back, play, step forward. Right: the jump chips and a readout line, then the timeline: the disruption index as a 1.6px ink line over a pale magenta fill, night quarters shaded with faint navy, gridlines at 0, half and max with mono labels, the peak marked by a white dot with a navy ring, and one strip per disruption below it at its exact start and length, filled with its sign pattern (orange or yellow with black chevrons, or red and white stripes). A navy playhead with a navy tab shows the current index. Day labels in readout small sit underneath. The timeline is a keyboard slider.

### Live run row (run viewer during a run)
While a run is going, a row sits at the top of the time bar above the jump chips, with a hairline under it.
- **Running:** a navy "Running" pill, a mono line ("Quarter-day 37 of 120 done · about 1 min 50 s left"), an 8px chevron progress bar that fills the spare width, and "Stop run" set apart on the right. The map follows the newest finished quarter-day. If the user moves the timeline themselves, following stops and a "Follow live" text link appears to rejoin.
- **Stopping:** after Stop is pressed the pill turns white with an ink edge and reads "Stopping…", the line says "Stops after quarter-day N. Nothing after it is charged.", and the Stop button goes away.
- **Stopped:** a white ink-edged "Stopped" pill, a line saying how far it got and that it can be replayed but not compared, and a "Reuse these settings" link. The progress bar goes away.
- **Failed:** an ink-filled "Failed" pill with the plain reason, and "Reuse these settings". The unrun part of the timeline reads "Not run: the run failed".
- **Invalid:** a white ink-edged "Invalid" pill saying more than 2% of AI replies were lost, so it can't be compared.
- **Stop confirm:** "Stop run" first asks in place, replacing the row: "Stop the run here? The quarter-days done so far are kept." with a small Stop run and a quiet Keep running. The row's text wraps rather than being cut short.
- **Before the first quarter-day:** the viewer shows a centred state instead of the map ("Waiting to start" or "Working on the first quarter-day", full-width navy chevrons, "The map opens here as soon as the first quarter-day is done.", and Stop run).
- **Complete:** a white navy-edged "Complete" pill, "All 120 quarter-days done.", and the links "Compare with the baseline · Reuse these settings". The worst-moment chip and the peak dot appear only now, and a toast names the worst moment.
- **"Not run yet" hatch:** on the timeline, the part after the last finished quarter-day is a white area with a 45° navy hatch (2px stripes at 8%, every 6px) and a mono 10px ink-tertiary label at its start, "Not run yet" or, for a stopped run, "Not run: stopped". The index line, its fill and the playhead never go past the finished part.

### Map
The map is drawn on a canvas in the same tokens: road surface tiles with dashed white lane markings on the map ground, pale building tiles, homes shaded by the most upset person living there, residents as dots coloured by upset with a navy ring (larger with a white halo and a fading trail when moving, smaller when indoors), and disruption signs on top. A selected resident gets a white-and-navy double ring, a dashed navy line for their route that quarter-day, and a small navy sign label with a white keyline. Night is a 9% navy wash over the whole map.

### States
- **Empty:** plain sentences in ink-secondary that say why there is nothing and what to try ("No one reacted at this moment. Residents only decide when something gives them a reason, so try the next morning or jump to a disruption."). See Empty states above for list pages.
- **Night:** a sentence in the panel ("Night. Everyone is at home, and nobody decides anything until morning.") and the navy wash on the map.
- **Held quotes:** during playback, while the pointer or keyboard focus is inside the residents panel, the decisions list holds still on its quarter-day, and a wash bar under the header says "New at day 7, morning" with an underlined navy "Show" that brings the list up to now.
- **Not loaded:** when the simulator is off on Runs, the count reads "Not loaded" and the card says "Your runs aren't shown yet" (they are safe and come back with the simulator) instead of shimmering. With no runs at all, the header's New run button steps aside for the guide-sign link, so there is one way forward.
- **Disruption not started / active / ended:** faded at 45% with no shadow / full colour / white with a black slash.
- **Unavailable:** a control that cannot be used right now is faded (40 to 55%) and always says why, nearby or in its title.
- **Motion:** state transitions are short ease-out fades and turns (0.15 to 0.2s), progress widths ease over 0.3 to 0.4s, chevrons and skeletons loop; all of it is switched off under reduced-motion settings.

## Do's and Don'ts

### Do:
- **Do** let the map fill the screen and lay information over it on signs and quiet white cards.
- **Do** put the most important live numbers on a navy guide sign with its white inset keyline (2px white inside a 4px navy border, 12px radius).
- **Do** use orange for construction, yellow for road closures and red for closures' roundel and roadblocks, drawn as real Malaysian works signs.
- **Do** show upset only on the 7-step magenta scale, with a "Calm" to "Very upset" key nearby.
- **Do** set times, counts, steps and settings in Fragment Mono, and residents' own words in Brygada 1918 italic inside curly quotes.
- **Do** give every floating surface the Lift shadow and white cards the hairline edge.
- **Do** write empty and night states as plain sentences that say what to try next.
- **Do** keep the "Made-up residents" tag visible whenever the residents are made up rather than copied from the survey.
- **Do** give every control the 2px navy focus outline (white on navy surfaces).
- **Do** design and review at about 1280 to 1440px wide and on a projector.
- **Do** keep one navy primary button with its white keyline per screen, and make everything else secondary, small or quiet.
- **Do** show errors in ink: a 2px ink edge, an alert icon, what went wrong and how to fix it.
- **Do** show work in progress with navy chevrons, and say in words how far along it is.
- **Do** give each compared run its road-sign colour, its line style and a direct label, in the fixed order navy, green, brown, slate.
- **Do** keep Stop apart from other controls, and say what stopping means before and after.
- **Do** say why anything is unavailable (a disabled tick box, a faded run, an "Off" AI choice), next to it.
- **Do** confirm in place before throwing work away, and offer Undo in the toast after a removal.
- **Do** show loading as skeletons in the shape of the real content.

### Don't:
- **Don't** add a dark mode or dark surfaces beyond the navy header and sign plates.
- **Don't** use orange, yellow or red for anything that is not a disruption, including errors, warnings and progress.
- **Don't** use big condensed display numbers; keep numbers at sign size in Familjen Grotesk.
- **Don't** set app text in Brygada 1918 or residents' words in the interface face.
- **Don't** wrap the map in a grid of grey dashboard cards; one side panel and one time bar is the whole frame.
- **Don't** show a number the simulation did not compute, and don't use jargon on screen.
- **Don't** use hard or offset shadows.
- **Don't** tell compared runs apart by colour alone, and don't use the run colours for anything but run identity on Compare.
- **Don't** design narrow or phone layouts.
- **Don't** treat the dashed "Prototype · show state" box as part of the design.
