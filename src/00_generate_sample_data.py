"""Generate Datanic runbook PDFs and seed the lakehouse demonstration tables."""

from __future__ import annotations

import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

CATALOG = os.getenv("DATANIC_CATALOG", "datanic")
SCHEMA = os.getenv("DATANIC_SCHEMA", "core")
VOLUME = os.getenv("DATANIC_VOLUME", "runbooks")
VOLUME_PATH = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"

RUNBOOKS: list[dict[str, Any]] = [
    {
        "id": "RB-NODE-001",
        "title": "Compute Node Saturation and Recovery",
        "sections": [
            ("1. Scope and safety", "Use this procedure when CPU exceeds 90% for ten minutes. Never restart more than one replica per availability zone at a time."),
            ("2. Diagnosis", "Confirm CPU, memory pressure, queue depth, and the last deployment. Error E101 indicates scheduler starvation; E102 indicates runaway memory allocation."),
            ("3. Remediation", "Drain the node, preserve a diagnostic snapshot, restart the affected worker, and verify queue depth returns below 100 within fifteen minutes."),
            ("4. Escalation", "Escalate as SEV-2 when two nodes are unavailable and as SEV-1 when five nodes or data loss are observed."),
        ],
        "codes": [("E101", "Scheduler starvation", "Drain and rebalance"), ("E102", "Memory runaway", "Capture heap, then restart"), ("E109", "Thermal throttling", "Move workload and inspect cooling")],
    },
    {
        "id": "RB-STREAM-002",
        "title": "Streaming Lag and Checkpoint Recovery",
        "sections": [
            ("1. Scope and safety", "Use for consumer lag or failed structured streaming checkpoints. Preserve the checkpoint before any repair."),
            ("2. Diagnosis", "Compare input rate, processing rate, state-store size, and source throttling. S201 denotes stale offsets; S205 denotes a corrupted state snapshot."),
            ("3. Remediation", "Scale consumers first. For S201, validate offsets and resume. For S205, clone the checkpoint, restore the last valid state, and replay idempotently."),
            ("4. Validation", "Lag must decrease for three consecutive intervals and output reconciliation must show zero missing business keys."),
        ],
        "codes": [("S201", "Stale source offset", "Validate and resume offset"), ("S205", "State snapshot corrupt", "Restore cloned checkpoint"), ("S212", "Source throttled", "Request quota or reduce rate")],
    },
    {
        "id": "RB-QUALITY-003",
        "title": "Data Quality Quarantine and Rollback",
        "sections": [
            ("1. Scope and safety", "Use when quality checks detect schema drift, null spikes, or duplicate keys. Do not delete the source batch."),
            ("2. Containment", "Pause downstream publication, tag the affected Delta version, and copy suspect records to the governed quarantine table."),
            ("3. Repair", "Correct the producer or transformation, replay into a staging target, and compare counts, keys, and checksums before promotion."),
            ("4. Communication", "Notify the data owner for Q301 and the privacy officer for Q309. Any confirmed sensitive-data leak is SEV-1."),
        ],
        "codes": [("Q301", "Schema drift", "Quarantine and coordinate owner"), ("Q305", "Duplicate key spike", "Deduplicate in staging"), ("Q309", "Sensitive field exposed", "Revoke access and notify privacy")],
    },
]


