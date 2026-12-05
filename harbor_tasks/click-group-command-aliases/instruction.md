# Feature: Subcommand Aliases for `click.Group`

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
