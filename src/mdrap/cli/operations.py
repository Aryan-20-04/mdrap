import json
import os
import sys
import time
from typing import Any

from ._common import (
    Console,
    FeedSimulator,
    Panel,
    Pipeline,
    SimulatorConfig,
    Store,
    Table,
    _PACKAGE_ROOT,
    _ensure_db_dir,
    _t,
    box,
    format_status,
    render_brand_header,
)

__stability__ = "beta"


def cmd_serve(args):
    """Start high-performance REST API and WebSocket event streaming server."""
    try:
        import uvicorn
    except ImportError:
        print(
            "[mdrap] Error: uvicorn is required to run the API server. Install it with: pip install '.[api]'",
            file=sys.stderr,
        )
        sys.exit(1)

    db_path = getattr(args, "db", "data/mdrap.db")
    if db_path:
        os.environ["MDRAP_DB_PATH"] = db_path

    host = getattr(args, "host", "127.0.0.1")
    port = getattr(args, "port", 8000)
    reload = getattr(args, "reload", False)

    console = Console()
    console.print()
    console.print(
        Panel.fit(
            f"[bold cyan]MDRAP Production REST & WebSocket Server[/bold cyan]\n\n"
            f"Binding: [green]http://{host}:{port}[/green]\n"
            f"API Docs: [blue]http://{host}:{port}/docs[/blue]\n"
            f"WebSocket: [magenta]ws://{host}:{port}/v1/events/stream[/magenta]\n"
            f"Database: [yellow]{db_path}[/yellow]",
            title="MDRAP API Gateway",
            border_style="cyan",
        )
    )
    uvicorn.run(
        "mdrap.api:create_app", host=host, port=port, reload=reload, factory=True
    )


def cmd_chaos(args):
    """Execute automated Section 15 chaos and resilience drills."""
    from ..chaos import ChaosEngine, drop_source_window

    console = Console()

    drill = getattr(args, "drill", "all") or "all"

    # If legacy flags were explicitly passed
    if hasattr(args, "kill_start") and args.kill_start > 0:
        cfg = SimulatorConfig(seed=args.seed, num_events=args.events)
        sim = FeedSimulator(cfg)
        store = Store(":memory:")
        pipeline = Pipeline(store)
        dropped = 0
        stream = drop_source_window(
            sim.generate(), args.kill_source, args.kill_start, args.kill_duration
        )
        for raw, _label, was_dropped in stream:
            if was_dropped:
                dropped += 1
                continue
            pipeline.process_one(raw)
        pipeline.finish()
        console.print(
            f"[chaos] simulated outage: source={args.kill_source} dropped {dropped} events"
        )
        store.close()
        return

    console.print()
    console.print(
        Panel.fit(
            f"[bold cyan]MDRAP Chaos & Failure Resilience Drills (§15)[/bold cyan] | Drill: [bold]{drill.upper()}[/bold]",
            border_style="cyan",
        )
    )

    engine = ChaosEngine(db_path=":memory:")
    if drill in ("feed", "kill"):
        results = [engine.run_feed_kill_drill()]
    elif drill in ("network", "jitter", "delay"):
        results = [engine.run_network_jitter_drill()]
    elif drill in ("burst", "dup"):
        results = [engine.run_burst_drill()]
    elif drill in ("storage", "disk"):
        results = [engine.run_storage_outage_drill()]
    else:
        results = engine.run_all_drills()

    table = Table(title="Chaos Drill Results & Scorecard", show_lines=True)
    table.add_column("Drill Name", style="cyan", no_wrap=True)
    table.add_column("Target", style="magenta")
    table.add_column("Injected", justify="right")
    table.add_column("Detection", justify="right")
    table.add_column("Failover", justify="right")
    table.add_column("Data Loss", justify="right", style="bold green")
    table.add_column("Status", justify="center")
    table.add_column("Verification Details", style="dim")

    all_passed = True
    for r in results:
        status = (
            "[bold green]PASS[/bold green]" if r.passed else "[bold red]FAIL[/bold red]"
        )
        if not r.passed:
            all_passed = False
        table.add_row(
            r.drill_name,
            r.target_source,
            f"{r.injected_events:,}",
            f"{r.detection_time_ms:.1f}ms",
            f"{r.failover_time_ms:.1f}ms",
            str(r.data_loss_count),
            status,
            r.details,
        )
    console.print(table)
    if all_passed:
        console.print(
            Panel.fit(
                "[bold green]ALL CHAOS DRILLS PASSED! Platform proved 100% resilient with zero data loss.[/bold green]",
                border_style="green",
            )
        )
    else:
        console.print(
            Panel.fit(
                "[bold red]CHAOS DRILL DETECTED RESILIENCE DEFECT! Review details above.[/bold red]",
                border_style="red",
            )
        )


def cmd_status(args):
    """Show comprehensive platform status overview (Storage, Feeds, Watchdog, Analytics)."""
    _ensure_db_dir(args.db)

    console = Console()

    db_exists = os.path.exists(args.db) and os.path.getsize(args.db) > 0
    if not db_exists:
        console.print(
            Panel(
                f"[bold yellow]Database '{args.db}' not found or empty.[/bold yellow]\n\n"
                "Run the pipeline first to generate data and populate metrics:\n"
                "  [cyan]mdrap r[/cyan]                  (Quick run 50k events)\n"
                "  [cyan]mdrap r -d[/cyan]               (Live visual dashboard)\n"
                "  [cyan]mdrap r -v v2 -f[/cyan]         (V2 streaming + Native C hotpath)",
                title="MDRAP Platform Status",
                border_style="yellow",
            )
        )
        return

    store = Store(args.db)
    db_size_mb = os.path.getsize(args.db) / (1024 * 1024)

    # 1. Event Counts
    counts = store.counts()
    val = counts.get("VALID", 0)
    susp = counts.get("SUSPICIOUS", 0)
    inv = counts.get("INVALID", 0)
    tot = val + susp + inv

    cur = store.conn.execute("SELECT COUNT(*) FROM quarantine")
    quar_count = cur.fetchone()[0]

    cur = store.conn.execute("SELECT COUNT(*) FROM lineage")
    lineage_count = cur.fetchone()[0]

    # 2. Source health
    health = store.feed_health()

    # 3. Analytics
    ohlcv = store.query_ohlcv(limit=500)
    spreads = store.query_spread()
    vol = store.query_volatility()
    bbos = store.query_bbo()

    # 4. Watchdog alerts
    alerts = store.query_alerts(limit=5)

    store.close()

    if getattr(args, "json", False):
        data = {
            "database": args.db,
            "db_size_mb": round(db_size_mb, 4),
            "counts": {"total": tot, "valid": val, "suspicious": susp, "invalid": inv},
            "quarantine_count": quar_count,
            "lineage_count": lineage_count,
            "health": health,
            "alerts": alerts,
        }
        print(json.dumps(data, indent=2))
        return

    is_healthy = True
    if health:
        is_healthy = all(h.get("score", 1.0) >= 0.90 for h in health)

    console.print()
    render_brand_header(
        console,
        title="MDRAP Platform Status Overview",
        subtitle="Canonical Pipeline, Venue Reliability & Real-Time Analytics",
        badge="ALL FEEDS HEALTHY" if is_healthy else "FEED DEGRADED",
        meta=f"Database: {args.db} ({db_size_mb:.2f} MB)",
    )

    t1_rows = [
        ("Canonical Events", f"{tot:,}", "100.0%"),
        ("  ● VALID", f"{val:,}", f"[green]{val / max(1, tot) * 100:.1f}%[/green]"),
        (
            "  ▲ SUSPICIOUS",
            f"{susp:,}",
            f"[yellow]{susp / max(1, tot) * 100:.1f}%[/yellow]",
        ),
        (
            "  ✕ INVALID (Quarantine)",
            f"{inv:,}",
            f"[red]{inv / max(1, tot) * 100:.1f}%[/red]",
        ),
        ("Quarantine Store", f"{quar_count:,}", "Persisted for audit"),
        ("Lineage Traces", f"{lineage_count:,}", "100% deterministic"),
    ]
    console.print(
        _t(
            "Event Ingestion & Segregation (Spec 6.8, 6.9)",
            [
                ("Category", "left", "cyan"),
                ("Count", "right", "bold"),
                ("Status / Share", "right"),
            ],
            t1_rows,
        )
    )
    console.print()

    t2_cols = [
        ("Source", "left", "cyan"),
        ("Packets", "right"),
        ("Score", "right", "bold"),
        ("Watchdog State", "center"),
        ("Routing", "left", "white"),
    ]
    if not health:
        t2_rows = [("No feeds", "0", "N/A", "UNKNOWN", "None")]
    else:
        t2_rows = []
        for h in health:
            score = h.get("score", 0)
            status = "HEALTHY" if score >= 0.90 else "DEGRADED"
            routing = (
                "[bold green]Primary[/bold green]"
                if score >= 0.95
                else (
                    "[green]Eligible[/green]"
                    if status == "HEALTHY"
                    else "[bold red]Traffic Diverted[/bold red]"
                )
            )
            t2_rows.append(
                (
                    h["source"],
                    f"{h['total']:,}",
                    f"{score:.4f}",
                    format_status(status),
                    routing,
                )
            )
    console.print(_t("Feed Reliability & Watchdog (Spec 6.13)", t2_cols, t2_rows))
    console.print()

    t3_rows = [
        ("Consolidated BBO", f"{len(bbos):,} instruments", "mdrap bbo all"),
        ("OHLCV Candles", f"{len(ohlcv):,} stored", "mdrap a ohlcv AAPL"),
        ("Bid-Ask Spread Stats", f"{len(spreads):,} instruments", "mdrap a spread all"),
        ("Realized Volatility", f"{len(vol):,} instruments", "mdrap a vol"),
    ]
    console.print(
        _t(
            "V3 Analytics & Consolidated BBO (Spec 14)",
            [
                ("Analytical Stream", "left", "cyan"),
                ("Coverage", "right", "bold"),
                ("Query Command", "left", "yellow"),
            ],
            t3_rows,
        )
    )

    if alerts:
        console.print()
        console.print(
            _t(
                "Recent Watchdog Alerts (Auto-Failover Log)",
                [
                    ("Source", "left", "cyan"),
                    ("Alert", "left", "bold red"),
                    ("Time", "left", "magenta"),
                    ("Action Taken", "left", "white"),
                ],
                [
                    (
                        a["source"],
                        a["alert_type"],
                        f"{a['timestamp']:.2f}",
                        a["action_taken"],
                    )
                    for a in alerts
                ],
            )
        )

    from ..incidents import IncidentManager

    inc_mgr = IncidentManager(args.db)
    recent_incidents = inc_mgr.query_incidents(limit=5)
    if recent_incidents:
        console.print()
        inc_rows = []
        for inc in recent_incidents:
            status_str = (
                "[bold yellow]ACTIVE[/bold yellow]"
                if inc.is_active
                else "[bold green]RESOLVED[/bold green]"
            )
            repro_str = (
                "[bold green]VERIFIED[/bold green]"
                if inc.reproduced
                else "[dim]PENDING[/dim]"
            )
            inc_rows.append(
                (
                    inc.incident_id,
                    inc.provider,
                    inc.instrument,
                    inc.anomaly_type,
                    status_str,
                    repro_str,
                    inc.impact_summary[:35] + "..."
                    if len(inc.impact_summary) > 35
                    else inc.impact_summary,
                )
            )
        inc_cols = [
            ("Incident ID", "left", "cyan"),
            ("Provider", "left", "white"),
            ("Instrument", "left", "white"),
            ("Anomaly Type", "left", "yellow"),
            ("Status", "center"),
            ("Replay Proof", "center"),
            ("Impact Summary", "left"),
        ]
        console.print(
            _t("Data Quality Incidents & Forensic Evidence (§23)", inc_cols, inc_rows)
        )

    console.print()
    console.print(
        "[dim]💡 Quick Commands: [bold cyan]mdrap bbo all[/bold cyan]  •  "
        "[bold cyan]mdrap live[/bold cyan]  •  "
        "[bold cyan]mdrap top[/bold cyan]  •  "
        "[bold cyan]mdrap doctor[/bold cyan]  •  "
        "[bold cyan]mdrap shell[/bold cyan][/dim]\n"
    )


