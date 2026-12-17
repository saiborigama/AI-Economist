INTEGRATED RELEASE NOTE: The adapter is already present in backend. Do not rerun the installer on this merged package. The following is retained as historical reference.

AI Economist — optional MySQL research retrieval adapter

This package is additive and uses the installed V3.9 backend Python environment.
The unchanged default research source is SQLite. Only the retrieval input and
missing SQLite directory check are adapted for MySQL mode. Statistical forecasts,
market-proxy formulas, external assessment gates, user authorization, frontend
response format and all USFS engine files are left unchanged.

1. Extract into E:\AI_Economist\MySQL_Integration (not the backend directory).
2. Check only: from VS Code PowerShell run
   & "E:\AI_Economist\backend\USFS_V39\.venv\Scripts\python.exe" "E:\AI_Economist\MySQL_Integration\Install_MySQL_Retrieval.py" --backend "E:\AI_Economist\backend" --check
   This verifies exact required code anchors and syntax. It does not change files.
3. Await approval before installing. Installation automatically retains exact
   original .py.before_mysql.bak files and does not overwrite unrelated files.
4. Run the local offline test before any full frontend/backend run. The tester
   asks for the existing MySQL password, uses localhost:3306 and industry_user
   unless corresponding process environment variables override them, and sets
   mysql mode in its process only. The DB connection is a read-only, consistent
   transaction. No API calls or numerical effects are made in the retrieval test.
5. Later, enable MySQL for the backend process only via
   AI_ECONOMIST_RESEARCH_SOURCE=mysql; set the password via an interactive masked
   prompt (AI_ECONOMIST_MYSQL_PASSWORD), never save it in a script. Existing
   external assessment consent and API-key requirements remain unchanged.

The adapter queries latest imported document versions from industry_intelligence.
It maps actual article positions and sources onto the existing ranking interface
using temporary in-memory SQLite structures. It does not create another stored
SQLite research database. Context, coverage, document source records, and no-new-
development records are never promoted into evidence. Exact article hash copies
and source-less records are withheld. HTTP(S) links are structurally checked,
not independently verified. The original report date is not publication-date
verification. Results identify article positions instead of inventing Word
paragraph numbers. The MySQL structured-article corpus differs from the historical
SQLite candidate corpus; historical like-for-like comparisons require SQLite mode.

Tests performed in the preparation environment: synthetic mapping, duplicate,
missing source, coverage, fingerprint and syntax tests; dynamic patch compiled
against user-pasted code. Live MySQL connection and full backend performance are
not tested until installed on the user's machine. No passwords included.
