# The trading model as it is in the repository, in three of its scenarios and with six hours a snapshot, which solve fast.
set -e
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
cp -r projects/trade "$work/trade"
rm -rf "$work/trade/runs"
sed -i.before -e 's/step: {default: 3/step: {default: 6/' -e '/^  dear_carbon:/,/levers:/d' "$work/trade/scenarios.yaml"
rm "$work/trade/scenarios.yaml.before"
uv run workbench run --project "$work/trade" --runs "$work/runs" base &
uv run workbench run --project "$work/trade" --runs "$work/runs" more_grid no_trade
wait $!
exec uv run workbench serve --project "$work/trade" --runs "$work/runs" --port 8769
