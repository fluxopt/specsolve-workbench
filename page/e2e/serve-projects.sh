# A server that was started in no project, on a machine where none was opened yet, for `projects.spec.ts`.
set -e
cd "$(dirname "$0")/../.."
here=$(pwd)
work=$(mktemp -d)
cp -r projects/pathway "$work/found"
rm -rf "$work/found/runs"
cd "$work"
WORKBENCH_HOME="$work/machine" HOME="$work" exec uv run --project "$here" workbench serve --port 8770
