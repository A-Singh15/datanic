"""Parse runbooks, create the AI Search index, and initialize Lakebase state."""

from __future__ import annotations

import os
from typing import Any

CATALOG = os.getenv("DATANIC_CATALOG", "datanic")
SCHEMA = os.getenv("DATANIC_SCHEMA", "core")
VOLUME_PATH = f"/Volumes/{CATALOG}/{SCHEMA}/runbooks"
PARSED_TABLE = f"{CATALOG}.{SCHEMA}.parsed_docs"
INDEX_NAME = f"{CATALOG}.{SCHEMA}.runbooks_index"
SEARCH_ENDPOINT = os.getenv("DATANIC_SEARCH_ENDPOINT", "datanic-search")
EMBEDDING_ENDPOINT = os.getenv("DATANIC_EMBEDDING_ENDPOINT", "databricks-gte-large-en")


def parse_documents(spark: Any) -> None:
    """Use ai_parse_document v2 and flatten document elements into citable chunks."""
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
    spark.sql(
        f"""
        CREATE OR REPLACE TABLE {PARSED_TABLE}
        TBLPROPERTIES (delta.enableChangeDataFeed = true)
        AS
        WITH parsed AS (
          SELECT path,
                 ai_parse_document(content, map('version', '2.0')) AS payload
          FROM READ_FILES('{VOLUME_PATH}/*.pdf', format => 'binaryFile')
        ), elements AS (
          SELECT path, element.pos AS element_position, element.value AS element
          FROM parsed,
          LATERAL variant_explode(payload:document:elements) AS element
        )
        SELECT
          sha2(concat(path, ':', cast(element_position AS STRING)), 256) AS chunk_id,
          regexp_extract(path, '([^/]+)\\.pdf$', 1) AS doc_id,
          coalesce(
            element:section_header::STRING,
            element:content:section_header::STRING,
            'Unsectioned'
          ) AS section_title,
          coalesce(element:page_number::INT, element:page_id::INT + 1, 1) AS page_number,
          coalesce(element:content::STRING, element:text::STRING) AS chunk_text,
          path AS source_path
        FROM elements
        WHERE coalesce(element:content::STRING, element:text::STRING) IS NOT NULL
        """
    )


def provision_search_index() -> None:
    """Create or synchronize the Delta Sync AI Search index."""
    try:
        from databricks.vector_search.client import VectorSearchClient as SearchClient
    except ImportError:
        from databricks.sdk import WorkspaceClient

        client: Any = WorkspaceClient().vector_search_indexes
        try:
            client.get_index(INDEX_NAME)
        except Exception:
            client.create_index(name=INDEX_NAME, endpoint_name=SEARCH_ENDPOINT, primary_key="chunk_id", index_type="DELTA_SYNC", delta_sync_index_spec={"source_table": PARSED_TABLE, "pipeline_type": "TRIGGERED", "embedding_source_columns": [{"name": "chunk_text", "embedding_model_endpoint_name": EMBEDDING_ENDPOINT}]})
        return

    client = SearchClient(disable_notice=True)
    try:
        index = client.get_index(endpoint_name=SEARCH_ENDPOINT, index_name=INDEX_NAME)
        index.sync()
    except Exception:
        client.create_delta_sync_index(endpoint_name=SEARCH_ENDPOINT, index_name=INDEX_NAME, source_table_name=PARSED_TABLE, pipeline_type="TRIGGERED", primary_key="chunk_id", embedding_source_column="chunk_text", embedding_model_endpoint_name=EMBEDDING_ENDPOINT)


def initialize_lakebase() -> bool:
    """Create low-latency session and durable memory tables using OAuth credentials."""
    if not os.getenv("PGHOST"):
        print("PGHOST is not set; bind a Lakebase resource to initialize state tables.")
        return False
    import psycopg
    from databricks.sdk import WorkspaceClient

    password = os.getenv("PGPASSWORD")
    endpoint = os.getenv("ENDPOINT_NAME")
    if not password and endpoint:
        password = WorkspaceClient().postgres.generate_database_credential(endpoint=endpoint).token
    connection = psycopg.connect(host=os.environ["PGHOST"], port=os.getenv("PGPORT", "5432"), dbname=os.getenv("PGDATABASE", "databricks_postgres"), user=os.environ["PGUSER"], password=password, sslmode=os.getenv("PGSSLMODE", "require"))
    with connection, connection.cursor() as cursor:
        cursor.execute("""CREATE TABLE IF NOT EXISTS datanic_sessions (conversation_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, state JSONB NOT NULL DEFAULT '{}'::jsonb, updated_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        cursor.execute("""CREATE TABLE IF NOT EXISTS datanic_memory (memory_id BIGSERIAL PRIMARY KEY, user_id TEXT NOT NULL, incident_id TEXT, memory_text TEXT NOT NULL, attributes JSONB NOT NULL DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
        cursor.execute("CREATE INDEX IF NOT EXISTS datanic_memory_user_incident_idx ON datanic_memory (user_id, incident_id, created_at DESC)")
    return True


GENIE_AGENT_CONFIGURATION = {
    "name": "datanic-operations-genie",
    "description": "Natural-language analysis of Datanic telemetry and runbooks",
    "data_sources": [f"{CATALOG}.{SCHEMA}.system_telemetry", VOLUME_PATH],
    "execution_identity": "on_behalf_of_user",
    "author_compute_delegation": True,
    "governance": "End-user Unity Catalog row filters, column masks, and grants apply.",
}


def main() -> None:
    """Execute ingestion and infrastructure initialization on Databricks."""
    try:
        active_spark = spark  # type: ignore[name-defined]
    except NameError as exc:
        raise RuntimeError("Run this script on Databricks where a Spark session is available") from exc
    parse_documents(active_spark)
    provision_search_index()
    initialize_lakebase()
    print({"parsed_table": PARSED_TABLE, "index": INDEX_NAME, "genie": GENIE_AGENT_CONFIGURATION})


if __name__ == "__main__":
    main()
