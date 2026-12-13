#!/bin/bash
# Makes the login screen (SDDM) use the same monitor layout as your session:
# rotation, position, refresh rate and scale set in the corico.monitor panel.
# The lock screen already follows it, since it runs inside your Hyprland.
#
#   greeter/install.sh              install (asks for your password once)
#   greeter/install.sh --uninstall  go back to Omarchy's stock login screen
set -euo pipefail

DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [[ -n ${PKEXEC_UID:-} ]]; then
  USER_NAME="$(id -un "$PKEXEC_UID")"
else
  USER_NAME="${SUDO_USER:-$(id -un)}"
fi
STATE=/var/lib/corico-monitor
# Root's copy of the layout, the only one the login screen reads.
SYSTEM=/var/lib/corico-monitor-system
LIB=/usr/local/lib/corico-monitor
UNITS=/etc/systemd/system
LUA=/etc/sddm/corico-hyprland.lua
CONF=/etc/sddm.conf.d/20-corico-monitor.conf
SUDO=sudo
[[ $EUID -eq 0 ]] && SUDO=

if [[ ${1:-} == "--uninstall" ]]; then
  $SUDO systemctl disable --now corico-monitor-greeter.path 2>/dev/null || true
  $SUDO rm -f "$UNITS/corico-monitor-greeter.path" "$UNITS/corico-monitor-greeter.service"
  $SUDO systemctl daemon-reload
  $SUDO rm -f "$CONF" "$LUA" "$LIB/greeter-sync" "$SYSTEM/greeter-monitors"
  # The boot splash (boot/install.sh) reads with read-safe and keeps its
  # layout in the same folders.
  [[ -e $LIB/boot-sync ]] || $SUDO rm -f "$LIB/read-safe"
  $SUDO rm -f "$STATE/greeter-monitors"
  $SUDO rmdir "$LIB" "$STATE" "$SYSTEM" 2>/dev/null || true
  echo "Login screen back to Omarchy's default."
  exit 0
fi

$SUDO install -d -m 755 -o "$USER_NAME" -g "$USER_NAME" "$STATE"
$SUDO install -d -m 755 "$LIB" "$SYSTEM"
$SUDO install -m 755 "$DIR/../boot/read-safe" "$LIB/read-safe"
$SUDO install -m 755 "$DIR/greeter-sync" "$LIB/greeter-sync"
$SUDO install -m 644 "$DIR/corico-monitor-greeter.path" "$UNITS/corico-monitor-greeter.path"
$SUDO install -m 644 "$DIR/corico-monitor-greeter.service" "$UNITS/corico-monitor-greeter.service"
$SUDO systemctl daemon-reload
$SUDO systemctl enable --now corico-monitor-greeter.path
$SUDO install -D -m 644 "$DIR/hyprland.lua" "$LUA"
printf '[Wayland]\nCompositorCommand=start-hyprland -- --config %s\n' "$LUA" \
  | $SUDO tee "$CONF" >/dev/null
$SUDO chmod 644 "$CONF"

# Write the current layout now, so the next login screen already uses it.
# Run as root (pkexec), there's no Hyprland session to read: the panel writes
# it on its next change, or run: displayctl.py sync-greeter
if [[ $EUID -ne 0 ]]; then
  python3 "$DIR/../displayctl.py" sync-greeter || true
fi
# And copy whatever is there now, in case the panel had already written it.
$SUDO "$LIB/greeter-sync" || true
echo "Done. The login screen now follows the display panel."
