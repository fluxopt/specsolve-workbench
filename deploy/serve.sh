# Clone the project the first time, and serve it to a team.
set -e
if [ ! -d /data/project ]; then
  rm -rf /data/coming
  git clone "https://github.com/$REPOSITORY" /data/coming
  mv /data/coming /data/project
fi
exec /app/.venv/bin/workbench serve --team --host 0.0.0.0 --port 8000 --project "/data/project/$FOLDER"
