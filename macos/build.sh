#!/bin/bash
# Builds the Strata application for this Mac from the sources next to this file.
#
#   macos/build.sh                build macos/build.noindex/Strata.app
#   macos/build.sh --install      build it and put it in /Applications (replacing an earlier copy of it); when this user
#                                 cannot write there, in ~/Applications. --install DIR puts it in DIR.
#
# To try a version beside the installed one, on this Mac or another, opened by a double click from wherever it is put:
#   macos/build.sh --candidate "OUT/Strata 14.app" [--installed FOLDER] [--pages DIR]
#                                 an application with its own name, identity and support folder that carries the code and the
#                                 built pages (frontend/dist) inside it, for both kinds of Mac. It uses the Python environment
#                                 and the data of the Strata installed in FOLDER (default ~/Coding/strata) and changes neither
#                                 that folder nor the installed application.
#
# Used by the application itself (Check for Updates, Rebuild the Application):
#   macos/build.sh --stage                                 build only
#   macos/build.sh --swap DEST --after-pid PID [--open] [--note FILE]
#                                                          put the staged build at DEST once process PID has ended. When that
#                                                          fails, the copy at DEST (the earlier build) is opened all the same
#                                                          and the reason is written to FILE, which the application shows
#
# Used by the lifecycle tests: a copy with another name and identity, which carries the test channel
#   macos/build.sh --test OUT.app --test-dir DIR --support-name NAME [--ports "P1 P2"] [--env K=V]... [--time K=SECONDS]...
#                  [--hidden] [--real-data] [--checkout DIR] [--carry [--pages DIR]]
# and, for any of the above:
#   --out DIR        where the build is made (default macos/build.noindex)
#   --no-register    the system is not told about the application that was put in place
#
# Needs Xcode's command line tools (swiftc, iconutil, codesign): `xcode-select --install`, once.
# Nothing is downloaded, and the application is signed for this Mac only (an ad-hoc signature).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd -P)"
ROOT="$(cd "$HERE/.." && pwd -P)"
OUT="$HERE/build.noindex"   # .noindex: Spotlight leaves this folder alone, so a search for Strata finds the installed one only
APP=""
VERSION="14.0"
BUNDLE_ID="local.strata-research.Strata"
NAME="Strata"

MODE=build; DEST=""; AFTER_PID=""; OPEN=0; NOTE=""; REGISTER=1; TEST_DIR=""; SUPPORT_NAME=""; PORTS=""; HIDDEN=0; REAL_DATA=0; CHECKOUT="$ROOT"; ENVS=(); TIMES=()
CARRY=0; PAGES=""; CODE_STAMP=""; COMMIT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --install) MODE=install; if [ $# -gt 1 ] && [ "${2#--}" = "$2" ]; then DEST="$2"; shift; fi ;;
    --stage) MODE=build ;;
    --candidate) MODE=candidate; CARRY=1; CHECKOUT="~/Coding/strata"; APP="$2"; shift ;;
    --installed) CHECKOUT="$2"; shift ;;
    --pages) PAGES="$2"; shift ;;
    --carry) CARRY=1 ;;
    --swap) MODE=swap; DEST="$2"; shift ;;
    --after-pid) AFTER_PID="$2"; shift ;;
    --open) OPEN=1 ;;
    --note) NOTE="$2"; shift ;;
    --no-register) REGISTER=0 ;;
    --out) OUT="$2"; shift ;;
    --test) MODE=test; APP="$2"; shift ;;
    --test-dir) TEST_DIR="$2"; shift ;;
    --support-name) SUPPORT_NAME="$2"; shift ;;
    --ports) PORTS="$2"; shift ;;
    --env) ENVS+=("$2"); shift ;;
    --time) TIMES+=("$2"); shift ;;
    --hidden) HIDDEN=1 ;;
    --real-data) REAL_DATA=1 ;;
    --checkout) CHECKOUT="$2"; shift ;;
    -h|--help) sed -n '2,28p' "$0"; exit 0 ;;
    *) echo "build.sh: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
