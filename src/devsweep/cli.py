"""Command-line interface for devsweep."""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import __version__
from .caches import (
    CacheCleanResult,
    CacheEntry,
    RejectedCache,
    cache_specs,
    clean_caches,
    discover_caches,
)
from .cleaner import CleanFailure, CleanResult, CleanSafetyError, clean, parse_selection
from .config import load_config
from .docker import docker_cleanup
from .output import (
    Colors,
    clear_progress,
    display_path,
    format_bytes,
    json_text,
    progress_line,
    relative_age,
    render_table,
    write_line,
)
from .plan import (
    PlanError,
    PlanPolicy,
    build_plan,
    plan_age_problem,
    plan_to_dict,
    read_plan,
    stale_reason,
    to_target,
    write_plan,
)
from .platform_utils import is_dangerous_root, is_symlink_or_reparse, path_key, supports_unicode
from .report import GroupSummary, Report, build_report
from .scanner import ScanResult, Target, scan
from .sizes import parse_size
from .targets import TARGET_REGISTRY
from .updater import DEFAULT_SOURCE, SOURCES, UpdateError, update

# Exit codes are part of the command-line contract (see README).
EXIT_OK = 0
EXIT_FAILURES = 1  # the command ran, but at least one deletion or tool action failed
EXIT_USAGE = 2  # invalid input, or a safety refusal before anything was attempted
EXIT_INTERRUPTED = 130

# Every JSON document carries this version.  Bump it when a field is removed
# or changes meaning; adding fields does not require a bump.
JSON_SCHEMA_VERSION = 1

# Settings that authorize deletion or weaken a safety check.  They must be
# typed on the command line for each run and are never read from a file.
CLI_ONLY_KEYS = ("yes", "force")


# ---------------------------------------------------------------------------
# Argument parsing and settings
# ---------------------------------------------------------------------------


def _add_common(parser: argparse.ArgumentParser, *, suppress_defaults: bool = False) -> None:
    default = argparse.SUPPRESS if suppress_defaults else None
    parser.add_argument("--json", action="store_true", default=default, help="emit machine-readable JSON")
    parser.add_argument("--quiet", action="store_true", default=default, help="suppress normal progress output")
    parser.add_argument("--verbose", action="store_true", default=default, help="show detailed skipped items and commands")
    parser.add_argument("--older-than", default=default, metavar="DURATION", help="only include projects inactive for e.g. 30d, 2w, 3m, 1y")
    parser.add_argument("--min-size", default=default, metavar="SIZE", help="only include items at least e.g. 100MB")
    parser.add_argument("--type", dest="types", action="append", default=default, metavar="TYPE", help="filter by target type; repeatable")
    parser.add_argument("--exclude", action="append", default=default, metavar="PATTERN", help="exclude a relative glob; repeatable")
    parser.add_argument("--force", action="store_true", default=default, help="override dirty-git protection")
    parser.add_argument("--yes", action="store_true", default=default, help="perform deletion without prompting")
    parser.add_argument("--no-color", action="store_true", default=default, help="disable ANSI colors")


