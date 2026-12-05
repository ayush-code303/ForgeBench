# Feature: Declarative `conflicts_with` and `requires` Constraints for `click.Option`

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
