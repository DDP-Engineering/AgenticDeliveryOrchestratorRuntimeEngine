#!/bin/sh
# Install and update ADORE as systemd services on a Linux server and show their state.
set -eu
fail() {
    printf 'adore-server: error: %s\n' "$1" >&2
    exit 1
}
PATH="${PATH:+$PATH:}/usr/bin:/bin"
export PATH
# The package's own Python cannot start on another system, so these two come first.
[ "$(uname -s)" = Linux ] || fail "this command needs Linux with systemd"
case "$(uname -m)" in
    x86_64 | amd64) ;;
    *) fail "this package is for x64 processors; this computer has $(uname -m)" ;;
esac
# The command is also started through the link in ~/.local/bin.
script=$(readlink -f -- "$0") || fail "cannot find the folder of $0"
bundle_dir=${script%/*}
exec "$bundle_dir/python/bin/python3.12" -I -B "$bundle_dir/adore_server" "$@"
