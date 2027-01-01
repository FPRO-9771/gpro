"""Keep documents at fpro.team: a file to copy into another of the team's
sites, as it is, beside fpro_sign_in.py. How to use it is
docs/documents-for-gpro.md in the fpro-website project, where this file is kept
and tested.

    import fpro_documents
    app.config["FPRO_SITE_KEY"] = os.environ["FPRO_SITE_KEY"]

A document belongs to a folder, which is your own id for something, such as a
project's. Nothing about it needs keeping here: ask for the list.

    listed(folder)           {"documents": [...], "large": bytes, "largest": bytes}
    start_upload(...)        an address for the browser to send one file to
    read(id)                 the file itself
    rename(id, name)  use(id, version)  remove(id)  put_back(id)
    rename_folder(folder, name, path)

Each works for whoever is signed in. For a program that works for someone when
no browser is open, such as Claude, give their lasting pass as `ticket`.

Refused is raised when fpro.team says no: `status`, and words to show. Any other
OSError, or a ValueError, means there was no answer: say that documents cannot
be reached just now, and let the rest of the page work.
"""

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from flask import current_app, session

SECONDS = 10        # to wait for an answer
FILE_SECONDS = 60   # and for a whole file


class Refused(Exception):
    """fpro.team said no. With `status` 403 the person has to sign in again."""

    def __init__(self, status: int, words: str):
        super().__init__(words)
        self.status = status


def listed(folder, removed: bool = False, ticket: str | None = None) -> dict:
    """A folder's documents, or its removed ones. Also `largest`, which no
    file can be over, and `large`, over which to ask if it has to be."""
    asked = {"folder": folder, **({"removed": 1} if removed else {})}
    return _json("?" + urlencode(asked), ticket)


def start_upload(file_name: str, folder="", folder_name: str = "", folder_path: str = "",
                 name: str = "", document: str = "", ticket: str | None = None) -> dict:
    """Where to send one file: {"url", "document", "minutes"}. Send it as the
    whole body of a PUT. The answer is the document, or {"error": words}.

    For a new one say the `folder`, what it is called and its page here
    ("/projects/3"); `name` is the file's own unless you give one. For a newer
    version say only which `document`."""
    return _json("/uploads", ticket, file_name=file_name, folder=folder, folder_name=folder_name,
                 folder_path=folder_path, name=name, document=document)


def read(document: str, version: int | None = None, ticket: str | None = None) -> bytes:
    return _ask(_of(document, "file") + (f"?version={version}" if version else ""), ticket,
                None, FILE_SECONDS)


def rename(document: str, name: str, ticket: str | None = None) -> dict:
    return _json(_of(document, "rename"), ticket, name=name)


def use(document: str, version: int, ticket: str | None = None) -> dict:
    """Go back to an older version, which becomes the newest."""
    return _json(_of(document, "use"), ticket, version=version)


def remove(document: str, ticket: str | None = None) -> dict:
    return _json(_of(document, "remove"), ticket, document=document)


def put_back(document: str, ticket: str | None = None) -> dict:
    return _json(_of(document, "put-back"), ticket, document=document)


def rename_folder(folder, name: str, path: str = "", ticket: str | None = None) -> dict:
    """When a project here is called something else."""
    return _json("/folder", ticket, folder=folder, folder_name=name, folder_path=path)


def _of(document: str, what: str) -> str:
    return f"/{quote(document, safe='')}/{what}"


def _json(path: str, ticket: str | None, **form) -> dict:
    return json.loads(_ask(path, ticket, form, SECONDS))


def _ask(path: str, ticket: str | None, form: dict | None, seconds: int) -> bytes:
    """With a `form` it is sent; without one the address is only asked for."""
    ticket = ticket or session.get("fpro_person", {}).get("pass", "")
    question = Request(
        current_app.config.get("FPRO_URL", "https://fpro.team") + "/api/documents" + path,
        data=urlencode(form).encode() if form else None,
        headers={"Authorization": f"Bearer {current_app.config['FPRO_SITE_KEY']}",
                 "X-FPRO-Pass": ticket})
    try:
        with urlopen(question, timeout=seconds) as reply:
            return reply.read()
    except HTTPError as problem:
        try:
            words = json.load(problem)["error"]
        except (ValueError, KeyError, TypeError, OSError, HTTPException):
            raise problem from None   # not its own answer: as good as none
        raise Refused(problem.code, words) from problem
    except HTTPException as broken:  # the answer stopped half way
        raise ConnectionError("The answer broke off") from broken
