#!/bin/bash
# Sets this Mac up to send GPRO's prints to the 3D printers. GPRO gives a mentor the line to paste:
# Settings > 3D Printers > Set Up a Mac. Running it again repairs it.
#
# It puts everything in one folder, runs as an account of its own that can do little else, and
# starts with the Mac. remove.sh takes it all away again.

main() {
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
URL='@GPRO_URL@'
CODE="${1:-}"
HOME_DIR='/Library/Application Support/GPRO Print Helper'
NAME=team.fpro.print-helper
ACCOUNT=_gproprint
PLIST="/Library/LaunchDaemons/$NAME.plist"

fail() { echo; echo "It didn't work: $1"; echo 'Once that is sorted out, paste the line again.'; exit 1; }

[ "$(uname)" = Darwin ] || fail 'this is only for Macs.'
[ "$(id -u)" = 0 ] || fail 'paste the whole line, with sudo in it.'
[ -n "$CODE" ] || fail 'part of the line is missing. Copy it from GPRO again.'

# A Python of its own, so that nothing on the Mac can break it
RELEASE=https://github.com/astral-sh/python-build-standalone/releases/download/20261215
case "$(uname -m)" in
  arm64) CHIP=aarch64; SUM=d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8 ;;
  x86_64) CHIP=x86_64; SUM=f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0 ;;
  *) fail 'this kind of Mac is not known.' ;;
esac
PAHO=https://files.pythonhosted.org/packages/bf/af/fea4b0ee14cee6149f18d180430a14be0963b9a4fbc7875421a7de75f831/paho_mqtt-2.2.0-py3-none-any.whl
PAHO_SUM=3243630f7c2b05f71d1de8c6f59865eb04d3a59ae8c866e92377faed6753db4d

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
get() { # address, where to, what it must add up to
  curl -fsSL --retry 2 --proto '=https' -o "$2" "$1" || fail 'a download failed. Is this Mac on the internet?'
  echo "$3  $2" | shasum -a 256 -c - >/dev/null 2>&1 || fail 'a download was not what it should be.'
}
echo '1 of 4  Downloading (about 20 MB)...'
get "$RELEASE/cpython-3.13.18%2B20261215-$CHIP-apple-darwin-install_only_stripped.tar.gz" "$WORK/python.tar.gz" "$SUM"
get "$PAHO" "$WORK/paho.whl" "$PAHO_SUM"
mkdir -p "$WORK/new/lib" "$WORK/new/versions"
tar -xzf "$WORK/python.tar.gz" -C "$WORK/new"
unzip -q "$WORK/paho.whl" -d "$WORK/new/lib"

echo '2 of 4  Connecting to GPRO...'
COMPUTER="$(scutil --get ComputerName 2>/dev/null || hostname -s)"
"$WORK/new/python/bin/python3" -I - "$URL" "$CODE" "$COMPUTER" "$WORK/new" "$HOME_DIR/config.json" <<'PYTHON' || fail 'see above.'
import hashlib, io, json, os, sys, urllib.error, urllib.request, zipfile
url, code, computer, new, old = sys.argv[1:]
def ask(op, data, key=''):
    request = urllib.request.Request(f'{url}/helper/ops/{op}', json.dumps(data).encode(), {
        'Content-Type': 'application/json', 'Authorization': f'Bearer {key}', 'User-Agent': 'GPRO-Print-Helper'})
    try:
        return urllib.request.urlopen(request, timeout=30).read()
    except urllib.error.HTTPError as error:
        try:
            sys.exit(json.loads(error.read())['message'])
        except (ValueError, KeyError):
            sys.exit(f'GPRO answered {error.code}.')
    except OSError as error:
        sys.exit(f'GPRO did not answer: {error}')
try:
    before = json.load(open(old)).get('id')
except (OSError, ValueError):
    before = None
me = json.loads(ask('enroll_print_helper', {'code': code, 'computer': computer[:60], 'helper_id': before}))['data']
program = ask('get_print_helper_program', {}, me['key'])
version = hashlib.sha256(program).hexdigest()
zipfile.ZipFile(io.BytesIO(program)).extractall(f'{new}/versions/{version}')
os.symlink(f'versions/{version}', f'{new}/current')
with open(os.open(f'{new}/config.json', os.O_WRONLY | os.O_CREAT, 0o600), 'w') as file:
    json.dump({'url': url, **me}, file)
