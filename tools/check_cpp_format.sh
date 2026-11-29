#!/usr/bin/env bash
set -euo pipefail

case "${1:---check}" in
  --check) format_args=(--dry-run --Werror) ;;
  --fix) format_args=(-i) ;;
  *) printf 'Usage: %s [--check|--fix]\n' "$0" >&2; exit 2 ;;
esac
if (( $# > 1 )); then
  printf 'Usage: %s [--check|--fix]\n' "$0" >&2
  exit 2
fi

repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"
tracked_paths=$(mktemp)
trap 'rm -f -- "$tracked_paths"' EXIT
git ls-files -z -- ':(glob)**/.clang-format-ignore' \
  '*.[cChH]' '*.cc' '*.cpp' '*.cxx' '*.c++' '*.hh' '*.hpp' '*.hxx' '*.h++' \
  '*.inc' '*.inl' '*.ipp' '*.tpp' '*.cu' '*.cuh' > "$tracked_paths"

source_files=()
while IFS= read -r -d '' path; do
  if [[ ${path##*/} == .clang-format-ignore ]]; then
    if [[ -e $path || -L $path ]]; then
      printf 'Remove clang-format ignore file: %s\n' "$path" >&2
      exit 1
    fi
  elif [[ ! -L $path ]]; then
    if [[ ! -f $path ]]; then
      printf 'Missing tracked C/C++ source: %s\n' "$path" >&2
      exit 1
    fi
    source_files+=("$repo_root/$path")
  fi
done < "$tracked_paths"

if (( ${#source_files[@]} == 0 )); then
  printf 'No tracked C/C++ source files found.\n' >&2
  exit 1
fi

printf 'clang-format: %s tracked C/C++ source files\n' "${#source_files[@]}"
"${CLANG_FORMAT:-clang-format}" "--style=file:$repo_root/.clang-format" "${format_args[@]}" "${source_files[@]}"
