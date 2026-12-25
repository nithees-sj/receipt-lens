#!/usr/bin/env bash
# Builds api/build/lambda.zip: the receipt_lens package and its runtime dependencies, as
# wheels for the Lambda python3.14 runtime on arm64 (Amazon Linux 2023, glibc 2.34).
#
#   api/scripts/build_lambda.sh           # arm64, for AWS
#   api/scripts/build_lambda.sh --host    # this machine's platform, for the import check
#
# The runtime already ships boto3 and botocore, so they and the packages only they need
# are left out: a second botocore in the zip would shadow the runtime's and could
# mismatch its boto3. The zip is deterministic: sorted entries, fixed times and modes,
# so the same source gives the same hash and Terraform only redeploys real changes.
set -euo pipefail

# -P: the real folder, not a symlink to it, so the path check below looks for the path
# the tools actually write.
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
uv="${UV:-$root/.tools/uv-venv/bin/uv}"
python="$root/api/.venv/bin/python"
build="$root/api/build"
out="$build/lambda"
zip="$build/lambda.zip"

platform="aarch64-manylinux_2_28"
if [[ "${1:-}" == "--host" ]]; then
  platform=""
  out="$build/lambda-host"
  zip="$build/lambda-host.zip"
fi

provided_by_runtime='^(boto3|botocore|s3transfer|jmespath|python-dateutil|six|urllib3)=='

rm -rf "$out" "$zip"
mkdir -p "$out"

"$uv" export --project "$root/api" --frozen --no-dev --no-default-groups --no-emit-project \
  --format requirements-txt --no-header --no-annotate >"$build/requirements.all.txt"

# Drop each runtime-provided package together with its hash lines.
awk -v skip="$provided_by_runtime" '
  /^[A-Za-z0-9]/ { dropping = ($0 ~ skip) }
  !dropping { print }
' "$build/requirements.all.txt" >"$build/requirements.txt"

platform_args=()
if [[ -n "$platform" ]]; then
  platform_args=(--python-platform "$platform")
fi

"$uv" pip install --quiet --python "$python" --target "$out" --python-version 3.14 \
  "${platform_args[@]}" --only-binary :all: --no-deps --require-hashes \
  -r "$build/requirements.txt"

# Console scripts such as bin/ulid start with this machine's venv path, and Lambda never
# runs them. Their RECORD lines go too: they hold those scripts' hashes.
rm -rf "${out:?}/bin"
find "$out" -path '*.dist-info/RECORD' -exec sed -i '/^bin\//d' {} +

# The package itself, without the local development server (it needs moto).
cp -R "$root/api/src/receipt_lens" "$out/receipt_lens"
rm -rf "$out/receipt_lens/local"
find "$out" -name __pycache__ -type d -prune -exec rm -rf {} +

# Compile ahead of time: /var/task is read-only, so Lambda would otherwise compile every
# module on each cold start. unchecked-hash bytecode never consults file times. Each .pyc
# records its source path: record where Lambda puts the code, /var/task, not this
# machine's build folder, so tracebacks are right and the zip is the same wherever it is built.
"$python" -m compileall -q -j 0 --invalidation-mode unchecked-hash -s "$out" -p /var/task \
  "$out" >/dev/null

# Nothing in the zip may name the folder it was built in (a home folder holds a username).
if command grep -rlF -- "$root" "$out"; then
  echo "build_lambda.sh: the files above contain the build folder path $root" >&2
  exit 1
fi

"$python" - "$out" "$zip" <<'PY'
import os
import sys
import zipfile
from pathlib import Path

source, target = Path(sys.argv[1]), Path(sys.argv[2])
files = sorted(p for p in source.rglob("*") if p.is_file())
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for path in files:
        info = zipfile.ZipInfo(path.relative_to(source).as_posix(), date_time=(1980, 1, 1, 0, 0, 0))
        info.external_attr = 0o100644 << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, path.read_bytes(), compresslevel=9)
size = os.path.getsize(target)
print(f"{target.relative_to(Path.cwd()) if target.is_relative_to(Path.cwd()) else target}: "
      f"{len(files)} files, {size / 1_048_576:.1f} MiB")
PY
