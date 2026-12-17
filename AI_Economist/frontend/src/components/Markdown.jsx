import { useMemo } from "react";
import {publicationName} from "../sourcePublications.js";
import { Icon } from "./Icons.jsx";
import { useCopy } from "./useCopy.js";

/* Small dependency-free Markdown renderer.
   Blocks: headings, paragraphs, bullet/numbered lists (nested), tables, code fences,
   blockquotes, horizontal rules.  Inline: **bold**, *italic*, `code`, [links](https://...).
   Everything is rendered through React (no raw HTML), so model output cannot inject markup. */

/* ---------------- inline ---------------- */

const INLINE_SOURCE =
  "(`[^`\\n]+`|\\*\\*[^*\\n]+?\\*\\*|\\[[^\\]\\n]+\\]\\([^)\\s]+\\)|(?<![\\w*])\\*[^*\\s][^*\\n]*?\\*(?![\\w*])|(?<!\\w)_[^_\\s][^_\\n]*?_(?!\\w))";

function inline(text, key = "i") {
  const re = new RegExp(INLINE_SOURCE, "g"); // fresh regex: this function is recursive
  const out = [];
  let last = 0;
  let n = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    const k = `${key}-${n++}`;
    if (tok[0] === "`") {
      out.push(
        <code key={k} className="md-code">
          {tok.slice(1, -1)}
        </code>
      );
    } else if (tok.startsWith("**")) {
      out.push(<strong key={k}>{inline(tok.slice(2, -2), k)}</strong>);
    } else if (tok[0] === "[") {
      const lm = tok.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (lm && /^(https?:\/\/|mailto:)/i.test(lm[2])) {
        out.push(
          <a key={k} href={lm[2]} target="_blank" rel="noopener noreferrer">
            {inline(publicationName(lm[2],lm[1]), k)}
          </a>
        );
      } else {
        out.push(tok);
      }
    } else {
      out.push(<em key={k}>{inline(tok.slice(1, -1), k)}</em>);
    }
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/* ---------------- block parsing ---------------- */

const FENCE_OPEN = /^\s*```\s*([\w+#.-]*)\s*$/;
const FENCE_CLOSE = /^\s*```\s*$/;
const HEADING = /^(#{1,6})\s+(.+?)\s*#*\s*$/;
const HR = /^\s*([-*_])(?:\s*\1){2,}\s*$/;
const LIST = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const QUOTE = /^\s*>\s?(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

const indentOf = (line) => line.match(/^\s*/)[0].replace(/\t/g, "    ").length;

const isTableStart = (lines, i) =>
  lines[i].includes("|") &&
  i + 1 < lines.length &&
  lines[i + 1].includes("|") &&
  TABLE_SEP.test(lines[i + 1]);

const startsBlock = (lines, i) => {
  const l = lines[i];
  return (
    FENCE_OPEN.test(l) ||
    HEADING.test(l) ||
    HR.test(l) ||
    QUOTE.test(l) ||
    LIST.test(l) ||
    isTableStart(lines, i)
  );
};

function splitCells(line) {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function alignOf(cell) {
  const left = cell.startsWith(":");
  const right = cell.endsWith(":");
  if (left && right) return "center";
  if (right) return "right";
  if (left) return "left";
  return undefined;
}

function parseList(lines, start) {
  const first = lines[start].match(LIST);
  const base = indentOf(lines[start]);
  const ordered = /\d/.test(first[2]);
  const items = [];
  let i = start;

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) {
      // a blank line continues the list only if the next content line still belongs to it
      let j = i + 1;
      while (j < lines.length && !lines[j].trim()) j++;
      if (j >= lines.length) break;
      const nm = lines[j].match(LIST);
      const ind = indentOf(lines[j]);
      if (ind > base || (nm && ind === base && /\d/.test(nm[2]) === ordered)) {
        if (items.length) items[items.length - 1].body.push("");
        i = j;
        continue;
      }
      break;
    }

    const m = line.match(LIST);
    const ind = indentOf(line);

    if (m && ind === base) {
      if (/\d/.test(m[2]) !== ordered) break;
      items.push({ text: m[3], body: [] });
      i++;
      continue;
    }
    if (m && ind < base) break;

    if (ind > base && items.length) {
      items[items.length - 1].body.push(line.slice(Math.min(ind, base + 2)));
      i++;
      continue;
    }

    // un-indented line directly after an item
    if (startsBlock(lines, i)) break;
    if (items.length) {
      items[items.length - 1].text += "\n" + line.trim();
      i++;
      continue;
    }
    break;
  }

  return {
    block: {
      type: "list",
      ordered,
      start: ordered ? parseInt(first[2], 10) : 1,
      items: items.map((it) => ({ text: it.text, blocks: it.body.some((b) => b.trim()) ? parse(it.body.join("\n")) : [] })),
    },
    next: i,
  };
}

function parse(src) {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }

    const fence = line.match(FENCE_OPEN);
    if (fence) {
      const body = [];
      i++;
      while (i < lines.length && !FENCE_CLOSE.test(lines[i])) body.push(lines[i++]);
      i++; // closing fence (or end of a still-streaming reply)
      blocks.push({ type: "code", lang: fence[1], code: body.join("\n") });
      continue;
    }

    const h = line.match(HEADING);
    if (h) {
      blocks.push({ type: "heading", level: h[1].length, text: h[2] });
      i++;
      continue;
    }

    if (HR.test(line)) {
      blocks.push({ type: "hr" });
      i++;
      continue;
    }

    if (isTableStart(lines, i)) {
      const head = splitCells(line);
      const aligns = splitCells(lines[i + 1]).map(alignOf);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
        const row=splitCells(lines[i++]);
        if(row.some(c=>c.trim())) rows.push(head.map((_,j)=>row[j]??"—"));
      }
      blocks.push({ type: "table", head, aligns, rows });
      continue;
    }

    if (QUOTE.test(line)) {
      const body = [];
      while (i < lines.length && QUOTE.test(lines[i])) body.push(lines[i++].match(QUOTE)[1]);
      blocks.push({ type: "quote", blocks: parse(body.join("\n")) });
      continue;
    }

    if (LIST.test(line)) {
      const { block, next } = parseList(lines, i);
      blocks.push(block);
      i = next;
      continue;
    }

    const para = [lines[i++].trimEnd()];
    while (i < lines.length && lines[i].trim() && !startsBlock(lines, i)) para.push(lines[i++].trimEnd());
    blocks.push({ type: "para", text: para.join("\n") });
  }

  return blocks;
}

