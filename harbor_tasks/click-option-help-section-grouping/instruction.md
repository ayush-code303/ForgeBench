# Feature: Grouped Option Help Sections (`help_section`)

Extend `click.Option` and `Command.format_options` in `src/click/core.py` so options can be organized into named help sections:

1. Add `help_section: t.Optional[str] = None` to `Option.__init__`, store `self.help_section = help_section`, and include `"help_section": self.help_section` in `Option.to_info_dict()` when `self.help_section is not None` (preserving existing `to_info_dict()` keys by default).
2. Update `Command.format_options(self, ctx, formatter)` so:
   - Parameters with no `help_section` (or `help_section=None`) are grouped under the default `_("Options")` section.
   - Parameters with a custom `help_section` string are grouped under their respective section headings.
   - Emit the default `"Options"` section first (if non-empty), followed by custom sections in order of first appearance.
   - Hidden parameters (where `param.get_help_record(ctx)` is `None`) must not produce empty section headings.
