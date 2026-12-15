-- Datanic production observability queries.

-- P50/P95 end-to-end trace latency.
SELECT
  date_trunc('hour', timestamp) AS hour,
  percentile_approx(execution_duration_ms, 0.50) AS p50_latency_ms,
  percentile_approx(execution_duration_ms, 0.95) AS p95_latency_ms,
  count(*) AS trace_count
FROM datanic.observability.datanic_oai_trace_unified
WHERE timestamp >= current_timestamp() - INTERVAL 7 DAYS
GROUP BY 1
ORDER BY 1 DESC;

-- P50/P95 child-span latency by span type.
SELECT
  span_type,
  percentile_approx((end_time_unix_nano - start_time_unix_nano) / 1000000.0, 0.50) AS p50_ms,
  percentile_approx((end_time_unix_nano - start_time_unix_nano) / 1000000.0, 0.95) AS p95_ms,
  count(*) AS span_count
FROM datanic.observability.datanic_oai_otel_spans
WHERE start_time_unix_nano >= (unix_timestamp(current_timestamp() - INTERVAL 7 DAYS) * 1000000000)
GROUP BY span_type
ORDER BY p95_ms DESC;

-- Tool failure rate by tool name.
SELECT
  attributes['mlflow.spanFunctionName'] AS tool_name,
  count_if(status_code = 'ERROR') AS failures,
  count(*) AS calls,
  round(100.0 * count_if(status_code = 'ERROR') / count(*), 2) AS failure_rate_pct
FROM datanic.observability.datanic_oai_otel_spans
WHERE span_type = 'TOOL'
GROUP BY 1
ORDER BY failure_rate_pct DESC, calls DESC;

-- Supervisor handoff frequency.
SELECT
  attributes['agent.handoff.target'] AS handoff_target,
  count(*) AS handoff_count
FROM datanic.observability.datanic_oai_otel_spans
WHERE attributes['agent.handoff.target'] IS NOT NULL
GROUP BY 1
ORDER BY handoff_count DESC;

-- Token volume and estimated spend by principal and model service.
SELECT
  usage_date,
  identity_metadata.run_as AS principal,
  model_service_name,
  sum(input_tokens) AS input_tokens,
  sum(output_tokens) AS output_tokens,
  sum(estimated_cost_usd) AS estimated_cost_usd
FROM system.ai_gateway.usage
WHERE usage_date >= current_date() - INTERVAL 30 DAYS
GROUP BY 1, 2, 3
ORDER BY usage_date DESC, estimated_cost_usd DESC;

-- Fallback triggers and retryable gateway errors.
SELECT
  date_trunc('hour', event_time) AS hour,
  count_if(fallback_model_service_name IS NOT NULL) AS fallback_triggers,
  count_if(status_code = 429) AS rate_limited_requests,
  count_if(status_code BETWEEN 500 AND 599) AS server_errors,
  count(*) AS total_requests
FROM system.ai_gateway.usage
WHERE event_time >= current_timestamp() - INTERVAL 7 DAYS
GROUP BY 1
ORDER BY 1 DESC;

-- ONLINE JUDGES (run as Python in a Databricks notebook):
-- from mlflow.genai.scorers import RelevanceToQuery, Safety, ScorerSamplingConfig
-- sampling = ScorerSamplingConfig(sample_rate=0.10)
-- RelevanceToQuery(name="online_relevance", model="databricks").start(sampling_config=sampling)
-- Safety(name="online_safety", model="databricks").start(sampling_config=sampling)
-- Code-based scorers remain in the offline suite; managed online evaluation supports LLM judges.
