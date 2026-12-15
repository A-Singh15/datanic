-- Governed Datanic tools. Run as the catalog owner or a delegated deployment principal.
CREATE CATALOG IF NOT EXISTS datanic;
CREATE SCHEMA IF NOT EXISTS datanic.tools;

CREATE OR REPLACE FUNCTION datanic.tools.get_node_telemetry(
  node_id STRING COMMENT 'Exact operational node identifier, for example node-003',
  lookback_minutes INT COMMENT 'Observation window in minutes from 1 through 1440'
)
RETURNS TABLE (
  node_id STRING,
  event_ts TIMESTAMP,
  cpu_pct DOUBLE,
  memory_pct DOUBLE,
  error_rate DOUBLE,
  healthy INT
)
COMMENT 'Returns recent metrics for one node. Unity Catalog row filters and column masks are enforced for the invoking principal.'
RETURN
  SELECT node_id, event_ts, cpu_pct, memory_pct, error_rate, healthy
  FROM datanic.core.system_telemetry
  WHERE system_telemetry.node_id = get_node_telemetry.node_id
    AND event_ts >= current_timestamp() - make_interval(0, 0, 0, 0, 0, lookback_minutes, 0)
  ORDER BY event_ts DESC;

CREATE OR REPLACE FUNCTION datanic.tools.lookup_recent_incidents(
  asset_id STRING COMMENT 'Asset or node identifier used to find related incidents',
  max_results INT COMMENT 'Maximum number of incidents to return, between 1 and 50'
)
RETURNS TABLE (
  ticket_id STRING,
  asset_id STRING,
  severity STRING,
  summary STRING,
  resolution STRING,
  created_at TIMESTAMP,
  status STRING
)
COMMENT 'Returns governed incident history for an asset, newest first.'
RETURN
  SELECT ticket_id, asset_id, severity, summary, resolution, created_at, status
  FROM datanic.core.incident_tickets
  WHERE incident_tickets.asset_id = lookup_recent_incidents.asset_id
  ORDER BY created_at DESC
  LIMIT least(greatest(max_results, 1), 50);

CREATE OR REPLACE FUNCTION datanic.tools.create_escalation_ticket(
  node_id STRING COMMENT 'Node or asset requiring escalation',
  severity STRING COMMENT 'Validated severity: SEV-1, SEV-2, SEV-3, or SEV-4',
  summary STRING COMMENT 'PII-free operational summary, at most 500 characters',
  requested_by STRING COMMENT 'Workspace principal requesting the governed action'
)
RETURNS STRUCT<ticket_id: STRING, node_id: STRING, severity: STRING, summary: STRING,
               requested_by: STRING, status: STRING, created_at: TIMESTAMP>
COMMENT 'Validates and emits a governed escalation command. The workflow consumer persists the command to the enterprise ticket system.'
RETURN CASE
  WHEN severity NOT IN ('SEV-1', 'SEV-2', 'SEV-3', 'SEV-4')
    THEN raise_error('severity must be SEV-1 through SEV-4')
  WHEN length(trim(summary)) < 5 OR length(summary) > 500
    THEN raise_error('summary must contain 5 through 500 characters')
  ELSE named_struct(
    'ticket_id', concat('ESC-', upper(substr(replace(uuid(), '-', ''), 1, 12))),
    'node_id', node_id,
    'severity', severity,
    'summary', summary,
    'requested_by', requested_by,
    'status', 'OPEN',
    'created_at', current_timestamp()
  )
END;

GRANT USE CATALOG ON CATALOG datanic TO `datanic-operators`;
GRANT USE SCHEMA ON SCHEMA datanic.tools TO `datanic-operators`;
GRANT EXECUTE ON FUNCTION datanic.tools.get_node_telemetry TO `datanic-operators`;
GRANT EXECUTE ON FUNCTION datanic.tools.lookup_recent_incidents TO `datanic-operators`;
GRANT EXECUTE ON FUNCTION datanic.tools.create_escalation_ticket TO `datanic-operators`;
