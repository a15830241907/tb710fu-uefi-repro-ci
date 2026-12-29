#!/usr/bin/env bash
set -euo pipefail
: "${REAL_LLVM_BIN:?REAL_LLVM_BIN must be set}"
REAL="$REAL_LLVM_BIN/clang++"
add_defs=0
for arg in "$@"; do
  case "$arg" in
    -c|*.c|*.cpp|*.cc) add_defs=1 ;;
  esac
done
if [ "$add_defs" -eq 1 ]; then
  exec "$REAL" "$@" '-D__DATE__="Dec 25 2026"' '-D__TIME__="13:43:46"' -Wno-builtin-macro-redefined -Wno-macro-redefined
fi
exec "$REAL" "$@"
