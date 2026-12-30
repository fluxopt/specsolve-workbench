# A copy of the project for `team.spec.ts`, as a team shares it: `gh` stands in for GitHub, and the project looks for what
# is merged every second. Beside it is `origin.git`, where the tests merge what is proposed.
set -e
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../.."
work=$(mktemp -d)
cp -r projects/pathway "$work/pathway"
rm -rf "$work/pathway/runs"
echo "runs/" > "$work/pathway/.gitignore"
git init -q --bare -b main "$work/origin.git"
git -C "$work/pathway" init -q -b main
git -C "$work/pathway" config user.name server
git -C "$work/pathway" config user.email server@example.com
git -C "$work/pathway" add .
git -C "$work/pathway" commit -q -m "the project"
git -C "$work/pathway" remote add origin "$work/origin.git"
git -C "$work/pathway" push -q origin main
uv run workbench run --project "$work/pathway" base cheap_solar
PATH="$here:$PATH" exec uv run python - "$work/pathway" <<'PYTHON'
import sys
from pathlib import Path

import uvicorn

from workbench.serve import create_app

root = Path(sys.argv[1])
uvicorn.run(create_app(root, root / 'runs', secret='the secret of the tests', often=1), port=8770, log_level='warning')
PYTHON