def _build_pdf(path: Path, runbook: dict[str, Any]) -> None:
    """Render one multi-page runbook containing sections and an error matrix."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    story: list[Any] = [
        Paragraph(f"{runbook['id']} — {runbook['title']}", styles["Title"]),
        Spacer(1, 0.25 * inch),
        Paragraph("Owner: Site Reliability Engineering | Review cadence: quarterly", styles["Normal"]),
    ]
    for index, (heading, body) in enumerate(runbook["sections"]):
        story.extend([PageBreak(), Paragraph(heading, styles["Heading1"]), Spacer(1, 0.1 * inch)])
        story.append(Paragraph(body, styles["BodyText"]))
        story.append(Spacer(1, 0.2 * inch))
        checks = [
            ["Step", "Operator check", "Expected result"],
            ["1", "Record incident and node identifiers", "Audit context is complete"],
            ["2", "Apply the least disruptive action", "Blast radius is contained"],
            ["3", "Observe for 15 minutes", "Health metrics remain stable"],
        ]
        table = Table(checks, colWidths=[0.6 * inch, 3.0 * inch, 2.6 * inch])
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#243B53")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(table)
        if index == len(runbook["sections"]) - 1:
            story.extend([Spacer(1, 0.3 * inch), Paragraph("Error-code matrix", styles["Heading2"])])
            matrix = [["Code", "Meaning", "Required action"], *runbook["codes"]]
            code_table = Table(matrix, colWidths=[0.9 * inch, 2.4 * inch, 2.9 * inch])
            code_table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#007A5A")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(code_table)

    def footer(canvas: Any, document: Any) -> None:
        canvas.saveState()
        canvas.drawString(0.7 * inch, 0.45 * inch, runbook["id"])
        canvas.drawRightString(7.8 * inch, 0.45 * inch, f"Page {document.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(path), pagesize=letter).build(story, onFirstPage=footer, onLaterPages=footer)


def generate_pdfs(output_dir: str = VOLUME_PATH) -> list[str]:
    """Create all sample PDFs and return their paths."""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for runbook in RUNBOOKS:
        path = target / f"{runbook['id']}.pdf"
        _build_pdf(path, runbook)
        paths.append(str(path))
    return paths


def seed_delta_tables(spark: Any) -> None:
    """Create and populate telemetry and incident Delta tables with deterministic data."""
    from pyspark.sql import functions as F

    spark.sql(f"CREATE CATALOG IF NOT EXISTS {CATALOG}")
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.tools")
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.models")
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.observability")
    spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.{VOLUME}")
    rng = random.Random(42)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    telemetry = []
    for node_number in range(1, 9):
        node = f"node-{node_number:03d}"
        for offset in range(72):
            timestamp = now - timedelta(minutes=5 * offset)
            degraded = node_number in {3, 7} and offset < 10
            telemetry.append(
                (
                    node,
                    timestamp,
                    round(rng.uniform(35, 75) + (25 if degraded else 0), 2),
                    round(rng.uniform(40, 78), 2),
                    round(rng.uniform(0.001, 0.025) + (0.12 if degraded else 0), 4),
                    0 if degraded and offset < 3 else 1,
                )
            )
    columns = ["node_id", "event_ts", "cpu_pct", "memory_pct", "error_rate", "healthy"]
    (spark.createDataFrame(telemetry, columns).withColumn("event_date", F.to_date("event_ts")).write.mode("overwrite").format("delta").partitionBy("event_date").saveAsTable(f"{CATALOG}.{SCHEMA}.system_telemetry"))

    incidents = [
        ("INC-1001", "node-003", "SEV-2", "E101 scheduler starvation", "Drained node and rebalanced workload", now - timedelta(days=14), "RESOLVED"),
        ("INC-1002", "stream-east", "SEV-3", "S201 stale offsets", "Validated offsets and resumed stream", now - timedelta(days=9), "RESOLVED"),
        ("INC-1003", "quality-orders", "SEV-2", "Q301 schema drift", "Quarantined batch and corrected producer", now - timedelta(days=4), "RESOLVED"),
        ("INC-1004", "node-007", "SEV-2", "Elevated errors under investigation", "Escalated to on-call", now - timedelta(hours=2), "OPEN"),
    ]
    incident_columns = ["ticket_id", "asset_id", "severity", "summary", "resolution", "created_at", "status"]
    spark.createDataFrame(incidents, incident_columns).write.mode("overwrite").format("delta").saveAsTable(f"{CATALOG}.{SCHEMA}.incident_tickets")


def main() -> None:
    """Run data generation inside a Databricks notebook or Spark-enabled job."""
    try:
        active_spark = spark  # type: ignore[name-defined]
    except NameError as exc:
        raise RuntimeError("Run this script on Databricks where a Spark session is available") from exc
    active_spark.sql(f"CREATE CATALOG IF NOT EXISTS {CATALOG}")
    active_spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
    active_spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.tools")
    active_spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.models")
    active_spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.observability")
    active_spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.{VOLUME}")
    generated = generate_pdfs()
    seed_delta_tables(active_spark)
    print({"pdfs": generated, "telemetry": f"{CATALOG}.{SCHEMA}.system_telemetry", "incidents": f"{CATALOG}.{SCHEMA}.incident_tickets"})


if __name__ == "__main__":
    main()