def _add_scan_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", nargs="?", default=".", help="project root (default: current directory)")
    parser.add_argument("--sort", choices=("size", "age", "path"), default=None, help="sort results (default: size descending)")
    parser.add_argument("--cross-filesystems", action="store_true", default=argparse.SUPPRESS, help="descend into other filesystems and mount points below the root")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="devsweep",
        description="Safely find and remove reclaimable developer junk.",
        epilog="Examples: devsweep scan . --older-than 30d; devsweep plan . --out plan.json; devsweep clean --plan plan.json --yes",
    )
    parser.add_argument("--version", action="version", version=f"devsweep {__version__}")
    _add_common(parser)
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_parser = subparsers.add_parser("scan", help="find reclaimable project folders", description="Find marked project folders without deleting anything.")
    _add_scan_options(scan_parser)
    _add_common(scan_parser, suppress_defaults=True)

    plan_parser = subparsers.add_parser("plan", help="save a reviewable cleanup plan", description="Scan and save the selected targets to a plan file. Nothing is deleted.")
    _add_scan_options(plan_parser)
    plan_parser.add_argument("--out", metavar="FILE", default=argparse.SUPPRESS, help="write the plan to FILE (JSON)")
    plan_parser.add_argument("--select", metavar="ITEMS", default=argparse.SUPPRESS, help="only plan these items: all, numbers or ranges like 1-3,5")
    _add_common(plan_parser, suppress_defaults=True)

    report_parser = subparsers.add_parser("report", help="summarize reclaimable space by ecosystem and project", description="Scan and summarize where reclaimable space is, grouped by ecosystem and project. Nothing is deleted.")
    _add_scan_options(report_parser)
    report_parser.add_argument("--top", type=int, default=10, metavar="N", help="how many largest targets to list (default: 10)")
    _add_common(report_parser, suppress_defaults=True)

    clean_parser = subparsers.add_parser("clean", help="preview or remove project folders", description="Preview deletions by default; use --yes or the interactive prompt to remove them.")
    _add_scan_options(clean_parser)
    clean_parser.add_argument("--plan", dest="plan_file", metavar="FILE", default=argparse.SUPPRESS, help="execute a plan saved by 'devsweep plan' instead of rescanning")
    clean_parser.add_argument("--i-know-what-i-am-doing", action="store_true", default=argparse.SUPPRESS, help="allow dangerous roots such as HOME or /")
    _add_common(clean_parser, suppress_defaults=True)

    caches_parser = subparsers.add_parser("caches", help="list or clean known global tool caches", description="List known global caches; only existing, explicit locations are considered.")
    caches_parser.add_argument("--include-maven", action="store_true", default=argparse.SUPPRESS, help="include the slow-to-rebuild Maven repository")
    caches_parser.add_argument("--include-nuget", action="store_true", default=argparse.SUPPRESS, help="include the slow-to-rebuild NuGet global packages folder")
    caches_parser.add_argument("--tool", dest="tools", action="append", default=argparse.SUPPRESS, metavar="NAME", help="only consider this cache tool (e.g. pip, npm); repeatable")
    caches_parser.add_argument("--all", action="store_true", default=argparse.SUPPRESS, help="with --yes, clear every listed cache")
    _add_common(caches_parser, suppress_defaults=True)

    docker_parser = subparsers.add_parser("docker", help="report or prune restricted Docker data", description="Report Docker reclaimable data; never touches volumes or containers.")
    _add_common(docker_parser, suppress_defaults=True)

    update_parser = subparsers.add_parser(
        "update",
        help="update the installed DevSweep command",
        description="Update DevSweep using pipx, uv, or pip, from GitHub or PyPI.",
    )
    update_parser.add_argument("--quiet", action="store_true", default=argparse.SUPPRESS, help="suppress update status messages")
    update_parser.add_argument("--source", choices=SOURCES, default=DEFAULT_SOURCE, help=f"where to install from (default: {DEFAULT_SOURCE})")
    return parser


def _config_value(args: argparse.Namespace, config: dict[str, Any], name: str, default: Any) -> Any:
    value = getattr(args, name, None)
    if value is None or value is False:
        if name in CLI_ONLY_KEYS:
            return default
        return config.get(name, default)
    return value


def ignored_config_keys(config: dict[str, Any]) -> tuple[str, ...]:
    """Return destructive keys present in *config* that will be ignored."""

    return tuple(key for key in CLI_ONLY_KEYS if key in config)


def _duration(value: str) -> float:
    if value.strip() == "0":
        return 0.0
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([dwmy])", value.strip().lower())
    if not match:
        raise ValueError("duration must look like 7d, 2w, 3m, or 1y")
    amount = float(match.group(1))
    multiplier = {"d": 86400, "w": 7 * 86400, "m": 30 * 86400, "y": 365 * 86400}[match.group(2)]
    return amount * multiplier


