import { Fragment, ReactNode, useState } from "react";
import hljs from "highlight.js/lib/core";
import bash from "highlight.js/lib/languages/bash";
import c from "highlight.js/lib/languages/c";
import cpp from "highlight.js/lib/languages/cpp";
import csharp from "highlight.js/lib/languages/csharp";
import css from "highlight.js/lib/languages/css";
import go from "highlight.js/lib/languages/go";
import java from "highlight.js/lib/languages/java";
import javascript from "highlight.js/lib/languages/javascript";
import json from "highlight.js/lib/languages/json";
import kotlin from "highlight.js/lib/languages/kotlin";
import markdown from "highlight.js/lib/languages/markdown";
import php from "highlight.js/lib/languages/php";
import powershell from "highlight.js/lib/languages/powershell";
import python from "highlight.js/lib/languages/python";
import rust from "highlight.js/lib/languages/rust";
import sql from "highlight.js/lib/languages/sql";
import typescript from "highlight.js/lib/languages/typescript";
import xml from "highlight.js/lib/languages/xml";
import yaml from "highlight.js/lib/languages/yaml";

/**
 * Minimal, safe Markdown for model answers. It builds React elements (never raw model HTML),
 * so model output cannot inject markup or scripts. Supports paragraphs, line breaks,
 * bullet and numbered lists, simple tables, quotes, dividers, **bold**, *italic*, ~~struck~~,
 * `code`, http(s)/mailto links (nothing else is ever clickable), fenced code blocks
 * with syntax highlighting and a Copy button, and shows citations such as [Page 2],
 * [report.pdf, Page 3] or [Web 1] as small pills.
 *
 * Code highlighting is the one place HTML is inserted: highlight.js escapes the code itself
 * and only adds its own <span class="hljs-..."> elements, so model text still can't add markup.
 */

const LANGUAGES = { bash, c, cpp, csharp, css, go, java, javascript, json, kotlin, markdown, php, powershell, python, rust, sql, typescript, xml, yaml };
for (const [name, language] of Object.entries(LANGUAGES)) hljs.registerLanguage(name, language);
const ALIASES: Record<string, string> = {
  sh: "bash", shell: "bash", zsh: "bash", console: "bash", js: "javascript", jsx: "javascript", ts: "typescript", tsx: "typescript",
  py: "python", ps: "powershell", ps1: "powershell", pwsh: "powershell", html: "xml", svg: "xml", yml: "yaml", md: "markdown",
  "c++": "cpp", cs: "csharp", "c#": "csharp", kt: "kotlin", rs: "rust", golang: "go", postgres: "sql", postgresql: "sql", mysql: "sql",
};
const LABELS: Record<string, string> = { cpp: "C++", csharp: "C#", javascript: "JavaScript", typescript: "TypeScript", xml: "HTML", powershell: "PowerShell", sql: "SQL", json: "JSON", yaml: "YAML", css: "CSS", php: "PHP" };

function highlight(code: string, lang: string): { html: string; label: string } {
  const name = ALIASES[lang.toLowerCase()] ?? lang.toLowerCase();
  if (name && hljs.getLanguage(name)) {
    return { html: hljs.highlight(code, { language: name, ignoreIllegals: true }).value, label: LABELS[name] ?? name[0].toUpperCase() + name.slice(1) };
  }
  if (code.length > 20000) return { html: escapeHtml(code), label: lang || "Code" };  // too long to guess the language quickly
  const auto = hljs.highlightAuto(code);
  return { html: auto.value, label: lang || (auto.language && auto.relevance > 5 ? LABELS[auto.language] ?? auto.language : "Code") };
}

function escapeHtml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export type RunOutput = { ok: boolean; stdout?: string; result?: string | null; error?: string | null };
type RunCode = (code: string) => Promise<RunOutput>;
type AskCode = (code: string, language: string) => void;

const EXTENSIONS: Record<string, string> = {
  python: "py", javascript: "js", typescript: "ts", java: "java", kotlin: "kt", csharp: "cs", cpp: "cpp", c: "c",
  go: "go", rust: "rs", php: "php", sql: "sql", bash: "sh", powershell: "ps1", json: "json", yaml: "yml",
  xml: "html", css: "css", markdown: "md",
};

function download(code: string, language: string) {
  const ext = EXTENSIONS[language] ?? "txt";
  const name = language === "java" ? `${code.match(/\bclass\s+(\w+)/)?.[1] ?? "Main"}.java` : `snippet.${ext}`;
  const url = URL.createObjectURL(new Blob([code.endsWith("\n") ? code : `${code}\n`], { type: "text/plain" }));
  const link = Object.assign(document.createElement("a"), { href: url, download: name });
  link.click();
  URL.revokeObjectURL(url);
}

