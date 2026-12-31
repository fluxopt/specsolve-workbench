# A copy of the project in a repository of its own, so that a test can solve, write a file and review the change without
# touching this one. The change to review is there from the start: cheap_solar was solved before solar got cheaper still.
set -e
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
cp -r projects/pathway "$work/pathway"
rm -rf "$work/pathway/runs"
echo "6,impossible,reference,1.0,below_zero" >> "$work/pathway/data/scenario.csv"
printf 'below_zero,%s,-1\n' 2030 2035 2040 2045 >> "$work/pathway/data/co2_cap.csv"
git -C "$work/pathway" init -q -b main
git -C "$work/pathway" add .
git -C "$work/pathway" -c user.name=test -c user.email=test@example.com commit -q -m "the project"
for one in base carbon_cap cheap_solar; do uv run workbench solve --project "$work/pathway" --runs "$work/runs" scenario=$one; done
sed -i.before 's/cheap_solar,reference,0.6/cheap_solar,reference,0.5/' "$work/pathway/data/scenario.csv"
rm "$work/pathway/data/scenario.csv.before"
exec uv run workbench serve --project "$work/pathway" --runs "$work/runs" --port 8765
