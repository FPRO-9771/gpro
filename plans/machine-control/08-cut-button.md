# Plan 08: The Cut Button

**Status:** Not started. **Not switched on for students until
[10-proving-gcode.md](10-proving-gcode.md) is done** · Part of
[machine-control](README.md) · Builds on 04, 05, 06 and 07

## Where this sits

| | |
|---|---|
| Side of the contract | **Above.** A job is run with the contract's `run_program`; progress is `status.program` |
| Tested against | **The fake machine** running a program, including one that fails part way, a pause, a stop and a lost link |
| After verification at the machine | Should not change |

## Goal

A **Cut** button on a part's job. The CNC screen opens with the job loaded: its
toolpath, the steps to get ready, then progress and time remaining while the agent
sends the program to the machine.

This unit puts a screen on `run_program`. By the time students use it, the board is
understood ([09](09-bring-up.md)), and GPRO's G-code has been proven on it by running
the same action from the command line ([10](10-proving-gcode.md)).

## Background

- Nothing here sends G-code. It hands a program to the contract; how the lines reach
  the board is the mapper's business ([03](03-mapper.md)).
- The G-code reader, with its time estimate and its check of accepted codes, comes from
  [07](07-gcode.md).
- `preview_part` already draws a part's jobs with `data-job`, `data-op` and
  `data-point` on every shape.

## Scope

In: the ops that load and run a job, job mode on the CNC screen, the live Cut button,
progress in status reports, writing cut history, time shown on the part screen.

Out: tool changes within a job (a job is one tool), probing, resuming a job part way
through after a stop.

## Approach

### Running a job from the GPRO half

- Running a program is an action in the contract, so the GPRO half runs a job the
  same way `python -m machine run` does, and closing the browser does not stop a cut.
- Ops: load a job, start, pause, resume, stop, unload. One job loaded at a time.
  **A loaded job is the GPRO half's own notion** (a program waiting, with its part
  and job ids and its map to operations). The contract only knows a program once it
  is told to run it, and reports how it ended in `status.program.outcome`.
- **The page hands the job to the agent.** The CNC page, which came from the site,
  already has the job: it asks the site for the program (G-code, dialect, the map
  from lines to operations) and passes it to the agent's load op. The agent never
  fetches anything from the site; it only sends reports.
- So loading a job needs the site; cutting, pausing and stopping do not, and a cut
  carries on if the page is closed.
- Every program passes the accepted-codes check from 07 before it is loaded, and
  carries its dialect; the machine refuses one written for another controller.
- **Cut history is sent when it can be.** `start_machine_run` and
  `finish_machine_run` are kept on the laptop until the site has taken them, and
  sent again after a failure, so a cut that ends with the internet down is still
  recorded ([05](05-gpro-site.md)).
- The line reached is the line being carried out, not the last one handed over
  ([contract.md](contract.md), "Running a program"). Where the status marks it
  approximate, the screen shows the operation without claiming more.
- The engine gives a map from program lines to operations, so `status.program`'s line
  reached gives the current operation and percent done. That mapping is GPRO's
  knowledge and stays above the line; the machine only counts lines.

### Job mode on the CNC screen

The manual screen ([06](06-cnc-screen.md)) plus:

- **Steps rail:** Load → Prepare (tool, clamps, set zero) → Air cut (optional) → Cut →
  Done. Each is confirmed by a person.
- **Prepare asks for Z zero afresh whenever the tool is not the one last zeroed
  with.** The contract's `work_zero_set` only knows that zero was set since the
  position was lost; it cannot know a longer bit is now in the spindle. This half
  remembers which tool Z was last zeroed for, and for job 2 of a part says "New
  tool: set Z zero again" and will not go on until it has been. X and Y carry over.
  (GPRO's knowledge, above the line; not a contract rule.)
- **Toolpath** in place of the map: the job's drawing, finished cuts filled in,
  still-to-cut dashed, the current operation highlighted, the tool live. Beside it the
  job's operations with Done / Cutting / Next.
- **Progress:** bar, percent, time remaining, finish time; **Pause** and **Stop**;
  feed and spindle overrides, if the machine's capabilities include them.
- **Jog is locked while cutting, and while paused** (the board takes no jog during a
  hold). Paused, the screen says the spindle is still on ([06](06-cnc-screen.md)).
  To move the tool away, Stop; the job then starts again from the top.
- **After this job:** "Next: job 3 of 3, Chamfer. Change to the 90° chamfer bit."

Cut buttons on the part screen: in the shop laptop's browser, "Cut" opens the CNC
page with that job loaded; "Machine busy: <part>, job N" when another is loaded. In
any other browser: "Cut from the shop laptop".

### Time remaining

- Before a job: the estimate from 07's G-code reader, shown per job on the part screen
  ("about 14 min"). It uses the top speeds copied into GPRO's machine settings at the
  end of bring-up (the contract's `top_speed` capability), because the part screen is drawn in the cloud, which never sees the
  board.
- While cutting: the GPRO half compares actual time with expected time so far and scales
  the rest by that ratio and the feed override.

## Tasks

- [ ] Job ops in `machine/server/`; tests against the fake machine
- [ ] Z zero asked for again on a change of tool; cut history kept and re-sent
- [ ] Line-to-operation map from the engine
- [ ] Job mode: steps rail, toolpath with progress, operations list, overrides, locked
      jog, next job
- [ ] Cut buttons on the part screen
- [ ] Cut history written at start and end, from the contract's outcome; progress in
      status reports
- [ ] "About N min" on the part screen
- [ ] Docs: `README-MACHINE.md`, `README-UI.md`, a `docs/usage/` page
- [ ] First cuts with students, a mentor at the machine

## Done when

On the fake machine: a job is loaded from a local copy of the site, cut, paused,
resumed, stopped, and failed part way, and the screen and the site's status follow
each. Then, on the simulator underneath (the joining test), the same with no change
to this unit.

## Proposed: every cut is checked first

From the [README](README.md), "Catching a bad program before it runs" (14 December
2026, not yet agreed). Start does `check_program`, shows "Checking…", and runs the
program only if the check finishes clean. A refused line is shown with its number
and text, and nothing has moved. To settle before building: the wait it adds, and
that leaving check mode does not lose work zero (bring-up).

Also proposed, with it: **the table check** ([README](README.md), "The table
check"). Before Start is offered, the screen shows whether the cut stays on the
table from the current work zero (homed), or how far it reaches from zero (not
homed).

## Open questions

- Mentor-only for starting a cut, at least at first?
- If the internet is down, should a job loaded earlier still be cuttable (kept on the
  laptop)?
