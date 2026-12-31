# The year model as it is in the repository, 8,760 hours in ten regions, in two scenarios without batteries, which solve fast.
# Its overview says what it compares and nothing else.
set -e
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
cp -r projects/regions "$work/regions"
echo "compare: scenario" > "$work/regions/dashboards/overview.yaml"
echo "position,scenario,gas_price,storage
1,base,60.0,0.0
2,dear_gas,90.0,0.0" > "$work/regions/data/scenario.csv"
uv run workbench solve --project "$work/regions" --runs "$work/runs" scenario=base &
uv run workbench solve --project "$work/regions" --runs "$work/runs" scenario=dear_gas
wait $!
exec uv run workbench serve --project "$work/regions" --runs "$work/runs" --port 8766
