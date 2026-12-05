"""Build, verify (nop/oracle/mutation), and export 6 distinct Harbor 0.25.x feature tasks on pallets/click."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from engine.ast_scanner import scan_repository  # noqa: E402
from engine.factory import TASKS_FILE, register_and_verify_feature_task  # noqa: E402
from engine.harbor_exporter import HARBOR_TASKS_DIR  # noqa: E402
from engine.schemas import FileEdit, LLMFeatureOutput  # noqa: E402

REPO_PATH = ROOT_DIR / "repos" / "click"


def build_feature_specs() -> list[tuple[LLMFeatureOutput, list[str]]]:
    """Return 6 substantively distinct feature-development specifications for pallets/click 8.1.8."""

    # 1. Choice.suggest_closest
    spec_choice = LLMFeatureOutput(
        feature_title="Add fuzzy closest-match suggestions to click.Choice",
        feature_slug="click-choice-suggest-closest",
        feature_category="type_conversion",
        estimated_difficulty="Medium",
        instruction_md="""# Feature: Closest-Match Suggestions for `click.Choice`

Extend `click.Choice` in `src/click/types.py` to support optional fuzzy suggestions when an invalid value is supplied:

1. Update `Choice.__init__` signature to:
   ```python
   def __init__(
       self,
       choices: t.Sequence[str],
       case_sensitive: bool = True,
       suggest_closest: bool = False,
       suggestion_cutoff: float = 0.6,
   ) -> None:
   ```
   - Raise `ValueError` if `suggestion_cutoff` is not in `(0.0, 1.0]` (`not (0.0 < suggestion_cutoff <= 1.0)`).
   - Store `self.suggest_closest = suggest_closest` and `self.suggestion_cutoff = suggestion_cutoff`.
2. Update `Choice.to_info_dict()` to include `"suggest_closest"` and `"suggestion_cutoff"` when `suggest_closest` is enabled (preserving existing `to_info_dict()` keys by default).
3. Update `Choice.convert()` so that when `suggest_closest=True` and the input value does not match any choice:
   - Use `difflib.get_close_matches` against the normalized choices (honoring `case_sensitive` and `ctx.token_normalize_func`) with `n=3` and `cutoff=self.suggestion_cutoff`.
   - Map matched keys back to the original choice strings (preserving similarity order without duplicates).
   - If 1 close match is found, append `" Did you mean {match!r}?"` to the failure message.
   - If multiple close matches are found, append `" Did you mean one of: {matches}?"` where `{matches}` is `", ".join(map(repr, suggestions))`.
   - When `suggest_closest=False` (default) or no matches meet the cutoff, keep the existing error message unchanged.
""",
        file_edits=[
            FileEdit(
                file_path="src/click/types.py",
                original_snippet="""    def __init__(self, choices: t.Sequence[str], case_sensitive: bool = True) -> None:
        self.choices = choices
        self.case_sensitive = case_sensitive

    def to_info_dict(self) -> t.Dict[str, t.Any]:
        info_dict = super().to_info_dict()
        info_dict["choices"] = self.choices
        info_dict["case_sensitive"] = self.case_sensitive
        return info_dict""",
                updated_snippet="""    def __init__(
        self,
        choices: t.Sequence[str],
        case_sensitive: bool = True,
        suggest_closest: bool = False,
        suggestion_cutoff: float = 0.6,
    ) -> None:
        if not (0.0 < suggestion_cutoff <= 1.0):
            raise ValueError("'suggestion_cutoff' must be in the range (0.0, 1.0].")
        self.choices = choices
        self.case_sensitive = case_sensitive
        self.suggest_closest = suggest_closest
        self.suggestion_cutoff = suggestion_cutoff

    def to_info_dict(self) -> t.Dict[str, t.Any]:
        info_dict = super().to_info_dict()
        info_dict["choices"] = self.choices
        info_dict["case_sensitive"] = self.case_sensitive
        if self.suggest_closest:
            info_dict["suggest_closest"] = self.suggest_closest
            info_dict["suggestion_cutoff"] = self.suggestion_cutoff
        return info_dict""",
            ),
            FileEdit(
                file_path="src/click/types.py",
                original_snippet="""        choices_str = ", ".join(map(repr, self.choices))
        self.fail(
            ngettext(
                "{value!r} is not {choice}.",
                "{value!r} is not one of {choices}.",
                len(self.choices),
            ).format(value=value, choice=choices_str, choices=choices_str),
            param,
            ctx,
        )""",
                updated_snippet="""        choices_str = ", ".join(map(repr, self.choices))
        message = ngettext(
            "{value!r} is not {choice}.",
            "{value!r} is not one of {choices}.",
            len(self.choices),
        ).format(value=value, choice=choices_str, choices=choices_str)

        if self.suggest_closest:
            from difflib import get_close_matches

            close_keys = get_close_matches(
                normed_value,
                list(normed_choices.keys()),
                n=3,
                cutoff=self.suggestion_cutoff,
            )
            suggestions: t.List[str] = []
            for key in close_keys:
                orig = normed_choices[key]
                if orig not in suggestions:
                    suggestions.append(orig)
            if len(suggestions) == 1:
                message += f" Did you mean {suggestions[0]!r}?"
            elif len(suggestions) > 1:
                joined = ", ".join(map(repr, suggestions))
                message += f" Did you mean one of: {joined}?"

        self.fail(message, param, ctx)""",
            ),
        ],
        feature_test_code="""import pytest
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
""",
        fail_to_pass_tests=[
            "test_choice_suggest_single_match",
            "test_choice_suggest_multiple_matches",
            "test_choice_suggest_case_insensitive_preserves_original_case",
            "test_choice_suggest_disabled_by_default_and_no_match",
            "test_choice_suggest_cutoff_validation_and_info_dict",
        ],
    )

    # 2. Group Command Aliases
    spec_aliases = LLMFeatureOutput(
        feature_title="Add subcommand alias registration and help formatting to click.Group",
        feature_slug="click-group-command-aliases",
        feature_category="context_lifecycle",
        estimated_difficulty="Hard",
        instruction_md="""# Feature: Subcommand Aliases for `click.Group`

