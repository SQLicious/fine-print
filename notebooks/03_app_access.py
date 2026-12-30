# Databricks notebook source
# MAGIC %md
# MAGIC # Give the app access
# MAGIC Create the app first. Copy its service principal client ID from the app's **Authorization** tab into the box at the top, then run.
# MAGIC The app can read the tables and page images, and add rows to `flags`. Nothing else.

# COMMAND ----------

import re
dbutils.widgets.text("client_id", "")
sp = dbutils.widgets.get("client_id").strip()
assert re.fullmatch(r"[0-9a-fA-F-]{36}", sp), "Paste the app's client ID in the box at the top"
S = "workspace.fine_print"
for g in ("USE CATALOG ON CATALOG workspace", f"USE SCHEMA ON SCHEMA {S}", f"READ VOLUME ON VOLUME {S}.pages", f"MODIFY ON TABLE {S}.flags",
          *(f"SELECT ON TABLE {S}.{t}" for t in ("silver_clauses", "silver_pages", "gold_terms", "flags"))):
    spark.sql(f"GRANT {g} TO `{sp}`")
print("Done. Redeploy the app.")
