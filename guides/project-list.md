---
title: What a project needs
about: The list of everything to make and buy for a robot, what is in the bins, and who is ordering what.
when: Someone asks what is left to make or buy, wants something ordered, has a receipt, or got a delivery. Also to put a design's or build guide's parts list into GPRO.
group: team
order: 13
status: draft
---

Open a project on GPRO's Parts page. Its page has links, such as its build guide, its documents, and **everything it
needs**: parts to cut, to 3D print and to buy. **It is the only list to order from.** If there are no numbers yet, press **Start
Counting Parts**.

## The one rule: it counts when it is in the bin

Not when it is made, delivered, or seen on a shelf. Each folder on the page, such as Shooter, has a real bin with the
same name on it. Once something is in a bin it is taken, so two folders can't count on the same gear. Big or shared
things, such as tube or tape, count once they are set aside for the project.

| On the page | Means |
|---|---|
| **2 of 4** | 2 are in the bin, and 4 are needed |
| **Check the lab** | We may have it. Nobody has looked yet |
| **Buy 3** | Still to buy, and nobody is ordering it |
| **Ana is ordering 3** | Ana said she will, and hasn't paid yet |
| **3 on order** | Bought, and not here yet |

## What you do

- **Need something?** Press **Something to Buy**. Give the link to the exact product, and what to know before
  ordering: whoever buys it is probably not you.
- **Check the lab:** press it for a checklist, and take your phone to the shelves. Put what you find in the bins and say how
  many. Found none? Just tick it. Then press **Save**. Rather have paper? Press **Print List**.
- **Order:** open **To buy** and press **Start this order** on a store's list, so nobody else buys those too. Anyone can.
  Order them on the store's site. **After it is paid for,** press **I placed it** and give the order number.
- **A box came?** Open **On order** and press **A box came**. Count what is really in it, and say how many went in
  each bin. The rest stays on order.
- **Made something?** Press **Put in the bin**. After a 3D print sent from GPRO, its page asks how many are good.
- **Made a mistake?** Everyone does, and it is easy to fix. Press the line's numbers, and put in the right number or press
  **Undo** in its history. Don't know which line it was? **⋯**, then **Recent Changes and Undo**.
- **Something broke or got lost?** Press **Count This Bin**, at the end of its folder, and put in what is
  left. Do this before a build too.

- **A drawing or a plan, as a PDF?** Press **Add a Document**. If it changed, use **Add a Newer Version** in its **⋯** menu,
  so nobody builds from the old one. Parents can open these too, so nothing private.

The rest is for Claude.

## For Claude

Read the list first, every time: `get_build_list`. Screws and tape may be in a folder of their own, so look there too
before you say that something can be built.

| The person | You |
|---|---|
| Asks what is left | Say what is left to make, to buy, to check in the lab, and to come, and who is ordering |
| Needs more of something, for the same folder | `set_need` to the new total: 4, and 2 more, is 6 |
| Needs it for another folder | `add_bought_items`: a new line, as each folder has its own bin. Copy the link and store |
| Has a receipt or confirmation | "A receipt", below |
| Doesn't need it any more | `set_need` to 0 |

**You can't** say what is in a bin, undo something, start an order for someone, or delete an item. You
can't see the bin, and a started order tells everyone that a person is buying. Say which button to press.

### A document

Look with `list_documents` first. If it is there already, this is a newer version: send its `document_id`, not the project.
Then use `start_document_upload` and send the file as it says. If you can't send files, give the person the project's page.
You can't read a document from the list. Ask the person to add the file to this chat.

**Remove one only when asked,** with `remove_document`, and say which. If two have alike names, ask first. An old drawing
that has changed isn't removed: send the newer version. `put_back_document` undoes it. Only a person can go back to an
older version, on the page.

### A receipt

1. **Match each line to the list,** by part number first, then name.
2. **Is some of it under "On order" from that store already?** The order may have been written down with no number, or
   only in part. Ask if it is the same one. If so, put its number right with `correct_order`, and leave out the
   items it has: written down again, they would count twice.
3. **Ask about what doesn't match:** things not on the list, another size, or fewer than we need. Something extra may be
   for another project. To add one, `add_bought_items` first. More than we need is fine: say so.
4. **Write down the rest with `record_order`.** Two entries may have the same order number. Count in the list's unit: a
   pack of 2 is 2 where it counts pieces, and 1 where it counts packs. This also ends "Check the lab" for them.
5. **Say what you saved,** and what nobody has ordered yet.

If an amount was wrong, `correct_order` puts it right: 0 if it wasn't ordered. Say what it was and is. If
GPRO says someone else started ordering one of them, stop and tell the person: it may have been bought twice.

### A whole parts list

1. **Show what you will add, by folder, and wait for a yes.** You can't delete items.
2. **Use the project's folders.** Screws, tape and other things many areas use can share one.
3. **Need is a whole number, spares included,** with its unit: "23 pairs, plus 2 spares" is 25 pairs. Keep the
   source's unit, and round up.
4. **Say where it is used** in the note, such as "Assembly 4".
5. **Never guess a product link.** Leave it out, and the page says it is missing.
6. **Leave `check_lab` on,** unless the person knows we don't have it.
7. **Already on the list?** Set its need to the source's number. Don't add the two together, unless the person says
   these are extra.
8. **Parts we make aren't bought.** Set how many with `set_need`: each starts at 1.
9. **Check it against the source,** line by line, and say what you couldn't match.