Add first-class subcommand alias support to `click.Group` in `src/click/core.py`:

1. In `Group.__init__`, track alias mappings (`self._aliases` mapping alias -> canonical command name, and `self._command_aliases` mapping canonical name -> list of aliases).
2. Update `Group.add_command`:
   ```python
   def add_command(
       self,
       cmd: Command,
       name: t.Optional[str] = None,
       aliases: t.Optional[t.Sequence[str]] = None,
   ) -> None:
   ```
   - Validate each alias: it must be non-empty, must not equal `name`, must not collide with an existing registered command name (`in self.commands` for another command), and must not already be bound to a different canonical command in `self._aliases` (raise `ValueError` on collision or invalid alias).
   - Deduplicate aliases while preserving declaration order.
3. Update `Group.command(...)` and `Group.group(...)` decorators to accept `aliases=...` in `kwargs` and forward `aliases` to `self.add_command(cmd, aliases=aliases)` (do not pass `aliases` into `Command.__init__`).
4. Update `Group.get_command(self, ctx, cmd_name)` to resolve both canonical names and registered aliases to the target `Command`.
5. Implement `Group.format_commands(self, ctx, formatter)` so canonical commands appear only once (ordered by `list_commands`) and commands with aliases display as `"<name> (<alias1>, <alias2>)"` in the help listing, adjusting column width calculation accordingly.
""",
        file_edits=[
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        #: The registered subcommands by their exported names.
        self.commands: t.MutableMapping[str, Command] = commands

    def add_command(self, cmd: Command, name: t.Optional[str] = None) -> None:
        \"\"\"Registers another :class:`Command` with this group.  If the name
        is not provided, the name of the command is used.
        \"\"\"
        name = name or cmd.name
        if name is None:
            raise TypeError("Command has no name.")
        _check_multicommand(self, name, cmd, register=True)
        self.commands[name] = cmd""",
                updated_snippet="""        #: The registered subcommands by their exported names.
        self.commands: t.MutableMapping[str, Command] = commands
        self._aliases: t.Dict[str, str] = {}
        self._command_aliases: t.Dict[str, t.List[str]] = {}

    def add_command(
        self,
        cmd: Command,
        name: t.Optional[str] = None,
        aliases: t.Optional[t.Sequence[str]] = None,
    ) -> None:
        \"\"\"Registers another :class:`Command` with this group.  If the name
        is not provided, the name of the command is used.
        \"\"\"
        name = name or cmd.name
        if name is None:
            raise TypeError("Command has no name.")
        if name in self._aliases and self._aliases[name] != name:
            raise ValueError(
                f"Command name {name!r} conflicts with an existing alias."
            )
        _check_multicommand(self, name, cmd, register=True)
        self.commands[name] = cmd

        if aliases:
            unique_aliases: t.List[str] = []
            for alias in aliases:
                if not alias or not isinstance(alias, str):
                    raise ValueError("Command aliases must be non-empty strings.")
                if alias == name:
                    raise ValueError(
                        f"Alias {alias!r} cannot be identical to command name {name!r}."
                    )
                if alias in self.commands:
                    raise ValueError(
                        f"Alias {alias!r} conflicts with existing command {alias!r}."
                    )
                existing_target = self._aliases.get(alias)
                if existing_target is not None and existing_target != name:
                    raise ValueError(
                        f"Alias {alias!r} is already registered for command {existing_target!r}."
                    )
                if alias not in unique_aliases:
                    unique_aliases.append(alias)
            for alias in unique_aliases:
                self._aliases[alias] = name
            self._command_aliases[name] = unique_aliases""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        if self.command_class and kwargs.get("cls") is None:
            kwargs["cls"] = self.command_class

        def decorator(f: t.Callable[..., t.Any]) -> Command:
            cmd: Command = command(*args, **kwargs)(f)
            self.add_command(cmd)
            return cmd""",
                updated_snippet="""        aliases = kwargs.pop("aliases", None)

        if self.command_class and kwargs.get("cls") is None:
            kwargs["cls"] = self.command_class

        def decorator(f: t.Callable[..., t.Any]) -> Command:
            cmd: Command = command(*args, **kwargs)(f)
            self.add_command(cmd, aliases=aliases)
            return cmd""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        if self.group_class is not None and kwargs.get("cls") is None:
            if self.group_class is type:
                kwargs["cls"] = type(self)
            else:
                kwargs["cls"] = self.group_class

        def decorator(f: t.Callable[..., t.Any]) -> "Group":
            cmd: Group = group(*args, **kwargs)(f)
            self.add_command(cmd)
            return cmd""",
                updated_snippet="""        aliases = kwargs.pop("aliases", None)

        if self.group_class is not None and kwargs.get("cls") is None:
            if self.group_class is type:
                kwargs["cls"] = type(self)
            else:
                kwargs["cls"] = self.group_class

        def decorator(f: t.Callable[..., t.Any]) -> "Group":
            cmd: Group = group(*args, **kwargs)(f)
            self.add_command(cmd, aliases=aliases)
            return cmd""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""    def get_command(self, ctx: Context, cmd_name: str) -> t.Optional[Command]:
        return self.commands.get(cmd_name)

    def list_commands(self, ctx: Context) -> t.List[str]:
        return sorted(self.commands)""",
                updated_snippet="""    def get_command(self, ctx: Context, cmd_name: str) -> t.Optional[Command]:
        canonical = self._aliases.get(cmd_name, cmd_name)
        return self.commands.get(canonical)

    def list_commands(self, ctx: Context) -> t.List[str]:
        return sorted(self.commands)

    def format_commands(self, ctx: Context, formatter: HelpFormatter) -> None:
        commands = []
        for subcommand in self.list_commands(ctx):
            cmd = self.commands.get(subcommand)
            if cmd is None or cmd.hidden:
                continue
            aliases = self._command_aliases.get(subcommand)
            label = f"{subcommand} ({', '.join(aliases)})" if aliases else subcommand
            commands.append((label, cmd))

        if len(commands):
            limit = formatter.width - 6 - max(len(item[0]) for item in commands)
            rows = []
            for label, cmd in commands:
                rows.append((label, cmd.get_short_help_str(limit)))
            if rows:
                with formatter.section(_("Commands")):
                    formatter.write_dl(rows)""",
            ),
        ],
        feature_test_code="""import pytest
import click


def test_group_command_aliases_invocation_and_help():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["d", "dep"])
    @click.option("--env", default="prod")
    def deploy(env):
        \"\"\"Deploy the application.\"\"\"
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
""",
        fail_to_pass_tests=[
            "test_group_command_aliases_invocation_and_help",
            "test_group_nested_subgroup_aliases_and_add_command",
            "test_group_alias_collisions_raise_value_error",
        ],
    )

    # 3. Option mutual exclusion & dependency constraints
    spec_constraints = LLMFeatureOutput(
        feature_title="Add declarative conflicts_with and requires constraints to click.Option",
        feature_slug="click-option-mutual-exclusion",
        feature_category="parameter_validation",
        estimated_difficulty="Hard",
        instruction_md="""# Feature: Declarative `conflicts_with` and `requires` Constraints for `click.Option`

Add cross-option mutual exclusion and dependency validation in `src/click/core.py`:

1. Update `Option.__init__` to accept:
   - `conflicts_with: t.Optional[t.Sequence[str]] = None`
   - `requires: t.Optional[t.Sequence[str]] = None`
   Store `self.conflicts_with = tuple(conflicts_with or ())` and `self.requires = tuple(requires or ())`.
2. Update `Option.to_info_dict()` to include `"conflicts_with"` and `"requires"` when non-empty (preserving existing `to_info_dict()` keys by default).
3. Enforce constraints at the end of `Command.parse_args(self, ctx, args)` when `not ctx.resilient_parsing`:
   - Consider an option "active" only when `ctx.get_parameter_source(param.name)` is one of `ParameterSource.COMMANDLINE`, `ParameterSource.ENVIRONMENT`, or `ParameterSource.PROMPT`. (Default values / `DEFAULT_MAP` must NOT trigger `conflicts_with` or `requires`.)
   - If an active `Option` declares `conflicts_with` containing another parameter name whose source is also active, raise `UsageError(f"Illegal usage: {hint1} is mutually exclusive with {hint2}.", ctx=ctx)`.
   - If an active `Option` declares `requires` containing another parameter name whose source is NOT active, raise `UsageError(f"Illegal usage: {hint1} requires {hint2}.", ctx=ctx)`.
   - Validation must be order-independent (works regardless of option declaration order or CLI flag order).
""",
        file_edits=[
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        ctx.args = args
        ctx._opt_prefixes.update(parser._opt_prefixes)
        return args""",
                updated_snippet="""        if not ctx.resilient_parsing:
            self._validate_option_constraints(ctx)

        ctx.args = args
        ctx._opt_prefixes.update(parser._opt_prefixes)
        return args

    def _validate_option_constraints(self, ctx: Context) -> None:
        active_sources = {
            ParameterSource.COMMANDLINE,
            ParameterSource.ENVIRONMENT,
            ParameterSource.PROMPT,
        }
        params = self.get_params(ctx)
        param_by_name = {p.name: p for p in params if p.name}

        for param in params:
            if not isinstance(param, Option) or not param.name:
                continue
            if ctx.get_parameter_source(param.name) not in active_sources:
                continue

            for conflict_name in param.conflicts_with:
                if ctx.get_parameter_source(conflict_name) in active_sources:
                    other = param_by_name.get(conflict_name)
                    hint1 = param.get_error_hint(ctx)
                    hint2 = other.get_error_hint(ctx) if other else f"'{conflict_name}'"
                    raise UsageError(
                        _("Illegal usage: {hint1} is mutually exclusive with {hint2}.").format(
                            hint1=hint1, hint2=hint2
                        ),
                        ctx=ctx,
                    )

            for req_name in param.requires:
                if ctx.get_parameter_source(req_name) not in active_sources:
                    other = param_by_name.get(req_name)
                    hint1 = param.get_error_hint(ctx)
                    hint2 = other.get_error_hint(ctx) if other else f"'{req_name}'"
                    raise UsageError(
                        _("Illegal usage: {hint1} requires {hint2}.").format(
                            hint1=hint1, hint2=hint2
                        ),
                        ctx=ctx,
                    )""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        show_choices: bool = True,
        show_envvar: bool = False,
        **attrs: t.Any,
    ) -> None:""",
                updated_snippet="""        show_choices: bool = True,
        show_envvar: bool = False,
        conflicts_with: t.Optional[t.Sequence[str]] = None,
        requires: t.Optional[t.Sequence[str]] = None,
        **attrs: t.Any,
    ) -> None:""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        self.allow_from_autoenv = allow_from_autoenv
        self.help = help
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar""",
                updated_snippet="""        self.allow_from_autoenv = allow_from_autoenv
        self.help = help
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar
        self.conflicts_with: t.Tuple[str, ...] = tuple(conflicts_with or ())
        self.requires: t.Tuple[str, ...] = tuple(requires or ())""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""            count=self.count,
            hidden=self.hidden,
        )
        return info_dict""",
                updated_snippet="""            count=self.count,
            hidden=self.hidden,
        )
        if self.conflicts_with:
            info_dict["conflicts_with"] = list(self.conflicts_with)
        if self.requires:
            info_dict["requires"] = list(self.requires)
        return info_dict""",
            ),
        ],
        feature_test_code="""import click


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
""",
        fail_to_pass_tests=[
            "test_option_conflicts_with_and_default_not_active",
            "test_option_requires_constraint_order_independent",
            "test_option_constraints_respect_envvar_and_info_dict",
        ],
    )

    # 4. NumberRange step validation & clamping
    spec_step = LLMFeatureOutput(
        feature_title="Add step-quantized validation and clamping to IntRange and FloatRange",
        feature_slug="click-number-range-step",
        feature_category="parameter_validation",
        estimated_difficulty="Medium",
        instruction_md="""# Feature: `step` Quantization for `click.IntRange` and `click.FloatRange`