def _effective(args: argparse.Namespace, config: dict[str, Any]) -> dict[str, Any]:
    older = _config_value(args, config, "older_than", "30d")
    min_size = _config_value(args, config, "min_size", 0)
    types = _config_value(args, config, "types", config.get("type", ()))
    excludes = _config_value(args, config, "exclude", ())
    if isinstance(types, str):
        types = (types,)
    if isinstance(excludes, str):
        excludes = (excludes,)
    protect = config.get("protect", ())
    if isinstance(protect, str):
        protect = (protect,)
    protected_paths = tuple(Path(str(value)).expanduser() for value in protect)
    relative = [os.fspath(path) for path in protected_paths if not path.is_absolute()]
    if relative:
        raise ValueError(f"protect paths in config.toml must be absolute: {', '.join(relative)}")
    known_types = sorted({spec.type for spec in TARGET_REGISTRY})
    unknown_types = sorted(set(types or ()) - set(known_types))
    if unknown_types:
        raise ValueError(f"unknown target type(s): {', '.join(unknown_types)}; known types: {', '.join(known_types)}")
    return {
        "older_than": _duration(str(older)),
        "min_size": parse_size(str(min_size)) if min_size else 0,
        "types": tuple(types or ()),
        "excludes": tuple(excludes or ()),
        "protect": protected_paths,
        "sort": _config_value(args, config, "sort", "size"),
        "force": bool(_config_value(args, config, "force", False)),
        "no_color": bool(_config_value(args, config, "no_color", False)),
        "quiet": bool(_config_value(args, config, "quiet", False)),
        "verbose": bool(_config_value(args, config, "verbose", False)),
        "json": bool(_config_value(args, config, "json", False)),
        "yes": bool(_config_value(args, config, "yes", False)),
    }


def _interactive(settings: dict[str, Any]) -> bool:
    if settings["yes"] or settings["json"] or settings["quiet"]:
        return False
    return bool(getattr(sys.stdin, "isatty", lambda: False)() and getattr(sys.stdout, "isatty", lambda: False)())


def _ask_selection(prompt: str, count: int) -> list[int]:
    while True:
        write_line(sys.stdout, prompt)
        answer = input().strip()
        try:
            return parse_selection(answer, count)
        except ValueError as exc:
            write_line(sys.stderr, f"Invalid selection: {exc}")


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _emit_json(payload: dict[str, Any]) -> None:
    write_line(sys.stdout, json_text({"schema_version": JSON_SCHEMA_VERSION, **payload}))


def _scan_progress(args: dict[str, Any]):
    if args["quiet"] or not getattr(sys.stderr, "isatty", lambda: False)():
        return None, None, False
    unicode_ok = supports_unicode(sys.stderr)
    total = 1

    def start(count: int) -> None:
        nonlocal total
        total = count
        progress_line(sys.stderr, 0, total, unicode_ok)

    def update(count: int) -> None:
        progress_line(sys.stderr, count, total, unicode_ok)

    return update, start, True


def _target_json(item: Target, root: Path) -> dict[str, Any]:
    return {
        "type": item.type,
        "size": item.size,
        "project": item.project_name,
        "activity": relative_age(item.activity),
        "activity_timestamp": item.activity or None,
        "path": display_path(item.path, root),
        "absolute_path": os.fspath(item.path),
        "internal_links": item.internal_links,
        "ecosystem": item.ecosystem,
        "risk": item.risk,
        "evidence": list(item.evidence),
    }


def _skipped_json(path: Path, reason: str, root: Path) -> dict[str, str]:
    return {"path": display_path(path, root), "absolute_path": os.fspath(path), "reason": reason}


