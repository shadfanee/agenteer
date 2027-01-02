#!/bin/sh
# Installs Agenteller's connector for the current user, links this computer and starts the connector in the background.
#
# Everything goes into one folder: ~/.local/share/agenteller-connector
# `agenteller-connector uninstall` removes it again. Nothing here needs an administrator.
set -eu

from='https://@ADDRESS@/_connector'
pin='sha256//@PIN@'

uv_version=0.14.0
uv_address="https://github.com/astral-sh/uv/releases/download/$uv_version"

stop() {
  echo "$1" >&2
  exit 1
}

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d ' ' -f 1
}

# From Agenteller. It makes its own certificate, so its key is checked instead.
get() {
  curl -fsSk --pinnedpubkey "$pin" -o "$2" "$from/$1" || stop "Agenteller didn't give out $1. If the code has expired, make a new one."
}

main() {
  [ "$(id -u)" != 0 ] || stop "Run this as yourself, not as root. Agents would be able to change everything on this computer."
  [ -n "${1:-}" ] || stop "The code is missing. Copy the whole line."

  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) kind=x86_64-unknown-linux-musl sum=faea6f7a44be208b108a0356a889cad02491e558920276c8622cf8c9d2caca08 ;;
    Linux-aarch64) kind=aarch64-unknown-linux-musl sum=b2e6fd5c9810c7a510850c23d53b673c46c38cbdf88c20c20a4e2f2fcc6c699c ;;
    Darwin-x86_64) kind=x86_64-apple-darwin sum=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
    Darwin-arm64) kind=aarch64-apple-darwin sum=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
    *) stop "There is no connector for this kind of computer yet: $(uname -s) $(uname -m)" ;;
  esac

  folder="${XDG_DATA_HOME:-$HOME/.local/share}/agenteller-connector"
  python="$folder/venv/bin/python"
  temporary="$(mktemp -d)"
  trap 'rm -rf "$temporary"' EXIT

  echo "Downloading the connector..."
  get connector.whl "$temporary/@WHEEL@"
  get requirements.txt "$temporary/requirements.txt"
  curl -fsSL -o "$temporary/uv.tar.gz" "$uv_address/uv-$kind.tar.gz" || stop "The installer couldn't be downloaded from GitHub."
  [ "$(sha256 "$temporary/uv.tar.gz")" = "$sum" ] || stop "The installer wasn't the expected file, so nothing was installed."
  tar -xzf "$temporary/uv.tar.gz" -C "$temporary"
  uv="$temporary/uv-$kind/uv"

  # Its own Python and packages, apart from the ones on this computer. The packages are checked against their checksums.
  export UV_NO_CONFIG=1 UV_CACHE_DIR="$temporary/cache" UV_PYTHON_INSTALL_DIR="$folder/python" UV_LINK_MODE=copy
  if [ -x "$python" ]; then "$python" -m agenteller_connector stop >/dev/null 2>&1 || true; fi
  mkdir -p "$folder"
  "$uv" venv --quiet --clear --managed-python --python 3.12 "$folder/venv"
  "$uv" pip install --quiet --python "$python" --only-binary :all: --require-hashes -r "$temporary/requirements.txt"
  "$uv" pip install --quiet --python "$python" --no-deps "$temporary/@WHEEL@"

  command="$HOME/.local/bin/agenteller-connector"
  mkdir -p "$HOME/.local/bin"
  if [ -L "$command" ] || [ ! -e "$command" ]; then ln -sf "$folder/venv/bin/agenteller-connector" "$command"; fi

  "$python" -m agenteller_connector link "$1"
  echo "Done. Go back to Agenteller to choose an agent. You can close this window."
  echo "To remove it later: $command uninstall"
}

# At the end, so that nothing runs if only a part of this arrives.
main "$@"
