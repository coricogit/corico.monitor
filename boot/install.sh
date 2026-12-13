#!/bin/bash
# Makes the boot splash (the Omarchy logo and the disk unlock prompt) turn each
# monitor the way the corico.monitor panel has it.
#
#   boot/install.sh              install (asks for your password once)
#   boot/install.sh --uninstall  go back to Omarchy's stock boot splash
#
# Omarchy draws the boot splash with sway inside the initramfs. This adds a
# mkinitcpio hook that changes the image's copy of the splash's sway.conf, and
# rebuilds the boot images once. From then on the panel writes each monitor's
# rotation to /var/lib/corico-monitor/boot-monitors, and a root service copies
# it to the ESP, which the splash reads at boot: no rebuild and no password on
# later changes. Nothing in /usr/share/omarchy and no kernel option changes.
set -euo pipefail

DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
if [[ -n ${PKEXEC_UID:-} ]]; then
  USER_NAME="$(id -un "$PKEXEC_UID")"
else
  USER_NAME="${SUDO_USER:-$(id -un)}"
fi
STATE=/var/lib/corico-monitor
# Root's own files (the rebuild stamp, the login screen's layout copy): never
# in $STATE, which is the user's folder.
SYSTEM=/var/lib/corico-monitor-system
LIB=/usr/local/lib/corico-monitor
HOOK=/etc/initcpio/install/corico-monitor-splash
DROPIN=/etc/mkinitcpio.conf.d/zz-corico-monitor.conf
UNITS=/etc/systemd/system
SUDO=sudo
[[ $EUID -eq 0 ]] && SUDO=

rebuild() {
  echo "Rebuilding the boot images (this takes a minute)..."
  if command -v omarchy-boot-rebuild >/dev/null; then
    $SUDO omarchy-boot-rebuild
  else
    $SUDO mkinitcpio -P
  fi
}

if [[ ${1:-} == "--uninstall" ]]; then
  $SUDO systemctl disable --now corico-monitor-boot.path 2>/dev/null || true
  # With no layout, boot-sync takes the credential off the ESP.
  if [[ -x $LIB/boot-sync ]]; then
    $SUDO env CORICO_MONITOR_BOOT_LAYOUT=/dev/null "$LIB/boot-sync" || true
  fi
  $SUDO rm -f "$UNITS/corico-monitor-boot.path" "$UNITS/corico-monitor-boot.service"
  $SUDO systemctl daemon-reload
  $SUDO rm -f "$HOOK" "$DROPIN" "$LIB/splash-rotate" "$LIB/boot-sync" "$LIB/splash-data" "$STATE/boot-monitors" "$STATE/baked" "$SYSTEM/baked"
  # The login screen (greeter/install.sh) reads with read-safe too.
  [[ -e $LIB/greeter-sync ]] || $SUDO rm -f "$LIB/read-safe"
  $SUDO rmdir "$LIB" "$STATE" "$SYSTEM" 2>/dev/null || true
  rebuild
  echo "Boot splash back to Omarchy's default."
  exit 0
fi

if [[ ! -f /etc/initcpio/install/omarchy-splash && ! -f /usr/lib/initcpio/install/omarchy-splash ]]; then
  echo "This Omarchy has no omarchy-splash boot splash; nothing to do." >&2
  exit 1
fi

$SUDO install -d -m 755 "$LIB"
$SUDO install -m 755 "$DIR/splash-rotate" "$LIB/splash-rotate"
$SUDO install -m 755 "$DIR/boot-sync" "$LIB/boot-sync"
$SUDO install -m 755 "$DIR/splash-data" "$LIB/splash-data"
$SUDO install -m 755 "$DIR/read-safe" "$LIB/read-safe"
$SUDO install -D -m 644 "$DIR/corico-monitor-splash" "$HOOK"
$SUDO install -D -m 644 "$DIR/mkinitcpio.conf" "$DROPIN"

# The panel writes the layout as you; the service only reads it.
$SUDO install -d -m 755 -o "$USER_NAME" -g "$USER_NAME" "$STATE"
[[ -e $STATE/boot-monitors ]] || $SUDO install -m 644 -o "$USER_NAME" -g "$USER_NAME" /dev/null "$STATE/boot-monitors"

$SUDO install -m 644 "$DIR/corico-monitor-boot.path" "$UNITS/corico-monitor-boot.path"
$SUDO install -m 644 "$DIR/corico-monitor-boot.service" "$UNITS/corico-monitor-boot.service"
$SUDO systemctl daemon-reload
$SUDO systemctl enable --now corico-monitor-boot.path

rebuild
# What that rebuild baked in, so boot-sync rebuilds only after a change.
# Older versions kept it in $STATE; rm only unlinks, even a symlink.
$SUDO rm -f "$STATE/baked"
$SUDO install -d -m 755 "$SYSTEM"
"$LIB/splash-data" stamp | $SUDO tee "$SYSTEM/baked" >/dev/null

# Write the current layout now. Run as root (pkexec) there's no Hyprland
# session to read: the panel writes it on its next change, or run:
#   displayctl.py sync-boot
if [[ $EUID -ne 0 ]]; then
  python3 "$DIR/../displayctl.py" sync-boot || true
fi
echo "Done. The boot splash now follows the display panel."
