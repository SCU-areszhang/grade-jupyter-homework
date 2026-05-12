#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OPENCODE_HOME="${OPENCODE_HOME:-$HOME/.config/opencode}"

mkdir -p "$OPENCODE_HOME/skills" "$OPENCODE_HOME/agents" "$OPENCODE_HOME/commands"

rsync -a --delete "$ROOT/skills/grade-jupyter-homework/" "$OPENCODE_HOME/skills/grade-jupyter-homework/"
rsync -a "$ROOT/agents/" "$OPENCODE_HOME/agents/"
rsync -a "$ROOT/commands/" "$OPENCODE_HOME/commands/"

echo "Installed grade-jupyter-homework to $OPENCODE_HOME"

