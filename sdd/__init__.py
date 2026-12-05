"""Spec-driven development (SDD) front-end.

The workflow is: constitution -> specify -> plan -> tasks -> implement ->
validate -> accept.  The artifacts live under `specs/`; validation is
`python3 -m sdd check`.  The behavior-pack engine is the executable acceptance
back-end for the behaviors a feature declares.
"""

__version__ = "0.1.0"
