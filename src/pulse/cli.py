"""CLI entry point for the Groww Weekly Review Pulse."""

from __future__ import annotations

import argparse
import logging
import sys

from pulse import __version__
from pulse.analysis.pipeline import AnalysisError, analyze, cluster_only, reviews_from_bundle
from pulse.config import load_config, load_hosted_mcp_config, project_root
from pulse.delivery.docs import DocsDeliveryError, append_report, check_health
from pulse.delivery.mail import MailDeliveryError, deliver_report_mail
from pulse.ingestion.google_play import IngestionError, fetch_reviews
from pulse.iso_week import current_iso_week, iter_iso_weeks
from pulse.ledger.runs import format_status, load_entry
from pulse.orchestrator import OrchestrationError, RunMode, backfill_pulse, dry_run_pulse, run_pulse
from pulse.paths import analysis_path, clusters_path, ensure_data_dirs, report_markdown_path, report_path
from pulse.rendering.pipeline import render_from_disk

logger = logging.getLogger(__name__)


def _load_dotenv() -> None:
    """Load .env from project root into os.environ (does not override existing vars)."""
    import os

    env_path = project_root() / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulse",
        description="Groww Weekly Review Pulse — Google Play reviews to Docs + Gmail",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run full pulse pipeline for an ISO week")
    run_parser.add_argument("--product", default="groww", choices=["groww"])
    run_parser.add_argument("--iso-week", required=True, help="ISO week label, e.g. 2026-W24")
    run_parser.add_argument(
        "--mode",
        choices=["live", "dry-run", "draft-email-only"],
        default="live",
    )
    run_parser.add_argument("--force", action="store_true", help="Bypass ledger short-circuit")
    run_parser.add_argument(
        "--force-recompute",
        action="store_true",
        help="Ignore cached embeddings",
    )
    run_parser.add_argument(
        "--skip-fetch",
        action="store_true",
        help="Use existing normalized review cache",
    )
    run_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable info logging",
    )

    fetch_parser = subparsers.add_parser(
        "fetch",
        help="Fetch Google Play reviews and refresh the shared review cache",
    )
    fetch_parser.add_argument("--product", default="groww", choices=["groww"])
    fetch_parser.add_argument(
        "--iso-week",
        help="ISO week that ends the rolling window (default: current week)",
    )
    fetch_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable info logging",
    )

    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Cluster and summarize normalized reviews (Phase 2)",
    )
    analyze_parser.add_argument("--product", default="groww", choices=["groww"])
    analyze_parser.add_argument(
        "--iso-week",
        help="ISO week label for processed output paths (default: current week)",
    )
    analyze_parser.add_argument(
        "--cluster-only",
        action="store_true",
        help="Run Phase 2a only (embed + cluster, no Groq LLM)",
    )
    analyze_parser.add_argument(
        "--force-recompute",
        action="store_true",
        help="Ignore cached embeddings",
    )
    analyze_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable info logging",
    )

    report_parser = subparsers.add_parser(
        "report",
        help="Render report.json + report.md from existing analysis",
    )
    report_parser.add_argument(
        "--iso-week",
        help="ISO week (default: current week)",
    )
    report_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable info logging",
    )

    dry_run_parser = subparsers.add_parser(
        "dry-run",
        help="Analyze + render report (no MCP / Google API calls)",
    )
    dry_run_parser.add_argument("--product", default="groww", choices=["groww"])
    dry_run_parser.add_argument(
        "--iso-week",
        help="ISO week (default: current week)",
    )
    dry_run_parser.add_argument(
        "--render-only",
        action="store_true",
        help="Skip analysis; render from existing analysis.json",
    )
    dry_run_parser.add_argument(
        "--force-recompute",
        action="store_true",
        help="Ignore cached embeddings during analysis",
    )
    dry_run_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable info logging",
    )

    backfill_parser = subparsers.add_parser(
        "backfill", help="Run pulse for a range of ISO weeks"
    )
    backfill_parser.add_argument("--product", default="groww", choices=["groww"])
    backfill_parser.add_argument("--from", dest="from_week", required=True, metavar="ISO_WEEK")
    backfill_parser.add_argument("--to", dest="to_week", required=True, metavar="ISO_WEEK")
    backfill_parser.add_argument(
        "--mode",
        choices=["live", "dry-run", "draft-email-only"],
        default="dry-run",
        help="Run mode (default: dry-run — no MCP delivery)",
    )
    backfill_parser.add_argument("--force", action="store_true")
    backfill_parser.add_argument(
        "--fetch",
        action="store_true",
        help="Re-fetch Play reviews for each week (default: use cached normalized reviews)",
    )
    backfill_parser.add_argument(
        "--force-recompute",
        action="store_true",
        help="Ignore cached embeddings",
    )

    status_parser = subparsers.add_parser("status", help="Show ledger status for ISO week(s)")
    status_parser.add_argument("--iso-week", help="Single ISO week")
    status_parser.add_argument("--from", dest="from_week", metavar="ISO_WEEK")
    status_parser.add_argument("--to", dest="to_week", metavar="ISO_WEEK")

    deliver_doc_parser = subparsers.add_parser(
        "deliver-doc",
        help="Append report doc_content to Google Docs via Railway MCP (Phase 5)",
    )
    deliver_doc_parser.add_argument(
        "--iso-week",
        help="ISO week (default: current week)",
    )
    deliver_doc_parser.add_argument(
        "--force",
        action="store_true",
        help="Append even if idempotency key was already delivered",
    )
    deliver_doc_parser.add_argument(
        "--skip-health",
        action="store_true",
        help="Skip MCP health preflight",
    )
    deliver_doc_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable info logging",
    )

    mcp_health_parser = subparsers.add_parser(
        "mcp-health",
        help="Check hosted Railway MCP /health (Phase 5)",
    )

    deliver_mail_parser = subparsers.add_parser(
        "deliver-mail",
        help="Create Gmail draft teaser via Railway MCP (Phase 6)",
    )
    deliver_mail_parser.add_argument(
        "--iso-week",
        help="ISO week (default: current week)",
    )
    deliver_mail_parser.add_argument(
        "--section-link",
        help="Doc section URL (default: from Phase 5 docs idempotency store)",
    )
    deliver_mail_parser.add_argument(
        "--force",
        action="store_true",
        help="Create draft even if idempotency key was already delivered",
    )
    deliver_mail_parser.add_argument(
        "--skip-health",
        action="store_true",
        help="Skip MCP health preflight",
    )
    deliver_mail_parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable info logging",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if getattr(args, "verbose", False):
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    config = load_config()
    ensure_data_dirs()

    if args.command == "run":
        if args.product != "groww":
            print("Only product=groww is supported.", file=sys.stderr)
            return 1
        try:
            result = run_pulse(
                args.iso_week,
                config,
                product=args.product,
                mode=args.mode,
                force=args.force,
                force_recompute=args.force_recompute,
                skip_fetch=args.skip_fetch,
            )
        except OrchestrationError as exc:
            print(f"Run failed: {exc}", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f"Invalid input: {exc}", file=sys.stderr)
            return 1

        if result.short_circuited:
            print(f"Skipped — prior run already {result.ledger.status.value if result.ledger else 'completed'}")
            if result.ledger:
                print(format_status(result.ledger, args.iso_week))
            return 0

        report = result.report
        if report is None:
            print("Run completed without a report.", file=sys.stderr)
            return 1

        print(f"Report: {report.section_heading}")
        print(f"Saved to {report_path(args.iso_week)}")
        print(f"Saved to {report_markdown_path(args.iso_week)}")
        if result.ledger:
            print(format_status(result.ledger, args.iso_week))
        return 0

    if args.command == "fetch":
        if args.product != "groww":
            print("Only product=groww is supported.", file=sys.stderr)
            return 1
        try:
            reviews = fetch_reviews(config, reference_iso_week=args.iso_week)
        except IngestionError as exc:
            print(f"Fetch failed: {exc}", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f"Invalid input: {exc}", file=sys.stderr)
            return 1

        window = config.review_window_weeks
        print(f"Fetched {len(reviews)} normalized reviews ({window}-week window)")
        print("Saved to data/raw/actual_reviews.json")
        print("Saved to data/raw/normalized_reviews.json")
        return 0

    if args.command == "analyze":
        if args.product != "groww":
            print("Only product=groww is supported.", file=sys.stderr)
            return 1
        iso_week = args.iso_week or current_iso_week()
        try:
            review_list = reviews_from_bundle(config)
            if args.cluster_only:
                result = cluster_only(
                    review_list,
                    iso_week,
                    config,
                    force_recompute=args.force_recompute,
                )
                print(
                    f"Clustered {result.review_count} reviews into "
                    f"{len(result.clusters.clusters)} themes (2a only)"
                )
                print(f"Saved to {clusters_path(iso_week)}")
            else:
                result = analyze(
                    iso_week,
                    config,
                    review_list,
                    force_recompute=args.force_recompute,
                )
                print(
                    f"Analyzed {result.review_count} reviews -> "
                    f"{len(result.themes)} themes "
                    f"({result.groq_requests} Groq requests, {result.tokens_used} tokens)"
                )
                print(f"Saved to {clusters_path(iso_week)}")
                print(f"Saved to {analysis_path(iso_week)}")
                if result.themes:
                    print(f"Saved to {report_path(iso_week)}")
                    print(f"Saved to {report_markdown_path(iso_week)}")
                for theme in result.themes:
                    print(f"\n## {theme.title}")
                    print(theme.summary)
                    for quote in theme.quotes:
                        print(f'  - "{quote.text}"')
        except AnalysisError as exc:
            print(f"Analysis failed: {exc}", file=sys.stderr)
            return 1
        except FileNotFoundError as exc:
            print(f"{exc}", file=sys.stderr)
            print("Run `pulse fetch` first to populate normalized reviews.", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f"Invalid input: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "report":
        iso_week = args.iso_week or current_iso_week()
        try:
            report = render_from_disk(iso_week, config)
            print(f"Report: {report.section_heading}")
            print(f"Saved to {report_path(iso_week)}")
            print(f"Saved to {report_markdown_path(iso_week)}")
            print()
            print(report.markdown)
        except FileNotFoundError as exc:
            print(f"{exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "dry-run":
        if args.product != "groww":
            print("Only product=groww is supported.", file=sys.stderr)
            return 1
        iso_week = args.iso_week or current_iso_week()
        try:
            result = dry_run_pulse(
                iso_week,
                config,
                render_only=args.render_only,
                force_recompute=args.force_recompute,
            )
            report = result.report
            if report is None:
                print("Dry-run completed without a report.", file=sys.stderr)
                return 1
            print(f"Saved to {report_path(iso_week)}")
            print(f"Saved to {report_markdown_path(iso_week)}")
            if result.ledger:
                print(format_status(result.ledger, iso_week))
            print()
            print("--- Email teaser (not sent) ---")
            print(f"Subject: {report.email.subject}")
            print(report.email.text_body)
            print()
            print("--- Full report ---")
            print(report.markdown)
        except OrchestrationError as exc:
            print(f"Dry-run failed: {exc}", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f"Invalid input: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "backfill":
        if args.product != "groww":
            print("Only product=groww is supported.", file=sys.stderr)
            return 1
        try:
            results = backfill_pulse(
                args.from_week,
                args.to_week,
                config,
                product=args.product,
                mode=args.mode,
                force=args.force,
                force_recompute=args.force_recompute,
                skip_fetch=not args.fetch,
            )
        except OrchestrationError as exc:
            print(f"Backfill failed: {exc}", file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f"Invalid input: {exc}", file=sys.stderr)
            return 1

        for result in results:
            if result.short_circuited:
                print(f"{result.iso_week}: skipped (already completed)")
            elif result.report:
                print(
                    f"{result.iso_week}: {result.report.metadata.theme_count} themes, "
                    f"{result.report.metadata.review_count} reviews"
                )
            else:
                print(f"{result.iso_week}: no report")
        print(f"Backfill complete: {len(results)} week(s)")
        return 0

    if args.command == "mcp-health":
        try:
            result = check_health(load_hosted_mcp_config())
            print(f"MCP health: {result['status']}")
            print(load_hosted_mcp_config().base_url)
        except DocsDeliveryError as exc:
            print(f"MCP health check failed: {exc}", file=sys.stderr)
            return 1
        return 0

    if args.command == "deliver-doc":
        iso_week = args.iso_week or current_iso_week()
        try:
            health_preflight = not args.skip_health
            if health_preflight:
                check_health(load_hosted_mcp_config())
                print("MCP health: ok")
            result = append_report(
                iso_week,
                config=config,
                force=args.force,
                skip_health_check=health_preflight,
            )
            if result.skipped_duplicate:
                print(f"Skipped duplicate append for {result.idempotency_key}")
            else:
                print(f"Appended section to Google Doc {result.document_id}")
            print(f"Section: {result.section_heading}")
            print(f"Link: {result.section_link}")
        except DocsDeliveryError as exc:
            print(f"Doc delivery failed: {exc}", file=sys.stderr)
            return 1
        except FileNotFoundError as exc:
            print(f"{exc}", file=sys.stderr)
            print("Run `pulse dry-run` first to create report.json.", file=sys.stderr)
            return 1
        return 0

    if args.command == "deliver-mail":
        iso_week = args.iso_week or current_iso_week()
        try:
            if not args.skip_health:
                check_health(load_hosted_mcp_config())
                print("MCP health: ok")
            result = deliver_report_mail(
                iso_week,
                config=config,
                section_link=args.section_link,
                force=args.force,
                skip_health_check=args.skip_health,
            )
            if result.skipped_duplicate:
                print(f"Skipped duplicate mail for {result.idempotency_key}")
            elif result.mode == "send":
                print(f"Sent email(s) to {len(result.recipients)} recipient(s)")
            else:
                print(f"Created Gmail draft(s) for {len(result.recipients)} recipient(s)")
            print(f"Recipients: {', '.join(result.recipients)}")
            if result.draft_ids:
                print(f"Draft IDs: {', '.join(result.draft_ids)}")
            if result.message_ids:
                print(f"Message IDs: {', '.join(result.message_ids)}")
            print(f"Section link: {result.section_link}")
        except MailDeliveryError as exc:
            print(f"Mail delivery failed: {exc}", file=sys.stderr)
            return 1
        except FileNotFoundError as exc:
            print(f"{exc}", file=sys.stderr)
            print("Run `pulse dry-run` first to create report.json.", file=sys.stderr)
            return 1
        return 0

    if args.command == "status":
        try:
            if args.iso_week:
                weeks = [args.iso_week]
            elif args.from_week and args.to_week:
                weeks = iter_iso_weeks(args.from_week, args.to_week)
            else:
                print(
                    "Provide --iso-week or both --from and --to.",
                    file=sys.stderr,
                )
                return 1

            for week in weeks:
                print(format_status(load_entry(week), week))
        except ValueError as exc:
            print(f"Invalid input: {exc}", file=sys.stderr)
            return 1
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