function CodeBlock({ code, lang, open, runCode, askCode }: { code: string; lang: string; open: boolean; runCode?: RunCode; askCode?: AskCode }) {
  const [copied, setCopied] = useState(false);
  const [running, setRunning] = useState(false);
  const [output, setOutput] = useState<RunOutput | null>(null);
  const { html, label } = highlight(code, lang);
  const language = ALIASES[lang.toLowerCase()] ?? (lang.toLowerCase() || label.toLowerCase());
  const runnable = Boolean(runCode) && language === "python" && !open;
  async function run() {
    if (!runCode) return;
    setRunning(true);
    try {
      setOutput(await runCode(code));
    } catch (cause) {
      setOutput({ ok: false, error: cause instanceof Error ? cause.message : "Could not run this code." });
    } finally {
      setRunning(false);
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
    } catch {
      // Older phones or http: fall back to a hidden text area.
      const area = document.createElement("textarea");
      area.value = code;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }
  return (
    <div className="md-codeblock">
      <div className="md-codebar">
        <span>{label}{open ? " · writing…" : ""}</span>
        <span className="md-codeactions">
          {runnable && (
            <button type="button" onClick={() => void run()} disabled={running} aria-label="Run this code in the sandbox"
              title="Run in the local sandbox: no internet or files, a few safe imports (math, json, re, datetime, collections…)">
              {running ? "Running…" : "▶ Run"}
            </button>
          )}
          {!open && askCode && (
            <button type="button" onClick={() => askCode(code, language)} aria-label="Ask about this code" title="Put this code in the message box to ask about it">💬 Ask</button>
          )}
          {!open && <button type="button" onClick={() => download(code, language)} aria-label="Download code" title="Save as a file">⤓</button>}
          <button type="button" onClick={() => void copy()} disabled={open} aria-label="Copy code">{copied ? "✓ Copied" : "⧉ Copy"}</button>
        </span>
      </div>
      <pre><code className="hljs" dangerouslySetInnerHTML={{ __html: html }} /></pre>
      {output && (
        <div className={`md-runout ${output.ok ? "" : "failed"}`} role="status">
          <div className="md-runbar"><span>{output.ok ? "Output" : "Error"}</span><button type="button" onClick={() => setOutput(null)} aria-label="Close output">×</button></div>
          <pre>{output.ok ? [output.stdout?.trimEnd(), output.result != null ? `result = ${output.result}` : ""].filter(Boolean).join("\n") || "(no output)" : output.error}</pre>
        </div>
      )}
    </div>
  );
}

// Order matters: a Markdown link is tried before the citation pill, which also starts with "[".
const INLINE = /(\[[^\]\n]+\]\((?:https?:\/\/|mailto:)[^\s)]+\)|https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"]|~~[^~\n]+~~|\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\s\n][^*\n]*\*|_[^_\s\n][^_\n]*_|\[[^\]\n]*\b(?:Page|Web) \d+[^\]\n]*\])/g;
const LINK = /^\[([^\]\n]+)\]\(((?:https?:\/\/|mailto:)[^\s)]+)\)$/;

/** Only web and mail links become clickable, so javascript: or data: URLs never do. */
function SafeLink({ href, children }: { href: string; children: ReactNode }) {
  return <a className="md-link" href={href} target="_blank" rel="noopener noreferrer nofollow">{children}</a>;
}

function inline(text: string, keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let index = 0;
  for (const match of text.matchAll(INLINE)) {
    const token = match[0];
    const start = match.index ?? 0;
    if (start > last) out.push(text.slice(last, start));
    const key = `${keyPrefix}-${index++}`;
    const link = token.match(LINK);
    if (link) out.push(<SafeLink key={key} href={link[2]}>{link[1]}</SafeLink>);
    else if (/^https?:\/\//.test(token)) out.push(<SafeLink key={key} href={token}>{token}</SafeLink>);
    else if (token.startsWith("~~")) out.push(<del key={key}>{token.slice(2, -2)}</del>);
    else if (token.startsWith("**")) out.push(<strong key={key}>{token.slice(2, -2)}</strong>);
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
const RULE = /^\s*(?:-\s*){3,}$|^\s*(?:\*\s*){3,}$|^\s*(?:_\s*){3,}$/;
const QUOTE = /^\s*>\s?/;

function cells(row: string): string[] {
  return row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

export default function Markdown({ text, runCode, askCode }: { text: string; runCode?: RunCode; askCode?: AskCode }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let key = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = line.match(/^\s*(`{3,}|~{3,})\s*([\w+#.-]*)/);
    if (fence) {
      // Fenced code block. While an answer streams the closing fence may not have arrived yet.
      const marker = fence[1];
      const body: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(marker)) body.push(lines[i++]);
      const closed = i < lines.length;
      if (closed) i++;
      blocks.push(<CodeBlock key={key++} code={body.join("\n")} lang={fence[2] ?? ""} open={!closed} runCode={runCode} askCode={askCode} />);
      continue;
    }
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
    if (RULE.test(line)) {
      blocks.push(<hr key={key++} className="md-rule" />);
      i++;
      continue;
    }
    if (QUOTE.test(line)) {
      const quoted: string[] = [];
      while (i < lines.length && QUOTE.test(lines[i])) quoted.push(lines[i++].replace(QUOTE, ""));
      blocks.push(<blockquote key={key++} className="md-quote">{withBreaks(quoted, `q-${key}`)}</blockquote>);
      continue;
    }
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    if (heading) {
      blocks.push(<p key={key++} className="md-heading">{inline(heading[1], `h-${key}`)}</p>);
      i++;
      continue;
    }
    const paragraph: string[] = [];
    while (i < lines.length && lines[i].trim() && !BULLET.test(lines[i]) && !NUMBERED.test(lines[i]) && !/^#{1,4}\s/.test(lines[i])
      && !/^\s*(`{3,}|~{3,})/.test(lines[i]) && !QUOTE.test(lines[i]) && !RULE.test(lines[i])) {
      paragraph.push(lines[i++]);
    }
    blocks.push(<p key={key++}>{withBreaks(paragraph, `p-${key}`)}</p>);
  }
  return <div className="md">{blocks.map((block, n) => <Fragment key={n}>{block}</Fragment>)}</div>;
}