/* ---------------- rendering ---------------- */

function CodeBlock({ lang, code }) {
  const [copied, copy] = useCopy(code);
  return (
    <div className="code-block">
      <div className="code-head">
        <span>{lang || "code"}</span>
        <button type="button" onClick={copy}>
          <Icon name={copied ? "check" : "copy"} size={14} />
          {copied ? "Copied" : "Copy code"}
        </button>
      </div>
      <pre>
        <code>{code.replace(/\n$/, "")}</code>
      </pre>
    </div>
  );
}

const MODEL_TABLE_HEADINGS = [
  [/^Model paths in the chart/i, "Show model comparison"],
  [/^Top model summary/i, "Show model summary"],
  [/^Core 20 model comparison/i, "Show Core 20 model comparison"],
  [/^Economic variable qualification/i, "View recorded variable diagnostics"],
  [/^Industry evidence qualification/i, "View industry evidence and assessment reasons"],
];

/* "### Top model summary" + table -> one collapsible block (tables of many models are long). */
function foldModelTables(blocks) {
  const out = [];
  for (let i = 0; i < blocks.length; i++) {
    const b = blocks[i];
    const hit = b.type === "heading" && blocks[i + 1]?.type === "table" && MODEL_TABLE_HEADINGS.find(([re]) => re.test(b.text));
    if (hit) {
      out.push({ type: "details", summary: hit[1], table: blocks[i + 1] });
      i++;
    } else out.push(b);
  }
  return out;
}

function render(blocks, key) {
  return foldModelTables(blocks).map((b, idx) => {
    const k = `${key}-${idx}`;
    switch (b.type) {
      case "heading": {
        const level = Math.min(b.level, 4);
        const Tag = `h${Math.min(b.level + 1, 6)}`;
        return (
          <Tag key={k} className={`md-h md-h${level}`}>
            {inline(b.text, k)}
          </Tag>
        );
      }
      case "para":
        return (
          <p key={k} className="md-p">
            {inline(b.text, k)}
          </p>
        );
      case "list": {
        const Tag = b.ordered ? "ol" : "ul";
        return (
          <Tag key={k} className="md-list" start={b.ordered && b.start !== 1 ? b.start : undefined}>
            {b.items.map((it, j) => (
              <li key={`${k}-${j}`}>
                {inline(it.text, `${k}-${j}`)}
                {it.blocks.length > 0 && render(it.blocks, `${k}-${j}`)}
              </li>
            ))}
          </Tag>
        );
      }
      case "details":
        return (
          <details key={k} className="model-table-details">
            <summary>{b.summary}</summary>
            {render([b.table], k)}
          </details>
        );
      case "table":
        return (
          <div key={k} className="result-table-wrap">
            <table className="result-table">
              <thead>
                <tr>
                  {b.head.map((c, j) => (
                    <th key={j} style={{ textAlign: b.aligns[j] }}>
                      {inline(c, `${k}-h${j}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, j) => (
                  <tr key={j}>
                    {r.map((c, z) => (
                      <td key={z} style={{ textAlign: b.aligns[z] }}>
                        {inline(c, `${k}-${j}-${z}`)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      case "quote":
        return (
          <blockquote key={k} className="md-quote">
            {render(b.blocks, k)}
          </blockquote>
        );
      case "hr":
        return <hr key={k} className="md-hr" />;
      case "code":
        return <CodeBlock key={k} lang={b.lang} code={b.code} />;
      default:
        return null;
    }
  });
}

export default function Markdown({ text }) {
  const nodes = useMemo(() => render(parse(String(text ?? "")), "b"), [text]);
  return <div className="md">{nodes}</div>;
}
