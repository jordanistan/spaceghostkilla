#!/usr/bin/env python3
"""Fail-closed regression tests for the complete site workflow contracts."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
PAGES_WORKFLOW = ROOT / ".github/workflows/pages.yml"
SITE_CHECKS_WORKFLOW = ROOT / ".github/workflows/site-checks.yml"
EXPECTED_PAGES_WORKFLOW = """name: Deploy to GitHub Pages

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  build:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Check out without persisted credentials
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
        with:
          persist-credentials: false

      - name: Validate before publication
        run: |
          python3 scripts/check_site.py
          node --check script.js
          node --check service-assets/site.js

      - name: Stage site files
        run: bash scripts/stage_site.sh _site

      - name: Setup Pages
        uses: actions/configure-pages@45bfe0192ca1faeb007ade9deae92b16b8254a0d # v6

      - name: Upload artifact
        uses: actions/upload-pages-artifact@184611a949513b20f61dfa428290541c8711cfdf # v5.0.1
        with:
          path: _site

  deploy:
    permissions:
      contents: read
      pages: write
      id-token: write
    needs: build
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Deploy to GitHub Pages
        id: deployment
        uses: actions/deploy-pages@368f82528645a54fb793d4d04e342629a3f51346 # v5
"""
EXPECTED_SITE_CHECKS_WORKFLOW = """name: Site checks

on:
  pull_request:
    branches: [main]
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  validate:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Check out without persisted credentials
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
        with:
          persist-credentials: false
      - name: Check secret-scan workflow policy
        run: python3 -m unittest scripts.test_secret_scan_workflow -v
      - name: Check Pages workflow policy
        run: python3 -m unittest scripts.test_pages_workflow -v
      - name: Check JavaScript syntax
        run: |
          node --check script.js
          node --check service-assets/site.js
      - name: Check links and sitemap
        run: python3 scripts/check_site.py
      - name: Stage the exact Pages artifact
        run: bash scripts/stage_site.sh _site
      - name: Keep private and development files out of the artifact
        run: |
          test -f _site/index.html
          cmp assets/downloads/SpaceGhostKilla-Cloud-Security-Quick-Audit-v1.2.pdf _site/assets/downloads/SpaceGhostKilla-Cloud-Security-Quick-Audit-v1.2.pdf
          cmp assets/downloads/sgk-quick-audit-v1.2.zip _site/assets/downloads/sgk-quick-audit-v1.2.zip
          test -f _site/.well-known/security.txt
          test ! -e _site/docs
          test ! -e _site/scripts
          test ! -e _site/.github
          test ! -e _site/README.md
          test ! -e _site/Dockerfile
          if find _site -type f \\( -name '*.md' -o -name '.env*' \\) | grep -q .; then
            echo 'Unexpected private/development file in Pages artifact'
            exit 1
          fi
"""


class PagesWorkflowTests(unittest.TestCase):
    def test_complete_pages_workflow_contract_is_exact(self) -> None:
        self.assertEqual(
            PAGES_WORKFLOW.read_bytes(),
            EXPECTED_PAGES_WORKFLOW.encode("utf-8"),
        )

    def test_complete_site_checks_workflow_contract_is_exact(self) -> None:
        self.assertEqual(
            SITE_CHECKS_WORKFLOW.read_bytes(),
            EXPECTED_SITE_CHECKS_WORKFLOW.encode("utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
