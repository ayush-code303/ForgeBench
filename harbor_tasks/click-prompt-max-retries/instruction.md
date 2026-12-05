# Feature: Bounded Retry Support (`max_retries`) for `click.prompt`, `click.confirm`, and `click.Option`

Add `max_retries` support in `src/click/termui.py` and `src/click/core.py` so interactive prompts fail deterministically instead of looping indefinitely:

1. Update `click.prompt` in `src/click/termui.py` to accept `max_retries: t.Optional[int] = None`.
   - Raise `ValueError` if `max_retries is not None and max_retries < 1`.
   - Allow 1 initial attempt plus up to `max_retries` retries (`max_retries + 1` total attempts). When validation (`value_proc` raising `UsageError`) or `confirmation_prompt` mismatch occurs and retries are exhausted, raise `UsageError("Maximum number of prompt retries exceeded.")`.
2. Update `click.confirm` in `src/click/termui.py` to accept `max_retries: t.Optional[int] = None`.
   - Validate `max_retries >= 1` (`ValueError` otherwise).
   - Count unrecognized inputs against `max_retries` and raise `UsageError("Maximum number of prompt retries exceeded.")` once exhausted.
3. Update `Option.__init__` in `src/click/core.py` to accept `prompt_max_retries: t.Optional[int] = None` (raising `ValueError` if `< 1`), store `self.prompt_max_retries`, and pass `max_retries=self.prompt_max_retries` to both `confirm(...)` and `prompt(...)` inside `Option.prompt_for_value`.
