# A folder that has nothing but archives of specsolve, which something else has solved.
set -e
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
mkdir -p "$work/sack/runs"
uv run python page/e2e/archives.py "$work/sack/runs"
exec uv run workbench serve --project "$work/sack" --port 8770
