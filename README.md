# Fine Print

Ask a credit card agreement a question and see the exact words that answer it, highlighted on the page.

> **Status:** the code is written and 9 local tests pass using a stand-in model. It hasn't run on real agreements in Databricks yet.

Built for Databricks Free Edition with public agreements from the [CFPB database](https://www.consumerfinance.gov/credit-cards/agreements/). For learning only, not financial advice.

## The idea

A model can invent a quote. So the model only names a clause and copies the words it relied on. Code then looks for those words on the page and checks that every number in the answer appears in the clause. If either check fails, the app says so.

This catches made-up quotes and numbers. It does not catch a real quote that is misread, which is why there is a "This looks wrong" button.

## How it works

| Layer | What happens |
|---|---|
| Volume `raw` | PDFs land here |
| `bronze_parsed` | `ai_parse_document` output with a box for every word |
| `silver_clauses`, `silver_pages` | Clauses with positions, and page images |
| `gold_terms` | Ten terms per agreement, each checked against its clause |
| App | FastAPI on Databricks Apps. Flags go to Delta, or to Lakebase if switched on |
| Evaluation | Hand-made labels, scored in MLflow |

## Set it up

Needs Python 3.10 or later and the [Databricks CLI](https://docs.databricks.com/dev-tools/cli/install.html).

1. Unzip, open a terminal in this folder, and sign in to your **personal** workspace:
   ```
   databricks auth login --host https://YOUR-WORKSPACE.cloud.databricks.com
   databricks workspace import-dir . /Workspace/Users/YOUR-EMAIL/fine-print
   ```
2. Run `notebooks/00_first_hour_check`. It creates the schema and volume, and tells you where to upload a PDF.
3. Upload 3 agreements to the `raw` volume and run `notebooks/01_build`.
4. In Databricks, create a custom app called `fine-print`. Add your SQL warehouse as a resource with the key `sql-warehouse` and permission **Can use**.
5. Copy the app's client ID from its Authorization tab and run `notebooks/03_app_access` with it.
6. Deploy the app from `/Workspace/Users/YOUR-EMAIL/fine-print/app`.
7. Label the terms by hand and run `notebooks/02_evaluate`.

Restart the app after adding agreements, because it loads the tables when it starts.

## Test it without Databricks

```
pip install fastapi httpx pillow pytest
pytest tests
```

## Results

Not measured yet. Fill this in from `02_evaluate`, misses included.

| Measure | Result |
|---|---|
| Terms correct against hand labels | |
| Quotes found on the page | |
| Declined when the agreement was silent | |

## Known gaps in the "verified" check

I tried to break my own checker and it failed in these ways. They need fixing before anyone trusts the label.

- A $95 fee misread as $0 can still be marked verified
- 3% can be read as $3
- "Up to $40" can be shown as a flat $40
- An annual fee can pass as a late fee
- A real quote can support an answer that reverses its meaning
- A broken model reply looks the same as "not in this agreement"

## Known limits

- Free Edition stops apps after 24 hours and has a daily compute quota
- Scanned agreements may parse poorly
- Highlights assume the quote sits inside one clause

Built by [Ruby Gunna](https://github.com/SQLicious) with Claude and Codex.