Extend `_NumberRangeBase`, `IntRange`, and `FloatRange` in `src/click/types.py` to support a `step` increment constraint:

1. Update `_NumberRangeBase.__init__` and `FloatRange.__init__` to accept `step: t.Optional[float] = None` (integers also valid for `IntRange`).
   - Raise `ValueError("'step' must be a positive number.")` if `step is not None and step <= 0`.
2. Update `to_info_dict()` to include `"step": self.step` when `self.step is not None` (preserving existing `to_info_dict()` keys by default), and `_describe_range()` to append `f", step={self.step}"` when `self.step is not None`.
3. Define step alignment relative to `anchor = self.min if self.min is not None else 0`:
   - For integer inputs/steps: `(value - anchor) % step == 0`.
   - For float inputs/steps: `abs(((value - anchor) / step) - round((value - anchor) / step)) <= 1e-9`.
4. In `_NumberRangeBase.convert()`:
   - When `clamp=False` and `rv` is within bounds but does not align with `self.step`, fail with `BadParameter` mentioning `step` and the range.
   - When `clamp=True` and `self.step is not None`, snap out-of-range or off-step values to the nearest valid step inside the range (breaking ties downward). If no valid step lies within the configured bounds, fail with `BadParameter`.
""",
        file_edits=[
            FileEdit(
                file_path="src/click/types.py",
                original_snippet="""class _NumberRangeBase(_NumberParamTypeBase):
    def __init__(
        self,
        min: t.Optional[float] = None,
        max: t.Optional[float] = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
    ) -> None:
        self.min = min
        self.max = max
        self.min_open = min_open
        self.max_open = max_open
        self.clamp = clamp

    def to_info_dict(self) -> t.Dict[str, t.Any]:
        info_dict = super().to_info_dict()
        info_dict.update(
            min=self.min,
            max=self.max,
            min_open=self.min_open,
            max_open=self.max_open,
            clamp=self.clamp,
        )
        return info_dict

    def convert(
        self, value: t.Any, param: t.Optional["Parameter"], ctx: t.Optional["Context"]
    ) -> t.Any:
        import operator

        rv = super().convert(value, param, ctx)
        lt_min: bool = self.min is not None and (
            operator.le if self.min_open else operator.lt
        )(rv, self.min)
        gt_max: bool = self.max is not None and (
            operator.ge if self.max_open else operator.gt
        )(rv, self.max)

        if self.clamp:
            if lt_min:
                return self._clamp(self.min, 1, self.min_open)  # type: ignore

            if gt_max:
                return self._clamp(self.max, -1, self.max_open)  # type: ignore

        if lt_min or gt_max:
            self.fail(
                _("{value} is not in the range {range}.").format(
                    value=rv, range=self._describe_range()
                ),
                param,
                ctx,
            )

        return rv""",
                updated_snippet="""class _NumberRangeBase(_NumberParamTypeBase):
    def __init__(
        self,
        min: t.Optional[float] = None,
        max: t.Optional[float] = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
        step: t.Optional[float] = None,
    ) -> None:
        if step is not None and step <= 0:
            raise ValueError("'step' must be a positive number.")
        self.min = min
        self.max = max
        self.min_open = min_open
        self.max_open = max_open
        self.clamp = clamp
        self.step = step

    def to_info_dict(self) -> t.Dict[str, t.Any]:
        info_dict = super().to_info_dict()
        info_dict.update(
            min=self.min,
            max=self.max,
            min_open=self.min_open,
            max_open=self.max_open,
            clamp=self.clamp,
        )
        if self.step is not None:
            info_dict["step"] = self.step
        return info_dict

    def _in_bounds(self, value: float) -> bool:
        if self.min is not None:
            if value < self.min or (self.min_open and value <= self.min):
                return False
        if self.max is not None:
            if value > self.max or (self.max_open and value >= self.max):
                return False
        return True

    def _is_valid_step(self, value: float) -> bool:
        if self.step is None:
            return True
        anchor = self.min if self.min is not None else 0
        if (
            isinstance(value, int)
            and isinstance(self.step, int)
            and isinstance(anchor, int)
        ):
            return (value - anchor) % self.step == 0
        quotient = (value - anchor) / self.step
        return abs(quotient - round(quotient)) <= 1e-9

    def _snap_to_step(self, value: float) -> t.Optional[t.Union[int, float]]:
        import math

        assert self.step is not None
        anchor = self.min if self.min is not None else 0
        raw_k = (value - anchor) / self.step
        k_low = math.floor(raw_k)
        k_high = math.ceil(raw_k)

        candidates: t.List[t.Union[int, float]] = []
        for k in (k_low, k_high):
            cand = anchor + k * self.step
            if isinstance(self, IntParamType) and isinstance(self.step, int) and isinstance(anchor, int):
                cand = int(round(cand))
            else:
                cand = round(float(cand), 12)
            if self._in_bounds(cand) and cand not in candidates:
                candidates.append(cand)

        if not candidates and self.min is not None:
            cand = anchor + self.step if self.min_open else anchor
            if isinstance(self, IntParamType) and isinstance(self.step, int) and isinstance(anchor, int):
                cand = int(round(cand))
            if self._in_bounds(cand):
                candidates.append(cand)

        if not candidates and self.max is not None:
            k_max = math.floor((self.max - anchor) / self.step)
            for k in (k_max, k_max - 1):
                cand = anchor + k * self.step
                if isinstance(self, IntParamType) and isinstance(self.step, int) and isinstance(anchor, int):
                    cand = int(round(cand))
                if self._in_bounds(cand) and cand not in candidates:
                    candidates.append(cand)

        if not candidates:
            return None
        candidates.sort(key=lambda c: (abs(c - value), c))
        return candidates[0]

    def convert(
        self, value: t.Any, param: t.Optional["Parameter"], ctx: t.Optional["Context"]
    ) -> t.Any:
        import operator

        rv = super().convert(value, param, ctx)
        lt_min: bool = self.min is not None and (
            operator.le if self.min_open else operator.lt
        )(rv, self.min)
        gt_max: bool = self.max is not None and (
            operator.ge if self.max_open else operator.gt
        )(rv, self.max)

        if self.clamp:
            if lt_min:
                rv = self._clamp(self.min, 1, self.min_open)  # type: ignore
                if self.step is None:
                    return rv
            elif gt_max:
                rv = self._clamp(self.max, -1, self.max_open)  # type: ignore
                if self.step is None:
                    return rv

            if self.step is not None:
                if self._in_bounds(rv) and self._is_valid_step(rv):
                    return rv
                snapped = self._snap_to_step(rv)
                if snapped is None:
                    self.fail(
                        _("{value} has no valid step in the range {range}.").format(
                            value=rv, range=self._describe_range()
                        ),
                        param,
                        ctx,
                    )
                return snapped

        if lt_min or gt_max:
            self.fail(
                _("{value} is not in the range {range}.").format(
                    value=rv, range=self._describe_range()
                ),
                param,
                ctx,
            )

        if self.step is not None and not self._is_valid_step(rv):
            self.fail(
                _("{value} does not align with step {step} in range {range}.").format(
                    value=rv, step=self.step, range=self._describe_range()
                ),
                param,
                ctx,
            )

        return rv""",
            ),
            FileEdit(
                file_path="src/click/types.py",
                original_snippet="""    def _describe_range(self) -> str:
        \"\"\"Describe the range for use in help text.\"\"\"
        if self.min is None:
            op = "<" if self.max_open else "<="
            return f"x{op}{self.max}"

        if self.max is None:
            op = ">" if self.min_open else ">="
            return f"x{op}{self.min}"

        lop = "<" if self.min_open else "<="
        rop = "<" if self.max_open else "<="
        return f"{self.min}{lop}x{rop}{self.max}" """.rstrip(),
                updated_snippet="""    def _describe_range(self) -> str:
        \"\"\"Describe the range for use in help text.\"\"\"
        if self.min is None:
            op = "<" if self.max_open else "<="
            desc = f"x{op}{self.max}"
        elif self.max is None:
            op = ">" if self.min_open else ">="
            desc = f"x{op}{self.min}"
        else:
            lop = "<" if self.min_open else "<="
            rop = "<" if self.max_open else "<="
            desc = f"{self.min}{lop}x{rop}{self.max}"

        if self.step is not None:
            desc = f"{desc}, step={self.step}"
        return desc""",
            ),
            FileEdit(
                file_path="src/click/types.py",
                original_snippet="""    def __init__(
        self,
        min: t.Optional[float] = None,
        max: t.Optional[float] = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
    ) -> None:
        super().__init__(
            min=min, max=max, min_open=min_open, max_open=max_open, clamp=clamp
        )""",
                updated_snippet="""    def __init__(
        self,
        min: t.Optional[float] = None,
        max: t.Optional[float] = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
        step: t.Optional[float] = None,
    ) -> None:
        super().__init__(
            min=min,
            max=max,
            min_open=min_open,
            max_open=max_open,
            clamp=clamp,
            step=step,
        )""",
            ),
        ],
        feature_test_code="""import pytest