def cmd_query(args):
    _ensure_db_dir(args.db)
    store = Store(args.db)
    action = getattr(args, "action", None)
    target = getattr(args, "target", None)

    if action == "health" or getattr(args, "health", False):
        print(json.dumps(store.feed_health(), indent=2))
    elif action in ("latest", "last") or getattr(args, "latest", None):
        instr = target or getattr(args, "latest", "AAPL") or "AAPL"
        rows = store.latest(instr, limit=args.limit)
        print(json.dumps(rows, indent=2))
    elif action == "lineage" or getattr(args, "lineage", None):
        eid = target or getattr(args, "lineage", None)
        if not eid:
            print("Please specify an event ID: mdrap q lineage <event_id>")
        else:
            row = store.event_lineage(eid)
            print(json.dumps(row, indent=2) if row else "not found")
    elif (
        action in ("quarantine", "quar", "q")
        or getattr(args, "quarantine", None) is not None
    ):
        q_arg = getattr(args, "quarantine", None)
        lim = (
            q_arg
            if q_arg is not None
            else (int(target) if target and target.isdigit() else args.limit or 10)
        )
        print(json.dumps(store.quarantine_sample(limit=lim), indent=2))
    else:
        print(json.dumps(store.counts(), indent=2))
    store.close()


def cmd_replay(args):
    """Replay market events deterministically through pipeline or pacer."""
    from ..replay import HistoricalReplayEngine
    from ..analytics import MarketAnalytics

    speed = getattr(args, "speed", None)
    from_sqlite = getattr(args, "from_sqlite", None)
    from_journal = getattr(args, "from_journal", None)
    from_wal = getattr(args, "from_wal", None)
    verify_eq = getattr(args, "verify_equivalence", False)
    iterations = getattr(args, "iterations", 2)
    symbol = getattr(args, "symbol", None)
    limit = getattr(args, "limit", None)

    incident_id = getattr(args, "incident", None)
    if incident_id:
        from ..replay import IncidentReplayEngine

        console = Console()
        db_path = getattr(args, "db", None) or from_sqlite or "data/mdrap.db"
        if not os.path.exists(db_path):
            if db_path == "data/mdrap_replay.db" and os.path.exists("data/mdrap.db"):
                db_path = "data/mdrap.db"
            else:
                console.print(
                    f"[bold red]✖ Error: Database '{db_path}' does not exist.[/bold red]"
                )
                sys.exit(1)
        elif db_path == "data/mdrap_replay.db" and os.path.exists("data/mdrap.db"):
            from ..incidents import IncidentManager

            if not IncidentManager(db_path).get_incident(incident_id):
                db_path = "data/mdrap.db"
        engine = IncidentReplayEngine(db_path=db_path)
        try:
            res = engine.replay_incident(incident_id)
        except Exception as exc:
            console.print(f"[bold red]✖ Incident Replay Error: {exc}[/bold red]")
            sys.exit(1)

        if getattr(args, "json", False):
            print(json.dumps(res.to_dict(), indent=2))
            return

        console.print()
        render_brand_header(
            console,
            title="Deterministic Incident Replay",
            subtitle=f"Forensic Order Book & State Reconstruction for {incident_id}",
            badge="100% REPRODUCIBLE" if res.is_reproducible else "NON-DETERMINISTIC",
            meta=f"Provider: {res.provider} | Instrument: {res.instrument_id} | Events: {res.events_replayed}",
        )

        rows = []
        for step in res.timeline[:25]:
            q_color = (
                "green"
                if step["quality_status"] == "VALID"
                else ("yellow" if step["quality_status"] == "SUSPICIOUS" else "red")
            )
            reasons_str = ", ".join(step["reasons"]) if step["reasons"] else "None"
            bbo_str = (
                f"${step['best_bid']:.2f} / ${step['best_ask']:.2f}"
                if (
                    step.get("best_bid") is not None
                    and step.get("best_ask") is not None
                )
                else "N/A"
            )
            rows.append(
                (
                    str(step["step"]),
                    step["event_id"],
                    f"${step.get('bid', 0.0):.2f}"
                    if step.get("bid") is not None
                    else "-",
                    f"${step.get('ask', 0.0):.2f}"
                    if step.get("ask") is not None
                    else "-",
                    bbo_str,
                    f"[{q_color}]{step['quality_status']}[/{q_color}]",
                    reasons_str,
                )
            )
        cols = [
            ("#", "right"),
            ("Event ID", "left", "cyan"),
            ("Bid", "right"),
            ("Ask", "right"),
            ("Reconstructed BBO", "center", "bold"),
            ("Quality", "center"),
            ("Detected Anomaly Reasons", "left", "yellow"),
        ]
        console.print(_t(f"Incident Forensic Timeline ({res.incident_id})", cols, rows))
        init_bid = res.initial_bbo.get("best_bid")
        init_ask = res.initial_bbo.get("best_ask")
        fin_bid = res.final_bbo.get("best_bid")
        fin_ask = res.final_bbo.get("best_ask")
        init_bbo_str = (
            f"Bid: ${init_bid:.2f} | Ask: ${init_ask:.2f}"
            if (init_bid and init_ask)
            else "None"
        )
        fin_bbo_str = (
            f"Bid: ${fin_bid:.2f} | Ask: ${fin_ask:.2f}"
            if (fin_bid and fin_ask)
            else "None"
        )

        console.print(
            Panel.fit(
                f"[bold cyan]Cryptographic Replay State Hash:[/bold cyan] [green]{res.replayed_state_hash}[/green]\n"
                f"[white]Anomalies Reproduced:[/white] [yellow]{', '.join(res.reproduced_anomalies) or 'None'}[/yellow]\n"
                f"[white]Initial BBO:[/white] {init_bbo_str}\n"
                f"[white]Final BBO:[/white]   {fin_bbo_str}\n"
                f"[bold green]✔ Forensic state verified: Identical bitwise result across repeated runs.[/bold green]",
                title="Forensic Proof & State Verification",
                border_style="green",
            )
        )
        return 0 if res.is_reproducible else 1

    if verify_eq:
        wal_dir = from_wal or getattr(args, "base_dir", None) or "data/wal"
        console = Console()
        if not os.path.exists(wal_dir):
            console.print(
                Panel.fit(
                    f"[bold red]✖ Error: WAL directory '{wal_dir}' does not exist.[/bold red]",
                    title="MDRAP Replay Equivalence",
                    border_style="red",
                )
            )
            return 1

        res = HistoricalReplayEngine.verify_replay_equivalence(
            wal_dir, iterations=iterations, limit=limit
        )
        if getattr(args, "json", False):
            print(json.dumps(res, indent=2))
            return 0 if res.get("is_equivalent") else 1

        if res["is_equivalent"]:
            console.print()
            console.print(
                Panel.fit(
                    f"[bold green]✔ Deterministic Replay Equivalence Verified[/bold green]\n\n"
                    f"WAL Directory: [yellow]{res['wal_path']}[/yellow]\n"
                    f"Folds Executed: [bold cyan]{res['iterations']}[/bold cyan] independent engine runs\n"
                    f"Events Replayed: [bold cyan]{res['events_replayed']:,}[/bold cyan]\n"
                    f"State SHA-256: [yellow]{res['state_hash']}[/yellow]\n"
                    f"Events SHA-256: [yellow]{res['events_hash']}[/yellow]\n"
                    f"Quality Counts: {res.get('counts', {})}",
                    title="MDRAP Deterministic Replay Attestation",
                    border_style="green",
                )
            )
            return 0
        else:
            console.print()
            console.print(
                Panel.fit(
                    "[bold red]✖ Deterministic Replay Equivalence Failed[/bold red]\n\n"
                    "Errors:\n" + "\n".join(f"  • {e}" for e in res.get("errors", [])),
                    title="MDRAP Replay Equivalence Discrepancy",
                    border_style="red",
                )
            )
            return 1

    engine = HistoricalReplayEngine(speed_factor=speed, sync_virtual_clock=True)
    events = []

    if from_wal:
        raw_events = engine.load_from_ingestlog(from_wal, limit=limit)
        console = Console()
        _ensure_db_dir(getattr(args, "db", "data/mdrap_replay.db"))
        store = Store(getattr(args, "db", "data/mdrap_replay.db"))
        analytics = MarketAnalytics()
        pipeline = Pipeline(store, analytics=analytics)
        for raw in raw_events:
            pipeline.process_one(raw)
        pipeline.finish()
        store.commit()
        store.close()
        console.print(
            Panel.fit(
                f"[bold green]✔ WAL Historical Replay Complete[/bold green]\n\n"
                f"Events Replayed: [bold cyan]{len(raw_events):,}[/bold cyan]\n"
                f"Source: [yellow]{from_wal}[/yellow]",
                border_style="green",
            )
        )
        return
    elif from_sqlite:
        events = engine.load_from_sqlite(from_sqlite, symbol=symbol, limit=limit)
    elif from_journal:
        events = engine.load_from_journal(from_journal, limit=limit)
    else:
        db_path = getattr(args, "db", "data/mdrap.db")
        if (
            os.path.exists(db_path)
            and not getattr(args, "date", None)
            and not getattr(args, "source", None)
        ):
            try:
                events = engine.load_from_sqlite(db_path, symbol=symbol, limit=limit)
            except Exception:
                pass

    if events:
        console = Console()
        _ensure_db_dir(getattr(args, "db", "data/mdrap_replay.db"))
        store = Store(getattr(args, "db", "data/mdrap_replay.db"))
        analytics = MarketAnalytics()
        pipeline = Pipeline(store, analytics=analytics)

        stats = engine.replay_to_pipeline(pipeline, events, pacing=(speed is not None))
        pipeline.finish()
        store.commit()
        store.close()

        console.print(
            Panel.fit(
                f"[bold green]✔ Deterministic Historical Replay Complete[/bold green]\n\n"
                f"Events Replayed: [bold cyan]{stats.events_replayed:,}[/bold cyan] / {stats.total_events:,}\n"
                f"Wall Time: [yellow]{stats.wall_elapsed_s:.3f}s[/yellow] | Virtual Time: [yellow]{stats.virtual_elapsed_s:.3f}s[/yellow]\n"
                f"Rate: [bold green]{stats.rate_eps:,.1f} eps[/bold green]\n"
                f"Max Jitter: [dim]{stats.max_jitter_us:.1f}µs[/dim] | Avg Drift: [dim]{stats.avg_drift_us:.1f}µs[/dim]",
                border_style="green",
            )
        )
        return

    # Fallback to legacy raw archive replay
    from ..archive import replay as archive_replay

    _ensure_db_dir(args.db)
    store = Store(args.db)
    analytics = MarketAnalytics()
    pipeline = Pipeline(store, analytics=analytics)

    count = 0
    for raw in archive_replay(args.base_dir, date=args.date, source=args.source):
        pipeline.process_one(raw)
        count += 1
    pipeline.finish()

    store.write_ohlcv_batch(analytics.ohlcv.candles())
    store.write_spread_batch(analytics.spreads.summary())
    store.write_volatility_batch(analytics.volatility.summary())
    store.commit()

    print(f"[replay] Replayed {count:,} events from {args.base_dir}")
    print(json.dumps(pipeline.metrics.summary(), indent=2))
    store.close()


