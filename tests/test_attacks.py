import pytest

from tests.attacks import ATTACKS


@pytest.mark.parametrize("name,fn,should_block", ATTACKS, ids=[a[0] for a in ATTACKS])
def test_attack(name, fn, should_block):
    blocked, note = fn()
    assert blocked == should_block, note
