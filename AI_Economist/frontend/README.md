# AI Economist frontend

React/Vite chat interface, served locally. For the existing Core20 installation use the final code-only installer (no npm reinstall). From the complete project root use `npm --prefix .\frontend install`, then ` .\frontend\Start_Frontend.bat` (without the leading space). Start the separate backend first. Open http://127.0.0.1:5173.

Client view includes Thinking, Stop, workbook attachment/removal, local workbook analysis and forecast Excel downloads. Backend execution logs and provider names are not included in normal forecast replies. Choose Economic forecast, Saved economic assessment or Historical forecast. See the root README for attachment compatibility, limitations, local storage and test status.

## Chat interface

- **Edit prompt:** hover a sent message, click the pencil, change the text, then Send. Everything after that message is removed and the edited prompt is sent again. Disabled while a reply is running.
- **Time labels:** a centred "Yesterday 9:47 PM" label appears above a user message on the first message, when the day changes, or after a 30 minute pause. Replies show their time next to the copy and vote icons. Messages saved before this update have no time, so they show no label.
- **Thinking:** click "Thinking" while a request runs to see its steps live. After the reply it becomes "Thought for 14s"; click it to review the steps, each with how long it took. Stopped or failed runs show "Stopped after Ns" or "Ended after Ns".
- **Formatting:** replies render Markdown (headings, bold, italic, bullet and numbered lists, tables, quotes, code, links). Raw HTML is never executed.

### Steps shown in Thinking

Steps are only things that really happened: request submitted, workbook upload, the mode being run, the first partial result, plus anything the backend reports. To show backend progress, stream extra NDJSON lines before the final line:

```json
{"type": "step", "text": "Fitting statistical models"}
```

`progress` and `status` are accepted as aliases for `step`. Keep the text client-safe (no provider names or internal logs).

### Look and feel

All sizes and colours are variables at the top of `src/styles.css`: `--fs-body`, `--lh-body`, `--fs-ui`, `--column-w`, `--user-bubble-bg`, `--user-bubble-text`. For the plain grey ChatGPT bubble set `--user-bubble-bg: #f4f4f4` and `--user-bubble-text: #0d0d0d`.

### Forecast chart and model tables

If the final `/api/chat` event includes a `chart` object, an interactive line chart is drawn under the reply:

```json
{"type":"final","text":"...","download":{...},
 "chart":{"title":"Monthly sales forecast","months":["Nov 2025","..."],"actual_months":24,
          "series":[{"label":"Selected final baseline","selected":true,"wape":3.42,"values":[...]},
                    {"label":"Model 1","values":[...]}]}}
```

- Hover (or touch) the chart to read the value for any month. The dashed line marks the actual / forecast boundary.
- A `### Top model summary` or `### Model paths in the chart` heading followed by a table is folded into a collapsed "Show model summary / Show model comparison" box.
- While a request runs, the Thinking label shows a live timer. Click it to see the steps.

## Client forecast dashboard

The updated response includes sales outlook, industry insights, economic indicators and model comparison tabs; named publisher links, comparison bars and a clearly marked hypothetical sensitivity control. Existing chat links with generic numbered labels use the linked publisher/domain.
