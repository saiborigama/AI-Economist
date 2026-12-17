# AI Economist — Automobile Economics Core 20

## Existing Windows installation (recommended)
Use the accompanying **AI_Economist_Final_Update.py** code-only installer,
not a replacement of the existing folder. Save it in E:\AI_Economist, stop
both servers (Ctrl+C), keep the original terminals open, and run:
```powershell
cd "E:\AI_Economist"
.\backend\USFS_V39\.venv\Scripts\python.exe .\AI_Economist_Final_Update.py --project "E:\AI_Economist"
```
Expect PASS_FINAL_DASHBOARD_UPDATE. This accepts the original Core20, Client
Intelligence, or Industry Dashboard release and refuses unexpected modifications.
It backs up source files next to the project, preserves the current workbook,
virtual environment, node_modules, MySQL and chat workspaces, and rolls back on
preflight failure. Do not reinstall dependencies or re-import the database.
Restart backend in its original terminal:
```powershell
cd "E:\AI_Economist\backend"
.\Start_Backend.bat
```
Restart frontend in its original terminal:
```powershell
cd "E:\AI_Economist\frontend"
.\Start_Frontend.bat
```
Open http://localhost:5173 and refresh. A new backend terminal requires the
existing session credentials and authorization again; never print your key.

## Client dashboard
New forecasts show primary, industry scenario, historical holdout WAPE and
selected model; executive outlook, approach comparisons, monthly comparison bars,
actual/forecast paths, ranked Core20 models, logical linkage and recorded
variable rejection reasons. Industry publications are linked by real names (or
domain if no verified name is available). Additional grounded research is
shown in Industry insights. Industry publications are also clickable in Excel.
Conditional industry revisions and reported-sales planning views never change
the statistical forecast or original data. The client-side demand sensitivity
slider is a hypothetical illustration, not a model recalculation.
Saved-chat links with generic labels are normalized on rendering. Older
forecasts do not acquire new qualification details until a fresh request.
Completed compatible qualification can be reused across chats; the first
qualification for a new target, horizon or dataset may still take time.

## Fresh clean source installation and credentials
For a new separate installation, extract the complete ZIP, run the engine's
`setup_windows.ps1` using PowerShell with Python 3.13.5 installed, and use
Node.js 20+ with `npm.cmd ci` in frontend. For an existing project, use
the patch instead; no reinstall required.

If starting a new backend PowerShell session, restore your existing settings:
```powershell
$env:AI_ECONOMIST_RESEARCH_SOURCE = 'mysql'
$env:AI_ECONOMIST_MYSQL_USER = 'industry_user'
$secret = Read-Host 'Existing MySQL password' -AsSecureString
$env:AI_ECONOMIST_MYSQL_PASSWORD = [System.Net.NetworkCredential]::new('', $secret).Password
Remove-Variable secret
```
SQLite remains the default when no source mode is set. For authorized external
processing, enter your key and set the original explicit consent variable:
```powershell
$secret = Read-Host 'Gemini API key' -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
Remove-Variable secret
$env:AI_ECONOMIST_EXTERNAL_DATA = 'PUBLIC_EVIDENCE_AND_AGGREGATE_FORECAST_AUTHORIZED'
```
Use the full key; a one-character/empty secret is invalid. Do not enable
external processing of confidential material. Do not rerun MySQL imports.

## Forecasting
20 default catalog candidates: Last Observation Naive, Seasonal Naive,
Seasonal Recent Change, SARIMA, ETS, Distributed Lag, ARDL, NARDL, ARIMAX,
SARIMAX, Dynamic Factor, direct Ridge with forecasted same-month X, Partial
Least Squares, Ridge with projected X, direct horizon-specific Ridge,
Elastic Net, Random Forest, XGBoost, LightGBM, ETS + Ridge. Adaptive
ensemble and the existing legacy comparator are additional. The full catalog
remains available for research. Eligibility and qualification govern which
models actually run and which forecasts are selected.

Economic mode requires credible automobile linkage (HIGH/MEDIUM logic rating)
and historical statistical qualification for X inclusion. Direction/lag
proposals are hypotheses, not proof of causation. If no X qualifies, use an
eligible statistical fallback. Historical-only comparisons remain available.
Future X projections, rolling evaluation and locked code integrity remain.
The existing numerical industry scenario is available for three-month
forecasts only. If connected research cannot support an adjustment, named, grounded industry publications can support a conditional revision through the same bounded scenario checks. No numerical effect is fabricated; the primary statistical estimate is unchanged. Model comparisons and recorded fixed-set qualification diagnostics are available in chat and Excel.

## Conversations and files
Natural-language requests, professional AI Economist voice, follow-up context,
and independent chats. Up to two simultaneous heavy forecasts; further jobs
queue. Each chat has separate job, workspace, cancellation and downloads.
One active attachment per chat (20 MB); Excel, CSV, text, Markdown, DOCX and
optional text-based PDF. No OCR. Local analysis by default; external processing
requires explicit file opt-in as well as existing authorization. Public search
uses configured AI credentials and supported native search grounding, with
source references. If grounded research is unavailable, report the gap rather
than inventing evidence. Do not submit private details as public search queries.

## Dynamic workbook
Keep Y-VARIABLE and X-VARIABLES sheets, monthly date column first, unique
headers, monthly sales in units, valid consecutive dates for the selected Y.
Append monthly rows or model/indicator columns; save and close Excel. Do not
edit during a run. Minimum consecutive sales history is 45/49/55/68 months
for 1/3/6/12 month horizons; eligibility may need more. The clean full ZIP
includes the original sample workbook, not your personal latest workbook.

## Verification and limitations
See INTEGRATION_VERIFICATION.txt. Python 3.13.5 and engine dependencies are
unchanged. Full catalog, historical test fixtures and verification scripts
are retained. Runtime caches, virtual environments, node_modules and old
generated outputs are excluded from the distribution. Existing installation
is not indiscriminately cleaned. Live Windows, browser rendering, MySQL and
external AI/search must be validated locally before production use.
