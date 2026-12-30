# Databricks notebook source
# MAGIC %md
# MAGIC # Fine Print: PDFs to governed tables
# MAGIC Upload agreements to `/Volumes/workspace/fine_print/raw`, then Run all.
# MAGIC Finished PDFs are skipped, so rerun it whenever you add more.
# MAGIC Start with **3 PDFs**, check the results, then add the rest.

# COMMAND ----------

import json, os, re, sys
sys.path.append(os.path.abspath("../app"))
import core
from pyspark.sql.functions import expr

S, MODEL, MAX_NEW = "workspace.fine_print", "databricks-gpt-oss-120b", 5   # MAX_NEW protects the daily quota
RAW, PAGES = "/Volumes/workspace/fine_print/raw", "/Volumes/workspace/fine_print/pages"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {S}")
for v in ("raw", "pages", "labels"):
    spark.sql(f"CREATE VOLUME IF NOT EXISTS {S}.{v}")
spark.sql(f"CREATE TABLE IF NOT EXISTS {S}.bronze_parsed (doc_id STRING, path STRING, parsed_json STRING, parsed_at TIMESTAMP)")
spark.sql(f"CREATE TABLE IF NOT EXISTS {S}.silver_clauses (doc_id STRING, clause_id INT, page INT, kind STRING, text STRING, boxes STRING, words STRING)")
spark.sql(f"CREATE TABLE IF NOT EXISTS {S}.silver_pages (doc_id STRING, page INT, image_uri STRING)")
spark.sql(f"""CREATE TABLE IF NOT EXISTS {S}.gold_terms (
  doc_id STRING COMMENT 'Agreement id, from the file name', issuer STRING COMMENT 'Bank that issues the card',
  card STRING COMMENT 'Card name', term STRING COMMENT 'Which term, such as late_fee or purchase_apr',
  value DOUBLE COMMENT 'Number for the term: percent, dollars, days or months. Null when the agreement does not say',
  clause_id INT COMMENT 'Clause that supports the value', quote STRING COMMENT 'Exact words from the clause',
  verified BOOLEAN COMMENT 'True when code found the quote and the number in the clause')
  COMMENT 'One row per agreement and term, extracted from public credit card agreements'""")
spark.sql(f"CREATE TABLE IF NOT EXISTS {S}.flags (at TIMESTAMP, doc_id STRING, question STRING, answer STRING, clause_id INT)")

def doc_id(path):
    return re.sub(r"[^a-z0-9]+", "-", path.split("/")[-1].lower().removesuffix(".pdf")).strip("-")[:80]

def ids(table):
    return {r.doc_id for r in spark.sql(f"SELECT DISTINCT doc_id FROM {S}.{table}").collect()}

# COMMAND ----------

# MAGIC %md ## Bronze: parse each PDF once

# COMMAND ----------

have = ids("bronze_parsed")
files = sorted(f.path.replace("dbfs:", "") for f in dbutils.fs.ls(RAW) if f.name.lower().endswith(".pdf"))
todo = [p for p in files if doc_id(p) not in have]
print(f"{len(files)} PDFs, {len(have)} already parsed, doing {min(len(todo), MAX_NEW)} now")

for p in todo[:MAX_NEW]:
    d = doc_id(p)
    (spark.read.format("binaryFile").load(p)
        .withColumn("parsed", expr(f"""ai_parse_document(content, map('version','2.0','enableWordBoxes','true',
             'imageOutputPath','{PAGES}/{d}','descriptionElementTypes',''))"""))
        .selectExpr(f"'{d}' AS doc_id", "path", "to_json(parsed) AS parsed_json", "current_timestamp() AS parsed_at")
        .write.mode("append").saveAsTable(f"{S}.bronze_parsed"))
    print("parsed", d)

# COMMAND ----------

# MAGIC %md ## Silver: clauses with their position on the page

# COMMAND ----------

done = ids("silver_clauses")
for r in spark.table(f"{S}.bronze_parsed").collect():
    if r.doc_id in done:
        continue
    pages, clauses = core.parse_doc(r.parsed_json)
    if not clauses:
        print("SKIPPED, no text found:", r.doc_id); continue
    spark.createDataFrame([(r.doc_id, k, v) for k, v in pages.items()], "doc_id string, page int, image_uri string"
        ).write.mode("append").saveAsTable(f"{S}.silver_pages")
    spark.createDataFrame([(r.doc_id, c["clause_id"], c["page"], c["kind"], c["text"], json.dumps(c["boxes"]), json.dumps(c["words"]))
        for c in clauses], "doc_id string, clause_id int, page int, kind string, text string, boxes string, words string"
        ).write.mode("append").saveAsTable(f"{S}.silver_clauses")
    print(r.doc_id, len(clauses), "clauses")

# COMMAND ----------

# MAGIC %md ## Gold: ten terms per agreement, each checked against its clause

# COMMAND ----------

def ask(prompt):
    return spark.createDataFrame([(prompt,)], "p string").selectExpr(f"ai_query('{MODEL}', p) AS a").first().a

done = ids("gold_terms")
for r in spark.table(f"{S}.bronze_parsed").collect():
    if r.doc_id in done or r.doc_id not in ids("silver_clauses"):
        continue
    clauses = core.parse_doc(r.parsed_json)[1]
    rows = core.read_terms(r.doc_id, ask(core.terms_prompt(clauses)), clauses)
    if all(x[4] is None for x in rows):
        print("NOTHING EXTRACTED, will retry next run:", r.doc_id); continue
    spark.createDataFrame(rows, "doc_id string, issuer string, card string, term string, value double, clause_id int, quote string, verified boolean"
        ).write.mode("append").saveAsTable(f"{S}.gold_terms")
    print(r.doc_id, sum(x[7] for x in rows), "of", len(rows), "terms verified")

display(spark.table(f"{S}.gold_terms"))
