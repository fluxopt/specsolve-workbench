"""What stands in for GitHub: it has one repository, two people who may work on it and one who may not."""

import subprocess
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlencode

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse

PEOPLE = {'ada': True, 'ben': True, 'eve': False}
app = FastAPI()


@app.get('/login/oauth/authorize')
def authorize(redirect_uri: str, state: str) -> HTMLResponse:
    """The page that asks who it is, with a link for each."""
    links = (f'<a href="{redirect_uri}?{urlencode({"code": one, "state": state})}">{one}</a>' for one in PEOPLE)
    return HTMLResponse(f'<h1>Who is it?</h1>{" ".join(links)}')


@app.post('/login/oauth/access_token')
async def access_token(request: Request) -> dict[str, str]:
    (code,) = parse_qs((await request.body()).decode())['code']
    return {'access_token': f'of {code}', 'token_type': 'bearer', 'scope': 'user:email,read:org'}


@app.get('/')
def root(authorization: str = Header()) -> dict[str, str]:
    """Asked right after the sign-in, to see that what it gave is good for something."""
    return {'current_user_url': _person(authorization)}


@app.get('/user')
def user(authorization: str = Header()) -> dict[str, object]:
    return {'login': _person(authorization), 'id': 7}


@app.get('/user/emails')
def emails(authorization: str = Header()) -> list[dict[str, object]]:
    return [{'email': f'{_person(authorization)}@example.com', 'primary': True, 'verified': True}]


@app.get('/user/orgs')
@app.get('/user/teams')
def groups() -> list[object]:
    return []


@app.get('/repos/owner/name/collaborators/{person}')
def collaborator(person: str, authorization: str = Header()) -> Response:
    """Asked with the key of the server, and not with what the person has signed in with."""
    if authorization != 'token no-key':
        raise HTTPException(403)
    return Response(status_code=204 if PEOPLE[person] else 404)


def _person(authorization: str) -> str:
    return authorization.removeprefix('token of ')


def repository() -> None:
    """The projects of this repository, as one that git is served from."""
    root = Path(tempfile.mkdtemp())
    origin = root / 'owner' / 'name'
    copy = root / 'copy'

    def git(*command: str) -> None:
        subprocess.run(['git', *command], check=True)

    git('init', '-q', '--bare', '-b', 'main', str(origin))
    git('init', '-q', '-b', 'main', str(copy))
    subprocess.run(['cp', '-r', '/projects/pathway', str(copy)], check=True)
    (copy / '.gitignore').write_text('runs/\n')
    git('-C', str(copy), 'add', '.')
    git('-C', str(copy), 'commit', '-qm', 'the project')
    git('-C', str(copy), 'push', '-q', str(origin), 'main')
    subprocess.Popen(['git', 'daemon', f'--base-path={root}', '--export-all', '--enable=receive-pack'])


if __name__ == '__main__':
    repository()
    uvicorn.run(app, host='0.0.0.0', port=8771, log_level='warning')
