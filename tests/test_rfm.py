#!/usr/bin/env python3
"""Тесты логики RFM. Гоняются без данных (чистая логика), ловят регрессию вроде
мёртвых правил сегментации. Запуск: .venv/bin/python tests/test_rfm.py  (или pytest)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import pandas as pd
from analysis import SEGMENT_MAP, assign_segment, ntile


def test_every_segment_is_reachable():
    """Каждый объявленный сегмент должен присваиваться хотя бы на одной (R,F)-ячейке.
    Это ловит мёртвые правила, перекрытые более общими (классический баг порядка)."""
    produced = {assign_segment(r, f) for r in range(1, 6) for f in range(1, 6)}
    declared = {name for name, _ in SEGMENT_MAP}
    dead = declared - produced
    assert not dead, f"Недостижимые сегменты (мёртвые правила): {dead}"


def test_known_cells_map_as_expected():
    assert assign_segment(5, 5) == "Champions"
    assert assign_segment(5, 1) == "New"          # не должен поглощаться Potential
    assert assign_segment(1, 5) == "Can't Lose"   # не должен поглощаться At Risk
    assert assign_segment(1, 3) == "At Risk"
    assert assign_segment(1, 1) == "Hibernating"
    assert assign_segment(3, 1) == "Others"


def test_assign_segment_is_total():
    """Любая (R,F) пара получает ровно один сегмент."""
    for r in range(1, 6):
        for f in range(1, 6):
            assert isinstance(assign_segment(r, f), str)


def test_ntile_groups_are_balanced_and_complete():
    """NTILE-эквивалент: 5 групп, размеры различаются максимум на 1, все 1..5 присутствуют."""
    frame = pd.DataFrame({"CustomerID": range(103), "v": range(103)})
    s = ntile(frame, "v", ascending=True, n=5)
    counts = s.value_counts()
    assert set(counts.index) == {1, 2, 3, 4, 5}
    assert counts.max() - counts.min() <= 1
    assert len(s) == 103


def test_ntile_direction():
    """ascending=False => наибольшее значение попадает в группу 1 (как ORDER BY ... DESC)."""
    frame = pd.DataFrame({"CustomerID": [1, 2, 3, 4, 5], "v": [10, 20, 30, 40, 50]})
    s = ntile(frame, "v", ascending=False, n=5)
    assert s.loc[4] == 1   # v=50, индекс строки 4 -> группа 1
    assert s.loc[0] == 5   # v=10 -> группа 5


def _run():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"  ok  {t.__name__}")
    print(f"\n{len(tests)} тест(ов) пройдено.")


if __name__ == "__main__":
    _run()