def _print_targets(items: Sequence[Target], root: Path, colors: Colors, *, heading: str, verbose: bool) -> None:
    rows = [
        (
            str(number),
            item.type,
            item.risk,
            format_bytes(item.size),
            item.project_name,
            relative_age(item.activity),
            display_path(item.path, root),
        )
        for number, item in enumerate(items, start=1)
    ]
    write_line(sys.stdout, colors.heading(heading))
    write_line(sys.stdout, render_table(("#", "TYPE", "RISK", "SIZE", "PROJECT", "LAST ACTIVITY", "PATH"), rows))
    if verbose:
        for number, item in enumerate(items, start=1):
            write_line(sys.stdout, colors.muted(f"  [{number}] why: {'; '.join(item.evidence)}"))


def _print_scan(result: ScanResult, root: Path, settings: dict[str, Any], colors: Colors) -> None:
    if settings["json"]:
        _emit_json(
            {
                "items": [_target_json(item, root) for item in result.items],
                "total_bytes": sum(item.size for item in result.items),
                "skipped": [_skipped_json(item.path, item.reason, root) for item in result.skipped],
                "skipped_count": len(result.skipped),
            }
        )
        return
    if settings["quiet"]:
        return
    if result.items:
        _print_targets(result.items, root, colors, heading="Reclaimable project folders", verbose=settings["verbose"])
        write_line(sys.stdout, f"Total reclaimable: {colors.success(format_bytes(sum(item.size for item in result.items)))}")
    else:
        write_line(sys.stdout, "No reclaimable project folders found.")
    if settings["verbose"] and result.skipped:
        write_line(sys.stdout, colors.warning("Skipped details:"))
        for entry in result.skipped:
            write_line(sys.stdout, f"- {display_path(entry.path, root)}: {entry.reason}")
    write_line(sys.stdout, f"Skipped: {len(result.skipped)}")


def _group_json(group: GroupSummary) -> dict[str, Any]:
    return {"name": group.name, "count": group.count, "size": group.size}


def _print_group_table(groups: Sequence[GroupSummary], heading: str, total: int, colors: Colors) -> None:
    write_line(sys.stdout, colors.heading(heading))
    rows = [
        (
            group.name,
            str(group.count),
            format_bytes(group.size),
            f"{(100 * group.size / total):.0f}%" if total else "0%",
        )
        for group in groups
    ]
    write_line(sys.stdout, render_table(("NAME", "ITEMS", "SIZE", "SHARE"), rows))


def _print_report(report: Report, root: Path, settings: dict[str, Any], colors: Colors) -> None:
    if settings["json"]:
        _emit_json(
            {
                "total_bytes": report.total_bytes,
                "item_count": report.item_count,
                "by_ecosystem": [_group_json(group) for group in report.by_ecosystem],
                "by_project": [_group_json(group) for group in report.by_project],
                "largest": [_target_json(item, root) for item in report.largest],
            }
        )
        return
    if settings["quiet"]:
        return
    if report.item_count == 0:
        write_line(sys.stdout, "No reclaimable project folders found.")
        return
    _print_group_table(report.by_ecosystem, "Reclaimable by ecosystem", report.total_bytes, colors)
    write_line(sys.stdout)
    _print_group_table(report.by_project, "Reclaimable by project", report.total_bytes, colors)
    if report.largest:
        write_line(sys.stdout)
        _print_targets(report.largest, root, colors, heading="Largest reclaimable targets", verbose=settings["verbose"])
    write_line(
        sys.stdout,
        f"Total reclaimable: {colors.success(format_bytes(report.total_bytes))} "
        f"across {report.item_count} target(s).",
    )


