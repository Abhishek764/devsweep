#!/usr/bin/env node
'use strict';

// Thin launcher: run the Python DevSweep with the same arguments, stdio and
// exit code. No shell is used, so arguments are passed through unchanged.

const { spawn, spawnSync } = require('node:child_process');
const path = require('node:path');
const fs = require('node:fs');
const { INSTALL_HELP, resolveLaunch } = require('../lib/resolve');
const { version } = require('../package.json');

const GUARD = 'DEVSWEEP_NPM_LAUNCHER';
const NOT_FOUND = 127;

function probe(command, args) {
  try {
    const result = spawnSync(command, args, {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
      timeout: 15000,
      windowsHide: true,
    });
    if (result.error || result.status !== 0) return null;
    return result.stdout.trim() || null;
  } catch {
    return null;
  }
}

function which(name) {
  const extensions = process.platform === 'win32'
    ? (process.env.PATHEXT || '.EXE;.CMD;.BAT').split(';')
    : [''];
  for (const directory of (process.env.PATH || '').split(path.delimiter)) {
    if (!directory) continue;
    for (const extension of extensions) {
      try {
        if (fs.statSync(path.join(directory, name + extension)).isFile()) return true;
      } catch {
        // not here
      }
    }
  }
  return false;
}

function main() {
  if (process.env[GUARD]) {
    // The Python side never calls this launcher; seeing the guard means a
    // misconfigured PATH or DEVSWEEP_PYTHON points back at us.
    process.stderr.write('devsweep: launcher recursion detected; check DEVSWEEP_PYTHON and PATH.\n');
    return process.exit(NOT_FOUND);
  }
  const launch = resolveLaunch({ version, env: process.env, platform: process.platform, probe, which });
  if (!launch) {
    process.stderr.write(`${INSTALL_HELP}\n`);
    return process.exit(NOT_FOUND);
  }
  if (launch.warning) process.stderr.write(`warning: ${launch.warning}\n`);

  const child = spawn(launch.command, [...launch.args, ...process.argv.slice(2)], {
    stdio: 'inherit',
    env: { ...process.env, [GUARD]: '1' },
    windowsHide: false,
  });
  // The terminal delivers Ctrl-C to the child too; the launcher just waits
  // so the child can finish its own interrupt handling.
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
    process.on(signal, () => {});
  }
  child.on('error', (error) => {
    process.stderr.write(`devsweep: could not start ${launch.command}: ${error.message}\n${INSTALL_HELP}\n`);
    process.exit(NOT_FOUND);
  });
  child.on('exit', (code, signal) => {
    if (signal) {
      process.exit(128 + (require('node:os').constants.signals[signal] || 1));
    }
    process.exit(code === null ? 1 : code);
  });
}

main();
