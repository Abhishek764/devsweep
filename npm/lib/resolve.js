'use strict';

// Decide how to run the Python implementation of DevSweep.
//
// The npm package never contains cleanup logic. It only finds a Python
// runtime that has DevSweep (or a tool that can provide it) and forwards the
// arguments. Every function here is pure apart from the injected `probe` and
// `which`, so the order of preference can be tested without real installs.

// The import package and command are devsweep; the PyPI distribution that
// provides them is devsweep-tool.
const PACKAGE = 'devsweep';
const DISTRIBUTION = 'devsweep-tool';

/**
 * Python interpreters to try, most specific first.
 * @param {NodeJS.Platform} platform
 * @returns {string[][]} each entry is [command, ...prefixArgs]
 */
function pythonCandidates(platform) {
  return platform === 'win32'
    ? [['py', '-3'], ['python'], ['python3']]
    : [['python3'], ['python']];
}

/**
 * @typedef {{command: string, args: string[], warning?: string}} Launch
 * @typedef {(command: string, args: string[]) => string | null} Probe
 *   Runs command+args and returns trimmed stdout, or null on any failure.
 * @typedef {(name: string) => boolean} Which
 */

/**
 * @param {object} options
 * @param {string} options.version npm package version; the Python version wanted
 * @param {NodeJS.ProcessEnv} options.env
 * @param {NodeJS.Platform} options.platform
 * @param {Probe} options.probe
 * @param {Which} options.which
 * @returns {Launch | null}
 */
function resolveLaunch({ version, env, platform, probe, which }) {
  const versionScript = 'import devsweep; print(devsweep.__version__)';

  // 1. An explicit interpreter always wins.
  if (env.DEVSWEEP_PYTHON) {
    return { command: env.DEVSWEEP_PYTHON, args: ['-m', PACKAGE] };
  }

  // 2. A Python that already has exactly this DevSweep version.
  const installed = [];
  for (const [command, ...prefix] of pythonCandidates(platform)) {
    const found = probe(command, [...prefix, '-c', versionScript]);
    if (found) {
      installed.push({ command, args: [...prefix, '-m', PACKAGE], found });
      if (found === version) {
        return { command, args: [...prefix, '-m', PACKAGE] };
      }
    }
  }

  // 3. A tool runner that can fetch the matching release from PyPI.
  const spec = `${DISTRIBUTION}==${version}`;
  if (which('uvx')) {
    return { command: 'uvx', args: ['--from', spec, PACKAGE] };
  }
  if (which('pipx')) {
    return { command: 'pipx', args: ['run', '--spec', spec, PACKAGE] };
  }

  // 4. Any installed DevSweep, with a warning about the version difference.
  if (installed.length > 0) {
    const { command, args, found } = installed[0];
    return {
      command,
      args,
      warning: `devsweep (npm ${version}) is running the installed Python devsweep ${found}.`,
    };
  }
  return null;
}

const INSTALL_HELP = [
  'DevSweep needs Python 3.9+ and the Python package "devsweep-tool".',
  'Install one of:',
  '  uv tool install devsweep-tool      (https://docs.astral.sh/uv/)',
  '  pipx install devsweep-tool',
  '  python -m pip install devsweep-tool',
  'or set DEVSWEEP_PYTHON to a Python interpreter that has devsweep-tool installed.',
].join('\n');

module.exports = { INSTALL_HELP, PACKAGE, pythonCandidates, resolveLaunch };
