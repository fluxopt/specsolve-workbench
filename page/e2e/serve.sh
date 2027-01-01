# Serve a project for the specs: `sh e2e/serve.sh <name> <port>`. Each is a copy in a folder of its own, which a test can change.
set -e
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
cd "$repo"
port=$2
work=$(mktemp -d)
runs=$work/runs

copy() {
  root=$work/$1
  cp -r "projects/$1" "$root"
  rm -rf "$root/runs"
}
commit() {
  git -C "$root" init -q -b main
  git -C "$root" config user.name test
  git -C "$root" config user.email test@example.com
  git -C "$root" add .
  git -C "$root" commit -q -m "the project"
}
solve() {
  for one in "$@"; do uv run workbench solve --project "$root" --runs "$runs" "scenario=$one"; done
}
serve() {
  exec uv run workbench serve --project "$root" --runs "$runs" --port "$port" "$@"
}

case $1 in
  pathway)
    # The change to review is there from the start: cheap_solar was solved before solar got cheaper still.
    copy pathway
    echo "6,impossible,reference,1.0,below_zero" >> "$root/data/scenario.csv"
    printf 'below_zero,%s,-1\n' 2030 2035 2040 2045 >> "$root/data/co2_cap.csv"
    commit
    solve base carbon_cap cheap_solar
    sed -i.before 's/cheap_solar,reference,0.6/cheap_solar,reference,0.5/' "$root/data/scenario.csv"
    rm "$root/data/scenario.csv.before"
    serve
    ;;
  year)
    # 8,760 hours in ten regions, in two scenarios without batteries, which solve fast. Its overview says what it compares and nothing else.
    copy regions
    echo "compare: scenario" > "$root/dashboards/overview.yaml"
    printf '%s\n' position,scenario,gas_price,storage 1,base,60.0,0.0 2,dear_gas,90.0,0.0 > "$root/data/scenario.csv"
    solve base &
    solve dear_gas
    wait $!
    serve
    ;;
  model)
    copy pathway
    commit
    solve base
    serve
    ;;
  draft)
    # Its repository has an origin to push to, and a script each stands in for an agent and for GitHub.
    copy pathway
    runs=$root/runs
    echo "runs/" > "$root/.gitignore"
    commit
    git init -q --bare -b main "$work/origin.git"
    git -C "$root" remote add origin "$work/origin.git"
    git -C "$root" push -q origin main
    solve base cheap_solar
    PATH="$here:$PATH"
    serve --agent "python3 '$here/agent.py'"
    ;;
  trade)
    # Three of its scenarios, with six hours a snapshot, which solve fast.
    copy trade
    sed -i.before '/dear_carbon/d' "$root/data/scenario.csv"
    rm "$root/data/scenario.csv.before"
    printf 'hours\n6\n' > "$root/data/step.csv"
    solve base &
    solve more_grid no_trade
    wait $!
    serve
    ;;
  archives)
    # Nothing but archives of specsolve, which something else has solved.
    root=$work/sack
    runs=$root/runs
    mkdir -p "$runs"
    uv run python page/e2e/archives.py "$runs"
    serve
    ;;
  projects)
    # Started in no project, on a machine where none was opened yet.
    copy pathway
    mv "$root" "$work/found"
    cd "$work"
    WORKBENCH_HOME="$work/machine" HOME="$work" exec uv run --project "$repo" workbench serve --port "$port"
    ;;
esac
