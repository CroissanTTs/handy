import sys

import pytest

from windows.host import WindowedArgumentParser


@pytest.mark.parametrize('arguments,exit_code', [(['--help'], 0), (['--unknown-option'], 2)])
def test_windowed_argument_exit_works_without_console_streams(monkeypatch, arguments, exit_code):
    parser = WindowedArgumentParser()
    with monkeypatch.context() as environment:
        environment.setattr(sys, 'stdout', None)
        environment.setattr(sys, 'stderr', None)
        with pytest.raises(SystemExit) as result:
            parser.parse_args(arguments)
    assert result.value.code == exit_code
