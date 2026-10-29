# INSTRUCTIONS — FYPFinalSubmission

The rebuilt simulation product and final deliverable of the FYP. Read this at the start of every session.

## Source of truth

The planning vault is `D:\FYProject` on the `joshu` PC and `C:\Users\User\Desktop\My Repos\FYProject` on the `User` PC. Its decisions are the spec; code in `FYPTesting` and `MVPTest` is a legacy prototype and never the source of truth. `MVPTest` is archived: it is kept on GitHub, and local copies are being removed (the `joshu` PC's on 2026-10-29). All build work goes in this repo.

- Build order and stage gates: `02-Architecture/build-pipeline.md`
- Requirements (FR and NFR IDs): `mvp-requirements`
- Decisions D0–D18: `00-Meta/confirmed-decisions.md`
- Dates: `07-Documentation/final-report-roadmap.md`

## Session start

1. `git fetch` and check `git status -sb` (two PCs). If behind, tell the user before pulling; if the tree is dirty, tell the user instead of stashing.
2. Read `06-Memory/context.md` in the vault for the current state.
3. Ask which stage of `build-pipeline` the session is on. Do not start a stage unless the user says to.

## Rules

- Work step by step. Ask when unsure.
- Nothing is built until the user says start. An agreed direction is not a go.
- Follow the rules that hold at every stage in `build-pipeline` (one-way layers, pure deterministic core, one tick loop, loud failures, a stage is done only when its gate is green).
- Git rules are in `CLAUDE.md`: no Claude attribution, never push without asking, commit only when asked.
