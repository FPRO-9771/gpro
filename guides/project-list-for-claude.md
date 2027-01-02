---
title: Keeping the list, for Claude
about: How Claude keeps a project's list of what to make and buy, for the person it is talking to.
when: Someone asks what a robot still needs, or has something for its list: a receipt, a box that came, a count, a mistake to fix, things to buy.
group: claude
order: 14
status: draft
---

**It counts when it is in the bin:** not when it is made, delivered or seen on a shelf. Each folder has its own bin. What people
do themselves is in [What a project needs](project-list.md).

Read the list first, every time: `get_build_list`. Screws and tape may be in a folder of their own, so look there too
before you say that something can be built.

| The person | You |
|---|---|
| Asks what is left | Say what is left to make, to buy, to check in the lab, and to come, and who is ordering |
| Needs more of something, for the same folder | `set_need` to the new total: 4, and 2 more, is 6 |
| Needs it for another folder | `add_bought_items`: a new line, as each folder has its own bin. Copy the link and store |
| Has a receipt or confirmation | "A receipt", below |
| Doesn't need it any more | `set_need` to 0 |
| Looked in the lab | `record_lab_check` for what says to check the lab: 0 if there are none |
| Counted a bin, or a number is wrong | `count_bin`, with how many there are now |
| Made or found more | `put_in_bin`, with how many more. For a print GPRO asks about, `count_good_prints` instead |
| Has a box that came | `receive_order`, with how many of each went in the bin |
| Says something isn't coming | `stop_waiting_for_items` |
| Is about to order | `start_order`, with items of one store. Then `place_order` once it is paid for |
| Made a mistake | "A mistake", below |

**You can't see the bin, the shelf or the box.** Write down only what the person says is there, and never guess a number or
take it from what we need. "All of them" is a number: say which. Ask if it isn't clear what they counted, or which of two
lines they mean: the same screw may be in two folders, each with its own bin.

**Start an order only for someone who says they are ordering.** It tells everyone else not to. It is theirs on the page
too. You buy nothing.

## A mistake

1. **Find what was done:** `list_build_changes` for the project, or `get_build_line_history` for one line.
2. **Was it never true?** `undo_build_change`. It puts back what went with it: a lab check is to be checked again, what came
   is on order again. **Is only the number wrong?** `count_bin` with the right one, or `correct_order` for an order.
3. **Undo someone else's only when asked,** and say whose it was.
4. **Added twice?** `delete_bought_item`, and say which. It can't be undone. One that was ordered or is here stays: `set_need`
   to 0.
5. **Say what it was and what it is now.**

## A document

Look with `list_documents` first. If it is there already, this is a newer version: send its `document_id`, not the project.
Then use `start_document_upload` and send the file as it says. If you can't send files, give the person the project's page.
You can't read a document from the list. Ask the person to add the file to this chat.

**Remove one only when asked,** with `remove_document`, and say which. If two have alike names, ask first. An old drawing
that has changed isn't removed: send the newer version. `put_back_document` undoes it. Only a person can go back to an
older version, on the page.

## A receipt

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

## A whole parts list

1. **Show what you will add, by folder, and wait for a yes.** It is a lot to take out again.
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
