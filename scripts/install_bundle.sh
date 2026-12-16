#!/bin/bash
# Keep a restorable, verified archive outside Launch Services discovery.
# Called after the installer has checked the destination and stopped for a live app.
set -euo pipefail
[[ $# == 3 && "$1" = */Moot.app && "$2" = /*/Moot.app && "$3" = /* ]] || exit 2
src="$1"; app="$2"; backups="$3"
verified() {
  [[ ! -L "$1" && "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$1/Contents/Info.plist")" = local.moot.voice ]] &&
    codesign --verify --deep --strict "$1"
}
verified "$src"
[[ ! -L "$app" ]]
if [[ -e "$app" ]]; then verified "$app"; fi
umask 077
tmp="$(mktemp -d "${app%/*}/.moot.XXXXXX")"
cleanup() {
  if [[ -d "$tmp/previous" && ! -e "$app" ]]; then
    mv "$tmp/previous" "$app" || return 1
  fi
  # A failed rollback keeps the original bundle available for recovery.
  if [[ -d "$tmp/previous" && ! -f "${archive:-}" ]]; then return 1; fi
  rm -r -- "$tmp"
}
trap cleanup EXIT
ditto "$src" "$tmp/Moot.app"
if [[ -n ${MOOT_SIGN_IDENTITY:-} ]]; then
  [[ "$MOOT_SIGN_IDENTITY" =~ ^[[:xdigit:]]{40}$ ]] || { echo "Use the 40-character certificate fingerprint." >&2; exit 2; }
  args=(--force --sign "$MOOT_SIGN_IDENTITY")
  if [[ -n ${MOOT_SIGN_KEYCHAIN:-} ]]; then args+=(--keychain "$MOOT_SIGN_KEYCHAIN"); fi
  codesign "${args[@]}" "$tmp/Moot.app"
fi
verified "$tmp/Moot.app"
if [[ -d "$app" ]]; then
  # A signed installation must never silently fall back to ad hoc signing.
  if ! codesign -dv "$app" 2>&1 | grep '^Signature=adhoc$' >/dev/null; then
    requirement="$(codesign -d -r- "$app" 2>&1 | sed -n 's/^designated => //p')"
    [[ -n "$requirement" ]] && codesign --verify -R="$requirement" "$tmp/Moot.app" || {
      echo "The new build does not match the installed signing identity. Use the original MOOT_SIGN_IDENTITY." >&2
      exit 1
    }
  fi
  mkdir -p "$backups"
  archive="$(mktemp -d "$backups/$(date +%Y%m%d-%H%M%S).XXXXXX")/Moot.app.zip"
  ditto -c -k --sequesterRsrc --keepParent "$app" "$archive"
  ditto -x -k "$archive" "$tmp/verify"
  verified "$tmp/verify/Moot.app"
  diff -qr "$app" "$tmp/verify/Moot.app"
  mv "$app" "$tmp/previous"
fi
mv "$tmp/Moot.app" "$app"
