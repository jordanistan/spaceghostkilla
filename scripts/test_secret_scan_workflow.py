#!/usr/bin/env python3
"""Offline regression tests for the SpaceGhostKilla secret-scan workflow."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SECRET_SCAN_WORKFLOW = ROOT / ".github/workflows/secret-scan.yml"
SITE_CHECKS_WORKFLOW = ROOT / ".github/workflows/site-checks.yml"
EXPECTED_SECRET_SCAN_WORKFLOW = """name: Repository secret scan
on:
  pull_request:
    branches: [main]
  push:
    branches: [main]
  workflow_dispatch:
  schedule:
    - cron: '41 1 * * 2'
permissions:
  contents: read
concurrency:
  group: sgk-secret-scan-${{ github.ref }}
  cancel-in-progress: true
jobs:
  secrets:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
        with:
          fetch-depth: 0
          persist-credentials: false
      - name: Scan repository history for secrets
        uses: gitleaks/gitleaks-action@e0c47f4f8be36e29cdc102c57e68cb5cbf0e8d1e # v3.0.0
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
          GITLEAKS_ENABLE_COMMENTS: 'false'
          GITLEAKS_ENABLE_UPLOAD_ARTIFACT: 'false'
"""


class SecretScanWorkflowTests(unittest.TestCase):
    def test_complete_secret_scan_workflow_contract_is_exact(self) -> None:
        self.assertEqual(
            SECRET_SCAN_WORKFLOW.read_bytes(),
            EXPECTED_SECRET_SCAN_WORKFLOW.encode("utf-8"),
        )

    def test_site_checks_run_policy_test(self) -> None:
        site_checks = SITE_CHECKS_WORKFLOW.read_text()
        command = "python3 -m unittest scripts.test_secret_scan_workflow -v"
        self.assertEqual(site_checks.count(command), 1)
        validate = site_checks.split("\n  validate:\n", 1)[1]
        self.assertIn(
            "name: Check secret-scan workflow policy\n"
            f"        run: {command}",
            validate,
        )


if __name__ == "__main__":
    unittest.main()
