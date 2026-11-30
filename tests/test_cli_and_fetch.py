import subprocess
import sys

import pytest

from olaf.ontology import _fetch_rdf


def _olaf(*args):
    return subprocess.run([sys.executable, "-c", "from olaf.server import main; main()", *args],
                          capture_output=True, text=True, timeout=120)


def test_help():
    result = _olaf("--help")
    assert result.returncode == 0 and "usage: olaf" in result.stdout


def test_unknown_command_does_not_start_server():
    result = _olaf("frobnicate")
    assert result.returncode == 2 and "Unknown command" in result.stderr


@pytest.mark.parametrize("url", ["http://localhost:7878/", "http://127.0.0.1/x", "file:///etc/passwd"])
async def test_seed_fetch_refuses_private_targets(url):
    with pytest.raises(ValueError):
        await _fetch_rdf(url, allow_private_hosts=False)
