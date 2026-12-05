import pytest
import click


def test_choice_suggest_single_match():
    @click.command()
    @click.option("--env", type=click.Choice(["production", "staging", "development"], suggest_closest=True))
    def cli(env):
        click.echo(env)

    runner = click.testing.CliRunner()
    res = runner.invoke(cli, ["--env", "producton"])
    assert res.exit_code == 2
    assert "Did you mean 'production'?" in res.output


def test_choice_suggest_multiple_matches():
    @click.command()
    @click.option("--mode", type=click.Choice(["fast", "faster", "fastest", "slow"], suggest_closest=True, suggestion_cutoff=0.5))
    def cli(mode):
        click.echo(mode)

    runner = click.testing.CliRunner()
    res = runner.invoke(cli, ["--mode", "faste"])
    assert res.exit_code == 2
    assert "Did you mean one of:" in res.output
    assert "'faster'" in res.output
    assert "'fastest'" in res.output


def test_choice_suggest_case_insensitive_preserves_original_case():
    @click.command()
    @click.option("--format", "fmt", type=click.Choice(["JSON", "YAML", "TOML"], case_sensitive=False, suggest_closest=True))
    def cli(fmt):
        click.echo(fmt)

    runner = click.testing.CliRunner()
    res = runner.invoke(cli, ["--format", "jsn"])
    assert res.exit_code == 2
    assert "Did you mean 'JSON'?" in res.output


def test_choice_suggest_disabled_by_default_and_no_match():
    c_default = click.Choice(["alpha", "beta"])
    with pytest.raises(click.BadParameter) as exc_info:
        c_default.convert("alpa", None, None)
    assert "Did you mean" not in exc_info.value.message

    c_enabled = click.Choice(["alpha", "beta"], suggest_closest=True)
    with pytest.raises(click.BadParameter) as exc_none:
        c_enabled.convert("zzzzzz", None, None)
    assert "Did you mean" not in exc_none.value.message


def test_choice_suggest_cutoff_validation_and_info_dict():
    with pytest.raises(ValueError):
        click.Choice(["a", "b"], suggest_closest=True, suggestion_cutoff=0.0)
    with pytest.raises(ValueError):
        click.Choice(["a", "b"], suggest_closest=True, suggestion_cutoff=1.2)

    choice = click.Choice(["a", "b"], suggest_closest=True, suggestion_cutoff=0.7)
    info = choice.to_info_dict()
    assert info["suggest_closest"] is True
    assert info["suggestion_cutoff"] == 0.7
