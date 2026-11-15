#!/usr/bin/env bash
# Liga a skill rea-virals nas pastas de skills dos agentes instalados (Claude Code, Codex, .agents). Pode rodar de novo.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
targets=()
for home in "$HOME/.claude" "$HOME/.codex" "$HOME/.agents"; do
  [ -d "$home" ] && targets+=("$home/skills")
done
[ ${#targets[@]} -eq 0 ] && targets=("$HOME/.claude/skills")
for dir in "${targets[@]}"; do
  mkdir -p "$dir"
  dest="$dir/rea-virals"
  if [ -e "$dest" ] && [ ! -L "$dest" ]; then
    echo "pulei $dest: já existe uma pasta de verdade ali" >&2
    continue
  fi
  ln -sfn "$ROOT" "$dest"
  echo "ligado: $dest -> $ROOT"
done
command -v rea-video >/dev/null || echo "falta o rea-video: https://github.com/JuneYaooo/rea-video" >&2
