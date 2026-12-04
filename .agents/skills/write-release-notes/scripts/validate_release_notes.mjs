#!/usr/bin/env node
/**
 * Deterministic validator for Nowledge Mem release notes & changelog entries.
 *
 * Checks:
 *  - Canonical entry in `nowledge-mem/data/changelog.ts` (static parse, no eval)
 *  - Matching Japanese entry & structural index parity in `changelog-ja.json`
 *  - Internal `/docs/...` link resolution against `nowledge-mem/content/docs/`
 *  - Anti-pattern / leak detection (PR/issue IDs, 40-char SHAs, React warnings,
 *    RC build stamps, `Settings >` instead of `Settings →`, buried removals)
 *  - Optional GitHub GA release body (`--ga-body <path>`) hygiene
 *
 * Usage:
 *   node validate_release_notes.mjs --version 0.10.129 --website /path/to/nowledge-labs-website [--expect-unreleased] [--ga-body path/to/ga-release-body.md] [--strict]
 */

import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

const ALLOWED_CATEGORIES = new Set(["added", "improved", "fixed", "platform"]);
const ALLOWED_TYPES = new Set(["major", "minor", "patch", "hotfix"]);
const SEMVER_RE = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function parseArgs(argv) {
  const opts = {
    version: null,
    website: null,
    gaBody: null,
    expectUnreleased: false,
    strict: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--version" && argv[i + 1]) {
      opts.version = argv[++i].replace(/^v/i, "");
    } else if (arg === "--website" && argv[i + 1]) {
      opts.website = resolve(argv[++i]);
    } else if (arg === "--ga-body" && argv[i + 1]) {
      opts.gaBody = resolve(argv[++i]);
    } else if (arg === "--expect-unreleased") {
      opts.expectUnreleased = true;
    } else if (arg === "--strict") {
      opts.strict = true;
    } else if (arg === "--help" || arg === "-h") {
      printUsage();
      process.exit(0);
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }
  if (!opts.version || !SEMVER_RE.test(opts.version)) {
    throw new Error("Missing or invalid --version <x.y.z>.");
  }
  if (!opts.website && !opts.gaBody) {
    throw new Error("Provide at least --website <path> or --ga-body <path>.");
  }
  return opts;
}

function printUsage() {
  console.log(
    "Usage: node validate_release_notes.mjs --version <x.y.z> [--website <website-repo>] [--ga-body <ga-release-body.md>] [--expect-unreleased] [--strict]",
  );
}

/**
 * Lightweight, zero-eval recursive-descent parser for JS/TS array/object literals.
 * Supports single/double/plain template strings, comments, unquoted keys, and trailing commas.
 */
class LiteralParser {
  constructor(src, pos = 0) {
    this.src = src;
    this.pos = pos;
  }

  skipWS() {
    while (this.pos < this.src.length) {
      const ch = this.src[this.pos];
      if (/\s/.test(ch)) {
        this.pos++;
      } else if (ch === "/" && this.src[this.pos + 1] === "/") {
        this.pos += 2;
        while (this.pos < this.src.length && this.src[this.pos] !== "\n") {
          this.pos++;
        }
      } else if (ch === "/" && this.src[this.pos + 1] === "*") {
        this.pos += 2;
        const end = this.src.indexOf("*/", this.pos);
        if (end === -1) throw new Error("Unterminated block comment.");
        this.pos = end + 2;
      } else {
        break;
      }
    }
  }

  peek() {
    this.skipWS();
    return this.src[this.pos];
  }

  expect(ch) {
    this.skipWS();
    if (this.src[this.pos] !== ch) {
      throw new Error(
        `Expected '${ch}' at offset ${this.pos}, found '${this.src[this.pos] ?? "EOF"}'`,
      );
    }
    this.pos++;
  }

