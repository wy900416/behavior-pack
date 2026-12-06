"""Spec-driven development (SDD) front-end.

The user-facing entry point is `bp spec`; this package is the library plus the
command implementation behind it.

The workflow is: constitution -> specify -> plan -> tasks -> implement ->
validate -> accept.  The artifacts live under `specs/`; validation is
`bp spec check`.  The behavior-pack engine is the executable acceptance
back-end for the behaviors a feature declares.
"""

__version__ = "0.2.0"
