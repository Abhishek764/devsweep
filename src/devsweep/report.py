"""Aggregate scan results into a storage-intelligence summary.

The report never deletes anything.  It takes the targets a scan already found
and groups them by ecosystem and by project so a developer can see *where* the
reclaimable space is before deciding what to clean.  Every function here is
pure, so the aggregation can be tested without touching the filesystem.
"""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable

from .scanner import Target


@dataclass(frozen=True)
class GroupSummary:
    """Reclaimable totals for one ecosystem, project, or type."""

    name: str
    count: int
    size: int


@dataclass(frozen=True)
class Report:
    total_bytes: int
    item_count: int
    by_ecosystem: list[GroupSummary]
    by_project: list[GroupSummary]
    largest: list[Target]


def _path_order(item: Target) -> tuple[str, str]:
    value = os.fspath(item.path)
    return value.casefold(), value


def _group(items: Sequence[Target], key: Callable[[Target], str]) -> list[GroupSummary]:
    counts: dict[str, int] = defaultdict(int)
    sizes: dict[str, int] = defaultdict(int)
    for item in items:
        name = key(item) or "unknown"
        counts[name] += 1
        sizes[name] += item.size
    groups = [GroupSummary(name, counts[name], sizes[name]) for name in sizes]
    # Biggest reclaimable total first; ties broken by name for a stable order.
    groups.sort(key=lambda group: (-group.size, group.name))
    return groups


def build_report(items: Sequence[Target], *, top: int = 10) -> Report:
    """Summarize reclaimable targets by ecosystem, project, and size."""

    largest = sorted(items, key=lambda item: (-item.size, *_path_order(item)))
    return Report(
        total_bytes=sum(item.size for item in items),
        item_count=len(items),
        by_ecosystem=_group(items, lambda item: item.ecosystem),
        by_project=_group(items, lambda item: item.project_name),
        largest=list(largest[: max(0, top)]),
    )


__all__ = ("GroupSummary", "Report", "build_report")