[ -n "$APP" ] || APP="$OUT/Strata.app"
if [ "$MODE" = test ]; then
  if [ -z "$TEST_DIR" ] || [ -z "$SUPPORT_NAME" ]; then echo "build.sh: --test needs --test-dir and --support-name" >&2; exit 2; fi
  BUNDLE_ID="local.strata-research.StrataLifecycleTest"; NAME="Strata Lifecycle Test"
  if [ "$CARRY" = 1 ]; then BUNDLE_ID="${BUNDLE_ID}14"; NAME="Strata Lifecycle Test 14"; fi
elif [ "$MODE" = candidate ]; then
  BUNDLE_ID="local.strata-research.Strata14"; NAME="Strata 14"; SUPPORT_NAME="Strata 14"
fi

# The bundle identifier of the application at a path ("" when there is none to read; PlistBuddy answers a missing file
# with a sentence of its own, so that case is seen first).
bundle_id_of() {
  [ -f "$1/Contents/Info.plist" ] || return 0
  /usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$1/Contents/Info.plist" 2>/dev/null || true
}

# Whether two paths name one and the same folder. (The application may be running from the folder it is built in: then
# the build is in place already, and there is nothing to copy and nothing to clear away.)
same_place() {
  [ -d "$1" ] && [ -d "$2" ] && [ "$(cd "$1" 2>/dev/null && pwd -P)" = "$(cd "$2" 2>/dev/null && pwd -P)" ]
}

# Put a built application where it belongs: copied next to the place first, then swapped in by renaming, so there is
# never half an application there. Only an earlier copy of the same application (the same bundle identifier) is ever replaced.
#
# The swap is two renames. If this script is ended between them (or the Mac loses power), the earlier copy is not lost: it
# is put back at once when the script is ended by a signal or an error, and otherwise the next run finds it next to the
# place and puts it back before doing anything else.
PIP_TMP=""; PIP_OLD=""; PIP_DEST=""
pip_undo() {
  if [ -n "$PIP_DEST" ]; then
    if [ ! -e "$PIP_DEST" ] && [ -n "$PIP_OLD" ] && [ -e "$PIP_OLD" ]; then mv "$PIP_OLD" "$PIP_DEST" 2>/dev/null || true; fi
    if [ -n "$PIP_TMP" ]; then rm -rf "$PIP_TMP"; fi
  fi
  PIP_DEST=""
}
put_in_place() {
  local src="$1" dest="$2" dir base id want left
  dir="$(dirname "$dest")"; base="$(basename "$dest")"
  case "$base" in *.app) ;; *) FAIL_WHY="$dest is not an application"; echo "build.sh: $dest is not an application" >&2; return 1 ;; esac
  want="$(bundle_id_of "$src")"
  case "$want" in local.strata-research.*) ;; *) FAIL_WHY="$src is not a build of Strata"; echo "build.sh: $src is not a build of Strata; nothing was replaced" >&2; return 1 ;; esac
  mkdir -p "$dir"
  # what an interrupted earlier run left: the copy it had moved aside comes back when there is none in place
  for left in "$dir"/."$base".old.*; do
    [ -e "$left" ] || continue
    if [ ! -e "$dest" ] && [ "$(bundle_id_of "$left")" = "$want" ]; then
      mv "$left" "$dest" && echo "build.sh: an earlier run was interrupted; the application it had moved aside is back at $dest"
    fi
  done
  if [ -e "$dest" ]; then
    id="$(bundle_id_of "$dest")"
    if [ "$id" != "$want" ]; then FAIL_WHY="$dest is another application"; echo "build.sh: $dest is another application (${id:-no identifier}); nothing was replaced" >&2; return 1; fi
  fi
  if [ -e "$dest" ]; then  # with a copy in place, what earlier runs left next to it is only in the way
    for left in "$dir"/."$base".old.* "$dir"/."$base".new.*; do
      [ -d "$left" ] && [ ! -L "$left" ] || continue
      id="$(bundle_id_of "$left")"   # a copy that was never finished has none
      if [ "$id" = "$want" ] || { [ -z "$id" ] && [ "${left##*.new.}" != "$left" ]; }; then rm -rf "$left"; fi
    done
  fi
  PIP_TMP="$dir/.$base.new.$$"; PIP_OLD="$dir/.$base.old.$$"; PIP_DEST="$dest"
  trap 'pip_undo; swap_exit' EXIT
  trap 'pip_undo; exit 130' INT TERM HUP
  rm -rf "$PIP_TMP"
  if ! /usr/bin/ditto "$src" "$PIP_TMP"; then
    FAIL_WHY="the new copy could not be written next to $dest (ditto failed: no permission there, or the disk is full)"
    return 1
  fi
  if [ -e "$dest" ]; then mv "$dest" "$PIP_OLD"; fi
  if ! mv "$PIP_TMP" "$dest"; then
    FAIL_WHY="the new copy could not be renamed into place at $dest"
    pip_undo
    trap - INT TERM HUP; trap 'swap_exit' EXIT  # swap_exit does nothing outside --swap
    return 1
  fi
  PIP_DEST=""
  trap - INT TERM HUP; trap 'swap_exit' EXIT
  rm -rf "$PIP_OLD"
  touch "$dest"
  if [ "$REGISTER" = 1 ]; then
    /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$dest" >/dev/null 2>&1 || true
  fi
}

