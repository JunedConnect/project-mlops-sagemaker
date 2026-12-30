"""Setup shared by the tests in this folder.

pytest loads this file by itself, because it is called conftest.py.
"""

import sys
from unittest.mock import Mock

import pytest

# Stops Python leaving __pycache__ in src/data, as the deploy step uploads everything in that folder
sys.dont_write_bytecode = True


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    """Stands in for AWS, so no test can reach the real one."""
    client = Mock()
    monkeypatch.setattr("boto3.client", lambda *args, **kwargs: client)
    return client


@pytest.fixture
def run(monkeypatch):
    """Runs a script with its options, like the pipeline does."""
    def run_script(script, **options):
        command = [script.__name__]
        for name, value in options.items():
            command += ["--" + name.replace("_", "-"), str(value)]
        monkeypatch.setattr("sys.argv", command)
        script.main()
    return run_script
