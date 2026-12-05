import click


def test_option_conflicts_with_and_default_not_active():
    @click.command()
    @click.option("--json-out", is_flag=True, default=False, conflicts_with=["csv_out"])
    @click.option("--csv-out", is_flag=True, default=True, conflicts_with=["json_out"])
    def export(json_out, csv_out):
        click.echo(f"json={json_out},csv={csv_out}")

    runner = click.testing.CliRunner()
    # Passing --json-out alone should succeed even though csv_out has default=True
    ok_res = runner.invoke(export, ["--json-out"])
    assert ok_res.exit_code == 0
    assert ok_res.output.strip() == "json=True,csv=True"

    # Explicitly passing both flags must fail
    bad_res = runner.invoke(export, ["--json-out", "--csv-out"])
    assert bad_res.exit_code == 2
    assert "mutually exclusive" in bad_res.output


def test_option_requires_constraint_order_independent():
    @click.command()
    @click.option("--ssl-cert", requires=["ssl_key"])
    @click.option("--ssl-key")
    def serve(ssl_cert, ssl_key):
        click.echo(f"{ssl_cert}:{ssl_key}")

    runner = click.testing.CliRunner()
    fail_res = runner.invoke(serve, ["--ssl-cert", "cert.pem"])
    assert fail_res.exit_code == 2
    assert "requires" in fail_res.output

    ok_res = runner.invoke(serve, ["--ssl-cert", "cert.pem", "--ssl-key", "key.pem"])
    assert ok_res.exit_code == 0
    assert ok_res.output.strip() == "cert.pem:key.pem"


def test_option_constraints_respect_envvar_and_info_dict():
    @click.command()
    @click.option("--token", envvar="API_TOKEN", conflicts_with=["username"])
    @click.option("--username")
    def auth(token, username):
        click.echo("ok")

    runner = click.testing.CliRunner()
    bad_res = runner.invoke(auth, ["--username", "alice"], env={"API_TOKEN": "xyz"})
    assert bad_res.exit_code == 2
    assert "mutually exclusive" in bad_res.output

    ctx = click.Context(auth)
    info = auth.to_info_dict(ctx)
    token_info = [p for p in info["params"] if p["name"] == "token"][0]
    assert token_info["conflicts_with"] == ["username"]
    assert "requires" not in token_info