PYTHON

echo '3 of 4  Installing...'
if ! id "$ACCOUNT" >/dev/null 2>&1; then
  NUMBER=''
  for try in $(seq 450 499); do
    if [ -z "$(dscl . -search /Users UniqueID "$try")$(dscl . -search /Groups PrimaryGroupID "$try")" ]; then
      NUMBER=$try; break
    fi
  done
  [ -n "$NUMBER" ] || fail 'there is no room for its account.'
  dscl . -create "/Groups/$ACCOUNT"
  dscl . -create "/Groups/$ACCOUNT" PrimaryGroupID "$NUMBER"
  dscl . -create "/Users/$ACCOUNT"
  dscl . -create "/Users/$ACCOUNT" UniqueID "$NUMBER"
  dscl . -create "/Users/$ACCOUNT" PrimaryGroupID "$NUMBER"
  dscl . -create "/Users/$ACCOUNT" UserShell /usr/bin/false
  dscl . -create "/Users/$ACCOUNT" NFSHomeDirectory /var/empty
  dscl . -create "/Users/$ACCOUNT" RealName 'GPRO Print Helper'
  dscl . -create "/Users/$ACCOUNT" IsHidden 1
fi

# Starts whichever version is current. After 5 starts that never got through to GPRO, it goes back
# to the version before, if that one ever did. No internet is not the version's fault, so the
# program itself keeps going without it, and doesn't end
cat > "$WORK/new/run.sh" <<'RUN'
#!/bin/sh
cd "$PRINT_HELPER_HOME" || exit 1
now="$(readlink current)"
if [ ! -e "$now/good" ]; then
  echo x >> "$now/starts"
  before="$(readlink previous 2>/dev/null)"
  if [ "$(wc -l < "$now/starts")" -gt 5 ] && [ -n "$before" ] && [ -e "$before/good" ]; then
    basename "$now" >> bad
    ln -sfn "$before" current
  fi
fi
export PYTHONPATH="$PRINT_HELPER_HOME/lib:$PRINT_HELPER_HOME/$(readlink current)"
export PYTHONDONTWRITEBYTECODE=1
exec python/bin/python3 -m print_helper
RUN

launchctl bootout "system/$NAME" >/dev/null 2>&1 || true
[ -f "$HOME_DIR/certificates.json" ] && cp "$HOME_DIR/certificates.json" "$WORK/new/"
rm -rf "$HOME_DIR"
mkdir -p "$HOME_DIR"
cp -R "$WORK/new/." "$HOME_DIR/"
# It can change its own versions and notes, but not its Python or what the Mac starts
chown -R root:wheel "$HOME_DIR"
chown "$ACCOUNT:$ACCOUNT" "$HOME_DIR"
chown -hR "$ACCOUNT:$ACCOUNT" "$HOME_DIR/versions" "$HOME_DIR/current" "$HOME_DIR/config.json"
[ -f "$HOME_DIR/certificates.json" ] && chown "$ACCOUNT:$ACCOUNT" "$HOME_DIR/certificates.json"
chmod 755 "$HOME_DIR" "$HOME_DIR/run.sh"
chmod 600 "$HOME_DIR/config.json"

cat > "$PLIST" <<PLIST_END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$NAME</string>
  <key>ProgramArguments</key><array><string>/bin/sh</string><string>$HOME_DIR/run.sh</string></array>
  <key>EnvironmentVariables</key><dict><key>PRINT_HELPER_HOME</key><string>$HOME_DIR</string></dict>
  <key>UserName</key><string>$ACCOUNT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
</dict></plist>
PLIST_END
chown root:wheel "$PLIST"
chmod 644 "$PLIST"
launchctl enable "system/$NAME"
launchctl bootstrap system "$PLIST" || fail 'the Mac would not start it. Restart the Mac.'

echo '4 of 4  Waiting for it to connect...'
for _ in $(seq 30); do
  if [ -e "$HOME_DIR/current/good" ]; then
    echo
    echo "Done. $COMPUTER can send prints now, for everyone who uses it. You can close this window."
    exit 0
  fi
  sleep 1
done
echo
echo "It is installed, but hasn't connected to GPRO yet. What it says:"
tail -5 "$HOME_DIR/log.txt" 2>/dev/null || true
exit 1
}

# All of it at once, so that half a download does nothing
main "$@"
