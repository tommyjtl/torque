#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

target=${1:-host}
out="build/$target"
lab=${MOJO_LAB:-../mojo-exploration}
compiler=("${MOJO:-$lab/.host-venv/bin/mojo}" build --emit object --fp-mode contract=off)
cc=("${CC:-cc}")
sdl_dir=${SDL2_INCLUDE:-"$(sdl2-config --prefix)/include/SDL2"}
libs=()

case "$target" in
    host)
        libs+=("-L$(sdl2-config --prefix)/lib" -lSDL2)
        ;;
    unoq)
        sdk=${SDL2_LIB_DIR:-../mojo-quake/build/sdk/lib}
        if [[ ! -r "$sdk/libSDL2.so" ]]; then
            echo "Set SDL2_LIB_DIR to a directory with the UNO Q libSDL2.so. See README.md." >&2
            exit 1
        fi
        compiler+=(--target-triple aarch64-unknown-linux-gnu --target-cpu cortex-a53)
        cc=("${ZIG:-$lab/.toolchains/zig-aarch64-macos-0.17.1/zig}" cc -target aarch64-linux-gnu.2.34 -mcpu=cortex_a53)
        libs+=("-L$sdk" -lSDL2)
        ;;
    *)
        echo "Usage: bash build.sh [host|unoq]" >&2
        exit 64
        ;;
esac
mkdir -p "$out"
"${compiler[@]}" src/game.mojo -o "$out/game.o"
"${cc[@]}" -O2 -std=c11 -Wall -Wextra -Werror -I"$sdl_dir" src/sdl.c \
    "$out/game.o" "${libs[@]}" -lm -o "$out/apex-coast"