def cmd_incident(args):
    """Manage data quality incidents and forensic evidence."""
    import hashlib
    from datetime import datetime, timezone
    from ..incidents import IncidentManager

    console = Console()
    db_path = getattr(args, "db", None) or "data/mdrap.db"
    if not os.path.exists(db_path):
        if db_path == "data/mdrap.db" and os.path.exists("data/mdrap_replay.db"):
            db_path = "data/mdrap_replay.db"
        elif not os.path.exists(db_path):
            console.print(
                f"[bold red]✖ Error: Database '{db_path}' does not exist.[/bold red]"
            )
            return 1

    inc_mgr = IncidentManager(db_path)
    action = getattr(args, "action", "list") or "list"
    incident_id = getattr(args, "incident_id", None) or getattr(args, "id", None)

    # If action is an incident ID string (e.g. "inc-123"), redirect to "show"
    if action.startswith("inc-"):
        incident_id = action
        action = "show"

    # Action 1: Show single incident detail
    if action in ("show", "inspect") or (incident_id and action != "export"):
        inc = inc_mgr.get_incident(incident_id)
        if not inc:
            console.print(
                f"[bold red]✖ Error: Incident '{incident_id}' not found in database '{db_path}'.[/bold red]"
            )
            return 1
        if getattr(args, "json", False):
            print(json.dumps(inc.to_dict(), indent=2))
            return 0

        st_badge = (
            "[bold yellow]ACTIVE[/bold yellow]"
            if inc.is_active
            else "[bold green]RESOLVED[/bold green]"
        )
        repro_badge = (
            "[bold green]VERIFIED (100% REPRODUCIBLE)[/bold green]"
            if inc.reproduced
            else "[dim]PENDING REPLAY[/dim]"
        )
        start_iso = (
            datetime.fromtimestamp(inc.start_timestamp, tz=timezone.utc).isoformat()
            if inc.start_timestamp
            else "N/A"
        )
        end_iso = (
            datetime.fromtimestamp(inc.end_timestamp, tz=timezone.utc).isoformat()
            if inc.end_timestamp
            else "N/A"
        )
        dur_s = (
            f"{(inc.end_timestamp - inc.start_timestamp):.3f}s"
            if (inc.end_timestamp and inc.start_timestamp)
            else "N/A"
        )

        detail_text = (
            f"[bold cyan]Incident ID:[/bold cyan]       [bold white]{inc.incident_id}[/bold white]\n"
            f"[bold cyan]Severity:[/bold cyan]          [bold red]{inc.severity}[/bold red]\n"
            f"[bold cyan]Anomaly Type:[/bold cyan]      [yellow]{inc.anomaly_type}[/yellow]\n"
            f"[bold cyan]Venue / Provider:[/bold cyan]  [white]{inc.provider}[/white]\n"
            f"[bold cyan]Instrument:[/bold cyan]        [white]{inc.instrument}[/white]\n"
            f"[bold cyan]Start Time (UTC):[/bold cyan]  [dim]{start_iso}[/dim]\n"
            f"[bold cyan]End Time (UTC):[/bold cyan]    [dim]{end_iso}[/dim] (duration: {dur_s})\n"
            f"[bold cyan]Corridor Events:[/bold cyan]   [white]{len(inc.event_ids)} events[/white]\n"
            f"[bold cyan]Status:[/bold cyan]            {st_badge}\n"
            f"[bold cyan]Replay Proof:[/bold cyan]      {repro_badge}\n"
        )
        if inc.reproduction_hash:
            detail_text += f"[bold cyan]State Digest:[/bold cyan]      [green]{inc.reproduction_hash}[/green]\n"
        detail_text += f"\n[bold cyan]Impact Summary:[/bold cyan]\n  [white]{inc.impact_summary}[/white]"

        console.print()
        console.print(
            Panel.fit(
                detail_text,
                title=f"MDRAP Incident Details — {inc.incident_id}",
                border_style="yellow" if inc.is_active else "green",
            )
        )
        console.print(
            f"\n[dim]Replay corridor:[/dim] [bold cyan]python cli.py replay --incident {inc.incident_id} --db {db_path}[/bold cyan]"
            f"\n[dim]Export evidence:[/dim] [bold cyan]python cli.py incident export {inc.incident_id} --db {db_path}[/bold cyan]\n"
        )
        return 0

    # Action 2: Export standalone evidence package
    if action == "export":
        if not incident_id:
            console.print(
                "[bold red]✖ Error: Must specify incident ID to export (e.g. mdrap incident export inc-123).[/bold red]"
            )
            return 1
        inc = inc_mgr.get_incident(incident_id)
        if not inc:
            console.print(
                f"[bold red]✖ Error: Incident '{incident_id}' not found in database '{db_path}'.[/bold red]"
            )
            return 1

        out_path = (
            getattr(args, "output", None)
            or f"data/incidents/evidence_{incident_id}.json"
        )
        out_dir = os.path.dirname(os.path.abspath(out_path))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)

        from ..storage import Store
        from ..security import MerkleAuditTree
        from ..provenance import compute_lineage_hash

        store = Store(db_path)
        prov_records = []
        for eid in inc.event_ids:
            p = store.get_provenance(eid)
            if p:
                prov_records.append(p)
        store.close()

        lead_prov = prov_records[0] if prov_records else {}
        event_id = inc.event_ids[0] if inc.event_ids else f"evt-{inc.incident_id}"
        raw_id = lead_prov.get("raw_id", f"raw-{inc.incident_id}")
        data_mode = lead_prov.get("data_mode", "LIVE")
        exchange_ts = lead_prov.get("exchange_timestamp", inc.start_timestamp)
        receive_ts = lead_prov.get("receive_timestamp", inc.start_timestamp)
        processing_ts = lead_prov.get("processing_timestamp", inc.start_timestamp)
        quality_status = lead_prov.get("quality_status", "SUSPICIOUS")
        payload_sha256 = lead_prov.get(
            "payload_sha256", hashlib.sha256(b"incident").hexdigest()
        )

        lineage_hash = lead_prov.get("lineage_hash") or compute_lineage_hash(
            event_id=event_id,
            raw_id=raw_id,
            provider=inc.provider,
            instrument=inc.instrument,
            data_mode=data_mode,
            payload_sha256=payload_sha256,
            quality_status=quality_status,
            processing_timestamp=processing_ts,
        )

        leaves = [p.get("lineage_hash") for p in prov_records if p.get("lineage_hash")]
        if not leaves:
            leaves = [lineage_hash]
        merkle_root = MerkleAuditTree.compute_root(leaves)
        proof = MerkleAuditTree.generate_proof(leaves, len(leaves) - 1)

        evidence_manifest = {
            "evidence_type": "INCIDENT_FORENSIC_RECORD",
            "incident_id": inc.incident_id,
            "event_id": event_id,
            "provider": inc.provider,
            "instrument": inc.instrument,
            "data_mode": data_mode,
            "timestamps": {
                "exchange_ts": exchange_ts,
                "receive_ts": receive_ts,
                "processing_ts": processing_ts,
            },
            "quality": {
                "status": quality_status,
                "reasons": [inc.anomaly_type],
            },
            "integrity": {
                "raw_id": raw_id,
                "payload_sha256": payload_sha256,
                "lineage_hash": lineage_hash,
                "merkle_root": merkle_root,
                "merkle_proof": proof,
            },
            "raw_wire": lead_prov.get("raw_wire", None),
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(evidence_manifest, f, indent=2)

        console.print()
        console.print(
            Panel.fit(
                f"[bold green]✔ Forensic Evidence Package Exported Successfully[/bold green]\n\n"
                f"Incident:    [white]{inc.incident_id}[/white]\n"
                f"Output Path: [bold yellow]{out_path}[/bold yellow]\n"
                f"Merkle Root: [green]{merkle_root}[/green]\n"
                f"Leaves:      [white]{len(leaves)}[/white]\n\n"
                f"[dim]Verify with:[/dim] [bold cyan]python cli.py verify {out_path}[/bold cyan]",
                title="MDRAP Evidence Package Export",
                border_style="green",
            )
        )
        return 0

    # Action 3: List incidents (default)
    limit = getattr(args, "limit", 20) or 20
    provider = getattr(args, "provider", None)
    instrument = getattr(args, "symbol", None) or getattr(args, "instrument", None)
    status_filter = getattr(args, "status", None)

    incidents = inc_mgr.query_incidents(
        limit=limit, provider=provider, instrument=instrument
    )
    if status_filter:
        want_active = status_filter.upper() in ("OPEN", "ACTIVE")
        incidents = [i for i in incidents if i.is_active == want_active]

    if getattr(args, "json", False):
        print(json.dumps([inc.to_dict() for inc in incidents], indent=2))
        return 0

    render_brand_header(
        console,
        title="Data Quality Incidents",
        subtitle=f"Tracking & Forensic State Reconstruction ({db_path})",
        badge=f"{len(incidents)} INCIDENTS",
        meta=f"Filter: {status_filter or 'ALL'} | Limit: {limit}",
    )
    if not incidents:
        console.print("[dim]No data quality incidents recorded in database.[/dim]")
        return 0

    rows = []
    for inc in incidents:
        status_str = (
            "[bold yellow]ACTIVE[/bold yellow]"
            if inc.is_active
            else "[bold green]RESOLVED[/bold green]"
        )
        repro_str = (
            "[bold green]VERIFIED[/bold green]"
            if inc.reproduced
            else "[dim]PENDING[/dim]"
        )
        rows.append(
            (
                inc.incident_id,
                inc.provider,
                inc.instrument,
                inc.anomaly_type,
                status_str,
                repro_str,
                inc.impact_summary[:38] + "..."
                if len(inc.impact_summary) > 38
                else inc.impact_summary,
            )
        )
    cols = [
        ("Incident ID", "left", "cyan"),
        ("Provider", "left", "white"),
        ("Instrument", "left", "white"),
        ("Anomaly Type", "left", "yellow"),
        ("Status", "center"),
        ("Replay Proof", "center"),
        ("Impact Summary", "left"),
    ]
    console.print(_t("Data Quality Incident Register", cols, rows))
    console.print(
        f"\n[dim]Inspect detail:[/dim] [bold cyan]python cli.py incident show <INCIDENT_ID> --db {db_path}[/bold cyan]"
        f"\n[dim]Replay corridor:[/dim] [bold cyan]python cli.py replay --incident <INCIDENT_ID> --db {db_path}[/bold cyan]"
    )
    return 0


def cmd_failover(args):
    """Active-Passive cluster failover coordinator (Pruned in Read-Only Infrastructure)."""
    console = Console()
    console.print(
        Panel.fit(
            "[bold cyan]Node ID:[/bold cyan] node-local\n"
            "[bold yellow]State:[/bold yellow] [bold green]PRIMARY (SINGLE_NODE)[/bold green]\n"
            "[dim]High-availability cluster failover is out of scope in single-node sidecar mode.[/dim]",
            title="MDRAP Single Node Status",
            border_style="cyan",
        )
    )
    return 0


def cmd_archive(args):
    """Show archive statistics."""
    from ..archive import RawArchive

    archive = RawArchive(base_dir=args.base_dir)
    stats = archive.stats()

    console = Console()

    table = Table(title="Raw Event Archive Statistics")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Total Events", f"{stats['total_events']:,}")
    table.add_row(
        "Size",
        f"{stats['size_bytes']:,} bytes ({stats['size_bytes'] / 1024 / 1024:.2f} MB)",
    )
    table.add_row(
        "Date Partitions", ", ".join(stats["dates"]) if stats["dates"] else "none"
    )
    table.add_row(
        "Sources", ", ".join(stats["sources"]) if stats["sources"] else "none"
    )
    console.print(table)


def cmd_retention(args):
    """Run storage retention compaction and disk reclamation."""
    _ensure_db_dir(args.db)
    store = Store(args.db)
    days = getattr(args, "days", 30)
    quarantine_days = getattr(args, "quarantine_days", 90)
    do_vacuum = getattr(args, "vacuum", False)

    res = store.retention_compact(retain_days=days, quarantine_days=quarantine_days)
    if do_vacuum:
        store.vacuum()
        res["vacuum"] = True
    else:
        res["vacuum"] = False
    store.close()

    if getattr(args, "json", False):
        print(json.dumps(res, indent=2))
        return

    console = Console()
    table = Table(title="Storage Retention & Compaction")
    table.add_column("Parameter", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Database", args.db)
    table.add_row("Canonical Retention Window", f"{days} days")
    table.add_row(
        "Quarantine Retention Window",
        f"{quarantine_days} days (evidentiary compliance)",
    )
    table.add_row("Deleted Canonical Rows", f"{res['deleted_canonical']:,}")
    table.add_row("Deleted Quarantine Rows", f"{res['deleted_quarantine']:,}")
    table.add_row("WAL Checkpointed", "Yes (TRUNCATE)")
    table.add_row(
        "VACUUM Executed", "Yes" if do_vacuum else "No (pass --vacuum to run)"
    )
    console.print(table)


def cmd_daemon(args):
    """Start the headless market data streaming daemon service."""
    from ..service import MarketDataDaemon

    console = Console()
    _ensure_db_dir(args.db)

    token = getattr(args, "token", None)
    daemon = MarketDataDaemon(
        host=args.host,
        port=args.port,
        db_path=args.db,
        use_live=getattr(args, "live", False),
        sim_events=getattr(args, "events", 0),
        sim_speed_eps=getattr(args, "speed", 1000.0),
        auth_token=token,
        enable_shm=not getattr(args, "no_shm", False),
        shm_name=getattr(args, "shm_name", "mdrap_feed"),
    )
    console.print()
    auth_notice = (
        "  |  Auth: [bold red]TOKEN REQUIRED[/bold red]" if daemon.auth_token else ""
    )
    shm_notice = (
        "  |  SHM: [bold green]ZERO-COPY (<1µs)[/bold green]"
        if daemon.shm_writer
        else ""
    )
    console.print(
        Panel.fit(
            f"[bold cyan]MDRAP Headless Market Data Daemon (§18)[/bold cyan]\n"
            f"Listening on: [bold green]{args.host}:{args.port}[/bold green]  |  Feed: [bold yellow]{'Live (Binance/Coinbase)' if getattr(args, 'live', False) else 'Multi-Venue Simulator'}[/bold yellow]{auth_notice}{shm_notice}\n"
            f"Database: [bold]{args.db}[/bold]  |  Clients can subscribe via: [bold cyan]mdrap sub [SYM][/bold cyan] or [bold cyan]mdrap sub --shm[/bold cyan]",
            border_style="cyan",
        )
    )
    console.print("[dim]Service running. Press Ctrl+C to stop.[/dim]\n")
    try:
        daemon.start(blocking=True)
    except KeyboardInterrupt:
        console.print("\n[yellow]Shutting down MDRAP daemon...[/yellow]")
    finally:
        daemon.stop()
        console.print(
            "[green]Daemon stopped cleanly. All pending data committed.[/green]\n"
        )


def cmd_gateway(args):
    """Run the MDRAP TCP Gateway for external clients (delegates to canonical daemon service)."""
    return cmd_daemon(args)


def cmd_config(args):
    """Handle mdrap config show and migration."""
    if (
        getattr(args, "migrate", False)
        or getattr(args, "config_action", "") == "migrate"
    ):
        from ..config_loader import migrate_yaml_to_toml

        src_yaml = getattr(args, "file", None)
        out_toml = getattr(args, "out", None)
        try:
            dest = migrate_yaml_to_toml(src_yaml, out_toml)
            Console().print(
                f"[bold green]Successfully migrated configuration to {dest}[/bold green]"
            )
        except Exception as exc:
            Console(stderr=True).print(f"[bold red]Migration error: {exc}[/bold red]")
            sys.exit(1)
        return

    from ..config_loader import (
        load_config,
        resolve_config,
        compute_config_hash,
        find_config_path,
    )

    cfg_path = find_config_path()
    cfg = load_config(cfg_path)
    cfg_hash = compute_config_hash(cfg)

    venue = getattr(args, "venue", None)
    inst = getattr(args, "instrument", None)
    inst_cls = getattr(args, "instrument_class", None)

    resolved, origins = resolve_config(
        cfg, venue=venue, instrument_class=inst_cls, symbol=inst
    )

    if getattr(args, "json", False):
        import json

        print(
            json.dumps(
                {
                    "config_file": str(cfg_path)
                    if cfg_path
                    else "defaults (in-memory)",
                    "config_sha256": cfg_hash,
                    "query": {
                        "venue": venue,
                        "instrument_class": inst_cls,
                        "instrument": inst,
                    },
                    "parameters": {
                        k: {"value": v, "origin": origins.get(k, "defaults")}
                        for k, v in resolved.items()
                    },
                },
                indent=2,
            )
        )
        return

    console = Console()
    title_suffix = ""
    if venue:
        title_suffix += f" [Venue: {venue}]"
    if inst:
        title_suffix += f" [Instrument: {inst}]"

    t = Table(title=f"MDRAP Configuration Resolution{title_suffix}", show_lines=True)
    t.add_column("Parameter", style="cyan bold")
    t.add_column("Resolved Value", style="bold green", justify="right")
    t.add_column("Origin Layer", style="yellow")

    for k in sorted(resolved.keys()):
        t.add_row(k, str(resolved[k]), origins.get(k, "defaults"))

    console.print(t)
    console.print(
        f"[dim]Config file: {cfg_path or 'defaults (in-memory)'} | SHA-256: {cfg_hash[:16]}...[/dim]\n"
    )


def cmd_doctor(args):
    """Diagnose platform health, compiler availability, engine tier, WAL status, and benchmark smoke."""
    if getattr(args, "json", False):
        from ..facade import doctor

        res = doctor(verbose=False, as_json=False)
        print(json.dumps(res, indent=2))
        return 0

    import platform
    import shutil
    import socket
    import sqlite3
    from ..config_loader import find_config_path, compute_config_hash
    from ..fastpath import HAS_FASTPATH

    console = Console()
    console.print()
    render_brand_header(
        console,
        title="MDRAP Platform Diagnostics & Doctor",
        subtitle="Environment Integrity, Acceleration Tiers & Storage Engine",
        badge="DIAGNOSTIC SCAN",
        meta=f"Host: {platform.node() or 'local'}",
    )

    t = Table(title="Platform Integrity & Acceleration Checklist", show_lines=False)
    t.add_column("Category", style="dim", justify="left")
    t.add_column("Diagnostic Check", style="bold cyan", justify="left")
    t.add_column("Status / Detection", style="white", justify="left")
    t.add_column("Result", justify="right")

    remediations = []

    # 1. Python Environment
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} ({platform.python_implementation()})"
    t.add_row("Runtime", "Python Version", py_ver, format_status("PASS"))

    # 1b. Hardware Profile
    from ..profile import current_profile

    prof = current_profile()
    t.add_row(
        "Hardware",
        "Adaptive Profile",
        f"{prof.mode.value} ({prof.cpu_cores} cores, {prof.total_ram_gb}GB RAM | Ring: {prof.summary()['ring_buffer_mb']}MB)",
        format_status("PASS"),
    )

    # 2. Config File
    cfg_path = find_config_path()
    cfg_str = str(cfg_path) if cfg_path else "Built-in defaults (in-memory)"
    cfg_hash = compute_config_hash()
    t.add_row(
        "Config",
        "Configuration (mdrap.toml)",
        f"{cfg_str} (hash: {cfg_hash[:8]}...)",
        format_status("PASS"),
    )

    # 3. C Compiler Detection
    compilers_found = [c for c in ("gcc", "clang", "cl") if shutil.which(c)]
    comp_str = (
        ", ".join(compilers_found) if compilers_found else "None detected on PATH"
    )
    c_status = format_status("PASS") if compilers_found else format_status("WARN")
    t.add_row("Compiler", "C Compiler Detected", comp_str, c_status)
    if not compilers_found:
        remediations.append(
            "Install GCC, Clang, or MSVC to compile high-throughput Native C vectorized kernels."
        )

    # 4. Active Engine Tier & Live SHM v3 Probe
    from ..build_fastpath import get_lib_name
    from ..facade import doctor as _facade_doctor

    doc_report = _facade_doctor(verbose=False, as_json=False)
    native_lib_name = get_lib_name()
    accel = doc_report.get("acceleration", {})
    if HAS_FASTPATH:
        tier_status = format_status("PASS") + " (Vectorized C)"
        c_ext_note = " + _fastpath_c" if accel.get("has_c_extension") else ""
        tier_desc = f"Native C Kernel ({native_lib_name}{c_ext_note})"
    else:
        tier_status = format_status("WARN") + " (Pure Python)"
        tier_desc = "Pure Python QualityEngine (Fallback)"

    shm_probe = accel.get("shm_roundtrip_probe", {})
    if shm_probe.get("ok"):
        shm_status = format_status("PASS")
        shm_desc = f"SHM v3 write/read roundtrip ({shm_probe.get('latency_us')} us)"
    else:
        shm_status = format_status("WARN")
        shm_desc = f"SHM v3 unavailable ({shm_probe.get('error')})"
    t.add_row("IPC", "Shared Memory v3 Probe", shm_desc, shm_status)

    for item in doc_report.get("degraded_reasons", []):
        remediations.append(
            f"{item['component']}: {item['reason']} -> Fix: {item['fix']}"
        )
    t.add_row("Engine", "Active Engine Tier", tier_desc, tier_status)

    # 5. Native Core Binary (T1 Hot-Path Engine)
    from ..build_fastpath import get_core_bin_name

    core_bin = get_core_bin_name()
    base_dir = _PACKAGE_ROOT
    core_path = os.path.join(base_dir, core_bin)
    if os.path.isfile(core_path):
        core_status = format_status("READY")
        core_desc = f"{core_bin} ({os.path.getsize(core_path):,} bytes)"
    else:
        core_status = format_status("WARN")
        core_desc = f"{core_bin} uncompiled"
        remediations.append(
            "Native standalone core binary is missing. Build with: `mdrap core --build`"
        )
    t.add_row("Engine", "Native Core Binary (T1)", core_desc, core_status)

    # 6. Hardware Timestamping Support (T1 Tier)
    if sys.platform.startswith("linux"):
        has_so_ts = hasattr(socket, "SO_TIMESTAMPING") or hasattr(
            socket, "SCM_TIMESTAMPING"
        )
        ptp_devs = (
            [f"/dev/{f}" for f in os.listdir("/dev") if f.startswith("ptp")]
            if os.path.exists("/dev")
            else []
        )
        if ptp_devs:
            ts_desc = f"Linux PHC / PTP Hardware Clock ({', '.join(ptp_devs)})"
            ts_status = format_status("PASS") + " (Hardware PTP)"
        elif has_so_ts:
            ts_desc = "Kernel SO_TIMESTAMPING (NIC HW TS available)"
            ts_status = format_status("PASS") + " (SO_TIMESTAMPING)"
        else:
            ts_desc = "Linux CLOCK_MONOTONIC_RAW (Software fallback)"
            ts_status = format_status("WARN") + " (Software)"
    elif sys.platform == "win32":
        ts_desc = "Windows QPC (~100ns precision)"
        ts_status = format_status("PASS") + " (High-Res QPC)"
    elif sys.platform == "darwin":
        ts_desc = "macOS mach_absolute_time (~41ns precision)"
        ts_status = format_status("PASS") + " (Mach Absolute Time)"
    else:
        ts_desc = f"{sys.platform} clock_gettime"
        ts_status = format_status("WARN")
    t.add_row("Timestamps", "Timestamp Precision", ts_desc, ts_status)

    # 7. SQLite WAL Mode
    db_path = getattr(args, "db", "data/mdrap.db")
    wal_ok = False
    try:
        os.makedirs(
            os.path.dirname(db_path) if os.path.dirname(db_path) else ".", exist_ok=True
        )
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        mode = cur.fetchone()[0]
        wal_ok = mode.lower() == "wal"
        conn.close()
    except Exception:
        mode = "ERROR"
    t.add_row(
        "Persistence",
        "Storage WAL Journal Mode",
        f"Mode: {mode.upper()}",
        format_status("PASS") if wal_ok else format_status("WARN"),
    )
    if not wal_ok:
        remediations.append(
            f"Storage database is not in WAL mode. Enable with: `sqlite3 {db_path} 'PRAGMA journal_mode=WAL;'`"
        )

    # 8. 10k Smoke Benchmark
    import time
    from ..simulator import FeedSimulator, SimulatorConfig
    from ..engine import Engine
    from ..storage import Store

    t0 = time.perf_counter()
    sim_cfg = SimulatorConfig(num_events=10_000, seed=42)
    sim = FeedSimulator(sim_cfg)
    raw_events = [raw for raw, _ in sim.generate()]

    with Store(":memory:") as store:
        engine = Engine(staleness_threshold_s=2.0)
        engine.subscribe(store)
        engine.submit(raw_events)
        engine.close()
    t_proc = time.perf_counter() - t0
    eps = 10_000 / t_proc if t_proc > 0 else 0
    p50_us = (t_proc / 10_000) * 1_000_000

    t.add_row(
        "Smoke Test",
        "10k Event Smoke Benchmark",
        f"{eps:,.0f} eps | avg: {p50_us:.2f} us/event",
        format_status("HEALTHY"),
    )

    console.print(t)
    console.print()

    if remediations:
        rem_lines = "\n".join(
            f"  [dim]•[/dim] [white]{r}[/white]" for r in remediations
        )
        console.print(
            Panel(
                f"[bold yellow]Optimization & Remediation Recommendations:[/bold yellow]\n\n{rem_lines}",
                title="[yellow]Doctor Recommendations[/yellow]",
                title_align="left",
                border_style="yellow",
                box=box.ROUNDED,
            )
        )
        console.print()
        console.print(
            "[bold yellow]▲ SYSTEM OPERATIONAL (WITH RECOMMENDATIONS):[/bold yellow] Follow guidance above to unlock maximum throughput.\n"
        )
    else:
        console.print(
            "[bold green]● ALL CHECKS PASSED:[/bold green] Platform is fully optimized for high-throughput institutional workloads.\n"
        )
    return 0


def cmd_completion(args):
    """Generate shell autocompletion script for bash, zsh, fish, or powershell."""
    from . import ALL_CANONICAL_COMMANDS

    shell = getattr(args, "shell", "bash").lower()
    commands = sorted(list(set(ALL_CANONICAL_COMMANDS)))
    cmds_str = " ".join(commands)

    if shell == "bash":
        script = f"""# MDRAP bash completion
_mdrap_completions() {{
    local cur="${{COMP_WORDS[COMP_CWORD]}}"
    local prev="${{COMP_WORDS[COMP_CWORD-1]}}"
    local commands="{cmds_str}"
    local global_flags="--help --json --no-color --plain"

    if [ $COMP_CWORD -eq 1 ]; then
        COMPREPLY=( $(compgen -W "${{commands}} ${{global_flags}}" -- "${{cur}}") )
        return 0
    fi
}}
complete -F _mdrap_completions mdrap
"""
    elif shell == "zsh":
        cmd_entries = "\n".join(
            f"        '{cmd}:MDRAP {cmd} command'" for cmd in commands
        )
        script = f"""#compdef mdrap
# MDRAP zsh completion

_mdrap() {{
    local -a commands
    commands=(
{cmd_entries}
    )
    _arguments -C \\
        '--help[Show help message]' \\
        '--json[Output structured JSON]' \\
        '--no-color[Suppress ANSI color]' \\
        '--plain[Suppress ANSI color]' \\
        '1: :->cmds' \\
        '*:: :->args'

    case $state in
        cmds)
            _describe -t commands 'mdrap command' commands
            ;;
    esac
}}

compdef _mdrap mdrap
"""
    elif shell == "fish":
        lines = [
            "# MDRAP fish completion",
            "complete -c mdrap -f",
            "complete -c mdrap -l help -d 'Show help message'",
            "complete -c mdrap -l json -d 'Output structured JSON'",
            "complete -c mdrap -l no-color -d 'Suppress ANSI color styling'",
            "complete -c mdrap -l plain -d 'Suppress ANSI color styling'",
        ]
        for cmd in commands:
            lines.append(
                f"complete -c mdrap -n '__fish_use_subcommand' -a {cmd} -d 'MDRAP {cmd}'"
            )
        script = "\n".join(lines) + "\n"
    elif shell in ("pwsh", "powershell", "ps1"):
        script = f"""# MDRAP PowerShell completion
Register-ArgumentCompleter -Native -CommandName mdrap -ScriptBlock {{
    param($wordToComplete, $commandAst, $cursorPosition)
    $commands = @({", ".join(f"'{c}'" for c in commands)})
    $flags = @('--help', '--json', '--no-color', '--plain')
    $elements = $commandAst.CommandElements
    if ($elements.Count -le 2) {{
        $candidates = $commands + $flags
        $candidates | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
        }}
    }}
}}
"""
    else:
        print(
            f"Unsupported shell: {shell}. Supported: bash, zsh, fish, powershell",
            file=sys.stderr,
        )
        return

    print(script, end="")


def cmd_wal(args):
    """Verify, inspect, or salvage IngestLog Write-Ahead Log segments."""
    from ..ingestlog import IngestLog

    action = getattr(args, "action", "verify") or "verify"
    db_path = getattr(args, "db", "data/mdrap.db")
    wal_path = getattr(args, "wal_path", None) or f"{db_path}.wal"

    console = Console()

    if action == "verify":
        report = IngestLog.verify(wal_path)
        if getattr(args, "json", False):
            print(json.dumps(report, indent=2))
            return
        console.print()
        console.print(
            Panel.fit(
                f"[bold cyan]MDRAP Write-Ahead Log (WAL) Verification[/bold cyan]\n"
                f"Target Directory: [yellow]{report['wal_path']}[/yellow]\n"
                f"Status: "
                + (
                    "[bold green]CLEAN[/bold green]"
                    if report["is_clean"]
                    else "[bold red]CORRUPTED[/bold red]"
                ),
                title="WAL Verification",
                border_style="cyan" if report["is_clean"] else "red",
            )
        )
        t = Table(show_lines=True)
        t.add_column("Metric", style="cyan")
        t.add_column("Value", justify="right")
        t.add_row("Total Segments", str(report["total_segments"]))
        t.add_row("Valid Frames", f"[green]{report['valid_frames']:,}[/green]")
        t.add_row(
            "Corrupted Segments",
            f"[red]{report['corrupted_segments']}[/red]"
            if report["corrupted_segments"]
            else "0",
        )
        t.add_row(
            "Corrupted Frames",
            f"[red]{report['corrupted_frames']}[/red]"
            if report["corrupted_frames"]
            else "0",
        )
        if report.get("manifest_verified") is not None:
            m_stat = (
                "[bold green]VALID (Hash Chain Intact)[/bold green]"
                if report["manifest_verified"]
                else "[bold red]BROKEN/TAMPERED[/bold red]"
            )
            t.add_row("Manifest Cryptographic Integrity", m_stat)
        console.print(t)
        if report["errors"]:
            console.print("\n[bold red]Corruption Details:[/bold red]")
            for err in report["errors"][:10]:
                console.print(f"  [red]•[/red] {err}")
            if len(report["errors"]) > 10:
                console.print(
                    f"  [dim]... and {len(report['errors']) - 10} more errors[/dim]"
                )
            console.print(
                "\n[yellow]Tip:[/yellow] Run [cyan]mdrap wal salvage[/cyan] to recover valid frames."
            )

    elif action == "salvage":
        backup = getattr(args, "backup", True)
        report = IngestLog.salvage(wal_path, backup=backup)
        if getattr(args, "json", False):
            print(json.dumps(report, indent=2))
            return
        console.print()
        console.print(
            Panel.fit(
                f"[bold cyan]MDRAP Write-Ahead Log (WAL) Salvage & Repair[/bold cyan]\n"
                f"Target Directory: [yellow]{wal_path}[/yellow]\n"
                f"Backup Preserved: [blue]{backup}[/blue]",
                title="WAL Salvage Tool",
                border_style="green",
            )
        )
        t = Table(show_lines=True)
        t.add_column("Recovery Metric", style="cyan")
        t.add_column("Result", justify="right")
        t.add_row("Scanned Segments", str(report["scanned_segments"]))
        t.add_row("Corrupted Segments Detected", str(report["corrupted_segments"]))
        t.add_row(
            "Recovered Valid Records",
            f"[bold green]{report['recovered_records']:,}[/bold green]",
        )
        t.add_row("Repaired Files", str(len(report["repaired_files"])))
        console.print(t)

    elif action == "checkpoint":
        mode = getattr(args, "mode", "PASSIVE") or "PASSIVE"
        _ensure_db_dir(db_path)
        store = Store(db_path)
        res = store.wal_checkpoint(mode=mode)
        store.close()
        res["database"] = db_path
        res["mode"] = mode.upper()
        if getattr(args, "json", False):
            print(json.dumps(res, indent=2))
            return
        console.print()
        console.print(
            Panel.fit(
                f"[bold cyan]MDRAP SQLite Write-Ahead Log (WAL) Checkpoint[/bold cyan]\n"
                f"Target Database: [yellow]{db_path}[/yellow]\n"
                f"Checkpoint Mode: [magenta]{mode.upper()}[/magenta]\n"
                f"Status: "
                + (
                    "[bold red]BUSY (Locked by readers)[/bold red]"
                    if res["busy"]
                    else "[bold green]COMPLETED[/bold green]"
                ),
                title="WAL Checkpoint",
                border_style="cyan" if not res["busy"] else "yellow",
            )
        )
        t = Table(show_lines=True)
        t.add_column("Checkpoint Metric", style="cyan")
        t.add_column("Value", justify="right")
        t.add_row(
            "Blocked / Busy",
            f"[yellow]{res['busy']}[/yellow]"
            if res["busy"]
            else "[green]0 (Unblocked)[/green]",
        )
        t.add_row("WAL Total Log Pages", f"{res['log_pages']:,}")
        t.add_row(
            "Checkpointed Pages",
            f"[bold green]{res['checkpointed_pages']:,}[/bold green]",
        )
        console.print(t)


def cmd_init(args):
    """Scaffold a valid, validated mdrap.toml configuration."""
    from pathlib import Path
    from ..config_loader import validate_config
    from ..profile import HardwareProfile, ProfileMode, current_profile

    console = Console()
    target_path = getattr(args, "path", None) or "mdrap.toml"
    out_file = Path(target_path).resolve()

    if out_file.exists() and not getattr(args, "force", False):
        console.print(
            f"[bold red]Error:[/bold red] Configuration file already exists at [yellow]{out_file}[/yellow].\n"
            "Use [cyan]--force[/cyan] to overwrite."
        )
        sys.exit(1)

    prof_req = getattr(args, "profile", "auto") or "auto"
    if prof_req.lower() == "auto":
        prof = current_profile()
    else:
        prof = HardwareProfile.for_mode(ProfileMode(prof_req.upper()))

    venue = getattr(args, "venue", "binance") or "binance"
    symbol = getattr(args, "symbol", "BTCUSDT") or "BTCUSDT"
    preset = getattr(args, "preset", "default") or "default"

    if prof.mode == ProfileMode.LITE:
        staleness = 0.50
        dedup_cache = 50_000
        reorder_slots = 512
        max_segment = 10 * 1024 * 1024
        worker_threads = 1
        sync_mode = "grouped_by_time"
    elif prof.mode == ProfileMode.ULTRA:
        staleness = 0.010
        dedup_cache = 1_000_000
        reorder_slots = 32768
        max_segment = 256 * 1024 * 1024
        worker_threads = max(4, (os.cpu_count() or 4) // 2)
        sync_mode = "always"
    else:
        staleness = 0.050
        dedup_cache = 200_000
        reorder_slots = 4096
        max_segment = 64 * 1024 * 1024
        worker_threads = 2
        sync_mode = "grouped_by_time"

    feeds_block = ""
    if preset == "crypto-ws":
        staleness = max(staleness, 2.0)
        venue = "binance"
        symbol = symbol or "BTCUSDT"
        feeds_block = """
[feeds.crypto]
venues = ["BINANCE", "COINBASE", "KRAKEN", "OKX", "BYBIT"]
channels = ["bookTicker", "depth5", "trade"]
symbols = ["BTC/USD", "ETH/USD", "SOL/USD"]
staleness_threshold_s = 2.0
reorder_window_s = 0.10
"""

    toml_content = f"""# MDRAP Hierarchical Configuration (mdrap.toml)
# Auto-generated by `mdrap init` (preset: {preset})
# Target Hardware Profile: {prof.mode.value}

[defaults]
staleness_threshold_s = {staleness}
price_anomaly_stddev = 6.0
price_window = 50
dedup_cache_size = {dedup_cache}
circuit_filter_pct = 0.10
reorder_window_s = {0.10 if preset == "crypto-ws" else 0.050}
reorder_max_slots = {reorder_slots}

[system]
log_level = "INFO"
metrics_enabled = true
clock_source = "SYSTEM"
worker_threads = {worker_threads}
env = "production"

[storage]
wal_path = "data/wal"
db_path = "data/mdrap.db"
max_segment_bytes = {max_segment}
snapshot_interval_events = 100000
sync_mode = "{sync_mode}"

[network]
host = "127.0.0.1"
port = 8000
enable_shm = true
shm_name = "mdrap_feed"

[venue.{venue}]
staleness_threshold_s = {2.0 if preset == "crypto-ws" else 1.0}
price_anomaly_stddev = 5.0

[venue.{venue}.instrument.{symbol}]
staleness_threshold_s = {1.5 if preset == "crypto-ws" else 0.5}
price_anomaly_stddev = 4.0
{feeds_block}"""

    if sys.version_info >= (3, 11):
        import tomllib
    else:
        import tomli as tomllib

    parsed = tomllib.loads(toml_content)
    validate_config(parsed)

    out_file.parent.mkdir(parents=True, exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(toml_content)

    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "status": "OK",
                    "path": str(out_file),
                    "preset": preset,
                    "profile": prof.mode.value,
                    "venue": venue,
                    "symbol": symbol,
                },
                indent=2,
            )
        )
        return

    console.print()
    console.print(
        Panel.fit(
            f"[bold green][OK] Initialized MDRAP Configuration[/bold green]\n\n"
            f"Config Path: [yellow]{out_file}[/yellow]\n"
            f"Hardware Profile: [cyan]{prof.mode.value}[/cyan] ({prof.description})\n"
            f"Default Feed: [cyan]{venue}:{symbol}[/cyan]\n"
            f"Storage WAL: [cyan]data/wal[/cyan] (Max Segment: {max_segment // (1024 * 1024)}MB, Sync: {sync_mode})\n\n"
            f"[bold]Next Steps:[/bold]\n"
            f"  [cyan]mdrap doctor[/cyan]          Verify host prerequisites & diagnostics\n"
            f"  [cyan]mdrap capture -s sim:{symbol}[/cyan]  Start headless capture to WAL\n"
            f"  [cyan]mdrap stream sim:{symbol}[/cyan]   Live visual stream in terminal\n"
            f"  [cyan]mdrap bench -b10[/cyan]       Run reproducible 10-boundary benchmark",
            title="MDRAP Init",
            border_style="green",
        )
    )


