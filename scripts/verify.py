"""Run the maintained Agent Researcher offline regression checks."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PYTHON_CHECKS = (
    "testing_native_source_scope.py",
    "testing_native_drafts.py",
    "testing_native_continue.py",
    "testing_native_platforms.py",
    "testing_native_platform_connections.py",
    "testing_native_platform_selection.py",
    "testing_native_roles.py",
    "testing_native_report_quality.py",
)
FRONTEND_CHECKS = (
    "testing_native_report_map.cjs",
    "testing_report_numbering_frontend.cjs",
)


def run_check(executable, filename, env):
    try:
        result = subprocess.run(
            [executable, str(ROOT / "tests" / filename)],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"check": filename, "status": "failed", "error": str(error)}
    status = "passed" if result.returncode == 0 else "failed"
    return {
        "check": filename,
        "status": status,
        "exit_code": result.returncode,
        "stdout": result.stdout.strip(),
        "stderr": result.stderr.strip(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Also write JSON results to this file.")
    args = parser.parse_args()
    env = {
        **os.environ,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "upstream")]),
    }
    checks = [run_check(sys.executable, name, env) for name in PYTHON_CHECKS]
    checks.extend(run_check("node", name, env) for name in FRONTEND_CHECKS)
    failed = sum(check["status"] == "failed" for check in checks)
    report = {
        "scope": "maintained offline regression checks",
        "passed": len(checks) - failed,
        "failed": failed,
        "checks": checks,
    }
    output = json.dumps(report, ensure_ascii=True, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
