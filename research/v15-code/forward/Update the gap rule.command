#!/bin/bash
# Double-click this file in Finder. It brings the paper record of the gap rule up to date from the prices Strata has stored on this Mac and opens its page.
# It sends nothing, trades nothing and leaves nothing running. A Terminal window shows for a few seconds; afterwards it can be closed.

here="$(cd "$(dirname "$0")" && pwd)"
home=""
try() {  # a folder is Strata's when it holds the program and its own Python; the first one found counts
  local d="${1/#\~/$HOME}"
  if [ -z "$home" ] && [ -n "$d" ] && [ -x "$d/backend/.venv/bin/python" ] && [ -f "$d/backend/strata/config.py" ]; then home="$d"; fi
}
asked() { [ -f "$1" ] && try "$(/usr/libexec/PlistBuddy -c "Print :$2" "$1" 2>/dev/null)"; }

d="$here"; while [ "$d" != "/" ] && [ "$d" != "." ]; do try "$d"; d="$(dirname "$d")"; done        # the Strata folder this file lies in
for f in "$HOME"/Library/Preferences/local.strata-research.*.plist; do asked "$f" checkout; done    # the one chosen in the application
for f in /Applications/Strata*.app "$HOME"/Applications/Strata*.app; do asked "$f/Contents/Info.plist" StrataCheckout; done   # the one the application was made from
if [ -z "$home" ]; then
  while read -r f; do asked "$f/Contents/Info.plist" StrataCheckout; done < <(/usr/bin/mdfind "kMDItemCFBundleIdentifier == 'local.strata-research.*'" 2>/dev/null)
fi
try "$HOME/Coding/strata"

stay() { read -n 1 -s -r -p "Press any key to finish."; echo; exit "$1"; }
if [ -z "$home" ]; then
  echo "Strata's folder was not found on this Mac. Put the folder “research” into the folder Strata was installed from (usually Coding/strata in your home folder), then double-click this file again."
  stay 1
fi
echo "Reading the stored QQQ prices ..."
"$home/backend/.venv/bin/python" -I "$here/follow_gap_rule.py" --home "$home"
code=$?
if [ $code -ne 0 ]; then
  [ $code -eq 1 ] && echo "Something unexpected happened. What was recorded before is still there."
  stay $code
fi
[ -n "$NO_PAGE" ] || open "$here/FOLLOW_THE_GAP_RULE.html"
echo "This window can be closed."
