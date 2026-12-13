"""Goal tension: held work is felt by the whole Body (ADR-0035)."""

from bigbang import Cell, big_bang


class Holder(Cell):
    """Holds a fixed amount of unfinished work and feels it, like a backlog that cannot drain."""

    lineage = "test"

    def __init__(self, name, held, **kw):
        super().__init__(name, **kw)
        self.memory["held"] = held

    def step(self, ctx):
        if self.memory["held"]:
            ctx.emit_gradient("tension", 0.2 * self.memory["held"])


def _modes(kernel, ticks):
    seen = []
    for _ in range(ticks):
        kernel.step()
        seen.append(kernel.operating_mode)
    return seen


def test_a_body_with_nothing_held_still_falls_asleep():
    k = big_bang(Holder("calm", 0))
    assert "SLEEP_REM" in _modes(k, 20)
    assert k.hormones["tension"] == 0.0


def test_held_work_keeps_a_rested_body_awake_and_raises_urgency():
    k = big_bang(Holder("busy", 3))
    modes = _modes(k, 30)
    assert "SLEEP_REM" not in modes
    assert k.hormones["tension"] >= 2.5  # about one unit per held item
    assert k.hormones["urgency"] > 0.05


def test_a_tired_body_rests_even_with_work_held():
    k = big_bang(Holder("tired", 3))
    for name in k.budgets:
        k.budgets[name].spent = k.budgets[name].capacity * 0.8  # 20% fuel left: below the wake threshold
        k.budgets[name].regen = 0.0
    assert "SLEEP_REM" in _modes(k, 20)


def test_tension_fades_once_the_work_is_done():
    holder = Holder("finisher", 2)
    k = big_bang(holder)
    _modes(k, 10)
    assert k.hormones["tension"] > 1.0
    holder.memory["held"] = 0
    modes = _modes(k, 40)
    assert k.hormones["tension"] == 0.0
    assert "SLEEP_REM" in modes  # rest returns once nothing is held