import click


def test_int_range_step_validation():
    r = click.IntRange(min=2, max=10, step=2)
    assert r.convert("2", None, None) == 2
    assert r.convert("6", None, None) == 6
    assert r.convert("10", None, None) == 10

    with pytest.raises(click.BadParameter) as exc:
        r.convert("5", None, None)
    assert "step 2" in exc.value.message
    assert "step=2" in r._describe_range()
    assert r.to_info_dict()["step"] == 2


def test_int_range_step_clamping():
    r = click.IntRange(min=0, max=10, step=3, clamp=True)
    assert r.convert("-5", None, None) == 0
    assert r.convert("4", None, None) == 3
    assert r.convert("5", None, None) == 6
    assert r.convert("15", None, None) == 9

    r_open = click.IntRange(min=0, max=10, min_open=True, max_open=True, step=3, clamp=True)
    assert r_open.convert("0", None, None) == 3
    assert r_open.convert("10", None, None) == 9

    r_no_min = click.IntRange(min=None, max=10, step=3, clamp=True)
    assert r_no_min.convert("14", None, None) == 9
    assert r_no_min.convert("4", None, None) == 3

    r_impossible = click.IntRange(min=1, max=2, min_open=True, max_open=True, step=5, clamp=True)
    with pytest.raises(click.BadParameter):
        r_impossible.convert("1", None, None)


