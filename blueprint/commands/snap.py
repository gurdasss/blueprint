"""`bp apply --snap PAGE`: snap the visuals on the named pages to the grid. Idempotent.

Only the pages named: a Copilot eval ran the old `bp fmt` unasked and it moved the visuals of a
hand-built page, because it swept every page. Snapping a hand-placed visual is still allowed, when
someone names its page.
"""

from __future__ import annotations

import argparse
import sys

from blueprint import grid, guidelines, manifest
from blueprint.model import Page, Report
from blueprint.pbir import writer
from blueprint.pbir.reader import read_report
from blueprint.plan import Plan


class SnapError(Exception):
    pass


def select(report: Report, wanted: list[str]) -> list[Page]:
    """The pages named, by display name or page id, in report order; an unknown name is refused."""
    unknown = [w for w in wanted if not any(w in (p.display_name, p.name) for p in report.pages)]
    if unknown:
        names = ", ".join(repr(p.display_name) for p in report.pages) or "none"
        raise SnapError(f"--snap: no page {', '.join(map(repr, unknown))} (pages: {names}); "
                        "nothing was written")
    return [p for p in report.pages if p.display_name in wanted or p.name in wanted]


def build_plan(args: argparse.Namespace) -> Plan:
    report = read_report(args.report)
    rules = _rules(args, report)
    result = grid.snap_report(report, rules.spacing.grid, rules.max_resize,
                              pages=select(report, args.snap))
    plan = writer.plan_writes(report, force_schema=args.force_schema)
    plan.warnings = report.warnings + result.warnings + plan.warnings
    return plan


def _rules(args: argparse.Namespace, report: Report) -> guidelines.Guidelines:
    return guidelines.load(args.guidelines, report.root,
                           guidelines.overrides_from(getattr(args, "overrides", None)),
                           visuals=getattr(args, "visuals", None) or ())


def run(args: argparse.Namespace) -> int:
    plan = build_plan(args)
    if args.dry_run:
        print(plan.render())
        return 0
    writer.apply(plan)
    if plan.writes and (plan.root / manifest.FILE).exists():
        # Keep an existing manifest describing the report (positions changed).
        report = read_report(args.report)
        follow = manifest.plan_for(report, _rules(args, report))
        writer.apply(follow)
        plan.writes.extend(follow.writes)
    print(plan.render())
    if not plan.empty:
        print(
            f"\nWrote {len(plan.writes)} file(s). If the report is open in Power BI Desktop, "
            "accept 'Apply external changes' (unsaved Desktop edits will be overwritten).",
            file=sys.stderr,
        )
    return 0
