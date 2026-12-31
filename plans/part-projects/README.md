# Parts in Projects

Built. Approved from [mockup.html](mockup.html) (open it in a browser).

Parts have a level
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
  Only a person can delete a project.
