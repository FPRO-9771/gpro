#!/bin/sh
# GPRO machine agent: install, repair or update. macOS.
#
#   curl -fsSL https://cnc.fpro.team/agent/install.sh | sh
#
# Everything goes in your own folders; no admin password is asked for.
# Running it again repairs what is there and updates it to the site's version.
# To remove it all: curl -fsSL https://cnc.fpro.team/agent/uninstall.sh | sh
#
# Set first, to change what it does:
#   GPRO_MACHINE_KEY   the machine key, so the script does not ask for it
#   GPRO_AGENT_NAME    what this agent is called ("Shop laptop")
#   GPRO_AGENT_PORT    the port of the local API (8765)

set -eu

# The site this script came from. The site fills it in when it serves the script.
SITE="${GPRO_SITE:-__SITE__}"
PORT="${GPRO_AGENT_PORT:-8765}"
PYTHON_VERSION="3.12"
APP="$HOME/Library/Application Support/GPRO Machine Agent"
ARCHIVE="gpro-machine-agent.tar.gz"
# What "status" ends with when a program is running (machine/server/service.py)
EXIT_BUSY=4
ANSWER_TRIES=30

say() { printf '%s\n' "$*"; }
fail() { printf '\n✗ %s\n' "$*" >&2; exit 1; }

# The installed agent's own command line
agent() { (cd "$APP/current" && ./.venv/bin/python -m machine.server "$@"); }

answers() {
    curl -fsS -o /dev/null -H "Origin: $SITE" "http://127.0.0.1:$PORT/machine/api/status" 2>/dev/null
}

wait_for_answer() {
    tries=0
    while [ "$tries" -lt "$ANSWER_TRIES" ]; do
        if answers; then return 0; fi
        tries=$((tries + 1))
        sleep 1
    done
    return 1
}

# Keep the agent running from the package "current" points at
set_up() {
    ( cd "$APP/current" &&
      GPRO_MACHINE_KEY="$KEY" ./.venv/bin/python -m machine.server setup \
          --site "$SITE" --listen "$PORT" ${GPRO_AGENT_NAME:+--name "$GPRO_AGENT_NAME"} \
          --python "$APP/current/.venv/bin/python" --home "$APP/current" )
}

main() {
    [ "$(uname -s)" = "Darwin" ] || fail "This installs the agent on a Mac only, so far."
    case "$SITE" in http://*|https://*) ;; *) fail "No site to install from: set GPRO_SITE." ;; esac
    command -v curl >/dev/null || fail "curl is needed and was not found."

    say "GPRO machine agent, from $SITE"
    mkdir -p "$APP/versions"

    # Never under a running cut
    previous=""
    if [ -x "$APP/current/.venv/bin/python" ]; then
        previous="$(readlink "$APP/current" || true)"
        code=0
        agent status >/dev/null 2>&1 || code=$?
        [ "$code" -ne "$EXIT_BUSY" ] ||
            fail "A program is running on the machine. Run this again when it has finished."
    fi

    # The machine key. Asked of the terminal, never of standard input: under
    # "curl ... | sh" standard input is this script.
    KEY="${GPRO_MACHINE_KEY:-}"
    if [ -z "$KEY" ] && (: < /dev/tty) 2>/dev/null; then
        if [ -f "$APP/agent.json" ]; then
            printf 'Machine key (Return to keep the one this laptop has): ' > /dev/tty
        else
            printf 'Machine key, from the set-up page (Return to do without for now): ' > /dev/tty
        fi
        IFS= read -r KEY < /dev/tty || KEY=""
    fi

    # The package
    work="$(mktemp -d "$APP/versions/new.XXXXXX")"
    trap 'rm -rf "$work"' EXIT
    say "Downloading the agent…"
    curl -fsSL "$SITE/agent/$ARCHIVE" -o "$work/$ARCHIVE" || fail "Could not download the agent from $SITE."
    mkdir "$work/package"
    tar -xzf "$work/$ARCHIVE" -C "$work/package"
    version="$(cat "$work/package/machine/server/VERSION")"
    [ -n "$version" ] || fail "The download is not the agent."

    # In place under its version. "current" still points at the one that is running.
    target="$APP/versions/$version"
    rm -rf "$target"
    mv "$work/package" "$target"

    # uv, which fetches Python: kept in the agent's own folder, off your PATH
    uv="$APP/uv/uv"
    export UV_CACHE_DIR="$APP/uv/cache"
    export UV_PYTHON_INSTALL_DIR="$APP/python"
    if [ ! -x "$uv" ]; then
        say "Installing uv…"
        curl -LsSf https://astral.sh/uv/install.sh |
            env UV_UNMANAGED_INSTALL="$APP/uv" sh >/dev/null 2>&1 ||
            fail "Could not install uv (https://astral.sh/uv)."
    fi

    say "Installing Python $PYTHON_VERSION and what the agent needs…"
    "$uv" venv --quiet --python "$PYTHON_VERSION" "$target/.venv" ||
        fail "Could not install Python $PYTHON_VERSION."
    "$uv" pip install --quiet --python "$target/.venv/bin/python" \
        -r "$target/machine/requirements.txt" ||
        fail "Could not install what the agent needs."

    rm -f "$APP/current"
    ln -s "versions/$version" "$APP/current"

    say "Starting it…"
    if set_up && wait_for_answer; then
        # Keep this version and the one before it
        for old in "$APP/versions"/*; do
            case "versions/$(basename "$old")" in
                "versions/$version"|"$previous") ;;
                *) rm -rf "$old" ;;
            esac
        done
        say ""
        say "✓ GPRO machine agent is running (version $version). Now go back to the set-up page in your browser."
        return 0
    fi

    # It did not start: back to the version that was running
    if [ -n "$previous" ] && [ "$previous" != "versions/$version" ] && [ -d "$APP/$previous" ]; then
        rm -f "$APP/current"
        ln -s "$previous" "$APP/current"
        KEY=""
        if set_up && wait_for_answer; then
            fail "The new version did not start, so the one before it is running again. Its log: $HOME/Library/Logs/GPRO Machine Agent"
        fi
    fi
    fail "The agent did not start. Its log: $HOME/Library/Logs/GPRO Machine Agent"
}

main "$@"
