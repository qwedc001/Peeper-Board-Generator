"""Collapse consecutive rows before calculating column breaks."""

from dataclasses import dataclass
from itertools import groupby
from typing import Protocol, TypeVar


class Ranked(Protocol):
    @property
    def rank(self) -> int | None: ...

    @property
    def unrated(self) -> bool: ...


R = TypeVar("R", bound=Ranked)


@dataclass(frozen=True)
class Omitted:
    count: int


def fold_rows(rows: list[R], limit: int = -1) -> list[R | Omitted]:
    """Keep both ends of long runs, or the first four names at a Top N cutoff."""
    result: list[R | Omitted] = []
    for rank, group in groupby(rows, key=lambda r: None if r.unrated else r.rank):
        block = list(group)
        if limit > 0 and rank == limit and len(block) > 4:
            result.extend(block[:4])
            result.append(Omitted(len(block) - 4))
        elif len(block) > 5:
            result.extend(block[:2])
            result.append(Omitted(len(block) - 4))
            result.extend(block[-2:])
        else:
            result.extend(block)
    return result
