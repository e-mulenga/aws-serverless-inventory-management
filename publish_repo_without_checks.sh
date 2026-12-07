#!/usr/bin/env bash
# Publishes a repository to your GitHub portfolio for the first time.
#
# Usage:  scripts/publish_repo.sh [path-to-repo]     (default: the current directory)
#
# It asks for the repository name and a commit message, then runs:
#   git init, git remote add origin, git add ., git commit, git branch -M main, git push -u origin main
# The GitHub repository must already exist (empty, no README) under GITHUB_USER.
#
# Environment:
#   GITHUB_USER   GitHub account (default: e-mulenga)
#   REMOTE_URL    full remote URL, overrides the GitHub URL (used for testing)
#   ASSUME_YES=1  skip the final confirmation (non-interactive use)
set -euo pipefail

GITHUB_USER="${GITHUB_USER:-e-mulenga}"
TARGET="${1:-.}"

cd "$TARGET"
TARGET="$(pwd)"
echo "Repository folder: $TARGET"

command -v git >/dev/null || { echo "git is not installed" >&2; exit 1; }

# ---- inputs
DEFAULT_NAME="$(basename "$TARGET")"
read -r -p "Repository name [$DEFAULT_NAME]: " REPO_NAME
REPO_NAME="${REPO_NAME:-$DEFAULT_NAME}"
if [[ ! "$REPO_NAME" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "Invalid repository name: $REPO_NAME" >&2
  exit 1
fi
REMOTE="${REMOTE_URL:-https://github.com/${GITHUB_USER}/${REPO_NAME}.git}"

read -r -p "Commit heading (one line): " HEADING
if [ -z "${HEADING// /}" ]; then
  echo "A commit heading is required" >&2
  exit 1
fi
echo "Commit body (optional). Paste or type it, then press Ctrl-D on an empty line to finish:"
BODY="$(cat || true)"

if [ -n "${BODY// /}" ]; then
  MESSAGE="${HEADING}"$'\n\n'"${BODY}"
else
  MESSAGE="${HEADING}"
fi

git init -q

# ---- summary and confirmation
echo
echo "Remote:  $REMOTE"
echo "Branch:  main"
echo "Message:"
printf '%s\n' "$MESSAGE" | sed 's/^/  | /'
echo
# The body was read until Ctrl-D, so ask the question on the terminal itself
if [ "${ASSUME_YES:-}" = "1" ]; then
  OK=y
elif [ -r /dev/tty ]; then
  read -r -p "Commit and push? [y/N]: " OK </dev/tty
else
  read -r -p "Commit and push? [y/N]: " OK
fi
[[ "$OK" =~ ^[Yy]$ ]] || { echo "Cancelled. Nothing was pushed."; exit 0; }

# ---- publish
if git remote get-url origin >/dev/null 2>&1; then
  git remote set-url origin "$REMOTE"
else
  git remote add origin "$REMOTE"
fi

git add .
if git diff --cached --quiet; then
  echo "Nothing to commit." >&2
  exit 1
fi
printf '%s\n' "$MESSAGE" | git commit -F -
git branch -M main
if ! git push -u origin main; then
  echo >&2
  echo "Push failed. Check that $REMOTE exists, is empty, and that you are signed in to GitHub." >&2
  exit 1
fi

echo
echo "Published: ${REMOTE%.git}"
