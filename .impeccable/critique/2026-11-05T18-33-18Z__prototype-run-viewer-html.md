---
target: the Run page prototype
total_score: 28
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 3
target_identity: "file:C:\\Users\\joshu\\Desktop\\2026Repos\\FYPFinalSubmission\\prototype\\run-viewer.html"
target_fingerprint: "sha256:8185c2f9545c2a13f2eb9f9f509fdac2defff1201f4cb9d1a909e5b9a4599f53"
target_path: "C:\\Users\\joshu\\Desktop\\2026Repos\\FYPFinalSubmission\\prototype\\run-viewer.html"
timestamp: 2026-11-05T18-33-18Z
slug: prototype-run-viewer-html
---
Method: dual-agent (A: design-review sub-agent · B: detector sub-agent). B finished first; A worked in isolation. Re-score after the critique and audit fixes, the bigger right panel, and the narrow-width changes.

## Design Health Score

| # | Heuristic | Score | Key issue |
|---|---|---|---|
| 1 | Visibility of system status | 3 | The decisions list changes during playback with no sign it is live |
| 2 | Match system / real world | 3 | "Step 21 of 60", "seed", "lost 8 steps" are simulation words |
| 3 | User control and freedom | 3 | At 760px, X and Esc clear the resident when you only wanted the map back |
| 4 | Consistency and standards | 2 | Map key says Space and 1-4 work everywhere; they stop on the timeline |
| 5 | Error prevention | 3 | "Find a resident" picks someone on an arrow key |
| 6 | Recognition rather than recall | 2 | Home, workplace and public colours look the same; three scales to remember |
| 7 | Flexibility and efficiency | 3 | Many shortcuts and jumps; they stop on the timeline |
| 8 | Aesthetic and minimalist design | 3 | Readout repeats the day sign; dead ground beside the map |
| 9 | Error recovery | 3 | Empty and night states say what to do next |
| 10 | Help and documentation | 3 | Map key is good; the index is explained only inside it |
| **Total** | | **28/40** | **Good** |

## Design Specificity Verdict

LLM assessment: specific to this product. The same diamond, roundel and barrier shapes repeat on the map, the jump chips and the timeline; residents' words in the serif stay apart from system text. The quiet white cards are the owner's choice.

Deterministic scan: file scan 2 findings, both false positives (cramped-padding on the sign rows; nested-cards for the map key, which opens outside its sign). Live URL scan at 1280x800: 0. At 390-500px: 1 real text-occlusion (Day 1 and Day 5 labels collide), below the required 760px. Overlay at 1440x900: clean by default; with the Map key open it covers the time bar controls (its height).

## Priority Issues

1. [P1] "Where was upset worst" cannot be read off the map: faint home shading, pink trails also read as upset, "Worst moment" gives only a time. Fix: on "Worst moment", outline the most upset block and add a plate naming it; stepped home shading; navy trails. Command: /impeccable colorize.
2. [P1] Keyboard focus breaks in the panel: an arrow key in "Find a resident" picks Resident 1 at once; each step or tick rebuilds the list and drops focus to the page. Fix: commit on Enter or blur; keep focus on the same entry after a refresh. Command: /impeccable harden.
3. [P1] At 760px the bigger panel (448 of 760px) hides the resident you picked; X and Esc clear the selection. Fix: bottom sheet or fit the map in the space left at narrow widths; X closes the panel but keeps the resident. Command: /impeccable adapt.
4. [P2] Shortcuts stop once the timeline is focused; speed sits far from play. Fix: Space and 1-4 on the timeline; speed buttons next to play. Command: /impeccable layout.
5. [P2] Quotes vanish while being read during playback (list swaps about every 1.9s at 8x). Fix: hold the list while pointer or focus is in it; a "New at ..." bar. Command: /impeccable harden.

## Persona Red Flags

- Alex: Space and 1-4 die on the timeline; speed in a different card from play; Space on a jump chip jumps again.
- Sam: picker jumps on arrow keys; focus lost every tick; map upset is colour-only with numbers only in a mouse tooltip; each decision button reads the whole card.
- First-time tester: "Disruption index" explained only in the Map key; "step" and "lost 8 steps"; "Roadblock · day 2" does not say it jumps to the start; the map does not point to where upset was worst; building colours look the same.

## Minor Observations

- The selected resident's name plate is drawn under the disruption signs.
- Building colours are about 1.05:1 apart.
- The resident's upset chart has no axes; its disruption bands are too faint for a projector.
- The map fills about 28% of a 1440 screen.
- "Resident 39" in a reaction is not a link.
- The "Keys" heading in the Map key is ambiguous.
- At 1280x800 the bigger panel and wrapped jump chips make the map smaller.

## Questions to Consider

- Should playing and reading be two modes, so they do not compete on one screen?
- Should a sign on the map say where upset is worst, in plain words?
- The index sits at 27-29 for ten days; should the chip point to the worst stretch instead of one moment?
