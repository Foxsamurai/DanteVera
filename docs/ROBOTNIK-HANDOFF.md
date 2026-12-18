# Robotnik project: handoff for Claude

Dante (GitHub **Foxsamurai**) is building a family of real-world gadgets inspired by Dr. Robotnik's
tech in the Sonic movies: robots, wearables and tools that work together as one system, controlled
from his ESP32 glove and his own Linux, DanteVera. He's a hobbyist in electrical, mechanical,
software and biomedical engineering; ambitious ideas are welcome ("that's how new better things are
made"). The budget is open; estimate honestly anyway.

## How to work on it
- **One project, one new Claude.** When Dante starts or resumes a project, start a fresh session
  (a new Claude Code session, a subagent, or a scheduled task) for that project alone, and hand it
  this file plus the project's section below. Long chats burn his usage limit; short focused
  sessions don't.
- **Each project gets its own repo** (`Foxsamurai/<project>`, e.g. `Foxsamurai/fox-bot`) or folder,
  with its own `CLAUDE.md` holding its decisions, part list, wiring and what's been tested. Update it
  at the end of every session, so the next Claude starts up to speed.
- **Talk to Dante in short, plain sentences** (he reads on his phone). Say clearly what is tested,
  what is untested, and what needs his hands at home.
- **Safety first** on anything that moves a person or lifts near faces: exo legs, gliding shoes,
  the giant hand and robot arms get force limits, hard stops, a physical stop button, and first tests
  with a spotter. Drones follow FAA rules (registration and Remote ID from 250 g).
- Never handle his passwords, keys or secrets; never repeat ones he posts.

## Where the plans live (Dante's private Claude artifacts; open them with the artifact/docs tools,
or ask him to paste them)
- Robotnik Tech: movie ideas to real builds (roadmap, desk helper arm, giant hand, exo legs):
  https://claude.ai/artifact/Q8Aubhek5yNR39dhcj5qph
- Robotnik projects: plan and prices (every project, costs, build order, open questions):
  https://claude.ai/artifact/QmiRHUyh5Kon47mCesP3pT
- Assembly cell whiteboard (4 helper arms that build things, Claude plans and checks):
  https://claude.ai/artifact/9n3Eh6ukKo1EHn4vfW8Qpb
- Arm exo project handoff: linked from the Robotnik Tech doc.

## Shared building blocks (reuse them)
- **Brains:** ESP32-S3 in every device; **Jetson Orin Nano Super** for bots that need AI on board.
- **Control:** the glove talks ESP-NOW to an ESP32 "glove bridge"; gesture mappings live in Glove
  Studio (a DanteVera app), so devices don't need reflashing to change controls.
- **Joints:** Feetech STS3215 smart servos (they report position) for arms, claws and hands;
  brushless joint motors for anything that walks.
- **Thinking:** Vera (DanteVera's assistant): a local model plus a cloud brain, with ask-first
  safety for anything that changes things.
- **Home base:** DanteVera PCs (see `/CLAUDE.md` in this repo): docking, charging, updates,
  the command center. Every device should be controllable from DanteVera and the glove.
- **Power:** one family of tool-style battery packs and one charger.

## Projects and status (Dec 2026)
| Project | Status | Notes |
| --- | --- | --- |
| DanteVera | Running on 3 PCs | This repo. Weekly check-up runs as a scheduled task. |
| Glove + Glove Studio | Built | ESP32 glove; app in DanteVera. |
| MouseVera | Built, untested on hardware | `mousevera/` in this repo. |
| Desktop icons program | Being built by a scheduled task | Per-screen icons for DanteVera. |
| Lab brain, glove bridge, smart workshop, command center | Planned (phase 1) | Cheap foundations. |
| Desk helper arm | Planned (phase 1) | 5–6 joints, ~45 cm reach, quick-change tool mount; prototype for the assembly cell. |
| Crab + mouse helper bots, follow-and-carry tortoise | Planned (phase 2) | Wheels under animal shells. |
| Assembly cell | Planned (phase 3) | 4 helper arms in an enclosure; first real build: the glove. |
| Flying bots, 4DX flight deck, giant hand | Planned (phase 4) | Egg observer drone, hawk claw drone; motion seat + curved screen. |
| Butler rover, fox-bot companion | Planned (phase 5) | Fox: quadruped, Jetson AI, voice, back arms, USB tail (keyboard/mouse device for trusted PCs only). |
| Exo legs, gliding shoes, omni treadmill | Planned (phase 6) | Safety-critical; buy the treadmill. |
| Cloak | Waiting for Dante's photo | LED trim, heating, pockets, hood speaker. |

## Starting a project: what to hand the new Claude
"Read docs/ROBOTNIK-HANDOFF.md in Foxsamurai/DanteVera and the plan doc linked there. You are
working on <project> only. Create or open the repo Foxsamurai/<project>, write its CLAUDE.md
(goal, parts and prices, wiring, decisions, test status), and do <today's task>. Report to Dante
in short plain language, saying what is tested and what isn't."