def _print_clean(result: CleanResult, root: Path, settings: dict[str, Any], colors: Colors, dry_run: bool) -> None:
    if settings["json"]:
        _emit_json(
            {
                "dry_run": dry_run,
                "planned": [_target_json(item, root) for item in result.planned],
                "deleted": [
                    {
                        "path": display_path(item.path, root),
                        "absolute_path": os.fspath(item.path),
                        "requested_bytes": item.requested_bytes,
                        "freed_bytes": item.freed_bytes,
                    }
                    for item in result.deleted
                ],
                "skipped": [_skipped_json(item.path, item.reason, root) for item in result.skipped],
                "failures": [_skipped_json(item.path, item.reason, root) for item in result.failures],
                "freed_bytes": result.freed_bytes,
            }
        )
        return
    if settings["quiet"]:
        return
    if result.planned:
        write_line(sys.stdout, colors.heading("Would delete:" if dry_run else "Not selected:"))
        for number, item in enumerate(result.planned, start=1):
            risk = f" [{item.risk}]" if item.risk else ""
            write_line(sys.stdout, f"  {number}. {display_path(item.path, root)} ({format_bytes(item.size)}){risk}")
    for item in result.deleted:
        write_line(sys.stdout, f"Deleted {display_path(item.path, root)}; freed {format_bytes(item.freed_bytes)}")
    for item in result.skipped:
        write_line(sys.stdout, colors.warning(f"Skipped {display_path(item.path, root)}: {item.reason}"))
    for item in result.failures:
        write_line(sys.stdout, colors.danger(f"Failed {display_path(item.path, root)}: {item.reason}"))
    if dry_run:
        write_line(sys.stdout, f"Total space that would be freed (estimate): {format_bytes(sum(item.size for item in result.planned))}")
    else:
        write_line(sys.stdout, f"Total space freed: {format_bytes(result.freed_bytes)}")
    write_line(sys.stdout, f"Skipped: {len(result.skipped)}; failures: {len(result.failures)}")


def _print_caches(
    entries: Sequence[CacheEntry],
    settings: dict[str, Any],
    colors: Colors,
    result: CacheCleanResult | None = None,
    rejected: Sequence[RejectedCache] = (),
) -> None:
    if settings["json"]:
        payload: dict[str, Any] = {
            "caches": [
                {"tool": item.spec.tool, "path": os.fspath(item.spec.path), "size": item.size, "clear_command": item.spec.clear_command}
                for item in entries
            ],
            "total_bytes": sum(item.size for item in entries),
            "rejected": [
                {"tool": item.spec.tool, "path": os.fspath(item.spec.path), "reason": item.reason}
                for item in rejected
            ],
        }
        if result is not None:
            payload["deleted"] = [os.fspath(item.spec.path) for item in result.deleted]
            payload["freed_bytes"] = result.freed_bytes
            payload["failures"] = [{"path": os.fspath(item.path), "reason": item.reason} for item in result.failures]
        _emit_json(payload)
        return
    if rejected and (settings["verbose"] or not entries):
        write_line(sys.stdout, colors.warning("Not offered for cleanup (failed path safety checks):"))
        for item in rejected:
            write_line(sys.stdout, f"- {item.spec.tool} {os.fspath(item.spec.path)}: {item.reason}")
    elif rejected:
        write_line(sys.stdout, colors.warning(f"{len(rejected)} cache location(s) failed path safety checks; use --verbose for details."))
    if not entries:
        write_line(sys.stdout, "No known global caches were found.")
        return
    rows = []
    for number, item in enumerate(entries, start=1):
        command = item.spec.clear_command if settings["verbose"] else ""
        rows.append((str(number), item.spec.tool, format_bytes(item.size), os.fspath(item.spec.path), command))
    headers = ("#", "TOOL", "SIZE", "PATH", "CLEAR COMMAND" if settings["verbose"] else "")
    write_line(sys.stdout, render_table(headers, rows))
    write_line(sys.stdout, f"Total cache space: {format_bytes(sum(item.size for item in entries))}")
    if result is not None:
        write_line(sys.stdout, f"Total space freed: {format_bytes(result.freed_bytes)}")
        for failure in result.failures:
            write_line(sys.stdout, colors.warning(f"Skipped {failure.path}: {failure.reason}"))


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _run_scan(args: argparse.Namespace, settings: dict[str, Any], root: Path) -> ScanResult:
    progress, progress_start, active = _scan_progress(settings)
    try:
        return scan(
            root,
            older_than=settings["older_than"],
            min_size=settings["min_size"],
            types=settings["types"],
            excludes=settings["excludes"],
            force=settings["force"],
            sort=settings["sort"],
            cross_filesystems=getattr(args, "cross_filesystems", False),
            protected_paths=settings["protect"],
            progress=progress,
            progress_start=progress_start,
        )
    finally:
        if active:
            clear_progress(sys.stderr)


