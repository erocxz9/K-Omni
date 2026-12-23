#!/bin/sh
# Runs a command on a virtual screen that has what a person's desktop has: a session bus and a window manager. It gets a runtime
# folder of its own: the accessibility service of a real desktop would otherwise end together with this one.
XDG_RUNTIME_DIR=$(mktemp -d) && export XDG_RUNTIME_DIR || exit 1
dbus-run-session -- xvfb-run -a -s '-screen 0 1400x1000x24' sh -c 'xfwm4 --compositor=off >/dev/null 2>&1 & sleep 2; "$@"; code=$?; kill $!; exit $code' sh "$@"
code=$?
rm -rf --one-file-system "$XDG_RUNTIME_DIR"   # never into a folder that a desktop service has mounted there
exit $code
