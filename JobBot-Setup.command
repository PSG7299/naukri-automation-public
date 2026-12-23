#!/bin/bash
# Job Bot for Mac: one-line setup for Naukri + LinkedIn job automation.
# First time, paste this into Terminal:
#   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/PSG7299/naukri-automation-public/main/JobBot-Setup.command)"
# It checks the tools, makes your own PRIVATE copy on GitHub and walks you through
# setup. Afterwards the "Job Bot" shortcut on your desktop opens the menu.
set -e
SOURCE="${JOBBOT_SOURCE:-https://raw.githubusercontent.com/PSG7299/naukri-automation-public/main}"
TOOLS="$HOME/naukri-bot/tools"
PY=/usr/bin/python3   # Apple's own: comes with the command line tools, along with git

if [ "$(uname)" != "Darwin" ]; then echo "This is the Mac setup. On Windows use JobBot-Setup.bat."; exit 1; fi

# git and python3
if ! xcode-select -p >/dev/null 2>&1; then
  echo "Your Mac needs Apple's command line tools (git and Python). A window opens: click Install."
  xcode-select --install >/dev/null 2>&1 || true
  read -r -p "When that installation has finished, press Enter here: "
  if ! xcode-select -p >/dev/null 2>&1; then echo "The tools aren't there yet. Run the setup again once they are."; exit 1; fi
fi

# GitHub's command line tool: the one already installed, else GitHub's own download
find_gh() { command -v gh || { [ -x "$TOOLS/gh/bin/gh" ] && echo "$TOOLS/gh/bin/gh"; } || true; }
GH="$(find_gh)"
if [ -z "$GH" ]; then
  echo "Downloading GitHub CLI ..."
  tag="$(curl -fsSLI -o /dev/null -w '%{url_effective}' https://github.com/cli/cli/releases/latest)"; ver="${tag##*/v}"
  arch=amd64; if [ "$(uname -m)" = "arm64" ]; then arch=arm64; fi
  zip="gh_${ver}_macOS_${arch}.zip"; tmp="$(mktemp -d)"
  curl -fsSL -o "$tmp/$zip" "https://github.com/cli/cli/releases/download/v${ver}/$zip"
  curl -fsSL -o "$tmp/sums" "https://github.com/cli/cli/releases/download/v${ver}/gh_${ver}_checksums.txt"
  (cd "$tmp" && grep " $zip\$" sums | shasum -a 256 -c - >/dev/null) || { echo "The GitHub CLI download is damaged. Try again."; exit 1; }
  unzip -q "$tmp/$zip" -d "$tmp"
  mkdir -p "$TOOLS"; rm -rf "$TOOLS/gh"; mv "$tmp/gh_${ver}_macOS_${arch}" "$TOOLS/gh"
  rm -rf "$tmp"; GH="$(find_gh)"
fi
export PATH="$(dirname "$GH"):$PATH"

if [ ! -d "/Applications/Google Chrome.app" ] && [ ! -d "$HOME/Applications/Google Chrome.app" ]; then
  echo "Google Chrome is needed. Install it from the page that opens (drag it to Applications)."
  open "https://www.google.com/chrome/"
  read -r -p "When Chrome is installed, press Enter here: "
fi
if [ "$1" = "--tools-only" ]; then echo "Tools ready: $("$GH" --version | head -1), $("$PY" --version)"; exit 0; fi

if ! "$GH" auth status >/dev/null 2>&1; then
  echo "Sign in to GitHub: a code appears below; press Enter, then paste it in the browser page and approve."
  "$GH" auth login --hostname github.com --git-protocol https --web
fi
"$GH" auth setup-git

# Inside a downloaded repo: open the menu. Piped from the web: make/find the repo first.
here="$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd)"
if [ -f "$here/setup/menu.py" ]; then
  cd "$here"
  if [ ! -x .venv/bin/python ]; then
    echo "Preparing the bot (once, about a minute) ..."
    "$PY" -m venv .venv
    .venv/bin/python -m pip install -q --disable-pip-version-check --upgrade pip
  fi
  .venv/bin/python -m pip install -q --disable-pip-version-check --only-binary=:all: -r requirements.txt
  exec .venv/bin/python setup/menu.py "$@"
fi
echo "=== Job Bot setup ==="
boot="$(mktemp -d)/bootstrap.py"
curl -fsSL -o "$boot" "$SOURCE/setup/bootstrap.py"
exec "$PY" "$boot" "$GH"
