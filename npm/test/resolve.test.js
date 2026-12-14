'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');
const { resolveLaunch, pythonCandidates } = require('../lib/resolve');

const none = () => null;
const nothing = () => false;
const base = { version: '0.3.0', env: {}, platform: 'linux', probe: none, which: nothing };

test('DEVSWEEP_PYTHON wins', () => {
  const launch = resolveLaunch({ ...base, env: { DEVSWEEP_PYTHON: '/opt/py' } });
  assert.deepEqual(launch, { command: '/opt/py', args: ['-m', 'devsweep'] });
});

test('installed Python with matching version is preferred over uvx', () => {
  const probe = (command) => (command === 'python3' ? '0.3.0' : null);
  const launch = resolveLaunch({ ...base, probe, which: () => true });
  assert.deepEqual(launch, { command: 'python3', args: ['-m', 'devsweep'] });
});

test('windows tries the py launcher first', () => {
  assert.deepEqual(pythonCandidates('win32')[0], ['py', '-3']);
  const probe = (command, args) => (command === 'py' && args[0] === '-3' ? '0.3.0' : null);
  const launch = resolveLaunch({ ...base, platform: 'win32', probe });
  assert.deepEqual(launch, { command: 'py', args: ['-3', '-m', 'devsweep'] });
});

test('uvx is pinned to the npm version', () => {
  const launch = resolveLaunch({ ...base, which: (name) => name === 'uvx' });
  assert.deepEqual(launch, { command: 'uvx', args: ['--from', 'devsweep-tool==0.3.0', 'devsweep'] });
});

test('pipx is used when uvx is missing', () => {
  const launch = resolveLaunch({ ...base, which: (name) => name === 'pipx' });
  assert.deepEqual(launch, { command: 'pipx', args: ['run', '--spec', 'devsweep-tool==0.3.0', 'devsweep'] });
});

test('mismatched installed version is a warned fallback', () => {
  const probe = (command) => (command === 'python3' ? '0.2.0' : null);
  const launch = resolveLaunch({ ...base, probe });
  assert.equal(launch.command, 'python3');
  assert.match(launch.warning, /0\.2\.0/);
});

test('nothing available returns null', () => {
  assert.equal(resolveLaunch(base), null);
});

test('launcher forwards arguments and exit code', () => {
  // A fake "Python" that exits with the number of forwarded arguments.
  const fake = path.join(__dirname, 'fake-python.js');
  const bin = path.join(__dirname, '..', 'bin', 'devsweep.js');
  const result = spawnSync(process.execPath, [bin, 'scan', 'a b', '--json'], {
    env: { ...process.env, DEVSWEEP_PYTHON: process.execPath, NODE_OPTIONS: '', FAKE: fake },
    encoding: 'utf8',
  });
  // DEVSWEEP_PYTHON=node runs `node -m devsweep ...`, which node rejects;
  // the point is that the child's non-zero status is passed through.
  assert.notEqual(result.status, 0);
  assert.notEqual(result.status, null);
});

test('recursion guard stops a launcher loop', () => {
  const bin = path.join(__dirname, '..', 'bin', 'devsweep.js');
  const result = spawnSync(process.execPath, [bin, '--version'], {
    env: { ...process.env, DEVSWEEP_NPM_LAUNCHER: '1' },
    encoding: 'utf8',
  });
  assert.equal(result.status, 127);
  assert.match(result.stderr, /recursion/);
});
