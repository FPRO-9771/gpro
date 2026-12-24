# Staying in Sync with Onshape: Things to Solve

**Status:** For later. A list so nothing is forgotten, not a plan. Nothing here is being
built. Started 23 December 2026.

GPRO remembers which Onshape part a part is (`onshape_link`). Keeping the two the same
after that is this list. Until then the button says **linked**, never "synced": GPRO
can't tell what has happened in Onshape since.

## A round trip changes the part

Bringing a part in, then sending it back, does not give the same part.

- [ ] **Drill sizes. The main one.** The import picks the closest drill, up to 0.010"
      bigger or 0.003" smaller than the hole drawn, and GPRO keeps only the drill. The
      2026 Baseplate's 0.159" holes became 0.156". Should an operation remember the size
      it was drawn at?
- [ ] **Holes grouped into rows and grids** can each move by up to about 0.002".
- [ ] **Sheet thickness:** a part takes a material within 0.010" of its own thickness, and
      goes back at the material's.
- [ ] **Things GPRO can't hold are left out:** countersinks, chamfers and fillets on
      edges, anything on another face, and curves it can't cut. The import says so in its
      notes, which aren't kept.
- [ ] **Positions:** the import leaves 0.5" of stock round the part, and the upload puts
      its corner back at 0,0. That matters if the Onshape part sits somewhere else.
- [ ] Which of these differences should count as a change, and which are just how it gets
      made?

## Knowing that something changed

- [ ] **In GPRO:** the link stores the part's version at the upload. But any edit raises
      it, even a new name or a different feed, so it says "edited", not "a different
      shape".
- [ ] **In Onshape:** the link stores its state at the upload, but any edit to the
      document changes that, not only edits to this part. Asking costs a call.
- [ ] **When to ask:** on opening the part, on a click, or on a timer?
- [ ] The Onshape part or its tab may have been **deleted, moved or renamed**. The part's
      id can also change when it is edited.

## Deciding what to do about it

- [ ] **Which side is the master?** Perhaps where the part was made. The import plan
      already says GPRO tells you about a change and never overwrites a student's edits.
- [ ] **What if both changed?**
- [ ] **Updating an uploaded part in place,** instead of making a second one, so that
      assemblies and drawings that use it survive. Not tried yet.
- [ ] What if someone has **added to the uploaded part in Onshape** by hand?
- [ ] Who may update a part, and is there a way back?

## Links that are missing

- [ ] **Parts imported before links existed** have no record of where they came from.
      Import them again, or link them by hand?
- [ ] **One Onshape part imported twice** gives two GPRO parts with the same link. Is that
      allowed? It could be on purpose, for another material or season.
