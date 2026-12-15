"""The machine agent, published: what the shop laptop installs.

    GET /agent/install.sh                 the script behind the one pasted line
    GET /agent/uninstall.sh
    GET /agent/gpro-machine-agent.tar.gz  the agent package
    GET /agent/version                    the version of that package

**No login, on purpose:** the install line is run by ``curl``, which has no
session, and the installed agent asks for the version with no user at all.
Nothing here is secret: the repository is public, and the package never holds
the machine key (``machine/package.py``).

The package is built from the site's own files the first time it is asked
for, and kept: it cannot change until the next deploy.
"""
from functools import lru_cache

from flask import Blueprint, Response, abort, jsonify, request

from machine.package import ARCHIVE_NAME, SCRIPTS, AgentPackage, build, script

agent_bp = Blueprint('agent', __name__)


@lru_cache(maxsize=1)
def package() -> AgentPackage:
    return build()


@agent_bp.route('/version')
def version():
    return jsonify(version=package().version)


@agent_bp.route(f'/{ARCHIVE_NAME}')
def archive():
    built = package()
    response = Response(built.archive, mimetype='application/gzip')
    response.headers['Content-Disposition'] = f'attachment; filename="{ARCHIVE_NAME}"'
    response.headers['ETag'] = f'"{built.version}"'
    return response


@agent_bp.route('/<name>')
def install_script(name: str):
    if name not in SCRIPTS:
        abort(404)
    # The script installs from the address it was fetched from
    return Response(script(name, request.url_root), mimetype='text/x-shellscript')
