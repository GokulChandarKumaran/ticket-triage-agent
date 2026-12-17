"""Re-analyze a saved experiment folder (no API calls).

    python analyze_experiment.py outputs/experiment_20261217_120000
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from triage_agent.experiment import analyze, report_markdown


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    root = Path(sys.argv[1])
    metrics = analyze(root)
    (root / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    report = report_markdown(metrics)
    (root / "report.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