# --swap runs after the application has quit, so nobody sees what it prints. Whatever ends it before the new build is in
# place (a copy that fails, a folder that cannot be written, the application that does not close), the earlier build at
# DEST is opened again and the reason is left in the note file for it to show (V13, macos-app-3). STRATA_BUILD_OPENER
# replaces /usr/bin/open for the tests only.
SWAP_DONE=0; FAIL_WHY=""
OPENER="${STRATA_BUILD_OPENER:-/usr/bin/open}"
swap_exit() {
  [ "$MODE" = swap ] && [ "$SWAP_DONE" = 0 ] || return 0
  SWAP_DONE=1
  local why="${FAIL_WHY:-the swap was interrupted}"
  echo "build.sh: the new application was not put in place: $why" >&2
  if [ -n "$NOTE" ]; then
    mkdir -p "$(dirname "$NOTE")" 2>/dev/null || true
    printf 'The rebuilt Strata application could not replace the one at %s: %s. You are using the earlier build. Choose Check for Updates, then Rebuild the Application, to try again.\n' "$DEST" "$why" > "$NOTE" 2>/dev/null || true
  fi
  if [ "$OPEN" = 1 ] && [ -n "$DEST" ] && [ -d "$DEST" ]; then /usr/bin/env -i "$OPENER" "$DEST" || true; fi
}

if [ "$MODE" = swap ]; then
  set -o errtrace
  trap 'FAIL_WHY="${FAIL_WHY:-line $LINENO: $BASH_COMMAND ended with code $?}"' ERR
  trap 'swap_exit' EXIT
  [ -d "$APP" ] || { echo "build.sh: there is no staged build at $APP" >&2; exit 1; }
  [ -n "$DEST" ] || { echo "build.sh: --swap needs the place of the application" >&2; exit 2; }
  if [ -n "$AFTER_PID" ]; then
    n=0
    while kill -0 "$AFTER_PID" 2>/dev/null && [ "$n" -lt 600 ]; do /bin/sleep 0.2; n=$((n + 1)); done
    if kill -0 "$AFTER_PID" 2>/dev/null; then
      FAIL_WHY="the application (process $AFTER_PID) had not closed after two minutes"
      echo "build.sh: process $AFTER_PID is still running; nothing was replaced" >&2; exit 1
    fi
  fi
  if same_place "$APP" "$DEST"; then
    echo "build.sh: the new application was built where it runs from, at $DEST"
  else
    put_in_place "$APP" "$DEST"  # not in an `if` or `||`: inside those, set -e would not stop it at a failed copy
    rm -rf "$APP"
    echo "build.sh: the new application is in place at $DEST"
  fi
  SWAP_DONE=1
  # opened with an empty environment, the way the Finder opens it
  if [ "$OPEN" = 1 ]; then /usr/bin/env -i "$OPENER" "$DEST"; fi
  exit 0
