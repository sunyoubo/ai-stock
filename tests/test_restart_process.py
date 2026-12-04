from pathlib import Path

import pytest

from scripts import restart_process


def fake_process(root, pid, project, argv):
    directory = root / str(pid)
    directory.mkdir()
    (directory / 'cwd').symlink_to(project, target_is_directory=True)
    (directory / 'cmdline').write_bytes(('\0'.join(argv) + '\0').encode())
    (directory / 'stat').write_text(f'{pid} (python) ' + ' '.join(['S'] + ['0'] * 18 + ['123']))


@pytest.fixture
def process_tree(tmp_path, monkeypatch):
    proc = tmp_path / 'proc'
    proc.mkdir()
    project = tmp_path / 'ai-stock'
    project.mkdir()
    original_path = Path
    monkeypatch.setattr(restart_process, 'Path', lambda path: proc if path == '/proc' else original_path(path))
    return proc, project


def test_process_detection_requires_exact_project_and_uvicorn_app(process_tree):
    proc, project = process_tree
    other_project = project.parent / 'SuperIndividual'
    other_project.mkdir()
    argv = ['/home/agentuser/.hermes/venv/bin/python', '/home/agentuser/.hermes/venv/bin/uvicorn',
            'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--env-file', '.env']
    fake_process(proc, 100, project, argv)
    fake_process(proc, 101, other_project, argv)
    fake_process(proc, 102, project, ['/usr/bin/python', '-m', 'hermes_cli.main', 'gateway'])

    pid, command, starttime = restart_process.find_process(project)

    assert pid == 100
    assert command == argv
    assert starttime == '123'


def test_process_detection_refuses_ambiguous_targets(process_tree):
    proc, project = process_tree
    for pid in [100, 101]:
        fake_process(proc, pid, project, ['/usr/bin/python', '-m', 'uvicorn', 'app.main:app'])
    with pytest.raises(RuntimeError, match='2 个 Uvicorn'):
        restart_process.find_process(project)


def test_process_detection_refuses_development_reload(process_tree):
    proc, project = process_tree
    fake_process(proc, 100, project, ['/usr/bin/python', '-m', 'uvicorn', 'app.main:app', '--reload'])
    with pytest.raises(RuntimeError, match='热重载'):
        restart_process.find_process(project)
