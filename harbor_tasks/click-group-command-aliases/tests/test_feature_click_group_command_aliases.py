import pytest
import click


def test_group_command_aliases_invocation_and_help():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["d", "dep"])
    @click.option("--env", default="prod")
    def deploy(env):
        """Deploy the application."""
        click.echo(f"deploy:{env}")

    @cli.command(hidden=True, aliases=["sec"])
    def secret():
        click.echo("secret")

    runner = click.testing.CliRunner()
    for cmd_name in ("deploy", "d", "dep"):
        res = runner.invoke(cli, [cmd_name, "--env", "staging"])
        assert res.exit_code == 0
        assert res.output.strip() == "deploy:staging"

    help_res = runner.invoke(cli, ["--help"])
    assert help_res.exit_code == 0
    assert "deploy (d, dep)" in help_res.output
    assert "secret" not in help_res.output


def test_group_nested_subgroup_aliases_and_add_command():
    @click.group()
    def root():
        pass

    @root.group(aliases=["db"])
    def database():
        pass

    @database.command(aliases=["mig"])
    def migrate():
        click.echo("migrated")

    @click.command()
    def status():
        click.echo("ok")

    root.add_command(status, name="status", aliases=["st", "st"])

    runner = click.testing.CliRunner()
    res1 = runner.invoke(root, ["db", "mig"])
    assert res1.exit_code == 0
    assert res1.output.strip() == "migrated"

    res2 = runner.invoke(root, ["st"])
    assert res2.exit_code == 0
    assert res2.output.strip() == "ok"


def test_group_alias_collisions_raise_value_error():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["b"])
    def build():
        pass

    @click.command()
    def other():
        pass

    with pytest.raises(ValueError):
        cli.add_command(other, name="clean", aliases=["b"])

    with pytest.raises(ValueError):
        cli.add_command(other, name="clean", aliases=["build"])

    with pytest.raises(ValueError):
        cli.add_command(other, name="clean", aliases=["clean"])
