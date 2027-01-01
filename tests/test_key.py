"""The key of the server: nothing but the page is for whoever does not have it, and nobody else gets to see it."""

import os
import re
import socket
import stat
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

import pytest
from conftest import KEY, KNOWN, serving
from fastapi.routing import APIRoute

from workbench import projects
from workbench.cli import main

#: What the page itself is made of, or leads to it.
PAGES = {'/', '/drafts/{name}', '/projects/'}


@pytest.fixture
def started(home, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Start the server on the command line, which ends as soon as it would serve, and say what it has printed."""
    monkeypatch.delenv('WORKBENCH_KEY', raising=False)
    monkeypatch.setattr('workbench.cli.create_app', lambda *_, **__: None)
    monkeypatch.setattr('workbench.cli._listening', lambda *_: [socket.create_server(('127.0.0.1', 0))])
    monkeypatch.setattr('uvicorn.Server.run', lambda _, sockets: [one.close() for one in sockets])

    def start(*more: str) -> str:
        main(['serve', '--project', str(home.root), '--port', '0', *more])
        return capsys.readouterr().out.strip()

    return start


def test_every_endpoint_asks_for_the_key(home):
    """Another user of the machine could solve, which runs Python, as whoever had started the server."""
    with serving(home.root, home.root / 'runs', others=True) as client:
        routes = [one for one in client.app.routes if isinstance(one, APIRoute)]
        asked = {(method, one.path) for one in routes for method in one.methods} - {('GET', page) for page in PAGES}
        assert len(asked) > 35, 'there are as many as there were, or more'
        del client.headers['authorization']
        ours = f'/projects/{projects.key(home.root)}'
        for before in ('', '/drafts/one', ours, f'{ours}/drafts/one', '/drafts/api', '/projects/api'):
            for method, path in asked:
                address = before + re.sub(r'\{.*?\}', '1', path)
                assert client.request(method, address).status_code == 401, f'{method} {address} asks for no key'


@pytest.mark.parametrize(
    'said',
    [
        pytest.param({}, id='none'),
        pytest.param({'authorization': 'Bearer '}, id='an empty one'),
        pytest.param({'authorization': f'Bearer {KEY}2'}, id='another one'),
        pytest.param({'authorization': KEY}, id='not said to be one'),
        pytest.param({'authorization': 'Bearer schlüssel'.encode('latin-1')}, id='one that is no ASCII'),
    ],
)
def test_who_does_not_have_the_key_gets_and_changes_nothing(home, said: dict):
    with serving(home.root, home.root / 'runs', others=True) as client:
        client.headers.pop('authorization')
        for answer in (
            client.get('/api/project', headers=said),
            client.get(f'/api/project?key={KEY}', headers=said),
            client.post('/api/jobs', json={'select': {}}, headers=said),
            client.post('/drafts/none/', headers=said),
        ):
            assert answer.status_code == 401
            assert answer.json()['problems'] == [
                'This asks for the key of the server, which is in the address that `workbench serve` has printed'
            ], 'it says where the key is, and nothing of the project'
        assert client.get('/api/jobs', headers=KNOWN).json() == [], 'nothing was solved'


def test_the_page_is_there_without_the_key(home):
    """It has to be, to say what is missing. That a draft is called like the endpoints makes no difference."""
    with serving(home.root, home.root / 'runs') as client:
        client.post('/api/drafts', json={'name': 'api'})
        del client.headers['authorization']
        for page in ('/', '/drafts/api', '/drafts/api/'):
            assert client.get(page).status_code == 200
        assert client.get('/drafts/api/api/project').status_code == 401


def test_the_address_has_a_new_key_each_time(started):
    addresses = [started(), started()]
    keys = [re.fullmatch(r'http://localhost:\d+/#key=([0-9a-f]{32})', one)[1] for one in addresses]
    assert keys[0] != keys[1], 'the key of a server that has ended opens no other'


def test_a_key_of_ones_own_is_written_as_an_address_has_it(started, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv('WORKBENCH_KEY', 'a+b&c #d')
    address = started()
    assert ' ' not in address
    assert unquote(urlsplit(address).fragment) == 'key=a+b&c #d'
    monkeypatch.setenv('WORKBENCH_KEY', '')
    assert re.search('#key=[0-9a-f]{32}$', started()), 'an empty one is none, and not a server without a key'


def test_the_browser_is_not_started_with_the_key(started, monkeypatch: pytest.MonkeyPatch):
    """Everybody on a machine can read how a program was started. What is opened is a file that no one else may read."""
    opened = []

    def browser(address: str) -> None:
        file = Path(url2pathname(urlsplit(address).path))
        opened.append((address, file, file.read_text(encoding='utf-8'), stat.S_IMODE(file.stat().st_mode)))

    monkeypatch.setattr('webbrowser.open', browser)
    address = started('--open')
    ((asked, file, text, mode),) = opened
    key = address.partition('#key=')[2]
    assert asked.startswith('file:') and key not in asked
    assert f'url={address}"' in text, 'it leads to the page, with the key'
    assert os.name == 'nt' or mode == 0o600
    assert not file.exists(), 'it is gone once the server is'
    started()
    assert len(opened) == 1, 'nothing opens unasked'
