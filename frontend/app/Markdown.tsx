import { Fragment, ReactNode } from "react";

/**
 * Minimal, safe Markdown for model answers. It builds React elements only (never sets HTML),
 * so model output cannot inject markup or scripts. Supports paragraphs, line breaks,
 * bullet and numbered lists, simple tables, **bold**, *italic*, `code`, and shows citations
 * such as [Page 2], [report.pdf, Page 3] or [Web 1] as small pills.
 */

const INLINE = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\s\n][^*\n]*\*|_[^_\s\n][^_\n]*_|\[[^\]\n]*\b(?:Page|Web) \d+[^\]\n]*\])/g;

function inline(text: string, keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let index = 0;
  for (const match of text.matchAll(INLINE)) {
    const token = match[0];
    const start = match.index ?? 0;
    if (start > last) out.push(text.slice(last, start));
    const key = `${keyPrefix}-${index++}`;
    if (token.startsWith("**")) out.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith("`")) out.push(<code key={key} className="md-code">{token.slice(1, -1)}</code>);
    else if (token.startsWith("[")) out.push(<span key={key} className="md-cite">{token.slice(1, -1)}</span>);
    else out.push(<em key={key}>{token.slice(1, -1)}</em>);
    last = start + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function withBreaks(lines: string[], keyPrefix: string): ReactNode[] {
  return lines.flatMap((line, i) => (i === 0 ? inline(line, `${keyPrefix}-${i}`) : [<br key={`${keyPrefix}-br-${i}`} />, ...inline(line, `${keyPrefix}-${i}`)]));
}

const BULLET = /^\s*[-*•]\s+/;
const NUMBERED = /^\s*\d+[.)]\s+/;
const TABLE_RULE = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/;

function cells(row: string): string[] {
  return row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

export default function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let key = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (BULLET.test(line) || NUMBERED.test(line)) {
      const ordered = NUMBERED.test(line);
      const pattern = ordered ? NUMBERED : BULLET;
      const items: string[] = [];
      while (i < lines.length && pattern.test(lines[i])) items.push(lines[i++].replace(pattern, ""));
      const children = items.map((item, n) => <li key={n}>{inline(item, `li-${key}-${n}`)}</li>);
      blocks.push(ordered ? <ol key={key++} className="md-list">{children}</ol> : <ul key={key++} className="md-list">{children}</ul>);
      continue;
    }
    if (line.includes("|") && i + 1 < lines.length && TABLE_RULE.test(lines[i + 1])) {
      const head = cells(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++]));
      blocks.push(
        <div key={key++} className="result-table-wrap">
          <table className="result-table">
            <thead><tr>{head.map((h, n) => <th key={n}>{inline(h, `th-${n}`)}</th>)}</tr></thead>
            <tbody>{rows.map((row, r) => <tr key={r}>{row.map((c, n) => <td key={n}>{inline(c, `td-${r}-${n}`)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      );
      continue;
    }
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    if (heading) {
      blocks.push(<p key={key++} className="md-heading">{inline(heading[1], `h-${key}`)}</p>);
      i++;
      continue;
    }
    const paragraph: string[] = [];
    while (i < lines.length && lines[i].trim() && !BULLET.test(lines[i]) && !NUMBERED.test(lines[i]) && !/^#{1,4}\s/.test(lines[i])) {
      paragraph.push(lines[i++]);
    }
    blocks.push(<p key={key++}>{withBreaks(paragraph, `p-${key}`)}</p>);
  }
  return <div className="md">{blocks.map((block, n) => <Fragment key={n}>{block}</Fragment>)}</div>;
}