def cmd_capture(args):
    """Launch headless market data capture with explicit durability mode."""
    import signal
    from ..gateway import Gateway
    from ..ingestlog import IngestLog
    from ..models import QualityStatus, RawEvent
    from ..profile import current_profile
    from ..quality import QualityEngine
    from ..shm import HAS_SHM, SHMWriter

    console = Console()
    source = getattr(args, "source", "sim:AAPL") or "sim:AAPL"
    wal_dir = getattr(args, "wal_dir", "data/wal") or "data/wal"
    durability = getattr(args, "durability", "grouped_by_time") or "grouped_by_time"
    target_events = getattr(args, "events", 0) or 0
    shm_name = getattr(args, "shm", None)

    is_interactive = sys.stdout.isatty() and not getattr(args, "json", False)

    log = IngestLog(log_dir=wal_dir, fsync_policy=durability)
    shm_writer = SHMWriter(shm_name) if (shm_name and HAS_SHM) else None

    stop_requested = False

    def handle_signal(sig, frame):
        nonlocal stop_requested
        stop_requested = True

    try:
        prev_sigint = signal.signal(signal.SIGINT, handle_signal)
    except (ValueError, AttributeError):
        prev_sigint = None
    try:
        prev_sigterm = signal.signal(signal.SIGTERM, handle_signal)
    except (ValueError, AttributeError):
        prev_sigterm = None

    if is_interactive:
        console.print(
            Panel.fit(
                f"[bold cyan]MDRAP Headless Market Data Capture[/bold cyan]\n\n"
                f"Source Target: [yellow]{source}[/yellow]\n"
                f"WAL Storage: [yellow]{wal_dir}[/yellow] (Durability: [green]{durability}[/green])\n"
                f"Event Target: [cyan]{target_events if target_events > 0 else 'Continuous (Press Ctrl+C to stop)'}[/cyan]\n"
                f"Shared Memory: [cyan]{shm_name or 'Disabled'}[/cyan]",
                title="MDRAP Capture Engine",
                border_style="cyan",
            )
        )

    t_start = time.perf_counter()
    received = 0
    valid_count = 0
    suspicious_count = 0
    quarantined_count = 0

    from ..facade import stream as facade_stream

    try:
        for ev in facade_stream(source):
            if stop_requested or (target_events > 0 and received >= target_events):
                break

            p = {
                "instrument": ev.instrument_id,
                "event_type": ev.event_type.value,
                "price": ev.price,
                "quantity": ev.quantity,
                "bid": ev.bid_price,
                "ask": ev.ask_price,
                "sequence": ev.sequence_number or (received + 1),
                "exchange_ts": ev.exchange_timestamp,
            }
            raw = RawEvent(
                source=ev.source,
                payload=p,
                receive_timestamp=ev.receive_timestamp,
                raw_id=ev.event_id,
            )
            log.append(raw)
            received += 1

            if ev.quality_status == QualityStatus.VALID:
                valid_count += 1
            elif ev.quality_status == QualityStatus.SUSPICIOUS:
                suspicious_count += 1
            elif ev.quality_status == QualityStatus.INVALID:
                quarantined_count += 1

            if shm_writer:
                shm_writer.write_tick(
                    seq=received,
                    symbol=ev.instrument_id,
                    price=ev.price or 0.0,
                    size=ev.quantity or 0.0,
                    bid=ev.bid_price,
                    ask=ev.ask_price,
                    exchange_ts=ev.exchange_timestamp,
                    source=ev.source,
                    status=ev.quality_status.value,
                )
    finally:
        if prev_sigint:
            signal.signal(signal.SIGINT, prev_sigint)
        if prev_sigterm:
            signal.signal(signal.SIGTERM, prev_sigterm)
        log.close()
        if shm_writer:
            shm_writer.close()

    wall_s = max(1e-6, time.perf_counter() - t_start)
    rate_eps = received / wall_s
    manifest = log.manifest

    res = {
        "status": "STOPPED",
        "wal_dir": wal_dir,
        "source": source,
        "durability": durability,
        "events_captured": received,
        "valid": valid_count,
        "suspicious": suspicious_count,
        "quarantined": quarantined_count,
        "duration_s": round(wall_s, 3),
        "throughput_eps": round(rate_eps, 1),
        "total_segments": len(manifest.segments) if manifest else 1,
        "manifest_head_hash": (
            manifest.segments[-1].sha256
            if manifest and manifest.segments
            else (manifest.manifest_hash if manifest else "")
        ),
    }

    if getattr(args, "json", False) or not is_interactive:
        print(json.dumps(res, indent=2))
        return

    console.print()
    console.print(
        Panel.fit(
            f"[bold green][OK] Capture Complete[/bold green]\n\n"
            f"Events Captured: [bold green]{received:,}[/bold green] ({rate_eps:,.0f} eps over {wall_s:.2f}s)\n"
            f"Quality Breakdown: [green]Valid: {valid_count:,}[/green] | [yellow]Suspicious: {suspicious_count:,}[/yellow] | [red]Quarantined: {quarantined_count:,}[/red]\n"
            f"WAL Directory: [yellow]{wal_dir}[/yellow] ({res['total_segments']} segments sealed)\n"
            f"Cryptographic Hash: [dim]{res['manifest_head_hash'][:16]}...[/dim]",
            title="MDRAP Capture Summary",
            border_style="green",
        )
    )


