import click


def test_option_help_section_grouping_order_and_hidden():
    @click.command()
    @click.option("--host", help="Server host.", help_section="Network Options")
    @click.option("--port", type=int, help="Server port.", help_section="Network Options")
    @click.option("--token", help="API token.", help_section="Auth Options")
    @click.option("--secret", hidden=True, help="Hidden.", help_section="Hidden Section")
    @click.option("--verbose", is_flag=True, help="Verbose logging.")
    def serve(host, port, token, secret, verbose):
        pass

    runner = click.testing.CliRunner()
    res = runner.invoke(serve, ["--help"])
    assert res.exit_code == 0
    out = res.output
    assert "Options:" in out
    assert "Network Options:" in out
    assert "Auth Options:" in out
    assert "Hidden Section:" not in out
    assert out.index("Options:") < out.index("Network Options:") < out.index("Auth Options:")

    ctx = click.Context(serve)
    info = serve.to_info_dict(ctx)
    host_info = [p for p in info["params"] if p["name"] == "host"][0]
    verbose_info = [p for p in info["params"] if p["name"] == "verbose"][0]
    assert host_info["help_section"] == "Network Options"
    assert "help_section" not in verbose_info


def test_option_help_section_only_custom_sections():
    @click.command(add_help_option=False)
    @click.option("--fmt", help="Format.", help_section="Output Options")
    def dump(fmt):
        pass

    ctx = click.Context(dump)
    help_text = dump.get_help(ctx)
    headings = [line.strip() for line in help_text.splitlines()]
    assert "Options:" not in headings
    assert "Output Options:" in headings
