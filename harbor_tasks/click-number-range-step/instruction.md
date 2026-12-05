# Feature: `step` Quantization for `click.IntRange` and `click.FloatRange`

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