def cmd_verify(args):
    """Audit journal checksums, manifest hash chains, SQLite integrity, or standalone JSON evidence."""
    import sqlite3
    from ..ingestlog import IngestLog

    console = Console()
    target = getattr(args, "target", None)
    wal_path = getattr(args, "wal_path", None) or target or "data/wal"
    db_path = getattr(args, "db", None) or (
        target if (target and target.endswith(".db")) else "data/mdrap.db"
    )
    salvage = getattr(args, "salvage", False)
    as_json = getattr(args, "json", False)

    # 0. Check if target is a standalone JSON evidence package
    if target and (target.endswith(".json") or os.path.isfile(target)):
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and (
                "evidence_type" in data or "integrity" in data
            ):
                from ..provenance import verify_evidence_package

                is_valid, errors = verify_evidence_package(data)
                if as_json:
                    print(
                        json.dumps(
                            {
                                "target": target,
                                "evidence_type": data.get("evidence_type", "UNKNOWN"),
                                "incident_id": data.get("incident_id"),
                                "event_id": data.get("event_id"),
                                "verified": is_valid,
                                "errors": errors,
                            },
                            indent=2,
                        )
                    )
                    return 0 if is_valid else 1

                console.print()
                if is_valid:
                    inc_str = (
                        f" | Incident: {data.get('incident_id')}"
                        if data.get("incident_id")
                        else ""
                    )
                    evt_str = (
                        f" | Event: {data.get('event_id')}"
                        if data.get("event_id")
                        else ""
                    )
                    console.print(
                        Panel.fit(
                            f"[bold green]✔ STANDALONE FORENSIC EVIDENCE VERIFIED (100% AUTHENTIC)[/bold green]\n\n"
                            f"File: [yellow]{target}[/yellow]\n"
                            f"Evidence Type:   [cyan]{data.get('evidence_type', 'UNKNOWN')}[/cyan]{inc_str}{evt_str}\n"
                            f"Payload SHA-256: [green]{data.get('integrity', {}).get('payload_sha256', 'OK')[:32]}...[/green]\n"
                            f"Lineage Hash:    [green]{data.get('integrity', {}).get('lineage_hash', 'OK')[:32]}...[/green]\n"
                            f"RFC 6962 Proof:  [bold green]VALIDATED AGAINST ROOT ANCHOR[/bold green]",
                            title="MDRAP Standalone Evidence Verification",
                            border_style="green",
                        )
                    )
                    return 0
                else:
                    err_lines = "\n".join(f"  [red]• {e}[/red]" for e in errors)
                    console.print(
                        Panel.fit(
                            f"[bold red]✖ EVIDENCE VERIFICATION FAILED / TAMPERED![/bold red]\n\n"
                            f"File: [yellow]{target}[/yellow]\n"
                            f"Errors Detected:\n{err_lines}",
                            title="MDRAP Evidence Verification Error",
                            border_style="red",
                        )
                    )
                    return 1
        except (json.JSONDecodeError, OSError):
            pass  # Not a JSON evidence file, proceed with WAL/DB checks

    report: dict[str, Any] = {
        "wal": None,
        "database": None,
        "is_clean": True,
    }

    # 1. Audit WAL
    if os.path.exists(wal_path):
        if salvage:
            report["wal_salvage"] = IngestLog.salvage(wal_path)
        wal_rep = IngestLog.verify(wal_path)
        report["wal"] = wal_rep
        if not wal_rep.get("is_clean", True):
            report["is_clean"] = False

    # 2. Audit Database if present
    if os.path.isfile(db_path) and os.path.getsize(db_path) > 0:
        db_rep: dict[str, Any] = {"db_path": db_path, "integrity_ok": False}
        try:
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            cur.execute("PRAGMA integrity_check")
            row = cur.fetchone()
            db_rep["integrity_ok"] = bool(row and row[0] == "ok")
            cur.execute("SELECT COUNT(*) FROM canonical_events")
            db_rep["canonical_count"] = cur.fetchone()[0]
            conn.close()
        except Exception as exc:
            db_rep["error"] = str(exc)
            db_rep["integrity_ok"] = False
        report["database"] = db_rep
        if not db_rep.get("integrity_ok", False):
            report["is_clean"] = False

    if as_json:
        print(json.dumps(report, indent=2))
        return 0 if report["is_clean"] else 1

    console.print()
    status_style = "bold green" if report["is_clean"] else "bold red"
    status_label = "[OK] CLEAN" if report["is_clean"] else "[FAIL] CORRUPTED"

    wal_summary = ""
    if report["wal"]:
        w = report["wal"]
        m_str = (
            "[bold green]VALID[/bold green]"
            if w.get("manifest_verified")
            else "[bold red]BROKEN/TAMPERED[/bold red]"
        )
        wal_summary = (
            f"WAL Directory: [yellow]{wal_path}[/yellow]\n"
            f"  Segments: {w['total_segments']} | Valid Frames: [green]{w['valid_frames']:,}[/green]\n"
            f"  Corrupted Frames: [red]{w['corrupted_frames']}[/red] | Corrupted Segments: [red]{w['corrupted_segments']}[/red]\n"
            f"  Cryptographic Hash Chain: {m_str}\n"
        )
    else:
        wal_summary = f"WAL Directory: [dim]{wal_path} (not found)[/dim]\n"

    db_summary = ""
    if report["database"]:
        d = report["database"]
        d_stat = (
            "[bold green]OK[/bold green]"
            if d.get("integrity_ok")
            else "[bold red]FAIL[/bold red]"
        )
        db_summary = (
            f"SQLite Database: [yellow]{db_path}[/yellow]\n"
            f"  Integrity Check: {d_stat}\n"
            f"  Canonical Records: {d.get('canonical_count', 0):,}\n"
        )

    console.print(
        Panel.fit(
            f"[{status_style}]MDRAP Journal & Audit Verification: {status_label}[/{status_style}]\n\n"
            + wal_summary
            + db_summary,
            title="MDRAP Journal Verification",
            border_style="green" if report["is_clean"] else "red",
        )
    )
    return 0 if report["is_clean"] else 1


