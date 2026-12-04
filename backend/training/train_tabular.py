"""Backward-compatible entry point.

The old FarmGuardAI build used this filename for direct disease classification. That
architecture is retired after committee feedback. Use Stage 1 by default, or the
explicit verified-label Stage-2 trainer for disease classification.
"""
import sys

MESSAGE = """
The legacy direct-disease tabular trainer has been retired.

Use Stage 1 (Healthy vs Potentially Unhealthy):
  python -m training.train_stage1_health [--csv VERIFIED_HEALTH.csv]

Use Stage 2 only with verified non-synthetic disease labels:
  python -m training.train_disease_stage2 --csv VERIFIED_DISEASE.csv --verified-labels
""".strip()

if __name__ == '__main__':
    print(MESSAGE)
    sys.exit(2)