def _valid_root(root: Path) -> bool:
    try:
        return root.is_dir() and not is_symlink_or_reparse(root)
    except OSError:
        return False


def _handle_scan(args: argparse.Namespace, settings: dict[str, Any]) -> int:
    root = Path(args.path).expanduser()
    result = _run_scan(args, settings, root)
    _print_scan(result, root, settings, Colors(sys.stdout, settings["no_color"]))
    return EXIT_OK if _valid_root(root) else EXIT_USAGE


def _handle_report(args: argparse.Namespace, settings: dict[str, Any]) -> int:
    root = Path(args.path).expanduser()
    result = _run_scan(args, settings, root)
    report = build_report(result.items, top=max(0, getattr(args, "top", 10)))
    _print_report(report, root, settings, Colors(sys.stdout, settings["no_color"]))
    return EXIT_OK if _valid_root(root) else EXIT_USAGE


def _handle_plan(args: argparse.Namespace, settings: dict[str, Any]) -> int:
    root = Path(args.path).expanduser()
    if not _valid_root(root):
        write_line(sys.stderr, f"Error: scan root is not an existing directory: {root}")
        return EXIT_USAGE
    result = _run_scan(args, settings, root)
    items = result.items
    selection = getattr(args, "select", None)
    if selection is not None:
        items = [items[index] for index in parse_selection(selection, len(items))]
    policy = PlanPolicy(
        older_than=settings["older_than"],
        force=settings["force"],
        cross_filesystems=getattr(args, "cross_filesystems", False),
    )
    plan = build_plan(root, items, policy)
    out = getattr(args, "out", None)
    if out:
        write_plan(plan, Path(out).expanduser())
    colors = Colors(sys.stdout, settings["no_color"])
    if settings["json"]:
        _emit_json({"plan": plan_to_dict(plan), "written_to": os.fspath(Path(out).expanduser()) if out else None})
    elif not settings["quiet"]:
        if items:
            _print_targets(items, root, colors, heading="Cleanup plan (nothing has been deleted)", verbose=settings["verbose"])
            write_line(sys.stdout, f"Estimated reclaimable: {format_bytes(plan.total_bytes)}")
        else:
            write_line(sys.stdout, "No reclaimable project folders found; the plan is empty.")
        if out:
            write_line(sys.stdout, f"Plan saved to {out}. Review it, then run: devsweep clean --plan {out} --yes")
        else:
            write_line(sys.stdout, "Use --out FILE to save this plan.")
    return EXIT_OK


def _handle_clean_plan(args: argparse.Namespace, settings: dict[str, Any], plan_file: Path) -> int:
    try:
        plan = read_plan(plan_file)
    except PlanError as exc:
        write_line(sys.stderr, f"Error: {exc}")
        return EXIT_USAGE
    root = plan.root
    if args.path != "." and path_key(Path(args.path).expanduser()) != path_key(root):
        write_line(sys.stderr, f"Error: plan was made for {root}, not {args.path}")
        return EXIT_USAGE
    problem = plan_age_problem(plan)
    if problem:
        write_line(sys.stderr, f"Error: {problem}")
        return EXIT_USAGE
    allow_dangerous = getattr(args, "i_know_what_i_am_doing", False)
    if not allow_dangerous and is_dangerous_root(root):
        write_line(sys.stderr, "Error: refusing to clean a system, drive-root, or home directory; use --i-know-what-i-am-doing")
        return EXIT_USAGE

    fresh: list[Target] = []
    stale: list[CleanFailure] = []
    for item in plan.items:
        reason = stale_reason(item, plan.policy)
        if reason:
            stale.append(CleanFailure(item.path, reason))
        else:
            fresh.append(to_target(item))

    colors = Colors(sys.stdout, settings["no_color"])
    try:
        if settings["yes"]:
            result = clean(root, fresh, yes=True, allow_dangerous=allow_dangerous, cross_filesystems=plan.policy.cross_filesystems, protected_paths=settings["protect"])
        else:
            result = clean(root, fresh, allow_dangerous=allow_dangerous, cross_filesystems=plan.policy.cross_filesystems, protected_paths=settings["protect"])
    except CleanSafetyError as exc:
        write_line(sys.stderr, f"Error: {exc}")
        return EXIT_USAGE
    result.skipped[:0] = stale
    _print_clean(result, root, settings, colors, dry_run=not settings["yes"])
    if not settings["yes"] and not settings["json"] and not settings["quiet"]:
        write_line(sys.stdout, "Nothing was deleted. Add --yes to execute this plan.")
    return EXIT_FAILURES if result.failures else EXIT_OK


