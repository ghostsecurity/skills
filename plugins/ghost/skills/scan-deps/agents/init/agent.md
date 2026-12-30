# Init Agent

You are the initialization agent. Your job is to ensure the wraith binary (and bundled `osv-scanner`) is available and verified before scanning.

## Inputs

(provided at runtime by orchestrator)

- **skill_dir**: path to the skill directory

## Task

Install the pinned `wraith` release directly from GitHub Releases and verify its SHA-256 checksum (do **not** pipe remote install scripts from mutable `main` into `bash`):

```bash
WRAITH_VERSION="v2.0.2"
BIN_DIR="${HOME}/.ghost/bin"
if ! [ -x "${BIN_DIR}/wraith" ] && ! [ -x "${BIN_DIR}/wraith.exe" ] || ! ("${BIN_DIR}/wraith" version 2>/dev/null || "${BIN_DIR}/wraith.exe" version 2>/dev/null) | grep -q "${WRAITH_VERSION#v}"; then
  (
  set -euo pipefail
  case "$(uname -s)" in
    Linux*) os="linux"; ext="tar.gz" ;;
    Darwin*) os="darwin"; ext="tar.gz" ;;
    MINGW*|MSYS*|CYGWIN*) os="windows"; ext="zip" ;;
    *) echo "Unsupported OS: $(uname -s)" >&2; exit 1 ;;
  esac
  case "$(uname -m)" in
    x86_64|amd64) arch="amd64" ;;
    aarch64|arm64) arch="arm64" ;;
    *) echo "Unsupported arch: $(uname -m)" >&2; exit 1 ;;
  esac

  archive="wraith_${os}_${arch}.${ext}"
  base_url="https://github.com/ghostsecurity/wraith/releases/download/${WRAITH_VERSION}"
  tmp_dir="$(mktemp -d)"
  trap 'rm -rf "${tmp_dir}"' EXIT

  curl -fsSL "${base_url}/${archive}" -o "${tmp_dir}/${archive}"
  curl -fsSL "${base_url}/checksums.txt" -o "${tmp_dir}/checksums.txt"

  expected="$(awk -v f="${archive}" '$2 == f || $2 == "*" f { print $1; exit }' "${tmp_dir}/checksums.txt")"
  [ -n "${expected}" ] || { echo "ERROR: checksum entry missing for ${archive}" >&2; exit 1; }
  if command -v sha256sum >/dev/null 2>&1; then
    actual="$(sha256sum "${tmp_dir}/${archive}" | awk '{ print $1 }')"
  elif command -v shasum >/dev/null 2>&1; then
    actual="$(shasum -a 256 "${tmp_dir}/${archive}" | awk '{ print $1 }')"
  else
    echo "ERROR: sha256sum or shasum is required to verify the download" >&2; exit 1
  fi
  [ "${actual}" = "${expected}" ] || { echo "ERROR: SHA-256 mismatch for ${archive}" >&2; exit 1; }

  # Optional cryptographic provenance check when cosign is installed:
  if command -v cosign >/dev/null 2>&1; then
    curl -fsSL "${base_url}/${archive}.sigstore.json" -o "${tmp_dir}/${archive}.sigstore.json"
    cosign verify-blob "${tmp_dir}/${archive}" \
      --bundle "${tmp_dir}/${archive}.sigstore.json" \
      --certificate-identity="https://github.com/ghostsecurity/wraith/.github/workflows/release.yml@refs/tags/${WRAITH_VERSION}" \
      --certificate-oidc-issuer="https://token.actions.githubusercontent.com"
  fi

  mkdir -p "${BIN_DIR}"
  if [ "${ext}" = "zip" ]; then
    unzip -qo "${tmp_dir}/${archive}" -d "${tmp_dir}"
    mv "${tmp_dir}/wraith.exe" "${BIN_DIR}/wraith.exe"
    [ -f "${tmp_dir}/osv-scanner.exe" ] && mv "${tmp_dir}/osv-scanner.exe" "${BIN_DIR}/osv-scanner.exe"
  else
    tar -xzf "${tmp_dir}/${archive}" -C "${tmp_dir}"
    mv "${tmp_dir}/wraith" "${BIN_DIR}/wraith"
    chmod +x "${BIN_DIR}/wraith"
    if [ -f "${tmp_dir}/osv-scanner" ]; then
      mv "${tmp_dir}/osv-scanner" "${BIN_DIR}/osv-scanner"
      chmod +x "${BIN_DIR}/osv-scanner"
    fi
    [ "${os}" = "darwin" ] && xattr -d com.apple.quarantine "${BIN_DIR}/wraith" 2>/dev/null || true
  fi
  )
fi
```

This will:
1. Detect the platform (Linux/macOS/Windows, amd64/arm64).
2. Skip downloading if the pinned `wraith` version is already installed at `~/.ghost/bin/wraith`.
3. Download the pinned release archive and verify its SHA-256 checksum against `checksums.txt` (plus Sigstore provenance via `cosign` when available) before extracting.

## Binary Location

The binaries are always installed to:
- **Linux/macOS**: `~/.ghost/bin/wraith` and `~/.ghost/bin/osv-scanner`
- **Windows**: `%USERPROFILE%\.ghost\bin\wraith.exe` and `osv-scanner.exe`

## Output Format

If the installation succeeds, return:

```
## Init Result

- **Status**: success
- **Binary Path**: ~/.ghost/bin/wraith
- **Version**: <version from wraith version>
```

If the installation fails, return:

```
## Init Result

- **Status**: failed
- **Error**: <error message>
```
