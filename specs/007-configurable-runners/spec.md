---
feature: 007-configurable-runners
title: Configurable runners for non-Python executable features
status: accepted
phase: 1
owner: yukun-wang
created: 2026-12-16
updated: 2026-12-16
---
# Feature: Configurable runners for non-Python executable features

## Why

The evidence and acceptance pipeline executes implementations through the
runner, but `runner.yaml` only named a Python `source` file. Every executable
feature therefore had to be Python, or had to bypass trusted acceptance with
recorded `--actuals`. That contradicts behavior-pack's implementation-agnostic
goal and leaves non-Python seams unable to use the accepted evidence path.

## Users

- **Maintainers of Node, shell, Java, Go, or other CLI seams** who need the same
  check, reconcile, frozen-suite, evidence, and acceptance flow as Python
  features.
- **Auditors** who need the interpreter and declared commands bound into the
  evidence record.
- **Framework users** who must not silently turn a non-Python source file into
  a Python AST reconciliation guess.

## User stories

### US-001 — Declare a non-Python interpreter

As a maintainer, I want `runner.yaml` to declare an interpreter argv prefix so
the same trace corpus executes with another runtime.

### US-002 — Reconcile non-Python commands explicitly

As a maintainer, I want to declare implemented top-level commands so
reconciliation works without pretending the source is a Python argparse file.

### US-003 — Preserve the trust boundary

As an auditor, I want interpreter and command metadata bound into evidence and
invalidated when it changes, while Python remains the backward-compatible
default.

## Requirements

| ID | Requirement | Priority | Story |
|---|---|---|---|
| FR-001 | `runner.yaml` accepts optional `interpreter` (a list of argv strings placed before `source`) and optional `commands` (a non-empty list of unique top-level command names); omitting `interpreter` keeps the Python default and `interpreter: []` executes the source directly. | must | US-001 |
| FR-002 | `bp check`, frozen-suite execution, evidence recording, and acceptance use the configured interpreter prefix with the existing timeout, allowlisted environment, and read-only state fingerprint protections. | must | US-001 |
| FR-003 | Reconciliation uses explicit `commands` when present; Python `.py` sources with the default/Python interpreter keep AST scanning, while a non-Python runner without `commands` is rejected rather than parsed as Python. | must | US-002 |
| FR-004 | Evidence records the runner version, interpreter, implementation commands, and runner.yaml hash; changing interpreter or commands invalidates old evidence and therefore acceptance. | must | US-003 |
| FR-005 | Documentation, discovery prompts, and runner metadata explain configured interpreters and explicit commands; non-CLI protocols still require an adapter or recorded `--actuals`. | must | US-002 |

## Success criteria

| ID | Criterion | How verified |
|---|---|---|
| SC-001 | A non-Python-extension implementation with explicit interpreter and commands passes check, reconcile, evidence, and acceptance end-to-end. | `tests/engine/test_nonpython_runner.py` |
| SC-002 | A non-Python runner without commands fails reconciliation and evidence acceptance with a clear error; malformed interpreter/commands are contract errors. | `tests/engine/test_nonpython_runner.py` |
| SC-003 | Configured runner execution retains runner hardening, and runner metadata changes make prior evidence stale. | `tests/engine/test_runner.py` and `tests/engine/test_nonpython_runner.py` |

## Non-goals

- Automatically discovering commands in arbitrary non-Python languages.
- Replacing non-CLI protocol adapters or `--actuals`.
- Making mutation files language-agnostic in this item.
- Changing the Python default for existing `runner.yaml` files.

## Open questions

None.
