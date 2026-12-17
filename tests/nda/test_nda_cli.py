"""Der Befehl `jarvis nda` ist registriert und ruft den NDA-Workflow auf."""

from click.testing import CliRunner

from openjarvis.cli import cli


def test_nda_registered_and_help():
    res = CliRunner().invoke(cli, ["nda", "--help"])
    assert res.exit_code == 0
    assert "lokal" in res.output.lower()