def test_float_range_step_and_invalid_step():
    r = click.FloatRange(min=0.0, max=1.0, step=0.25)
    assert r.convert("0.5", None, None) == 0.5
    with pytest.raises(click.BadParameter):
        r.convert("0.3", None, None)

    with pytest.raises(ValueError):
        click.IntRange(min=0, max=10, step=0)
    with pytest.raises(ValueError):
        click.FloatRange(min=0.0, max=1.0, step=-0.5)
""",
        fail_to_pass_tests=[
            "test_int_range_step_validation",
            "test_int_range_step_clamping",
            "test_float_range_step_and_invalid_step",
        ],
    )

    # 5. Prompt & Confirm max_retries
    spec_prompt = LLMFeatureOutput(
        feature_title="Add max_retries limit to click.prompt, click.confirm, and click.Option",
        feature_slug="click-prompt-max-retries",
        feature_category="interactive_prompt",
        estimated_difficulty="Medium",
        instruction_md="""# Feature: Bounded Retry Support (`max_retries`) for `click.prompt`, `click.confirm`, and `click.Option`

Add `max_retries` support in `src/click/termui.py` and `src/click/core.py` so interactive prompts fail deterministically instead of looping indefinitely:

1. Update `click.prompt` in `src/click/termui.py` to accept `max_retries: t.Optional[int] = None`.
   - Raise `ValueError` if `max_retries is not None and max_retries < 1`.
   - Allow 1 initial attempt plus up to `max_retries` retries (`max_retries + 1` total attempts). When validation (`value_proc` raising `UsageError`) or `confirmation_prompt` mismatch occurs and retries are exhausted, raise `UsageError("Maximum number of prompt retries exceeded.")`.
