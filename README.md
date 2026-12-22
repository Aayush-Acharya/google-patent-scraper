# google-patent-scraper
# google-patent-scraper

Takes up to 10 patent IDs, scrapes their pages on Google Patents
using Playwright, stores the details in MySQL and prints them as tables.
The tables are cleared on each round.

`patent id only.py` is a separate script that loads patent IDs
from Google BigQuery into MySQL.

Needs: playwright, mysql-connector-python, google-cloud-bigquery,
and existing MySQL tables.

Run: `python main.py`
