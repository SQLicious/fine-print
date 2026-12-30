"""Everything that talks to Databricks."""
import json
import os

from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config

SCHEMA = os.getenv("FINE_PRINT_SCHEMA", "workspace.fine_print")
MODEL = os.getenv("FINE_PRINT_MODEL", "databricks-gpt-oss-120b")


class Store:
    def __init__(self):
        self.cfg, self.w = Config(), WorkspaceClient()
        self.pg = os.getenv("LAKEBASE_ENDPOINT")  # optional: projects/.../branches/.../endpoints/...
        if self.pg:
            self._pg("CREATE TABLE IF NOT EXISTS flags (id bigserial PRIMARY KEY, at timestamptz DEFAULT now(), "
                     "doc_id text, question text, answer text, clause_id int)")

    def query(self, q, **params):
        with sql.connect(server_hostname=self.cfg.host.replace("https://", ""),
                         http_path=f"/sql/1.0/warehouses/{os.environ['WAREHOUSE_ID']}",
                         credentials_provider=lambda: self.cfg.authenticate) as c, c.cursor() as cur:
            cur.execute(q, params or None)
            return [r.asDict() for r in cur.fetchall()] if cur.description else []

    def _pg(self, q, args=()):
        import psycopg
        host = self.w.postgres.get_endpoint(name=self.pg).status.hosts.host
        token = self.w.postgres.generate_database_credential(endpoint=self.pg).token
        with psycopg.connect(host=host, dbname=os.getenv("LAKEBASE_DB", "databricks_postgres"), sslmode="require",
                             user=self.w.current_user.me().user_name, password=token) as c:
            cur = c.execute(q, args)
            return [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()] if cur.description else []

    def load(self):
        clauses = {}
        for r in self.query(f"SELECT * FROM {SCHEMA}.silver_clauses ORDER BY doc_id, clause_id"):
            clauses.setdefault(r["doc_id"], []).append(
                {**r, "boxes": json.loads(r["boxes"]), "words": json.loads(r["words"])})
        pages = {(r["doc_id"], r["page"]): r["image_uri"] for r in self.query(f"SELECT * FROM {SCHEMA}.silver_pages")}
        return clauses, pages, self.query(f"SELECT * FROM {SCHEMA}.gold_terms")

    def ask(self, prompt):
        return self.query(f"SELECT ai_query('{MODEL}', :p) AS a", p=prompt)[0]["a"]

    def image(self, uri):
        return self.w.files.download(uri.replace("dbfs:", "")).contents.read()

    def add_flag(self, doc_id, question, answer, clause_id):
        if self.pg:
            self._pg("INSERT INTO flags (doc_id, question, answer, clause_id) VALUES (%s,%s,%s,%s)",
                     (doc_id, question, answer, clause_id))
        else:
            self.query(f"INSERT INTO {SCHEMA}.flags SELECT current_timestamp(), :d, :q, :a, CAST(:c AS INT)",
                       d=doc_id, q=question, a=answer, c=clause_id)

    def flags(self):
        q = "SELECT doc_id, question, answer FROM {} ORDER BY at DESC LIMIT 20"
        return self._pg(q.format("flags")) if self.pg else self.query(q.format(f"{SCHEMA}.flags"))
