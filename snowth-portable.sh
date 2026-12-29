#!/bin/sh
# snowth_my_net, portable edition (Linux): ./snowth-portable.sh
#
# The first start downloads uv (one program, checked against the SHA-256 below), a Python and the
# libraries of uv.lock (each checked against its hash there). Everything goes into .portable/ in
# this folder: no root, nothing installed on the computer, no network needed afterwards.
# Missions are encrypted files in missions/, exports go to exports/.
set -eu
umask 077

HERE=$(cd "$(dirname "$0")" && pwd)
BOX="$HERE/.portable"
UV_VERSION=0.12.15
PYTHON=3.13

die() { printf 'snowth-portable: %s\n' "$*" >&2; exit 1; }

case "$(uname -m)" in
    x86_64 | amd64)
        TARGET=x86_64-unknown-linux-musl
        SHA=999c0c3da986953e508985c3932d283d2c62eb167b4f8d81e79f565e34104959 ;;
    aarch64 | arm64)
        TARGET=aarch64-unknown-linux-musl
        SHA=93b801abb146e6431fb0434346a0162e65d3f0d1cd7360144d04c43488fd7f7d ;;
    *) die "this processor is not supported: $(uname -m)" ;;
esac
[ "$(uname -s)" = Linux ] || die "Linux only (Windows: snowth-portable.cmd)"

mkdir -p "$BOX"
UV="$BOX/uv-$UV_VERSION-$TARGET/uv"
if [ ! -x "$UV" ]; then
    printf 'Downloading uv %s...\n' "$UV_VERSION"
    PACK="$BOX/uv.tar.gz"
    URL="https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$TARGET.tar.gz"
    if command -v curl >/dev/null 2>&1; then
        curl -fL --proto '=https' --tlsv1.2 -sS -o "$PACK" "$URL" || die "download failed: $URL"
    elif command -v wget >/dev/null 2>&1; then
        wget -q -O "$PACK" "$URL" || die "download failed: $URL"
    else
        die "curl or wget is needed for the first start"
    fi
    printf '%s  %s\n' "$SHA" "$PACK" | sha256sum -c - >/dev/null 2>&1 || {
        rm -f "$PACK"
        die "the download is not the expected file (SHA-256): nothing was run"
    }
    mkdir -p "$BOX/unpack"
    tar -xzf "$PACK" -C "$BOX/unpack"
    mkdir -p "$(dirname "$UV")"
    mv "$BOX/unpack/uv-$TARGET/uv" "$UV"
    rm -rf "$BOX/unpack" "$PACK"
fi

# All of uv's files stay in the folder, and no setting of this computer changes what it fetches.
export UV_NO_CONFIG=1 UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy
export UV_CACHE_DIR="$BOX/cache" UV_PYTHON_INSTALL_DIR="$BOX/python"
export UV_PROJECT_ENVIRONMENT="$BOX/venv" UV_PYTHON_BIN_DIR="$BOX/bin"

WANTED="$UV_VERSION $PYTHON $HERE $(sha256sum "$HERE/uv.lock" | cut -d' ' -f1)"
if [ ! -x "$BOX/venv/bin/python" ] || [ "$(cat "$BOX/ready" 2>/dev/null)" != "$WANTED" ]; then
    printf 'Preparing Python and the libraries (once)...\n'
    "$UV" sync --quiet --project "$HERE" --frozen --no-dev --no-install-project \
        --python "$PYTHON" || die "the preparation failed (it needs the network, once)"
    rm -rf "$BOX/cache"
    printf '%s' "$WANTED" > "$BOX/ready"
fi

LANGUAGE=fr
case "${LC_ALL:-${LANG:-fr}}" in fr*) ;; *) LANGUAGE=en ;; esac
export PYTHONPATH="$HERE/src" PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
exec "$BOX/venv/bin/python" -m snowth_my_net portable --dir "$HERE" --language "$LANGUAGE" "$@"