fi

if [ "$MODE" = candidate ] || [ "$MODE" = test ]; then  # what is at the place that was named is replaced: only ever an earlier build of the same application
  case "$APP" in *.app) ;; *) echo "build.sh: $APP does not end in .app, so it is not the name of an application. Nothing was built." >&2; exit 2 ;; esac
  if [ -e "$APP" ] && [ "$(bundle_id_of "$APP")" != "$BUNDLE_ID" ]; then
    echo "build.sh: $APP is there already and is not an earlier build of $NAME. Nothing was built and nothing was replaced." >&2; exit 1
  fi
fi

if [ "$CARRY" = 1 ]; then  # the pages are carried as they are: an old build of them must not go out with new code
  if [ -z "$PAGES" ]; then
    PAGES="$ROOT/frontend/dist"
    if [ -f "$PAGES/index.html" ] && [ -n "$(cd "$ROOT/frontend" && find src public index.html package.json pnpm-lock.yaml vite.config.ts tsconfig.json -newer dist/index.html -type f 2>/dev/null | head -1)" ]; then
      echo "build.sh: the built pages in $PAGES are older than their sources. Build them first (cd frontend && pnpm build)." >&2; exit 1
    fi
  fi
  if [ ! -f "$PAGES/index.html" ]; then echo "build.sh: there are no built pages in $PAGES. Build them first (cd frontend && pnpm build)." >&2; exit 1; fi
fi

SWIFTC="$(/usr/bin/xcrun --find swiftc 2>/dev/null || true)"
if [ ! -x "$SWIFTC" ]; then
  echo "build.sh: the Swift compiler was not found. Install Xcode's command line tools once (xcode-select --install), then run this again." >&2
  exit 1
fi
SDK="$(/usr/bin/xcrun --sdk macosx --show-sdk-path 2>/dev/null || true)"
case "$(uname -m)" in arm64) TARGET=arm64-apple-macos13.0 ;; *) TARGET=x86_64-apple-macos13.0 ;; esac
COMPILE=("$SWIFTC" -O -swift-version 5 -target "$TARGET")
if [ -n "$SDK" ]; then COMPILE+=(-sdk "$SDK"); fi
# the Python that writes Info.plist is this copy's own (or the system's); the one of the copy the application will start
# is only asked for the stamp of its sources
PY="$ROOT/backend/.venv/bin/python"; [ -x "$PY" ] || PY=/usr/bin/python3

mkdir -p "$OUT"

# The icon is drawn by icon/make_icon.swift, and made again only when that file changes.
ICON="$OUT/Strata.icns"
ICON_KEY="$(/usr/bin/shasum -a 256 "$HERE/icon/make_icon.swift" | cut -c1-16)"
if [ ! -f "$ICON" ] || [ "$(cat "$OUT/icon.key" 2>/dev/null || true)" != "$ICON_KEY" ]; then
  "${COMPILE[@]}" "$HERE/icon/make_icon.swift" -o "$OUT/make_icon"
  rm -rf "$OUT/Strata.iconset"
  "$OUT/make_icon" "$OUT/Strata.iconset" >/dev/null
  /usr/bin/iconutil -c icns "$OUT/Strata.iconset" -o "$ICON"
  echo "$ICON_KEY" > "$OUT/icon.key"
fi