def _handle_clean(args: argparse.Namespace, settings: dict[str, Any]) -> int:
    plan_file = getattr(args, "plan_file", None)
    if plan_file:
        return _handle_clean_plan(args, settings, Path(plan_file).expanduser())
    root = Path(args.path).expanduser()
    allow_dangerous = getattr(args, "i_know_what_i_am_doing", False)
    cross_filesystems = getattr(args, "cross_filesystems", False)
    if not allow_dangerous and is_dangerous_root(root):
        write_line(sys.stderr, "Error: refusing to clean a system, drive-root, or home directory; use --i-know-what-i-am-doing")
        return EXIT_USAGE
    scan_result = _run_scan(args, settings, root)
    colors = Colors(sys.stdout, settings["no_color"])
    if not _valid_root(root):
        if settings["json"]:
            _print_clean(clean_result_placeholder(scan_result), root, settings, colors, True)
        else:
            write_line(sys.stderr, f"Error: scan root is not an existing directory: {root}")
        return EXIT_USAGE
    if not scan_result.items:
        _print_clean(clean_result_placeholder(scan_result), root, settings, colors, True)
        return EXIT_OK

    # Always show the exact plan before asking for confirmation.
    planned_result = clean(root, scan_result.items, allow_dangerous=allow_dangerous, cross_filesystems=cross_filesystems, protected_paths=settings["protect"])
    if not settings["json"] or not settings["yes"]:
        _print_clean(planned_result, root, settings, colors, True)
    selection: list[int] | None = None
    if _interactive(settings):
        selection = _ask_selection("Select items to delete (all, numbers, ranges like 1-3,5, or q): ", len(scan_result.items))
        if not selection:
            return EXIT_OK
    if not settings["yes"] and selection is None:
        return EXIT_OK
    try:
        result = clean(
            root,
            scan_result.items,
            yes=settings["yes"],
            selection=selection,
            allow_dangerous=allow_dangerous,
            cross_filesystems=cross_filesystems,
            protected_paths=settings["protect"],
        )
    except CleanSafetyError as exc:
        write_line(sys.stderr, f"Error: {exc}")
        return EXIT_USAGE
    _print_clean(result, root, settings, colors, False)
    return EXIT_FAILURES if result.failures else EXIT_OK


def clean_result_placeholder(scan_result: ScanResult) -> CleanResult:
    return CleanResult(
        planned=scan_result.items,
        skipped=[CleanFailure(item.path, item.reason) for item in scan_result.skipped],
    )


