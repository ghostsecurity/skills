#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <scan_dir> <prompt> [extra_inputs] [max_parallel] [cache_dir]" >&2
  exit 2
fi

scan_dir="$1"
prompt="$2"
extra_inputs="${3:-}"
max_parallel="${4:-1}"
cache_dir="${5:-}"
skill_dir="$(cd "$(dirname "$0")/.." && pwd)"

if ! [[ "$max_parallel" =~ ^[1-9][0-9]*$ ]]; then
  echo "Error: max_parallel must be a positive integer (got '$max_parallel')." >&2
  exit 2
fi

tmpfiles=()
cleanup() {
  for f in "${tmpfiles[@]:-}"; do
    [ -n "$f" ] && rm -f "$f"
  done
}
trap cleanup EXIT INT TERM

run_one() {
  local work_item="$1"
  local inputs="- scan_dir: $scan_dir
- skill_dir: $skill_dir
- cache_dir: $cache_dir"
  if [ -n "$work_item" ]; then
    inputs="$inputs
- work_item: $work_item"
  fi
  if [ -n "$extra_inputs" ]; then
    inputs="$inputs
$extra_inputs"
  fi

  unset CLAUDECODE
  claude -p "Read and follow $skill_dir/prompts/$prompt.

## Inputs
$inputs" \
    --allowedTools 'Read,Write,Edit,Glob,Grep,Bash(mkdir:*)'
}

get_items() {
  case "$prompt" in
    nominator.md)
      grep '^- \[ \]' "$scan_dir/nominations.md" 2>/dev/null || true
      ;;
    analyzer.md)
      grep '^- \[ \]' "$scan_dir/analyses.md" 2>/dev/null || true
      ;;
    verifier.md)
      grep -rl '\*\*Status\*\*: unverified' "$scan_dir/findings/" 2>/dev/null \
        | while IFS= read -r f; do basename "$f"; done || true
      ;;
    *)
      echo "__SINGLE_RUN__"
      ;;
  esac
}

print_summary() {
  local result="$1"
  local summary
  summary=$(printf '%s\n' "$result" | grep -v 'GHOST_COMPLETE' | tail -n 1 || true)
  if [ -n "$summary" ]; then echo "  $summary"; fi
}

# Single-run prompts (planner)
items=$(get_items)
if [ "$items" = "__SINGLE_RUN__" ]; then
  echo "Running $prompt..."
  result=$(run_one "")
  print_summary "$result"
  exit 0
fi

# Parallel loop with progress & failure guard (prevents infinite loops)
while true; do
  items=$(get_items)
  if [ -z "$items" ]; then break; fi

  batch=$(printf '%s\n' "$items" | head -n "$max_parallel")
  count=$(printf '%s\n' "$batch" | grep -c . || true)
  echo "Dispatching $count worker(s) for $prompt..."

  pids=()
  batch_tmpfiles=()
  while IFS= read -r item; do
    [ -z "$item" ] && continue
    tmpfile=$(mktemp)
    tmpfiles+=("$tmpfile")
    batch_tmpfiles+=("$tmpfile")
    run_one "$item" > "$tmpfile" 2>&1 &
    pids+=($!)
  done <<< "$batch"

  batch_failures=0
  for i in "${!pids[@]}"; do
    if ! wait "${pids[$i]}"; then
      batch_failures=$((batch_failures + 1))
      echo "  ERROR: worker $((i + 1)) exited non-zero." >&2
    fi
    print_summary "$(cat "${batch_tmpfiles[$i]}")"
    rm -f "${batch_tmpfiles[$i]}"
  done

  next_items=$(get_items)
  if [ "$next_items" = "$items" ]; then
    echo "Error: no progress made in batch for $prompt ($batch_failures worker failure(s)); stopping to avoid an infinite loop." >&2
    exit 1
  fi
done

echo "All items completed."
