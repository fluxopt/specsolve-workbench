# The trading model as it is in the repository, in three of its scenarios and with six hours a snapshot, which solve fast.
set -e
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
cp -r projects/trade "$work/trade"
rm -rf "$work/trade/runs" "$work/trade/scenarios/dear_carbon.yaml"
sed -i.before 's/step: {default: 3/step: {default: 6/' "$work/trade/project.yaml"
rm "$work/trade/project.yaml.before"
uv run workbench run --project "$work/trade" --runs "$work/runs" base &
uv run workbench run --project "$work/trade" --runs "$work/runs" more_grid no_trade
wait $!
exec uv run workbench serve --project "$work/trade" --runs "$work/runs" --port 8769