  parseValue() {
    const ch = this.peek();
    if (ch === "{") return this.parseObject();
    if (ch === "[") return this.parseArray();
    if (ch === '"' || ch === "'" || ch === "`") return this.parseString();
    if (ch === "-" || (ch >= "0" && ch <= "9")) return this.parseNumber();
    if (this.src.startsWith("true", this.pos)) {
      this.pos += 4;
      return true;
    }
    if (this.src.startsWith("false", this.pos)) {
      this.pos += 5;
      return false;
    }
    if (this.src.startsWith("null", this.pos)) {
      this.pos += 4;
      return null;
    }
    if (this.src.startsWith("undefined", this.pos)) {
      this.pos += 9;
      return undefined;
    }
    throw new Error(
      `Unexpected token '${this.src.slice(this.pos, this.pos + 20)}' at offset ${this.pos}`,
    );
  }

  parseString() {
    this.skipWS();
    const quote = this.src[this.pos++];
    let out = "";
    while (this.pos < this.src.length) {
      const ch = this.src[this.pos++];
      if (ch === quote) return out;
      if (ch === "\\") {
        const next = this.src[this.pos++];
        switch (next) {
          case "n":
            out += "\n";
            break;
          case "r":
            out += "\r";
            break;
          case "t":
            out += "\t";
            break;
          case "\\":
          case "'":
          case '"':
          case "`":
            out += next;
            break;
          case "u": {
            if (this.src[this.pos] === "{") {
              const end = this.src.indexOf("}", this.pos + 1);
              const code = Number.parseInt(this.src.slice(this.pos + 1, end), 16);
              out += String.fromCodePoint(code);
              this.pos = end + 1;
            } else {
              const code = Number.parseInt(this.src.slice(this.pos, this.pos + 4), 16);
              out += String.fromCharCode(code);
              this.pos += 4;
            }
            break;
          }
          default:
            out += next;
        }
      } else {
        out += ch;
      }
    }
    throw new Error("Unterminated string literal.");
  }

  parseNumber() {
    this.skipWS();
    const match = /^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(this.src.slice(this.pos));
    if (!match) throw new Error(`Invalid number at offset ${this.pos}`);
    this.pos += match[0].length;
    return Number(match[0]);
  }

  parseKey() {
    const ch = this.peek();
    if (ch === '"' || ch === "'" || ch === "`") return this.parseString();
    const match = /^[A-Za-z_$][A-Za-z0-9_$]*/.exec(this.src.slice(this.pos));
    if (!match) throw new Error(`Invalid object key at offset ${this.pos}`);
    this.pos += match[0].length;
    return match[0];
  }

  parseObject() {
    this.expect("{");
    const obj = {};
    while (true) {
      if (this.peek() === "}") {
        this.pos++;
        return obj;
      }
      const key = this.parseKey();
      this.expect(":");
      obj[key] = this.parseValue();
      const next = this.peek();
      if (next === ",") {
        this.pos++;
      } else if (next === "}") {
        this.pos++;
        return obj;
      } else {
        throw new Error(`Expected ',' or '}' in object at offset ${this.pos}`);
      }
    }
  }

  parseArray() {
    this.expect("[");
    const arr = [];
    while (true) {
      if (this.peek() === "]") {
        this.pos++;
        return arr;
      }
      arr.push(this.parseValue());
      const next = this.peek();
      if (next === ",") {
        this.pos++;
      } else if (next === "]") {
        this.pos++;
        return arr;
      } else {
        throw new Error(`Expected ',' or ']' in array at offset ${this.pos}`);
      }
    }
  }
}