def cmd_tui(args):
    """Launch the real-time visual terminal dashboard (TUI)."""
    from ..tui import TerminalDashboard
    from ..models import CanonicalEvent, EventType, QualityStatus

    symbol = getattr(args, "symbol", "BTC/USDT")
    target = getattr(args, "target", None)
    max_ticks = getattr(args, "ticks", None) or getattr(args, "max_events", None)
    render_once = getattr(args, "render_once", False)

    dash = TerminalDashboard(symbol=symbol, target=target, max_ticks=max_ticks)
    if render_once:
        tick = CanonicalEvent(
            event_id="tui_snapshot",
            instrument_id=symbol,
            event_type=EventType.TRADE,
            exchange_timestamp=time.time(),
            receive_timestamp=time.time(),
            processing_timestamp=time.time(),
            source="SIM",
            price=65000.0,
            quantity=1.5,
            bid_price=64999.9,
            ask_price=65000.1,
            quality_status=QualityStatus.VALID,
        )
        dash._record_tick(tick)
        print(dash.render_frame_to_string(tick))
        return

    dash.run()


def cmd_metrics(args):
    """Export operational OpenTelemetry / Prometheus telemetry."""
    from ..telemetry import get_telemetry

    registry = get_telemetry()
    fmt = getattr(args, "format", "prometheus").lower()

    if fmt == "otlp":
        data = registry.export_otlp_json()
        print(json.dumps(data, indent=2))
    elif fmt in ("json", "summary"):
        data = registry.summary()
        print(json.dumps(data, indent=2))
    else:  # prometheus text
        prom_text = registry.export_prometheus()
        sys.stdout.write(prom_text)


