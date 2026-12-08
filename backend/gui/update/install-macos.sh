set -eu
source_app=$1
target=$2
stage=$(mktemp -d "$(dirname "$target")/.wence-update.XXXXXX")
# Keep the backup on disk if restoring it unexpectedly fails.
trap 'if [ ! -e "$stage/previous" ]; then rm -rf "$stage"; fi' EXIT
if [ "$(/usr/bin/stat -f %d "$source_app")" = "$(/usr/bin/stat -f %d "$stage")" ]; then
    mv "$source_app" "$stage/new"
else
    /usr/bin/ditto "$source_app" "$stage/new"
fi
if [ -e "$target" ]; then
    mv "$target" "$stage/previous"
fi
if ! mv "$stage/new" "$target"; then
    if [ -e "$stage/previous" ]; then mv "$stage/previous" "$target"; fi
    exit 1
fi
rm -rf "$stage/previous"