function parseChangelogTs(tsPath) {
  const src = readFileSync(tsPath, "utf8");
  const marker = /export\s+const\s+changelog\s*(?::\s*ChangelogEntry\[\])?\s*=\s*\[/m.exec(src);
  if (!marker) {
    throw new Error(`Could not locate 'export const changelog = [' in ${tsPath}`);
  }
  const arrayStart = marker.index + marker[0].length - 1;
  const parser = new LiteralParser(src, arrayStart);
  return parser.parseArray();
}

function resolveDocsLink(websiteRoot, link) {
  if (!link.startsWith("/docs")) return { checked: false, exists: true };
  const clean = link.split("#")[0].split("?")[0].replace(/\/+$/, "");
  const rel = clean === "/docs" ? "" : clean.slice("/docs/".length);
  const docsRoot = join(websiteRoot, "nowledge-mem", "content", "docs");
  if (!existsSync(docsRoot)) return { checked: false, exists: true };
  const candidates = rel
    ? [
        join(docsRoot, `${rel}.mdx`),
        join(docsRoot, `${rel}.md`),
        join(docsRoot, rel, "index.mdx"),
        join(docsRoot, rel, "index.md"),
      ]
    : [join(docsRoot, "index.mdx"), join(docsRoot, "index.md")];
  return {
    checked: true,
    exists: candidates.some((p) => existsSync(p)),
  };
}

function checkProseHygiene(text, location, errors, warnings, { isChangelog = true } = {}) {
  if (!text || typeof text !== "string" || !text.trim()) {
    errors.push(`${location}: text is empty.`);
    return;
  }
  if (/\b(?:PR\s*#\d+|JIRA-\d+|#\d{3,6})\b/i.test(text)) {
    errors.push(`${location}: contains internal PR/ticket reference ("${text.slice(0, 80)}").`);
  }
  if (/\b[0-9a-f]{40}\b/.test(text)) {
    errors.push(`${location}: contains raw 40-char commit SHA.`);
  }
  if (/duplicate React key|React key warning/i.test(text)) {
    errors.push(`${location}: leaks developer-only React console warning.`);
  }
  if (/release candidates? embed|full RC version/i.test(text)) {
    warnings.push(`${location}: mentions RC-only build detail; consider moving to engineering worksheet.`);
  }
  if (/\bSettings\s*>\s*[A-Z]/.test(text)) {
    warnings.push(`${location}: uses 'Settings > ...' instead of canonical 'Settings → ...'.`);
  }
  if (isChangelog && /rollback writers?|move proofs?|shadow-read compare rate/i.test(text)) {
    warnings.push(`${location}: may expose opaque internal storage mechanics; verify user-facing impact.`);
  }
}

function validateWebsite(opts, errors, warnings) {
  const tsPath = join(opts.website, "nowledge-mem", "data", "changelog.ts");
  const jaPath = join(opts.website, "nowledge-mem", "data", "changelog-ja.json");

  if (!existsSync(tsPath)) {
    errors.push(`Missing canonical changelog file: ${tsPath}`);
    return;
  }

  const entries = parseChangelogTs(tsPath);
  const matchingIndices = entries
    .map((e, idx) => (e?.version === opts.version ? idx : -1))
    .filter((idx) => idx !== -1);

  if (matchingIndices.length === 0) {
    errors.push(`Version ${opts.version} not found in changelog.ts.`);
    return;
  }
  if (matchingIndices.length > 1) {
    errors.push(`Version ${opts.version} appears ${matchingIndices.length} times in changelog.ts.`);
    return;
  }

  const entryIndex = matchingIndices[0];
  const entry = entries[entryIndex];
  if (entryIndex !== 0) {
    warnings.push(`Version ${opts.version} is at index ${entryIndex} (not top of changelog array).`);
  }

  // Date checks
  const dateStr = typeof entry.date === "string" ? entry.date.trim() : "";
  if (opts.expectUnreleased) {
    if (dateStr.toLowerCase() !== "unreleased") {
      errors.push(`Expected date "Unreleased" pre-GA, found "${dateStr}".`);
    }
  } else if (dateStr.toLowerCase() !== "unreleased" && !ISO_DATE_RE.test(dateStr)) {
    errors.push(`Invalid date "${dateStr}" (expected "Unreleased" or YYYY-MM-DD).`);
  }

  // Type, title, description
  if (!ALLOWED_TYPES.has(entry.type)) {
    errors.push(`Invalid entry.type "${entry.type}".`);
  }
  if (!entry.title || !String(entry.title).trim()) {
    errors.push("Missing entry.title.");
  } else if (entry.title.length > 80) {
    warnings.push(`entry.title is ${entry.title.length} chars (recommended <= 70).`);
  }
  if (!entry.description || !String(entry.description).trim()) {
    warnings.push("Missing entry.description (recommended 1-2 sentence release summary).");
  }

  // Highlights
  const highlights = Array.isArray(entry.highlights) ? entry.highlights : [];
  if (highlights.length === 0) {
    errors.push("Missing entry.highlights (required for Desktop Check for Updates /api/changelog/release-notes).");
  } else {
    if (highlights.length < 3 || highlights.length > 6) {
      warnings.push(`entry.highlights has ${highlights.length} items (recommended 3-5; top 4 feed Check for Updates).`);
    }
    highlights.forEach((item, idx) => {
      const loc = `highlights[${idx}]`;
      checkProseHygiene(item?.text, `${loc}.text`, errors, warnings);
      if (item?.text && item.text.length > 220) {
        warnings.push(`${loc}.text is ${item.text.length} chars; keep highlights concise for Desktop update prompt.`);
      }
      if (!item?.textZh?.trim()) errors.push(`${loc}: missing textZh.`);
      if (!item?.textZhTw?.trim()) errors.push(`${loc}: missing textZhTw.`);
      if (item?.link) {
        const res = resolveDocsLink(opts.website, item.link);
        if (res.checked && !res.exists) {
          errors.push(`${loc}: broken internal docs link "${item.link}".`);
        }
      }
    });
  }

  // Changes
  const changes = Array.isArray(entry.changes) ? entry.changes : [];
  if (changes.length === 0) {
    errors.push("entry.changes is empty.");
  }
  let totalLinks = highlights.filter((h) => h?.link).length;
  const seenCategories = new Set();

  changes.forEach((group, gIdx) => {
    const gLoc = `changes[${gIdx}]`;
    if (!ALLOWED_CATEGORIES.has(group?.category)) {
      errors.push(`${gLoc}: invalid category "${group?.category}".`);
    } else if (seenCategories.has(group.category)) {
      warnings.push(`${gLoc}: duplicate category "${group.category}".`);
    } else {
      seenCategories.add(group.category);
    }

    const items = Array.isArray(group?.items) ? group.items : [];
    if (items.length === 0) {
      errors.push(`${gLoc} (${group?.category}): has no items.`);
    }
    const seenTexts = new Set();
    items.forEach((item, iIdx) => {
      const loc = `changes[${gIdx}](${group?.category}).items[${iIdx}]`;
      checkProseHygiene(item?.text, `${loc}.text`, errors, warnings);
      if (item?.text) {
        const norm = item.text.trim();
        if (seenTexts.has(norm)) {
          errors.push(`${loc}: duplicate item text within category "${group.category}".`);
        }
        seenTexts.add(norm);
        if (
          group?.category === "improved" &&
          /\bis removed\b|\bhas been removed\b|\bno longer supported\b/i.test(norm) &&
          !/^(Breaking|Removed|Action required|Deprecated):/i.test(norm)
        ) {
          warnings.push(
            `${loc}: appears to describe a removal/breaking change inside 'improved' without a leading Breaking:/Removed: label.`,
          );
        }
      }
      if (!item?.textZh?.trim()) errors.push(`${loc}: missing textZh.`);
      if (!item?.textZhTw?.trim()) errors.push(`${loc}: missing textZhTw.`);
      if (item?.link) {
        totalLinks++;
        const res = resolveDocsLink(opts.website, item.link);
        if (res.checked && !res.exists) {
          errors.push(`${loc}: broken internal docs link "${item.link}".`);
        }
      }
    });
  });

  if (totalLinks === 0) {
    warnings.push("No documentation links (`ChangeItem.link`) attached to any item in this release.");
  }

  // Japanese parity check
  if (!existsSync(jaPath)) {
    warnings.push(`Japanese changelog not found at ${jaPath}; skipped ja parity check.`);
    return;
  }
  const jaData = JSON.parse(readFileSync(jaPath, "utf8"));
  const jaEntry = (jaData.changelog ?? []).find((e) => e?.version === opts.version);
  if (!jaEntry) {
    errors.push(`Version ${opts.version} missing from changelog-ja.json.`);
    return;
  }
  if (!jaEntry.title?.trim()) errors.push("changelog-ja.json: missing title.");
  if (entry.description && !jaEntry.description?.trim()) {
    errors.push("changelog-ja.json: missing description.");
  }
  const jaHighlights = Array.isArray(jaEntry.highlights) ? jaEntry.highlights : [];
  if (jaHighlights.length !== highlights.length) {
    errors.push(
      `changelog-ja.json: highlights length mismatch (ja=${jaHighlights.length}, en=${highlights.length}).`,
    );
  }
  const jaChanges = Array.isArray(jaEntry.changes) ? jaEntry.changes : [];
  if (jaChanges.length !== changes.length) {
    errors.push(
      `changelog-ja.json: changes group count mismatch (ja=${jaChanges.length}, en=${changes.length}).`,
    );
  } else {
    changes.forEach((group, gIdx) => {
      const jaGroup = jaChanges[gIdx];
      if (jaGroup?.category !== group?.category) {
        errors.push(
          `changelog-ja.json: changes[${gIdx}].category mismatch (ja="${jaGroup?.category}", en="${group?.category}").`,
        );
      }
      const jaCount = Array.isArray(jaGroup?.items) ? jaGroup.items.length : 0;
      const enCount = Array.isArray(group?.items) ? group.items.length : 0;
      if (jaCount !== enCount) {
        errors.push(
          `changelog-ja.json: changes[${gIdx}](${group?.category}).items length mismatch (ja=${jaCount}, en=${enCount}).`,
        );
      }
    });
  }
}

function validateGaBody(opts, errors, warnings) {
  if (!existsSync(opts.gaBody)) {
    errors.push(`GA release body not found: ${opts.gaBody}`);
    return;
  }
  const text = readFileSync(opts.gaBody, "utf8");
  const lines = text.split(/\r?\n/);

  if (!text.includes(opts.version)) {
    errors.push(`ga-release-body: does not mention version ${opts.version}.`);
  }
  if (!/https:\/\/mem\.nowledge\.co\/changelog/.test(text)) {
    warnings.push("ga-release-body: missing link to https://mem.nowledge.co/changelog.");
  }
  if (!/^##\s+Highlights\b/m.test(text)) {
    warnings.push("ga-release-body: missing '## Highlights' section.");
  }

  let blankBetweenBullets = 0;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith("- ")) {
      // Allow provenance SHA line
      if (!/^\-\s+\*\*Source:\*\*/.test(line)) {
        checkProseHygiene(line.slice(2), `ga-release-body:L${i + 1}`, errors, warnings, {
          isChangelog: true,
        });
      }
      if (i >= 2 && lines[i - 1].trim() === "" && lines[i - 2].startsWith("- ")) {
        blankBetweenBullets++;
      }
    }
  }
  if (blankBetweenBullets > 0) {
    warnings.push(
      `ga-release-body: found ${blankBetweenBullets} stray blank line(s) between consecutive list bullets.`,
    );
  }
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  const errors = [];
  const warnings = [];

  if (opts.website) validateWebsite(opts, errors, warnings);
  if (opts.gaBody) validateGaBody(opts, errors, warnings);

  console.log(`Release notes validation for v${opts.version}`);
  console.log(`  Errors:   ${errors.length}`);
  console.log(`  Warnings: ${warnings.length}`);

  if (errors.length > 0) {
    console.log("\nERRORS:");
    for (const err of errors) console.log(`  - ${err}`);
  }
  if (warnings.length > 0) {
    console.log("\nWARNINGS:");
    for (const warn of warnings) console.log(`  - ${warn}`);
  }

  if (errors.length > 0 || (opts.strict && warnings.length > 0)) {
    process.exit(1);
  }
}

try {
  main();
} catch (err) {
  console.error(`Validation aborted: ${err.message}`);
  process.exit(2);
}
