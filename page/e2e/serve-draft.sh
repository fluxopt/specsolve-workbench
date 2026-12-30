# A copy of the project for `draft.spec.ts`, whose repository has an origin to push to, and an agent that is a script.
# There is no `gh` that would answer for it, so a pull request is for the person to open.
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
uv run workbench run --project "$work/pathway" base cheap_solar
exec uv run workbench serve --project "$work/pathway" --port 8768 --agent "python3 '$here/agent.py'"