SOURCES=("$HERE"/Sources/*.swift); FLAGS=()
if [ "$MODE" = test ]; then SOURCES+=("$HERE"/TestSupport/*.swift); FLAGS=(-D STRATA_TEST); fi

STAGE="$APP.building.$$"
rm -rf "$STAGE"
mkdir -p "$STAGE/Contents/MacOS" "$STAGE/Contents/Resources"
trap 'rm -rf "$STAGE"' EXIT
if [ "$MODE" = candidate ]; then  # for both kinds of Mac: the one it is carried to may not be of this one's kind
  for ARCH in arm64 x86_64; do
    "$SWIFTC" -O -swift-version 5 -target "$ARCH-apple-macos13.0" ${SDK:+-sdk "$SDK"} "${SOURCES[@]}" -o "$STAGE/Strata.$ARCH"
  done
  /usr/bin/lipo -create "$STAGE/Strata.arm64" "$STAGE/Strata.x86_64" -output "$STAGE/Contents/MacOS/Strata"
  rm -f "$STAGE/Strata.arm64" "$STAGE/Strata.x86_64"
else
  "${COMPILE[@]}" ${FLAGS[@]+"${FLAGS[@]}"} "${SOURCES[@]}" -o "$STAGE/Contents/MacOS/Strata"
fi
cp "$ICON" "$STAGE/Contents/Resources/Strata.icns"

STAMP=""; REMOTE=""
if [ "$CARRY" = 1 ]; then
  CODE="$STAGE/Contents/Resources/strata"
  mkdir -p "$CODE/backend" "$CODE/frontend"
  /usr/bin/rsync -a --exclude __pycache__ --exclude .DS_Store "$ROOT/backend/strata" "$ROOT/backend/pyproject.toml" "$CODE/backend/"
  /usr/bin/rsync -a --exclude .DS_Store "$PAGES/" "$CODE/frontend/dist/"
  # names the folder this code runs from in the application's support folder: another code is another folder
  CODE_STAMP="$(cd "$CODE" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 /usr/bin/shasum -a 256 | /usr/bin/shasum -a 256 | cut -c1-16)"
  COMMIT="$(/usr/bin/git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || true)"
  if [ -n "$COMMIT" ] && [ -n "$(/usr/bin/git -C "$ROOT" status --porcelain -- backend/strata frontend/src macos 2>/dev/null)" ]; then COMMIT="$COMMIT, with changes"; fi
else
  # What the application was built from: "Check for Updates" compares this with the sources on disk.
  STAMP="$( (cd "$CHECKOUT" 2>/dev/null && "$CHECKOUT/backend/.venv/bin/python" -m strata.desktop stamp 2>/dev/null || true) | /usr/bin/sed -n 's/.*"stamp": *"\([0-9a-f]*\)".*/\1/p' | tail -1)"
  # Where this copy came from, to compare with at "Check for Updates". A name or token written into a web address
  # (https://name:token@host/…) is left out: the application's Info.plist is readable by every program on this Mac.
  REMOTE="$(/usr/bin/git -C "$CHECKOUT" remote get-url origin 2>/dev/null | /usr/bin/sed -E 's#^([Hh][Tt][Tt][Pp][Ss]?://)[^/@]*@#\1#' || true)"
fi

"$PY" -I - "$STAGE/Contents/Info.plist" "$NAME" "$BUNDLE_ID" "$VERSION" "$(date +%Y%m%d.%H%M)" "$CHECKOUT" "$STAMP" "$REMOTE" \
      "$TEST_DIR" "$SUPPORT_NAME" "$PORTS" "$HIDDEN" "$REAL_DATA" "$CARRY" "$CODE_STAMP" "$COMMIT" "${#ENVS[@]}" ${ENVS[@]+"${ENVS[@]}"} ${TIMES[@]+"${TIMES[@]}"} <<'PY'
import plistlib
import sys

out, name, bundle_id, version, build, checkout, stamp, remote, test_dir, support, ports, hidden, real, carry, code_stamp, commit, n_env = sys.argv[1:18]
info = {
    "CFBundleName": name, "CFBundleDisplayName": name, "CFBundleIdentifier": bundle_id, "CFBundleExecutable": "Strata",
    "CFBundleIconFile": "Strata", "CFBundlePackageType": "APPL", "CFBundleInfoDictionaryVersion": "6.0",
    "CFBundleShortVersionString": version, "CFBundleVersion": build, "LSMinimumSystemVersion": "13.0",
    "NSHighResolutionCapable": True, "NSPrincipalClass": "NSApplication", "LSApplicationCategoryType": "public.app-category.finance",
    # closing always goes through the application's own Quit, which stops the engine it started
    "NSSupportsAutomaticTermination": False, "NSSupportsSuddenTermination": False,
    "StrataCheckout": checkout, "StrataSourceStamp": stamp, "StrataRemote": remote,
}
if carry == "1":
    info.update({"StrataCarried": True, "StrataCodeStamp": code_stamp, "StrataCommit": commit, "StrataSupportName": support})
if test_dir:  # a test copy: its own folders, ports and data, and no window in front of the person at the Mac
    info.update({"StrataTestDir": test_dir, "StrataSupportName": support, "StrataTestHidden": hidden == "1", "StrataTestRealData": real == "1"})
    if ports.split():
        info["StrataPorts"] = [int(p) for p in ports.split()]
    rest = sys.argv[18:]
    env = dict(a.split("=", 1) for a in rest[:int(n_env)])
    if env:
        info["StrataEnv"] = env
    times = {k: float(v) for k, v in (a.split("=", 1) for a in rest[int(n_env):])}
    if times:  # shorter waits than the application's usual ones, for a test of what happens after them
        info["StrataTestTimes"] = times
    if hidden == "1":
        info["LSUIElement"] = True
with open(out, "wb") as f:
    plistlib.dump(info, f)
PY

/usr/bin/codesign --force --sign - "$STAGE" >/dev/null 2>&1
/usr/bin/codesign --verify --strict --deep "$STAGE"
rm -rf "$APP"
mv "$STAGE" "$APP"
trap - EXIT
if [ "$CARRY" = 1 ]; then
  echo "build.sh: built $APP (carries ${COMMIT:-code of no commit}, $(/usr/bin/lipo -archs "$APP/Contents/MacOS/Strata"); uses the Strata installed in $CHECKOUT)"
else
  echo "build.sh: built $APP (sources ${STAMP:-unknown})"
fi

if [ "$MODE" = install ]; then
  WHY=""
  if [ -z "$DEST" ]; then
    if [ -w /Applications ]; then
      DEST=/Applications
    else
      DEST="$HOME/Applications"
      WHY=" (this user cannot write to /Applications, so the Applications folder of this user is used; Spotlight and the Dock find it there too)"
    fi
  fi
  DEST="$(mkdir -p "$DEST" && cd "$DEST" && pwd -P)"
  if ! same_place "$APP" "$DEST/Strata.app"; then
    put_in_place "$APP" "$DEST/Strata.app"
    rm -rf "$APP"   # one Strata.app on this Mac: the installed one
  fi
  if [ "$REGISTER" = 1 ]; then /usr/bin/mdimport "$DEST/Strata.app" >/dev/null 2>&1 || true; fi
  echo "build.sh: Strata is installed at $DEST/Strata.app$WHY"
  # A second copy of the application elsewhere: Spotlight would offer both, and they would not know of each other's windows.
  {
    for other in /Applications/Strata.app "$HOME/Applications/Strata.app"; do echo "$other"; done
    if [ "$REGISTER" = 1 ]; then /usr/bin/mdfind "kMDItemCFBundleIdentifier == '$BUNDLE_ID'" 2>/dev/null || true; fi
  } | /usr/bin/sort -u | while IFS= read -r other; do
    [ -d "$other" ] || continue
    other="$(cd "$other" 2>/dev/null && pwd -P || true)"
    [ -n "$other" ] || continue
    if [ "$other" != "$DEST/Strata.app" ] && [ "$(bundle_id_of "$other")" = "$BUNDLE_ID" ]; then
      echo "build.sh: another copy of the Strata application is at $other. Move it to the Trash, so that there is one to open."
    fi
  done
  # A copy that is open now keeps running the build it was started from.
  /bin/ps -axo pid=,comm= 2>/dev/null | while read -r pid comm; do
    case "$comm" in */Contents/MacOS/Strata) ;; *) continue ;; esac
    running="${comm%/Contents/MacOS/Strata}"
    if [ "$running" = "$DEST/Strata.app" ]; then
      echo "build.sh: Strata is open now (process $pid). Quit it and open it again to use the new build."
    elif [ "$(bundle_id_of "$running")" = "$BUNDLE_ID" ]; then
      echo "build.sh: another copy of the Strata application is open now (process $pid, $running); it is not the one that was just installed."
    fi
  done
fi
