# Dispatch to fpro.team: keeping documents for the team's other sites

For a Claude Code session in the `fpro-website` repo. Written from GPRO (the `generate-g-code` repo, cnc.fpro.team).

## What we want

GPRO now has a page for each project: its description, links, and the list of what to make and buy. Brian wants to
keep documents there too: PDFs of drawings, plans and instructions. Today that page can only link to documents kept
elsewhere, and students may not be able to open those.

Brian's idea is that fpro.team keeps the files and GPRO uses its system, so the team has one place for files,
as it has one sign-in. ScoutPro could use it later.

**Please start with a short proposal, not code.** Brian decides, then you build your side and say how GPRO uses it.
GPRO's side is built in a GPRO session.

## What I found in your repo

I only read it, and may have missed things. Check before relying on any of this.

- **Storage is only for photos.** `fpro/pictures/bucket.py` (`BucketFiles`: `save`, `read`, `remove`) is small and
  nearly general. What ties it to photos is `TYPES` in `picture.py`, and `PHOTO_BUCKET`. Everything above it (reading,
  copies, location, duplicates, who is in it) is about photos.
- **The bucket is private,** and files go out through the site.
- **A file may be 30 MB** (`LARGEST_FILE`), because Cloud Run takes 32 MB in a request.
- **Other sites can only ask who someone is.** `/sso/authorize`, `/sso/person` and `/sso/still` give a person. The pass
  "can do nothing else", and sites have no id or secret of their own. So there is no way yet for GPRO to send
  or fetch a file.
- **`fpro/grants.py` hands someone to another site and back safely,** and `TOOLS` in `fpro/site.py` says which
  sites that may be.

## What GPRO needs

- **Add** a document to a project: a PDF first. Pictures, and perhaps CAD files such as STEP, later.
- **List** a project's documents: name, type, size, who added it and when.
- **Open** one in the browser, on a phone too. A PDF should show, not download.
- **Replace** one with a newer version, so that links to it still work and nobody builds from an old drawing.
- **Remove** one, and get it back if that was a mistake.

**Who:** whoever may use GPRO. That is students on either team, adult mentors and coaches, and fpro.team admins. Not
parents or fans. GPRO works this out from what your sign-in says, in `user_from()` in its `web/auth.py`.

**GPRO's limits:** it runs as one process with 1 GB of memory, and its database is one file copied to a bucket after
every change. So files can't go in its database, and it would rather not pass large ones through itself.

## One way to do it, to compare with yours

It follows the sign-in pattern, and needs no secret between the sites:

1. **Adding.** GPRO sends the person to a page on fpro.team, saying what the file is for (GPRO, project 3). They
   choose the file there, signed in as themselves, and are sent back to GPRO with the new document's id.
2. **Opening.** GPRO links to fpro.team's address for that document. fpro.team checks who is asking, and shows it.
3. **Keeping track.** GPRO stores only the id and the name.

GPRO never holds the file or a pass that can read files. The cost is that someone adding a file leaves GPRO for a
moment, and Claude can't add one by itself.

**The other ways:** an API that GPRO's server calls for a person, which is smoother but needs a new kind of pass or a
secret for each site. Or `BucketFiles` copied into GPRO with a bucket of its own, as `sso/client.py` is copied now: the
least work, but then there are two places for files. If you think that one is right, say so.

## Questions for your proposal

1. **Which way, and why?** What does it cost to run and look after?
2. **Who decides who may see a file:** fpro.team by its own rules, or the site it was added from? What happens when
   someone leaves the team, or a project's documents should be open to parents?
3. **Is it also a library on fpro.team,** with its own page, or only storage behind the other sites?
4. **Is a file's address safe to share?** It should do nothing for someone who isn't signed in.
5. **Is showing other people's files safe?** A PDF or an SVG can carry scripts. Which types are allowed, how is a file's
   real type checked, and is it shown from an address that can't touch someone's sign-in?
6. **How are versions, removing and getting back handled?** Bucket versioning, or records of your own?
7. **What about files over 30 MB?** Refuse them, or upload straight to the bucket?
8. **What if fpro.team is down?** GPRO otherwise goes on working.
9. **How can Claude use it?** Your connector, GPRO's, or not at first? It can't send a file in a tool call. GPRO gives it
   a signed address to upload to, for 15 minutes (`web/services/model_upload.py`).
10. **Does the privacy policy need a line?**

## Please keep

- What is there: photos and sign-in should work just as now.
- The smallest thing that does the job. One PDF on one project page is a good first version.

## What to send back

- The way that was chosen, and what Brian decided on the questions above.
- The addresses GPRO uses, with what goes in and comes out, and every refusal.
- Any file to copy into GPRO, kept and tested in your repo like `sso/client.py`.
- How to try it with both sites on one computer.
- A page in your `docs/`, beside `sign-on.md`.
