# Heat view: where the roads clog over a run

## Why
People watching a run want to see, at a glance, which streets jam again and again across the days, not just in the
quarter-day on screen. Today's street heat shows one quarter-day, counts only residents, and is a faint flat shade.

## What gets built
- **Heat button** beside "Map key" under the Viewer map toggles a Heat view.
- **Heat view:** residents, cars and signs hidden, the town dimmed. Each road tile gets a dark red-orange criss-cross,
  deeper with the steps lost there by everyone (residents and traffic) from day 1 up to the playhead. Playing the run
  builds it up. Steps are scaled to the run's busiest road so far. The map key reads "Steps lost here since day 1
  (everyone stuck in traffic)". Each quarter-day's movement is loaded once (about 40 for 10 days); while loading, a
  short "Adding up the days…" note shows.
- **Normal view:** this quarter-day's residents-only heat is drawn as the same criss-cross instead of a flat shade.
  Disruption areas keep their magenta criss-cross.

## Approaches
1. **Toggle inside the Viewer (picked).** Reuses the map, timeline and playback; scrubbing shows the build-up.
2. Separate page: duplicates the map, timeline and loading for no gain.
3. Backend total endpoint: faster on long runs, but needs API work; ~40 small frame loads are fine for now.

## Non-goals
No separate page, no export, no change to the Report or Compare.

## Calls left to the builder
- Heat hatch angle and density differ from the reach hatch so the two read apart where they overlap.
- Nights add nothing; a run still being written keeps adding as ticks land.
