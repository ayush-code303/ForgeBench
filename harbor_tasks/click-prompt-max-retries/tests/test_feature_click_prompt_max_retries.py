import pytest
import click


def test_prompt_max_retries_exceeded_and_succeeds_within_limit():
    @click.command()
    def cmd():
        val = click.prompt("Port", type=int, max_retries=1)
        click.echo(f"port={val}")

    runner = click.testing.CliRunner()
    # Initial bad + 1 retry bad => fails
    fail_res = runner.invoke(cmd, input="abc\ndef\n")
    assert fail_res.exit_code == 2
    assert "Maximum number of prompt retries exceeded." in fail_res.output

    # Initial bad + 1 retry valid => succeeds
    ok_res = runner.invoke(cmd, input="abc\n8080\n")
    assert ok_res.exit_code == 0
    assert "port=8080" in ok_res.output


def test_confirm_and_option_prompt_max_retries():
    @click.command()
    @click.option("--count", prompt="Count", type=int, prompt_max_retries=1)
    def cmd(count):
        click.echo(f"count={count}")

    runner = click.testing.CliRunner()
    res = runner.invoke(cmd, input="x\ny\n")
    assert res.exit_code == 2
    assert "Maximum number of prompt retries exceeded." in res.output

    @click.command()
    def ccmd():
        ans = click.confirm("Proceed", default=None, max_retries=1)
        click.echo(f"ans={ans}")

    res_c = runner.invoke(ccmd, input="maybe\nstillno\n")
    assert res_c.exit_code == 2
    assert "Maximum number of prompt retries exceeded." in res_c.output

    with pytest.raises(ValueError):
        click.prompt("X", max_retries=0)
    with pytest.raises(ValueError):
        click.confirm("X", max_retries=0)
    with pytest.raises(ValueError):
        click.Option(["--bad"], prompt="Bad", prompt_max_retries=0)

    @click.command()
    def confirm_pw():
        pw = click.prompt("PW", confirmation_prompt=True, max_retries=1)
        click.echo(pw)

    res_pw = runner.invoke(confirm_pw, input="a\nb\nc\nd\n")
    assert res_pw.exit_code == 2
    assert "Maximum number of prompt retries exceeded." in res_pw.output