2. Update `click.confirm` in `src/click/termui.py` to accept `max_retries: t.Optional[int] = None`.
   - Validate `max_retries >= 1` (`ValueError` otherwise).
   - Count unrecognized inputs against `max_retries` and raise `UsageError("Maximum number of prompt retries exceeded.")` once exhausted.
3. Update `Option.__init__` in `src/click/core.py` to accept `prompt_max_retries: t.Optional[int] = None` (raising `ValueError` if `< 1`), store `self.prompt_max_retries`, and pass `max_retries=self.prompt_max_retries` to both `confirm(...)` and `prompt(...)` inside `Option.prompt_for_value`.
""",
        file_edits=[
            FileEdit(
                file_path="src/click/termui.py",
                original_snippet="""    prompt_suffix: str = ": ",
    show_default: bool = True,
    err: bool = False,
    show_choices: bool = True,
) -> t.Any:""",
                updated_snippet="""    prompt_suffix: str = ": ",
    show_default: bool = True,
    err: bool = False,
    show_choices: bool = True,
    max_retries: t.Optional[int] = None,
) -> t.Any:""",
            ),
            FileEdit(
                file_path="src/click/termui.py",
                original_snippet="""    if value_proc is None:
        value_proc = convert_type(type, default)

    prompt = _build_prompt(
        text, prompt_suffix, show_default, default, show_choices, type
    )

    if confirmation_prompt:
        if confirmation_prompt is True:
            confirmation_prompt = _("Repeat for confirmation")

        confirmation_prompt = _build_prompt(confirmation_prompt, prompt_suffix)

    while True:
        while True:
            value = prompt_func(prompt)
            if value:
                break
            elif default is not None:
                value = default
                break
        try:
            result = value_proc(value)
        except UsageError as e:
            if hide_input:
                echo(_("Error: The value you entered was invalid."), err=err)
            else:
                echo(_("Error: {e.message}").format(e=e), err=err)
            continue
        if not confirmation_prompt:
            return result
        while True:
            value2 = prompt_func(confirmation_prompt)
            is_empty = not value and not value2
            if value2 or is_empty:
                break
        if value == value2:
            return result
        echo(_("Error: The two entered values do not match."), err=err)""",
                updated_snippet="""    if max_retries is not None and max_retries < 1:
        raise ValueError("'max_retries' must be at least 1.")

    if value_proc is None:
        value_proc = convert_type(type, default)

    prompt = _build_prompt(
        text, prompt_suffix, show_default, default, show_choices, type
    )

    if confirmation_prompt:
        if confirmation_prompt is True:
            confirmation_prompt = _("Repeat for confirmation")

        confirmation_prompt = _build_prompt(confirmation_prompt, prompt_suffix)

    retries_used = 0
    while True:
        while True:
            value = prompt_func(prompt)
            if value:
                break
            elif default is not None:
                value = default
                break
        try:
            result = value_proc(value)
        except UsageError as e:
            if hide_input:
                echo(_("Error: The value you entered was invalid."), err=err)
            else:
                echo(_("Error: {e.message}").format(e=e), err=err)
            if max_retries is not None and retries_used >= max_retries:
                raise UsageError(_("Maximum number of prompt retries exceeded.")) from e
            retries_used += 1
            continue
        if not confirmation_prompt:
            return result
        while True:
            value2 = prompt_func(confirmation_prompt)
            is_empty = not value and not value2
            if value2 or is_empty:
                break
        if value == value2:
            return result
        echo(_("Error: The two entered values do not match."), err=err)
        if max_retries is not None and retries_used >= max_retries:
            raise UsageError(_("Maximum number of prompt retries exceeded."))
        retries_used += 1""",
            ),
            FileEdit(
                file_path="src/click/termui.py",
                original_snippet="""def confirm(
    text: str,
    default: t.Optional[bool] = False,
    abort: bool = False,
    prompt_suffix: str = ": ",
    show_default: bool = True,
    err: bool = False,
) -> bool:""",
                updated_snippet="""def confirm(
    text: str,
    default: t.Optional[bool] = False,
    abort: bool = False,
    prompt_suffix: str = ": ",
    show_default: bool = True,
    err: bool = False,
    max_retries: t.Optional[int] = None,
) -> bool:""",
            ),
            FileEdit(
                file_path="src/click/termui.py",
                original_snippet="""    prompt = _build_prompt(
        text,
        prompt_suffix,
        show_default,
        "y/n" if default is None else ("Y/n" if default else "y/N"),
    )

    while True:
        try:
            # Write the prompt separately so that we get nice
            # coloring through colorama on Windows
            echo(prompt.rstrip(" "), nl=False, err=err)
            # Echo a space to stdout to work around an issue where
            # readline causes backspace to clear the whole line.
            value = visible_prompt_func(" ").lower().strip()
        except (KeyboardInterrupt, EOFError):
            raise Abort() from None
        if value in ("y", "yes"):
            rv = True
        elif value in ("n", "no"):
            rv = False
        elif default is not None and value == "":
            rv = default
        else:
            echo(_("Error: invalid input"), err=err)
            continue
        break""",
                updated_snippet="""    if max_retries is not None and max_retries < 1:
        raise ValueError("'max_retries' must be at least 1.")

    prompt = _build_prompt(
        text,
        prompt_suffix,
        show_default,
        "y/n" if default is None else ("Y/n" if default else "y/N"),
    )

    retries_used = 0
    while True:
        try:
            # Write the prompt separately so that we get nice
            # coloring through colorama on Windows
            echo(prompt.rstrip(" "), nl=False, err=err)
            # Echo a space to stdout to work around an issue where
            # readline causes backspace to clear the whole line.
            value = visible_prompt_func(" ").lower().strip()
        except (KeyboardInterrupt, EOFError):
            raise Abort() from None
        if value in ("y", "yes"):
            rv = True
        elif value in ("n", "no"):
            rv = False
        elif default is not None and value == "":
            rv = default
        else:
            echo(_("Error: invalid input"), err=err)
            if max_retries is not None and retries_used >= max_retries:
                raise UsageError(_("Maximum number of prompt retries exceeded."))
            retries_used += 1
            continue
        break""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        show_choices: bool = True,
        show_envvar: bool = False,
        **attrs: t.Any,
    ) -> None:""",
                updated_snippet="""        show_choices: bool = True,
        show_envvar: bool = False,
        prompt_max_retries: t.Optional[int] = None,
        **attrs: t.Any,
    ) -> None:""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        self.allow_from_autoenv = allow_from_autoenv
        self.help = help
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar""",
                updated_snippet="""        if prompt_max_retries is not None and prompt_max_retries < 1:
            raise ValueError("'prompt_max_retries' must be at least 1.")
        self.allow_from_autoenv = allow_from_autoenv
        self.help = help
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar
        self.prompt_max_retries = prompt_max_retries""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        if self.is_bool_flag:
            return confirm(self.prompt, default)

        return prompt(
            self.prompt,
            default=default,
            type=self.type,
            hide_input=self.hide_input,
            show_choices=self.show_choices,
            confirmation_prompt=self.confirmation_prompt,
            value_proc=lambda x: self.process_value(ctx, x),
        )""",
                updated_snippet="""        if self.is_bool_flag:
            return confirm(self.prompt, default, max_retries=self.prompt_max_retries)

        return prompt(
            self.prompt,
            default=default,
            type=self.type,
            hide_input=self.hide_input,
            show_choices=self.show_choices,
            confirmation_prompt=self.confirmation_prompt,
            value_proc=lambda x: self.process_value(ctx, x),
            max_retries=self.prompt_max_retries,
        )""",
            ),
        ],
        feature_test_code="""import pytest
