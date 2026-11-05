---
version: 1
slug: "prototype-run-viewer-html"
primary_target: "prototype/run-viewer.html"
related_targets: []
---

# Run viewer (prototype)

Scope: the run viewer screen as a standalone prototype with made-up data, so the owner can feel the look before the React build. Mode: operate. Light only.

Audience and job: urban planners and researchers (also non-expert testers and examiners) watching where upset spreads after placing disruptions, reading residents' own reasons, and finding when it was worst. Seen on a laptop, a projector and in report screenshots.

Constraints: plain words; never present made-up numbers as real (the prototype says it uses made-up data); one town, no zones; keep the viewer features from the requirements (play, pause, step, speed, timeline, jump to a disruption, index over time, decisions with quotes, resident detail with reactions and memories).

Unresolved: product name ("Agent sandbox" for now); diversion arrows and disruption reach need backend data in the real app.

## Direction contract

THESIS: The viewer reads like a street under works: the map owns the screen and every piece of information sits on a Malaysian road guide sign. It refuses the grey GIS dashboard of cards around a map.

OWN-WORLD: Deep navy #102A4C sign plates with a white inset keyline on a cool #EDF0F2 map ground with dashed lane markings. Roadworks orange #F28C00 and diversion yellow #FFD200 only on disruptions: diamond, red roundel #D3202F, barrier board, chevron strips, the black end bar. Upset in CARTO Magenta. Familjen Grotesk for the interface, Fragment Mono for readouts, Brygada 1918 italic only for residents' words.

STORY: A planner presses play, sees upset bloom around the disruptions as residents move and detour, clicks a resident to read why in their own words, and scrubs to when it was worst.

FIRST VIEWPORT: Navy header band with nav and a run plate; full-bleed map; a navy distance-sign plate top left listing the index, residents upset and residents moving; a white day sign top right with speed; the decisions or resident panel on the right; a bottom bar with play and step at left, the index line over chevron strips at exact lengths, and jump chips.

FORM: Roadworks Signs, refined; round 1's assigned candidate 5, re-rendered on the owner's steer (crisp, no big condensed numbers). seed:3f5b9099836df405

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
