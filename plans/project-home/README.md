# The Project Page: Links, and Everything a Build Needs

Built: how it works is in `docs/usage/README-PARTS.md` ("The Build List") and `docs/architecture/README-DATA.md` ("The build
list"). This keeps why, and what is left.

Approved from [mockup.html](mockup.html) (open it in a browser). It has a shooter prototype and the Sensor
Validation Platform (SVP). Its counts, people and orders are made up.

## Goal

A project's page answers four questions:

1. What is this, and where are its documents?
2. What is left to make?
3. What is left to buy, and who is buying it?
4. Can we build it yet, and if not, what are we waiting for?

## Background

A project has only a name and a season. Build guides are in Google Drive, and students hunt for them. Nothing
says how many of a part are needed, or how many are made. Bought parts aren't in GPRO at all: the SVP's are in
its build guide's Appendix, a list to print and tick. Several people order from it, and it can't show:

- who is ordering a line, so two people may buy it, or nobody
- whether it has arrived
- that the same item is on two lines
- whether anyone has done the "check the lab first"

## The rules

- **Have means it is in the bin.** Not "made", not "delivered", not "seen on a shelf". Once in a bin, a part is
  taken, so two mechanisms can't count the same gear. This is why GPRO needs no stock of the lab.
- **One bin for each folder**, labeled with the folder's name. A small project can use one for everything.
  Something big or shared (tube, a roll of tape) counts once it is set aside for the project.
- **Every line has need and have**, whether it is cut, printed or bought. Bought lines also have on order.
- **GPRO works out the rest.** Nobody sets a status:

| | |
|---|---|
| Still to get | need − have − on order, and never under 0 |
| Done | have is at least need |
| Not needed | need is 0. The line stays, so its orders can be returned |
| Folder ready to build | every line in it is done |

## Scope

**In:** a description and links; need and have; bought items, orders and arrivals; filters; counting a bin;
asking how many prints came out well.

**Out:** prices, budgets, approvals, stock of the lab, who is assigned to make a part, stages such as
deburred or installed. Links on a single part could come later.

## What people see

**Top of the page.** The description, a few sentences of plain text, and the links: a name, an address and an
optional note, in an order people choose. Links open in a new tab. The documents must be shared with the students
in Drive, which GPRO can't check, so the form says so.

**Folders.** Bought items are in the same folders as the parts. Each folder says "Ready to build", or what it is
waiting on.

**Filters:** Everything, Check the lab, To make, To buy, On order, each with its number of lines.

- **To buy** is grouped by store, as people order a store at a time. The same item in two
  folders is one row: "24T gear, 5: 3 Shooter, 2 Intake". Items with no store are under "No store yet".
- **On order** is by order. **A box came** asks how many of each line went in its bin. What didn't come stays on
  order.

**Ordering is a cart.** It is open: anyone can order from any store, at any time.

1. **Start this order** puts what is on that store's list now on an order in your name. It holds those items, not
   the store: what is added later is free for anyone to order, or you can add it to yours.
2. Open each product page and add it to the store's own cart. **×** takes an item off, back to To buy. **Cancel**
   puts everything back.
3. **I placed it** asks for the order number, and how many of each. The store can be changed there. What wasn't
   ordered goes back to To buy, and the rest moves to On order.

Others see "Ana is ordering, since yesterday", and can **Take over**, in case Ana is away. The history says so.
Folder rows only say what is happening; ordering is all in To buy.

**Saying exactly what to buy.** Whoever orders is often not who asked. A bought item has a link to its product page,
what to know before ordering (size, length, whether something similar is fine), and who asked for it. These are on its
row and in To buy. The link isn't required, as some things have no page, but a line without
one says **No product link** in red until it has one or is done.

**Which store.** An item has a store, which puts it on that store's list. The link fills it in: the name people gave
that web address before, or else the address. It can be changed, as a link may be to the maker's page, and typed
with no link, for a local shop. The box offers the stores already used, in any project, and takes "andy mark" as
AndyMark. Changing it moves the item to the other list. Someone's open order keeps the item until it is taken off.

**Check the lab.** A new bought item starts here, unless whoever adds it says otherwise. The check asks how many
went in the bin. 0 is an answer, and moves it to To buy.

**Count this bin** lists a folder's lines, to correct what each has. People will take parts and not say so.

**When a print is done**, GPRO asks whoever sent it how many are good, and adds those. It can't tell by itself.
Parts cut on the CNC, and prints sent from Bambu Studio, are added by hand.

**When a part changes after some were made**, its line says "2 from before the last change". A person decides:
the change may have been only to its name.

**Counting is off until someone turns it on** for a project. Then every part needs 1, and people raise the few that
need more. The description and links are always there.

## Who can do what

Anyone signed in can change any of it, including need: the design team are students. Every change to have, need
and orders is kept with a name, and shown on the line. That is the safety net.

**Claude** can write the description and links, add and change bought items, set need, and enter an order a person
made (from a pasted confirmation, say). It can't start or take over an order, and can't change have: it
can't see the bin.

## Tasks

- [ ] Add the two SVP build guides as links, and check that a student can open them
- [ ] Load the SVP's Appendix, with what is already ordered, and compare it line by line with the guide
- [ ] Replace the Appendix's buying tables with a link to GPRO
- [ ] Label the bins
- [ ] A guide for students on bins, in `guides/`, once the team has used them

## Open questions

- **The SVP's folders aren't its assemblies.** GPRO has Chassis, Cameras, Battery; the guide has Assembly 1, 2, W1.
  Screws are shared by many. The mockup puts shared things in a Hardware folder and names the assembly in the note.
  Is that enough for someone collecting parts for one assembly?
- **Ordering for several projects at once.** To buy is for one project. A page for the whole season could follow,
  if people order that way.
- **Does an order someone started but never placed go back by itself?** Proposed: no, but it shows how long it has
  been, and anyone can take it over.
- **Each assembly's own parts list stays in the build guide**, as builders need it there. If a design changes a
  quantity, both need changing.
