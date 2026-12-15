#!/bin/sh
# Exercise every preset in a fresh directory. Optionally select the pyhyp backend.
set -eu
cd "$(dirname "$0")/.."
backend="$1"
dest="$2"
mkdir -p "$dest"
for name in cylinder overlap gust jetfoil; do
    case "$name" in
      cylinder) set -- cylinder --overset off ;;
      overlap) set -- cylinder --overset on ;;
      jetfoil) set -- jetfoil --preview --frames 5 ;;
      *) set -- "$name" --frames 5 ;;
    esac
    ./mesh "$@" --backend "$backend" --out "$dest/$name"
    ./mesh replay --backend "$backend" "$dest/$name/replay.py" --check
    if [ "$backend" != numpy ] && command -v cgnscheck >/dev/null; then
      for file in "$dest/$name"/run/*.cgns; do
        log=$(cgnscheck "$file")
        if printf '%s\n' "$log" | grep -Eiq 'WARNING|ERROR'; then
          printf '%s\n' "$log"
          exit 1
        fi
        echo "CGNS clean $file"
      done
    fi
done
