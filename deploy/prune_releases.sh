#!/bin/sh
# Prune old versioned warehouse releases while keeping the newest N files,
# the active symlink target, and the release immediately before the active one
# (needed for the rollback command in deploy/README.md).
#
# Usage: prune_releases.sh [data_dir] [keep_count]
set -eu

data_dir=${1:-.}
keep=${2:-5}

case "$keep" in
    ''|*[!0-9]*|0*)
        echo "keep_count must be a positive integer, got: $keep" >&2
        exit 1
        ;;
esac

if [ ! -d "$data_dir" ]; then
    echo "data directory does not exist: $data_dir" >&2
    exit 1
fi

link="$data_dir/warehouse.duckdb"
if [ ! -L "$link" ]; then
    echo "refusing to prune: $link is not a symlink" >&2
    exit 1
fi

active=$(readlink "$link")

# Consider only regular files matching warehouse.<14-digit UTC stamp>.duckdb.
releases=$(
    for path in "$data_dir"/warehouse.*.duckdb; do
        [ -f "$path" ] && [ ! -L "$path" ] || continue
        name=${path##*/}
        case "$name" in
            warehouse.[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9].duckdb)
                printf '%s\n' "$name"
                ;;
        esac
    done | LC_ALL=C sort
)

if [ -z "$releases" ]; then
    echo "refusing to prune: no versioned release files in $data_dir" >&2
    exit 1
fi

# Abort if the active symlink does not point to a recognized release file.
active_index=$(ACTIVE="$active" awk '$0 == ENVIRON["ACTIVE"] { print NR; exit }' <<EOF
$releases
EOF
)
if [ -z "$active_index" ]; then
    echo "refusing to prune: active target is not a versioned release: $active" >&2
    exit 1
fi

total=$(printf '%s\n' "$releases" | wc -l)
keep_from=$((total - keep + 1))
prev_index=$((active_index - 1))

printf '%s\n' "$releases" | awk \
    -v keep_from="$keep_from" \
    -v active_index="$active_index" \
    -v prev_index="$prev_index" \
    'NR < keep_from && NR != active_index && NR != prev_index { print }' |
while IFS= read -r name; do
    rm -- "$data_dir/$name"
    printf 'pruned %s\n' "$name"
done
