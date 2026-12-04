#!/usr/bin/env bash
set -euo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

usage() {
    cat <<'MSG'
Usage:
  tools/spawn.sh smoke [PARENT_DIR]  Create a disposable local test repository
  tools/spawn.sh new TARGET_DIR      Create a named repository from this template
  tools/spawn.sh adopt REPO [--apply] Install into an existing Git repository

New and smoke repositories have no remotes. Adoption previews by default.
No command pushes to GitHub, starts Docker, or copies provider credentials.
MSG
}

fail() {
    printf 'ERROR: %s\n' "$1" >&2
    exit 1
}

copy_repository() {
    local destination="$1"
    rsync -a --safe-links \
        --exclude='.git' \
        --exclude='.env*' \
        --exclude='.venv/' \
        --exclude='.DS_Store' \
        --exclude='node_modules/' \
        --exclude='__pycache__/' \
        --exclude='*.pyc' \
        --exclude='.superpowers/' \
        --exclude='.cao/' \
        --filter=':- .gitignore' \
        "$SOURCE/" "$destination/"
    git -C "$destination" init -q -b main
    git -C "$destination" add -A
    git -C "$destination" \
        -c user.name='Council Smoke Test' \
        -c user.email='smoke-test@localhost' \
        commit -q -m 'Initial AI Council snapshot'
    [ -z "$(git -C "$destination" remote)" ] || fail 'Unexpected Git remote in new repository'
    printf 'REPOSITORY=%s\n' "$destination"
    printf '\nNext steps:\n  cd %q\n  ./ai-council up\n  ./ai-council login\n' "$destination"
    printf 'The new Docker environment has its own empty credential volume.\n'
}

command="${1:-}"
case "$command" in
    smoke)
        [ "$#" -le 2 ] || { usage >&2; exit 2; }
        parent="${2:-$(dirname "$SOURCE")}"
        [ -d "$parent" ] || fail "Parent directory does not exist: $parent"
        parent="$(cd "$parent" && pwd -P)"
        case "$parent/" in
            "$SOURCE/"*) fail 'Parent directory must be outside the source template' ;;
        esac
        destination="$(mktemp -d "$parent/ai-council-smoke.XXXXXX")"
        copy_repository "$destination"
        ;;
    new)
        [ "$#" -eq 2 ] || { usage >&2; exit 2; }
        target="$2"
        parent="$(dirname "$target")"
        [ -d "$parent" ] || fail "Target parent directory does not exist: $parent"
        parent="$(cd "$parent" && pwd -P)"
        destination="$parent/$(basename "$target")"
        if [ -e "$destination" ]; then
            [ -d "$destination" ] || fail "Target is not a directory: $destination"
            destination="$(cd "$destination" && pwd -P)"
        fi
        case "$destination/" in
            "$SOURCE/"*) fail 'Target must be outside the source template' ;;
        esac
        if [ -e "$destination" ]; then
            [ -z "$(ls -A "$destination")" ] || fail "Target directory is not empty: $destination"
        else
            mkdir "$destination"
        fi
        copy_repository "$destination"
        ;;
    adopt)
        if [ "$#" -eq 2 ]; then
            exec python3 "$SOURCE/tools/adopt.py" "$2"
        elif [ "$#" -eq 3 ] && [ "$3" = '--apply' ]; then
            exec python3 "$SOURCE/tools/adopt.py" "$2" --apply
        else
            usage >&2
            exit 2
        fi
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac
