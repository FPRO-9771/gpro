# Parts in Projects

**Built 30 December 2026.** Approved from [mockup.html](mockup.html) (open it in a browser).

The parts list held two very different things, the SVP robot and a spoil board. Parts now have a level
between the season and the category, so GPRO is laid out like Onshape:

| Onshape | GPRO |
|---|---|
| Season folder | Season |
| Document | **Project** |
| Folder of tabs | Category, shown as a folder |
| Tab | Part |

## Decisions

- **Fixed levels, not folders in folders.** Every part is in a predictable place, for students and for Claude.
- **Categories stay shared** by every project, so they are spelled the same everywhere. Renaming one renames
  it in every project.
- **A part's season is its project's.** `season_id` is gone from parts and printed parts.
- **Prints are in the same folders** as the parts to cut.
- **Claude can sort parts:** make and rename projects, and move parts between them. All of it can be undone.
  Only a person can delete a project. (At first Claude could only look; changed the same day.)

## After deploying

The migration puts each season's parts in one project called "Unsorted". In GPRO: rename this season's to
the same name as the robot's Onshape document, make a project "Shop", and move the spoil board into it.
