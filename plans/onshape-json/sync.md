# Staying in Sync with Onshape

**Status:** Built 26 December 2026 for parts made in GPRO. Tried on real Onshape in the Claude Test folder.

**GPRO owns the shape; Onshape owns where the part sits in the robot.** A part is changed in GPRO and sent again
into the same tab, as often as needed. Before this, a change meant a new part in both places.

## How it works

- **What was sent is kept** with the link (`onshape_link.sent`): the features, the ids Onshape gave them, and which
  cut in GPRO each entity is. So whether a part is out of date, and how, costs no calls
  (`onshape_export/changes.py`).
- **An update** reads the tab (1 call), then replaces, adds or deletes only the sketches and cuts that differ (1 call
  each). A changed name is 2 more. Several sketches can't go in one call: Onshape's `features/updates` refuses them.
- **Someone's change in Onshape** to a feature GPRO made stops the update until the person agrees to undo it. Features
  they added are left alone.
- **If it stops part-way,** what was done is kept, and updating again carries on.
- **Parts sent before this** are taken over at their first update, from what is in the tab. Their hole ids are kept. What
  someone changed there by hand can't be told, so it is undone.

## Claude

Since 27 December 2026 Claude can upload and update over MCP. GPRO holds it to these, whatever its instructions say:

- **A person's yes, each time.** Without `approved_calls`, the number of calls the person agreed to, it is refused. The
  free checks give the number. If more turn out to be needed, the update stops before changing anything.
- **Someone's changes are never lost by accident.** An update that would undo them is refused and names them. Only sending
  those names back in `overwrite` goes ahead. The same goes for parts sent before GPRO kept what it sent.
- **Unlinking, and reading or importing from Onshape,** are not offered to it.

GPRO can't tell whether Claude really asked. The Usage page shows what it sent, as "Claude for" whoever it was.

## Entities keep their ids

Tried on 26 December 2026, two plates fastened hole to hole:

| Change | The mate |
|---|---|
| Holes bigger; a hole added first in the list | Held |
| The mated hole moved 1/2" | Followed |
| The mated hole deleted, then put back | Error, then well again |
| **Holes numbered again in order, as uploads were** | **Moved to another hole, and Onshape said OK** |

So a new drawing is matched to the old: the same place first, then an edge along the same line, then the same cut in
GPRO. Anything else is new, and an id once used is never given to anything else.

A plate that grows to the left keeps its 0,0, so it stays put in the robot. One only moved on the stock hasn't changed.

## Left to do

- [ ] **Drill sizes on a round trip.** Importing picks the closest drill, up to 0.010" bigger or 0.003" smaller, and GPRO
      keeps only the drill. The 2026 Baseplate's 0.159" holes became 0.156".
- [ ] **Imported parts** are changed in Onshape and can't be updated from GPRO, or refreshed from Onshape.
- [ ] **Fewer calls for a first send.** One custom feature in FeatureScript could make it about 3 whatever the part. Someone
      would have to maintain it, and people would see one step in place of sketches. Not needed for updates.
- [ ] A changed material or tool size isn't noticed until the part itself is edited.