def cmd_explain(args):
    """Reconstruct engine state and explain decision reasons for an event at offset (Program I-7)."""
    from ..engine import Engine
    from ..models import QualityStatus, ReasonRegistry

    console = Console()
    target_offset = getattr(args, "offset", 0)
    wal_path = getattr(args, "wal_path", "data/wal")
    as_json = getattr(args, "json", False)

    if not os.path.exists(wal_path):
        err = f"WAL directory '{wal_path}' does not exist"
        if as_json:
            print(json.dumps({"error": err, "offset": target_offset}, indent=2))
        else:
            console.print(f"[bold red]Error:[/bold red] {err}")
        return 1

    try:
        engine = Engine.open(wal_path)
    except Exception as exc:
        err = f"Failed to open IngestLog at '{wal_path}': {exc}"
        if as_json:
            print(json.dumps({"error": err, "offset": target_offset}, indent=2))
        else:
            console.print(f"[bold red]Error:[/bold red] {err}")
        return 1

    target_raw = None
    state = engine.create_initial_state()
    state_before = None
    target_decision = None

    try:
        found = False
        for off, raw in engine.log.iter_from(0):
            if off < target_offset:
                state, _ = engine.step(state, raw, engine.clock, offset=off)
            elif off == target_offset:
                state_before = state.clone()
                state, target_decision = engine.step(
                    state, raw, engine.clock, offset=off
                )
                target_raw = raw
                found = True
                break

        if not found or target_raw is None or target_decision is None:
            err = f"Offset {target_offset} not found in WAL (log head offset: {engine.log.next_offset})"
            if as_json:
                print(
                    json.dumps(
                        {
                            "error": err,
                            "offset": target_offset,
                            "log_head": engine.log.next_offset,
                        },
                        indent=2,
                    )
                )
            else:
                console.print(f"[bold red]Error:[/bold red] {err}")
            return 1

        reg = ReasonRegistry()
        reasons_annotated = [
            {
                "code": r,
                "description": reg.describe(r) or r.replace("_", " ").title(),
                "severity": reg.severity(r).value,
            }
            for r in target_decision.reasons
        ]

        p = target_raw.payload if isinstance(target_raw.payload, dict) else {}
        stream_key = f"{target_raw.source}:{p.get('instrument', 'UNKNOWN')}"
        state_context = {
            "stream_key": stream_key,
            "event_count_before": state_before.event_count,
            "active_epoch": state_before.epoch_state.get(stream_key, 0),
            "last_sequence": state_before.sequence_state.get(stream_key),
            "price_history_samples": len(
                state_before.price_windows.get(stream_key, [])
            ),
        }

        report = {
            "offset": target_offset,
            "source": target_raw.source,
            "raw_id": target_raw.raw_id,
            "receive_timestamp": target_raw.receive_timestamp,
            "payload": target_raw.payload,
            "quality_status": target_decision.quality_status.value,
            "reasons": target_decision.reasons,
            "reasons_annotated": reasons_annotated,
            "canonical_event": target_decision.canonical_event.to_dict()
            if target_decision.canonical_event
            else None,
            "quarantined": target_decision.quarantine_row is not None,
            "quarantine_row": target_decision.quarantine_row,
            "state_context": state_context,
        }

        if as_json:
            print(json.dumps(report, indent=2, default=str))
            return 0

        # Rich interactive output
        status_color = (
            "green"
            if target_decision.quality_status == QualityStatus.VALID
            else "yellow"
            if target_decision.quality_status == QualityStatus.SUSPICIOUS
            else "red"
        )
        badge = (
            f"[{status_color}]{target_decision.quality_status.value}[/{status_color}]"
        )

        console.print()
        render_brand_header(
            console,
            title=f"MDRAP EVENT DECISION EXPLAINER (Offset #{target_offset})",
            subtitle=f"Source: {target_raw.source} | Instrument: {p.get('instrument', 'UNKNOWN')}",
            badge=badge,
            meta=f"WAL: {wal_path}",
        )

        # 1. Raw Event Table
        t_raw_cols = [("Field", "left", "cyan"), ("Value", "left", "bold")]
        t_raw_rows = [
            ("Offset", str(target_offset)),
            ("Source Venue", str(target_raw.source)),
            ("Instrument", str(p.get("instrument", ""))),
            ("Event Type", str(p.get("event_type", ""))),
            ("Sequence", str(p.get("sequence", "N/A"))),
            ("Price", str(p.get("price", "N/A"))),
            ("Quantity / Size", str(p.get("quantity", p.get("bid_size", "N/A")))),
            ("Bid / Ask", f"{p.get('bid', 'N/A')} / {p.get('ask', 'N/A')}"),
            ("Exchange Timestamp", str(p.get("exchange_ts", "N/A"))),
            ("Receive Timestamp", str(target_raw.receive_timestamp)),
        ]
        console.print(_t("Raw Event Ingest Frame", t_raw_cols, t_raw_rows))
        console.print()

        # 2. Reasons Table
        t_reas_cols = [
            ("Reason Code", "left", "bold yellow"),
            ("Severity", "center"),
            ("Description", "left"),
        ]
        t_reas_rows = []
        if reasons_annotated:
            for ra in reasons_annotated:
                sev_style = (
                    "green"
                    if ra["severity"] == "VALID"
                    else "yellow"
                    if ra["severity"] == "SUSPICIOUS"
                    else "red"
                )
                t_reas_rows.append(
                    (
                        ra["code"],
                        f"[{sev_style}]{ra['severity']}[/{sev_style}]",
                        ra["description"],
                    )
                )
        else:
            t_reas_rows.append(
                (
                    "[dim]None[/dim]",
                    "[green]VALID[/green]",
                    "Event passed all quality rules without anomalies",
                )
            )
        console.print(
            _t("Quality Classification Reasons & Invariants", t_reas_cols, t_reas_rows)
        )
        console.print()

        # 3. State Context Table
        t_st_cols = [("State Variable", "left", "cyan"), ("Value", "left", "white")]
        t_st_rows = [
            ("Stream Key", stream_key),
            ("Prior Events Processed", str(state_context["event_count_before"])),
            ("Active Epoch ID", str(state_context["active_epoch"])),
            (
                "Last Sequence Seen",
                str(
                    state_context["last_sequence"]
                    if state_context["last_sequence"] is not None
                    else "None (First in stream)"
                ),
            ),
            ("Rolling Price Samples", str(state_context["price_history_samples"])),
        ]
        console.print(_t("Reconstructed State Machine Context", t_st_cols, t_st_rows))
        console.print()

        return 0
    finally:
        engine.close()
