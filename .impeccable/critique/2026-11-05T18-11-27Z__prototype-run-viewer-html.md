---
target: the Run page prototype
total_score: 25
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 4
target_identity: "file:C:\\Users\\joshu\\Desktop\\2026Repos\\FYPFinalSubmission\\prototype\\run-viewer.html"
target_fingerprint: "sha256:15f94640bb41089f90296dbbf6e44f60e51b3bbbbff2a1e0cbfd03f7c7beb05e"
target_path: "C:\\Users\\joshu\\Desktop\\2026Repos\\FYPFinalSubmission\\prototype\\run-viewer.html"
timestamp: 2026-11-05T18-11-27Z
slug: prototype-run-viewer-html
---
Method: dual-agent (A: design-review sub-agent · B: detector sub-agent). Run note: B finished first, so its findings reached the parent before A's; A worked in isolation and never saw them.

## Design Health Score

| # | Heuristic | Score | Key issue |
|---|---|---|---|
| 1 | Visibility of system status | 3 | Day sign, playhead and play/pause are clear; the run stops at day 30 with no end state |
| 2 | Match system / real world | 3 | Road-sign world fits; "tick 21 of 120 · step 31 of 60", "needed 2 tries", "17 tiles" are jargon |
| 3 | User control and freedom | 3 | Play, step, drag, chips and Esc work; no Home/End, no step by day |
| 4 | Consistency and standards | 2 | Space taken over on every button; upset on three scales (index with no "of 100", "6 of 40", "3 of 10"); closure chip icon differs from its strip |
| 5 | Error prevention | 3 | Read-only screen, but the speed buttons move during playback |
| 6 | Recognition rather than recall | 2 | No legend for map symbols, "not started" and "ended" states, or building types; strips unnamed |
| 7 | Flexibility and efficiency | 2 | Top speed 4x is about 6 minutes a run; shortcuts never shown; no jump to the worst moment |
| 8 | Aesthetic and minimalist design | 3 | Strong look; resident panel leads with 11 traits; up to 20 decisions in one list |
| 9 | Error recovery | 3 | Empty states teach ("try the next morning or jump to a disruption") |
| 10 | Help and documentation | 1 | No shortcut hints, symbol legend, or explanation of the index |
| **Total** | | **25/40** | **Acceptable** |

## Design Specificity Verdict

LLM assessment: specific to this product. The guide-sign plates with a white keyline, the disruption furniture on the map (orange diamond, red roundel between chevron boards, red and white roadblock board) and the chevron strips at exact lengths under the index line would not transfer to another product. The weak link is the right panel, the time bar and the jump chips: plain white cards with hairlines and soft shadows, a softened version of the "cards around a map" the brief rejects.

Deterministic scan: the file scan found 1 (cramped-padding on the sign's stat rows), a false positive (the rows have 13px padding; the divider is not a container edge). The URL scan and the in-page overlay agree on 1 real finding: tiny-text, the 11px run caption in the header. The detector did not catch the generic cards, the keyboard problems or the chart labels; the review did.

Visual overlay: injected in a [Human] tab in the built-in browser pane; it highlights the one tiny-text element.

## Overall Impression

The world lands: this reads as a street under works, not a generic dashboard. The biggest opportunity is making the map read at a glance (residents visible, the worst moment findable) and bringing the side panel and time bar up to the map's level of authorship.

## What's Working

- Durations drawn in the map's own language: chevron strips at exact lengths under the index line use the same symbols as the map.
- Residents' words get the biggest type in the panel (Brygada italic, quote, then reason, then details), which serves "their reasons are always easy to reach".
- Selection is linked across the screen: ring, navy name plate and the day's route appear together; the resident's own upset chart is clickable.

## Priority Issues

1. [P1] Keyboard and screen-reader use breaks. Space toggles playback on any focused button (Space on a "Jump to" chip plays instead of jumping); the panel is a live region rebuilt every quarter-day, so a screen reader rereads it and focus drops to the page after picking or closing a resident; only residents who decided at that moment (14 of 40 at day 6) can be picked by keyboard; the map has no text version. Fix: handle Space only on the page, map or timeline; remove aria-live and add a short status line; move focus to the resident heading and back on close; add a keyboard resident picker with a text line of where each is. Command: /impeccable harden.
2. [P1] "When was it worst" is easy to misread. Day labels are spread evenly, so "Day 5" sits about 29px right of the real day 5; the chart has no scale; the index never says "of 100". Fix: place labels at real positions, add "of 100" and two scale marks, add a "Worst moment · day N" chip from the index peak. Command: /impeccable layout.
3. [P1] Residents are hard to see, the owner's original complaint. The calmest colour on a road is 1.03:1 (shapes need 3:1); indoor residents are grey pips at 2.3:1; a jump lands at step 1, when most are indoors, so the map looks empty; the roadblock board is tiny. Fix: navy rim on moving dots and a darker start to the on-road scale; indoor residents as small pips in their upset colour; land jumps mid-quarter-day; enlarge the roadblock board. Command: /impeccable colorize.
4. [P1] The sign row jumps during playback. From day 10 the wider number pushes the day sign onto a second row over the map and the speed buttons move about 650px. Fix: fixed-width number slots, no wrapping at desktop widths, re-layout when the row resizes. Command: /impeccable layout.
5. [P2] The resident panel buries the residents' words. Eleven traits come first, so reactions start below the fold at 1440x900; later reactions sit at 38% opacity (2.4:1, fails AA) and give away the future. Fix: upset chart, reactions so far, memories, then traits in an "About this resident" fold; "Show N later reactions" at full contrast. Command: /impeccable distill.

## Persona Red Flags

- Alex (power user): top speed 4x; timeline has no Home, End or Page keys; no shortcut for speed or jumps; Tab passes up to 20 entries before the play bar; speed buttons move at day 10.
- Sam (keyboard and screen reader): Space taken over; focus lost on select and close; panel floods the screen reader; map has no text; panel upset chart is click-only; colour key hidden at 860px and below; calm dots 1.03:1.
- First-time tester: map symbols and the "not started" and "ended" states never explained; strips unnamed; "tick" and "step" readout; at 760px the Decisions button is half under the open panel and the panel has no close button (Esc only); after "Roadblock starts" the map looks empty.

## Minor Observations

- "New run" wraps onto two lines at 1280.
- The made-up-data pill and run plate are hidden at 1120px and below, so narrow screenshots show made-up numbers unlabelled.
- The uppercase details line ("UPSET 3 OF 10 AFTER A DISRUPTION STARTING") reads as one run-on phrase.
- Two residents can get the same quote in one quarter-day.
- "Home 17 tiles from..." uses a simulation unit; say streets or blocks.
- The header run caption is 11px (detector).
- The index chart has a pointer cursor but no hover readout.
- The panel's close button squeezes to 24px wide.

## Questions to Consider

- Should the peak itself be a sign: a navy "Worst · day 7 · 29" plate on the timeline?
- While it plays, should the panel hold still with an "N new decisions" marker, so the map is the only thing moving?
- Indoors and at night residents become anonymous grey pips; is the town's mood visible at all then?