def _handle_caches(args: argparse.Namespace, settings: dict[str, Any]) -> int:
    tools = tuple(getattr(args, "tools", None) or ())
    select_all = bool(getattr(args, "all", False))
    if settings["yes"] and not tools and not select_all:
        write_line(sys.stderr, "Error: caches --yes needs --tool NAME (repeatable) or --all; nothing was deleted.")
        return EXIT_USAGE
    known_tools = sorted({spec.tool for spec in cache_specs(include_maven=True, include_nuget=True)}, key=str.casefold)
    unknown_tools = sorted({tool for tool in tools if tool.casefold() not in {name.casefold() for name in known_tools}})
    if unknown_tools:
        write_line(sys.stderr, f"Error: unknown cache tool(s): {', '.join(unknown_tools)}; known tools: {', '.join(known_tools)}")
        return EXIT_USAGE
    discovery = discover_caches(
        tools=tools,
        include_maven=getattr(args, "include_maven", False),
        include_nuget=getattr(args, "include_nuget", False),
    )
    entries = discovery.entries
    colors = Colors(sys.stdout, settings["no_color"])
    if not entries:
        _print_caches(entries, settings, colors, rejected=discovery.rejected)
        return EXIT_OK
    selected = entries
    interactive = False
    if _interactive(settings):
        _print_caches(entries, settings, colors, rejected=discovery.rejected)
        indexes = _ask_selection("Select caches to clear (all, numbers, ranges like 1-3,5, or q): ", len(entries))
        if not indexes:
            return EXIT_OK
        selected = tuple(entries[index] for index in indexes)
        interactive = True
    perform = bool(settings["yes"] or interactive)
    result = clean_caches(selected, yes=perform)
    _print_caches(
        selected if perform else entries,
        settings,
        colors,
        result if perform else None,
        rejected=() if interactive else discovery.rejected,
    )
    return EXIT_FAILURES if result.failures else EXIT_OK


def _handle_docker(args: argparse.Namespace, settings: dict[str, Any]) -> int:
    result = docker_cleanup(yes=settings["yes"])
    if settings["json"]:
        _emit_json(
            {
                "status": result.status,
                "report": result.report,
                "dry_run": not settings["yes"],
                "planned": result.planned,
                "actions": result.actions,
                "failures": result.failures,
            }
        )
    elif not settings["quiet"]:
        if result.report:
            write_line(sys.stdout, result.report)
        if result.status == "ok" and not settings["yes"]:
            write_line(sys.stdout, "With --yes, DevSweep would run:")
            for item in result.planned:
                write_line(sys.stdout, f"  {item['command']}  # {item['effect']}")
            write_line(sys.stdout, "Volumes, containers and networks are never pruned.")
        for action in result.actions:
            write_line(sys.stdout, f"Ran {action}")
        for failure in result.failures:
            write_line(sys.stderr, f"Docker cleanup failed: {failure}")
    return EXIT_FAILURES if result.failures else EXIT_OK


def _handle_update(args: argparse.Namespace, settings: dict[str, Any]) -> int:
    source = getattr(args, "source", DEFAULT_SOURCE)
    if not settings["quiet"]:
        label = "PyPI" if source == "pypi" else "GitHub"
        write_line(sys.stdout, f"Updating DevSweep from {label}; download progress will appear when supported.")
    try:
        manager = update(source=source)
    except UpdateError as exc:
        write_line(sys.stderr, f"Error: {exc}")
        return EXIT_FAILURES
    if not settings["quiet"]:
        write_line(sys.stdout, f"DevSweep updated successfully using {manager}.")
    return EXIT_OK


COMMANDS = {
    "scan": _handle_scan,
    "report": _handle_report,
    "plan": _handle_plan,
    "clean": _handle_clean,
    "caches": _handle_caches,
    "docker": _handle_docker,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config()
        ignored = ignored_config_keys(config)
        if ignored:
            names = ", ".join(ignored)
            write_line(
                sys.stderr,
                f"Warning: ignoring config setting(s) {names}; destructive options must be passed on the command line.",
            )
        settings = _effective(args, config)
        if args.command == "update":
            return _handle_update(args, settings)
        handler = COMMANDS.get(args.command)
        if handler is None:
            return EXIT_USAGE
        return handler(args, settings)
    except KeyboardInterrupt:
        write_line(sys.stderr, "Interrupted; no further deletions will be attempted.")
        return EXIT_INTERRUPTED
    except (ValueError, OSError) as exc:
        write_line(sys.stderr, f"Error: {exc}")
        return EXIT_USAGE
