# Feature: Closest-Match Suggestions for `click.Choice`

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
