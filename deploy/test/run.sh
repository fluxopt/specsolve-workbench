# Start the servers of ../compose.yaml with a stand-in for GitHub, have two people work there in a browser, and clear up.
# It needs Docker, the packages of page/ and the ports 80, 443, 8771 and 9418 of this machine.
set -e
cd "$(dirname "$0")/.."
compose() { docker compose -p workbench-test --env-file test/test.env -f compose.yaml -f test/compose.yaml "$@"; }
trap 'code=$?; [ $code = 0 ] || compose logs --tail 40; compose down --volumes' EXIT
compose build workbench
compose up --wait
compose exec -T workbench /app/.venv/bin/workbench run --project /data/project/pathway base cheap_solar
(cd ../page && TEAM=https://localhost npx playwright test --config deploy.config.ts "$@")
