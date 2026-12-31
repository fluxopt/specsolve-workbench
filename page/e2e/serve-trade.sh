# The trading model as it is in the repository, in three of its scenarios and with six hours a snapshot, which solve fast.
set -e
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
cp -r projects/trade "$work/trade"
rm -rf "$work/trade/runs"
sed -i.before '/dear_carbon/d' "$work/trade/data/scenario.csv"
rm "$work/trade/data/scenario.csv.before"
printf 'hours\n6\n' > "$work/trade/data/step.csv"
uv run workbench solve --project "$work/trade" --runs "$work/runs" scenario=base &
uv run workbench solve --project "$work/trade" --runs "$work/runs" --each scenario scenario=more_grid,no_trade
wait $!
exec uv run workbench serve --project "$work/trade" --runs "$work/runs" --port 8769