import click


def test_prompt_max_retries_exceeded_and_succeeds_within_limit():
    @click.command()
    def cmd():
        val = click.prompt("Port", type=int, max_retries=1)
        click.echo(f"port={val}")

    runner = click.testing.CliRunner()
    # Initial bad + 1 retry bad => fails
    fail_res = runner.invoke(cmd, input="abc\\ndef\\n")
    assert fail_res.exit_code == 2
    assert "Maximum number of prompt retries exceeded." in fail_res.output

    # Initial bad + 1 retry valid => succeeds
    ok_res = runner.invoke(cmd, input="abc\\n8080\\n")
    assert ok_res.exit_code == 0
    assert "port=8080" in ok_res.output


def test_confirm_and_option_prompt_max_retries():
    @click.command()
    @click.option("--count", prompt="Count", type=int, prompt_max_retries=1)
    def cmd(count):
        click.echo(f"count={count}")

    runner = click.testing.CliRunner()
    res = runner.invoke(cmd, input="x\\ny\\n")
    assert res.exit_code == 2
    assert "Maximum number of prompt retries exceeded." in res.output

    @click.command()
    def ccmd():
        ans = click.confirm("Proceed", default=None, max_retries=1)
        click.echo(f"ans={ans}")

    res_c = runner.invoke(ccmd, input="maybe\\nstillno\\n")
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

    res_pw = runner.invoke(confirm_pw, input="a\\nb\\nc\\nd\\n")
    assert res_pw.exit_code == 2
    assert "Maximum number of prompt retries exceeded." in res_pw.output
""",
        fail_to_pass_tests=[
            "test_prompt_max_retries_exceeded_and_succeeds_within_limit",
            "test_confirm_and_option_prompt_max_retries",
        ],
    )

    # 6. Option help_section grouping
    spec_help_section = LLMFeatureOutput(
        feature_title="Add help_section grouping for options in Command.format_options",
        feature_slug="click-option-help-section-grouping",
        feature_category="help_formatting",
        estimated_difficulty="Medium",
        instruction_md="""# Feature: Grouped Option Help Sections (`help_section`)

