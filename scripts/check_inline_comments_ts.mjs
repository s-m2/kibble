#!/usr/bin/env node
// Check for banned inline comments in TypeScript files.
//
// Bans all comments that are not JSDoc blocks (`/** ... */`). Exceptions:
//
// 1. Config files (`.json`, `.toml`) — exempt entirely.
// 2. `// NOTE: <message> [<reference>]` — allowed when `reference` is a valid URL,
//    doc path (`docs/...`), or GitHub issue/PR reference.
//
// Usage:
//   node scripts/check_inline_comments_ts.mjs [path ...]
//   # With no args, checks mcp/src and mcp/test.

import { execSync } from "node:child_process";
import { readFileSync } from "node:fs";

const REFERENCE_RE = new RegExp(
  "^(" +
  "https?://\\S+" +
  "|docs/[^\\s\\]]+\.md" +
  "|#\d+" +
  "|https://github.com/[^\s/]+/[^\s/]+/(issues|pull)/\d+" +
  ")$"
);

function isValidReference(ref) {
  return REFERENCE_RE.test(ref.trim());
}

function stripStrings(line) {
  const result = [];
  let i = 0;
  const n = line.length;
  while (i < n) {
    const ch = line[i];
    if (ch === '"' || ch === "'" || ch === "`") {
      const quote = ch;
      if (i + 2 < n && line[i + 1] === quote && line[i + 2] === quote) {
        const j = line.indexOf(quote.repeat(3), i + 3);
        if (j === -1) return "";
        i = j + 3;
      } else {
        const j = line.indexOf(quote, i + 1);
        if (j === -1) return "";
        i = j + 1;
      }
    } else {
      result.push(ch);
      i += 1;
    }
  }
  return result.join("");
}

function checkTsFile(path) {
  const issues = [];
  const content = readFileSync(path, "utf8");
  const lines = content.split("\n");

  let inJsdoc = false;

  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    const lineNum = i + 1;
    const stripped = rawLine.trim();
    const codeOnly = stripStrings(stripped);

    if (!inJsdoc) {
      if (stripped.startsWith("/**")) {
        const closeIdx = stripped.indexOf("*/", 3);
        if (closeIdx === -1) {
          inJsdoc = true;
        }
        continue;
      }
    }

    if (inJsdoc) {
      if (stripped.includes("*/")) {
        inJsdoc = false;
      }
      continue;
    }

    if (!stripped) continue;

    const hashPos = codeOnly.indexOf("//");
    if (hashPos === -1) continue;

    const beforeComment = codeOnly.slice(0, hashPos).trim();
    const commentText = codeOnly.slice(hashPos).trim();

    const noteMatch = commentText.match(/^\/\/\s*NOTE:\s*(.+?)\s*\[(.+?)\]\s*$/);
    if (noteMatch) {
      if (isValidReference(noteMatch[2])) continue;
    }

    if (!beforeComment) {
      issues.push({ line: lineNum, content: stripped, reason: "full-line comment not in JSDoc" });
      continue;
    }

    issues.push({ line: lineNum, content: stripped, reason: "inline comment" });
  }

  return issues;
}

function main() {
  const roots = process.argv.slice(2) || ["mcp/src", "mcp/test"];
  let total = 0;

  for (const root of roots) {
    try {
      const output = execSync(`find ${root} -name '*.ts' -type f`, {
        encoding: "utf8",
      });
      const files = output.trim().split("\n").filter(Boolean);
      for (const file of files) {
        const issues = checkTsFile(file);
        if (issues.length > 0) {
          console.log(`${file}:`);
          for (const { line, content, reason } of issues) {
            console.log(`  ${line}: ${content}  # ${reason}`);
          }
          total += issues.length;
        }
      }
    } catch {
      // find might not match anything
    }
  }

  if (total > 0) {
    console.log(`\n${total} inline comment issue(s) found.`);
    console.log("See docs/COMMENTS_BAN_AUDIT.md for the ban policy and exceptions.");
    return 1;
  }

  console.log("No inline comment issues found.");
  return 0;
}

process.exit(main());