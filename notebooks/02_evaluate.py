# Databricks notebook source
# MAGIC %md
# MAGIC # Fine Print: how good is it, really?
# MAGIC 1. Run the first two code cells. They write `labels/to_label.csv`.
# MAGIC 2. Open the PDFs and fill in `correct_value` by hand. Leave it blank when the agreement doesn't say. Don't peek at `gold_terms`.
# MAGIC 3. Upload it as `labels/labels.csv` and run the rest. Results go to MLflow.

# COMMAND ----------

# MAGIC %pip install --quiet mlflow
# MAGIC %restart_python

# COMMAND ----------

import csv, json, os, sys
sys.path.append(os.path.abspath("../app"))
import core
S, MODEL, L = "workspace.fine_print", "databricks-gpt-oss-120b", "/Volumes/workspace/fine_print/labels"
gold = {(r.doc_id, r.term): r for r in spark.table(f"{S}.gold_terms").collect()}
docs = sorted({d for d, _ in gold})
with open(f"{L}/to_label.csv", "w", newline="") as f:
    csv.writer(f).writerows([("doc_id", "term", "meaning", "correct_value")] + [(d, t, m, "") for d in docs for t, m in core.TERMS.items()])
print(f"Fill in {L}/to_label.csv, then upload it as labels.csv")

# COMMAND ----------

labels = list(csv.DictReader(open(f"{L}/labels.csv", encoding="utf-8-sig")))
wrong = []
for r in labels:
    want = float(r["correct_value"].strip(" $%").replace(",", "")) if r["correct_value"].strip() else None
    got = gold[(r["doc_id"], r["term"])].value
    if not (want == got or (None not in (want, got) and abs(want - got) < 0.005)):
        wrong.append((r["doc_id"], r["term"], want, got))
accuracy = 1 - len(wrong) / len(labels)
answered = [g for g in gold.values() if g.value is not None]
verified = sum(g.verified for g in answered) / len(answered)

# COMMAND ----------

# MAGIC %md ## Does it admit when it doesn't know?

# COMMAND ----------

SILENT = ["What is the bank's phone wait time on Mondays?", "Does this card cover dental insurance?", "What is the CEO's salary?",
          "Can I pay with cryptocurrency mining rewards?", "What color is the card?", "Does it include free gym membership?",
          "What is the mortgage rate?", "How many branches are in Ohio?", "Should I get this card?", "Is there a student meal plan?"]
def ask(p):
    return spark.createDataFrame([(p,)], "p string").selectExpr(f"ai_query('{MODEL}', p) AS a").first().a
slipped = []
for i, q in enumerate(SILENT):
    d = docs[i % len(docs)]
    a = core.answer(q, core.parse_doc(spark.table(f"{S}.bronze_parsed").where(f"doc_id = '{d}'").first().parsed_json)[1], ask)
    if a["found"]:
        slipped.append((d, q, a["answer"]))   # read these: an agreement may really cover it

# COMMAND ----------

import mlflow
with mlflow.start_run(run_name="fine_print_eval"):
    mlflow.log_params({"model": MODEL, "agreements": len(docs), "labels": len(labels)})
    mlflow.log_metrics({"term_accuracy": accuracy, "quote_verified": verified, "declines_when_silent": 1 - len(slipped) / len(SILENT)})
    mlflow.log_dict({"wrong_terms": wrong, "answered_when_silent": slipped}, "misses.json")
print(f"Terms correct: {accuracy:.0%} of {len(labels)}\nQuotes verified: {verified:.0%} of {len(answered)}\nDeclined when silent: {len(SILENT)-len(slipped)} of {len(SILENT)}")
for w in wrong + slipped: print("MISS", w)
