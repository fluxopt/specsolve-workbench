# A copy of the project for `draft.spec.ts`, whose repository has an origin to push to, and a script each that
# stands in for an agent and for GitHub.
set -e
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../.."
work=$(mktemp -d)
cp -r projects/pathway "$work/pathway"
rm -rf "$work/pathway/runs"
echo "runs/" > "$work/pathway/.gitignore"
git init -q --bare -b main "$work/origin.git"
git -C "$work/pathway" init -q -b main
git -C "$work/pathway" config user.name test
git -C "$work/pathway" config user.email test@example.com
git -C "$work/pathway" add .
git -C "$work/pathway" commit -q -m "the project"
git -C "$work/pathway" remote add origin "$work/origin.git"
git -C "$work/pathway" push -q origin main
for one in base cheap_solar; do uv run workbench solve --project "$work/pathway" scenario=$one; done
PATH="$here:$PATH" exec uv run workbench serve --project "$work/pathway" --port 8768 --agent "python3 '$here/agent.py'"
