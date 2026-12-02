#!/usr/bin/env node
// purge-mockups: list old mockup rounds in every app's mockups/ folder, and
// move them to the Trash only after a typed "yes".
//
//   node ~/bin/purge-mockups.mjs              list rounds older than 30 days, then ask
//   node ~/bin/purge-mockups.mjs --days 60    keep 60 days instead
//   node ~/bin/purge-mockups.mjs --list       only list, never ask or delete
//   node ~/bin/purge-mockups.mjs --yes        no prompt (Claude uses this only after
//                                             Starky said yes in the chat)
//
// A "round" is anything directly inside a mockups/ folder. Its age is the
// newest change anywhere inside it, so a round touched last week is kept.
// Deleted rounds go to the macOS Trash (and Google Drive's own trash).

import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import readline from 'node:readline';
import { execFileSync } from 'node:child_process';

const HOME = os.homedir();
const ROOTS = [
  path.join(HOME, 'Library/CloudStorage/GoogleDrive-starky@starkymorillo.com/My Drive/Claude'),
  path.join(HOME, 'Developer'),
];
const SKIP = new Set(['node_modules', '.git', '_to_delete', 'built', 'dist', 'build', '.Trash']);
const MAX_DEPTH = 4; // root/app/mockups is depth 2; leaves room for app/sub/mockups

const args = process.argv.slice(2);
const flag = (n) => args.includes(n);
const daysArg = args.indexOf('--days');
const DAYS = daysArg >= 0 ? Number(args[daysArg + 1]) : 30;
if (!Number.isFinite(DAYS) || DAYS < 0) { console.error('--days needs a number'); process.exit(1); }
const cutoff = Date.now() - DAYS * 86400e3;

function findMockupDirs(dir, depth, out) {
  if (depth > MAX_DEPTH) return;
  let entries;
  try { entries = fs.readdirSync(dir, { withFileTypes: true }); } catch { return; }
  for (const e of entries) {
    if (!e.isDirectory() || SKIP.has(e.name) || e.name.startsWith('.')) continue;
    const p = path.join(dir, e.name);
    if (e.name === 'mockups') out.push(p);
    else findMockupDirs(p, depth + 1, out);
  }
}

function walk(p) { // -> { bytes, newest }
  let st;
  try { st = fs.lstatSync(p); } catch { return { bytes: 0, newest: 0 }; }
  if (!st.isDirectory()) return { bytes: st.size, newest: st.mtimeMs };
  let bytes = 0, newest = st.mtimeMs;
  for (const name of fs.readdirSync(p)) {
    const r = walk(path.join(p, name));
    bytes += r.bytes; newest = Math.max(newest, r.newest);
  }
  return { bytes, newest };
}

const mb = (b) => (b / 1048576).toFixed(1).padStart(8) + ' MB';
const short = (p) => p.replace(ROOTS[0] + '/', '').replace(HOME, '~');

const dirs = [];
for (const r of ROOTS) findMockupDirs(r, 0, dirs);

const old = [];
let keptBytes = 0;
for (const d of dirs) {
  for (const name of fs.readdirSync(d)) {
    if (name === '.DS_Store') continue;
    const p = path.join(d, name);
    const { bytes, newest } = walk(p);
    if (newest < cutoff) old.push({ p, bytes, newest });
    else keptBytes += bytes;
  }
}

console.log(`Mockup folders found: ${dirs.length}`);
if (!old.length) { console.log(`Nothing older than ${DAYS} days. Kept: ${mb(keptBytes).trim()}.`); process.exit(0); }
old.sort((a, b) => b.bytes - a.bytes);
console.log(`\nOlder than ${DAYS} days:`);
for (const o of old) console.log(`${mb(o.bytes)}  ${new Date(o.newest).toISOString().slice(0, 10)}  ${short(o.p)}`);
const total = old.reduce((s, o) => s + o.bytes, 0);
console.log(`\nTotal to free: ${mb(total).trim()} in ${old.length} rounds (kept, newer: ${mb(keptBytes).trim()})`);

if (flag('--list')) process.exit(0);

async function confirmed() {
  if (flag('--yes')) return true;
  if (!process.stdin.isTTY) { console.log('\nNot deleted: run it in a terminal to answer, or pass --yes.'); return false; }
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  const a = await new Promise((res) => rl.question('\nMove these to the Trash? Type yes: ', res));
  rl.close();
  return a.trim().toLowerCase() === 'yes';
}

if (!(await confirmed())) { console.log('Nothing deleted.'); process.exit(0); }
let done = 0;
for (const o of old) {
  try { execFileSync('/usr/bin/trash', [o.p], { stdio: 'ignore' }); done++; }
  catch (e) { console.error(`Could not trash ${short(o.p)}: ${e.message}`); }
}
console.log(`Moved ${done} of ${old.length} rounds to the Trash.`);