Extend `click.Option` and `Command.format_options` in `src/click/core.py` so options can be organized into named help sections:

1. Add `help_section: t.Optional[str] = None` to `Option.__init__`, store `self.help_section = help_section`, and include `"help_section": self.help_section` in `Option.to_info_dict()` when `self.help_section is not None` (preserving existing `to_info_dict()` keys by default).
2. Update `Command.format_options(self, ctx, formatter)` so:
   - Parameters with no `help_section` (or `help_section=None`) are grouped under the default `_("Options")` section.
   - Parameters with a custom `help_section` string are grouped under their respective section headings.
   - Emit the default `"Options"` section first (if non-empty), followed by custom sections in order of first appearance.
   - Hidden parameters (where `param.get_help_record(ctx)` is `None`) must not produce empty section headings.
""",
        file_edits=[
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""    def format_options(self, ctx: Context, formatter: HelpFormatter) -> None:
        \"\"\"Writes all the options into the formatter if they exist.\"\"\"
        opts = []
        for param in self.get_params(ctx):
            rv = param.get_help_record(ctx)
            if rv is not None:
                opts.append(rv)

        if opts:
            with formatter.section(_("Options")):
                formatter.write_dl(opts)""",
                updated_snippet="""    def format_options(self, ctx: Context, formatter: HelpFormatter) -> None:
        \"\"\"Writes all the options into the formatter if they exist.\"\"\"
        default_section = _("Options")
        grouped: t.Dict[str, t.List[t.Tuple[str, str]]] = {}
        custom_order: t.List[str] = []

        for param in self.get_params(ctx):
            rv = param.get_help_record(ctx)
            if rv is None:
                continue
            section = getattr(param, "help_section", None) or default_section
            if section not in grouped:
                grouped[section] = []
                if section != default_section:
                    custom_order.append(section)
            grouped[section].append(rv)

        ordered_sections: t.List[str] = []
        if default_section in grouped:
            ordered_sections.append(default_section)
        ordered_sections.extend(custom_order)

        for section_name in ordered_sections:
            with formatter.section(section_name):
                formatter.write_dl(grouped[section_name])""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        show_choices: bool = True,
        show_envvar: bool = False,
        **attrs: t.Any,
    ) -> None:""",
                updated_snippet="""        show_choices: bool = True,
        show_envvar: bool = False,
        help_section: t.Optional[str] = None,
        **attrs: t.Any,
    ) -> None:""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""        self.allow_from_autoenv = allow_from_autoenv
        self.help = help
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar""",
                updated_snippet="""        self.allow_from_autoenv = allow_from_autoenv
        self.help = help
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar
        self.help_section = help_section""",
            ),
            FileEdit(
                file_path="src/click/core.py",
                original_snippet="""            count=self.count,
            hidden=self.hidden,
        )
        return info_dict""",
                updated_snippet="""            count=self.count,
            hidden=self.hidden,
        )
        if self.help_section is not None:
            info_dict["help_section"] = self.help_section
        return info_dict""",
            ),
        ],
        feature_test_code="""import click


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
""",
        fail_to_pass_tests=[
            "test_option_help_section_grouping_order_and_hidden",
            "test_option_help_section_only_custom_sections",
        ],
    )

    return [
        (spec_choice, None),
        (spec_aliases, None),
        (spec_constraints, None),
        (spec_step, None),
        (spec_prompt, None),
        (spec_help_section, None),
    ]


def main() -> int:
    import argparse
    from engine.factory import load_tasks

    parser = argparse.ArgumentParser(description="Build and verify 6 sample Harbor feature tasks.")
    parser.add_argument("--resume", action="store_true", help="Skip tasks already verified in data/tasks.json.")
    args = parser.parse_args()

    if not REPO_PATH.is_dir():
        print(f"ERROR: Base repo not found at {REPO_PATH}", file=sys.stderr)
        return 1

    candidates = scan_repository(REPO_PATH)
    cand_by_file = {c.file_path: c for c in candidates}

    existing_slugs = set()
    if args.resume and TASKS_FILE.exists():
        existing_slugs = {t.task_slug for t in load_tasks(TASKS_FILE)}
    elif TASKS_FILE.exists():
        TASKS_FILE.unlink()

    specs = build_feature_specs()
    print(f"[ForgeBench] Building and verifying {len(specs)} distinct feature tasks on pallets/click...")

    for idx, (payload, reg_targets) in enumerate(specs, start=1):
        if args.resume and payload.feature_slug in existing_slugs and (HARBOR_TASKS_DIR / payload.feature_slug / "task.toml").is_file():
            print(f"  [{idx}/{len(specs)}] SKIPPING (already verified) {payload.feature_slug}", flush=True)
            continue
        primary_file = payload.file_edits[0].file_path
        candidate = cand_by_file.get(primary_file)
        task, trace = register_and_verify_feature_task(
            repo_path=REPO_PATH,
            payload=payload,
            candidate=candidate,
            regression_targets=reg_targets,
            tasks_file=TASKS_FILE,
            harbor_output_root=HARBOR_TASKS_DIR,
            run_mutation=True,
        )
        mut = trace["mutation_report"]
        print(
            f"  [{idx}/{len(specs)}] VERIFIED {task.task_slug} | "
            f"base_commit={task.base_commit[:12]} | "
            f"fail_to_pass={len(task.fail_to_pass)} | pass_to_pass={len(task.pass_to_pass)} | "
            f"mutants_killed={mut['killed_mutants']}/{mut['total_mutants']} ({mut['kill_rate']*100:.0f}%)"
        )

    print(f"\n[ForgeBench] Successfully built {len(specs)} Harbor 0.25.x tasks in {HARBOR_TASKS_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
