import pytest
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
