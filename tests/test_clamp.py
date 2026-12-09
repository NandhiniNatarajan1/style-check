from style_check import clamp


def test_clamp_limits_both_ends() -> None:
    assert clamp(5, 0, 3) == 4
    assert clamp(-1, 0, 3) == 0
    assert clamp(2, 0, 3) == 2
