#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_ROOT="${HOME}/.gemini/config"
DRY_RUN=0
TOOLS=()

usage() {
  cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --tool <name>     Install/sync a specific plugin or skill (repeatable or comma-separated)
  --target <dir>    Target config root (default: ~/.gemini/config)
  --dry-run         Preview actions without copying files
  -h, --help        Show this help message
EOF
}

trim_ws() {
  local s="$1"
  s="${s#"${s%%[![:space:]]*}"}"
  s="${s%"${s##*[![:space:]]}"}"
  printf '%s' "$s"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tool)
      [[ $# -ge 2 ]] || { echo "Error: --tool requires an argument" >&2; exit 1; }
      IFS=',' read -ra PARTS <<< "$2"
      for p in "${PARTS[@]}"; do
        p="$(trim_ws "$p")"
        [[ -n "$p" ]] && TOOLS+=("$p")
      done
      shift 2
      ;;
    --target)
      [[ $# -ge 2 ]] || { echo "Error: --target requires an argument" >&2; exit 1; }
      TARGET_ROOT="$2"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

ALL_KINDS=()
ALL_NAMES=()
ALL_SRCS=()

if [[ -d "$SCRIPT_DIR/plugins" ]]; then
  for d in "$SCRIPT_DIR/plugins"/*; do
    [[ -d "$d" && -f "$d/plugin.json" ]] || continue
    ALL_KINDS+=("plugins")
    ALL_NAMES+=("$(basename "$d")")
    ALL_SRCS+=("$d")
  done
fi

if [[ -d "$SCRIPT_DIR/skills" ]]; then
  for d in "$SCRIPT_DIR/skills"/*; do
    [[ -d "$d" && -f "$d/SKILL.md" ]] || continue
    ALL_KINDS+=("skills")
    ALL_NAMES+=("$(basename "$d")")
    ALL_SRCS+=("$d")
  done
fi

if [[ ${#ALL_NAMES[@]} -eq 0 ]]; then
  echo "Error: no plugins or skills found under $SCRIPT_DIR" >&2
  exit 1
fi

lookup_index() {
  local needle="$1"
  local i
  for i in "${!ALL_NAMES[@]}"; do
    if [[ "${ALL_NAMES[$i]}" == "$needle" ]]; then
      printf '%s' "$i"
      return 0
    fi
  done
  return 1
}

SELECTED_INDICES=()
if [[ ${#TOOLS[@]} -eq 0 ]]; then
  for i in "${!ALL_NAMES[@]}"; do
    SELECTED_INDICES+=("$i")
  done
else
  for req in "${TOOLS[@]}"; do
    if idx="$(lookup_index "$req")"; then
      SELECTED_INDICES+=("$idx")
    else
      echo "Error: unknown tool '$req'. Available: ${ALL_NAMES[*]}" >&2
      exit 1
    fi
  done
fi

INSTALLED_PLUGINS=()
INSTALLED_SKILLS=()

for idx in "${SELECTED_INDICES[@]}"; do
  kind="${ALL_KINDS[$idx]}"
  name="${ALL_NAMES[$idx]}"
  src="${ALL_SRCS[$idx]}"
  dest="$TARGET_ROOT/$kind/$name"
  echo "[$kind] $name -> $dest"

  if [[ $DRY_RUN -eq 0 ]]; then
    mkdir -p "$dest"
  fi

  while IFS= read -r -d '' file; do
    rel="${file#"$src"/}"
    base="$(basename "$file")"
    case "/$rel/" in
      */__pycache__/*|*/.venv/*|*/archive/*|*/wechat-reader/*|*/.git/*) continue ;;
    esac
    case "$base" in
      *.pyc|*.pyo|.DS_Store|Thumbs.db) continue ;;
    esac

    dest_file="$dest/$rel"
    if [[ "$rel" == "local.json" && -f "$dest_file" ]]; then
      echo "  [keep] $rel (preserved existing local.json)"
      continue
    fi

    if [[ $DRY_RUN -eq 1 ]]; then
      echo "  [dry-run] $rel"
      continue
    fi

    mkdir -p "$(dirname "$dest_file")"
    cp -f "$file" "$dest_file"
  done < <(find "$src" -type f -print0)

  if [[ "$kind" == "plugins" ]]; then
    INSTALLED_PLUGINS+=("$name")
  else
    INSTALLED_SKILLS+=("$name")
  fi
done

echo ""
if [[ $DRY_RUN -eq 1 ]]; then
  echo "Dry-run complete (no files modified)."
else
  echo "Sync complete to: $TARGET_ROOT"
fi
if [[ ${#INSTALLED_PLUGINS[@]} -gt 0 ]]; then
  echo "  Plugins: ${INSTALLED_PLUGINS[*]}"
fi
if [[ ${#INSTALLED_SKILLS[@]} -gt 0 ]]; then
  echo "  Skills:  ${INSTALLED_SKILLS[*]}"
fi
