"""
WBR Deployment Analysis Scanner

Requirements:
    Python 3.8+
    Git

Usage:
    python3 wbr_scan.py

Scans committed files from the current Git HEAD.
Does not modify existing source code.
"""

import subprocess
import re
import sys
import tempfile

from pathlib import Path
from collections import defaultdict


# ============================================================
# Configuration
# ============================================================

REFERENCE_SERVICE = "wbr_wbrsvc-wbr-service-notification"


# ============================================================
# Git utilities
# ============================================================

def git(*args):
    return subprocess.check_output(["git", *args])


rev = git(
    "rev-parse",
    "HEAD"
).decode().strip()


paths = sorted(
    s.decode()
    for s in git(
        "ls-tree",
        "-rz",
        "--name-only",
        "--full-tree",
        rev
    ).split(b"\0")
    if s
)


print(f"Scanning Git commit: {rev}")
print(f"Total repository files: {len(paths)}")


# ============================================================
# Discover deployment services
# ============================================================

roots = defaultdict(list)
groups = defaultdict(list)
review = []


for p in paths:

    # Match both directory structures:
    #
    # wbr_actions/ansible-role/<service>/
    # wbr_actions/ansible/<service>/

    match = re.match(
        r"^(wbr_actions/ansible(?:-role)?/([^/]+))/(.+)$",
        p
    )

    if match:

        root, name, relative_path = match.groups()

        roots[root].append(p)

        # Identify deployment entry points

        if re.fullmatch(
            r"(?:(?:[\w.-]+[-_])?deployment|deploy_application)\.ya?ml",
            relative_path,
            re.IGNORECASE
        ):
            groups[name].append((root, p))

    elif re.search(
        r"deploy.*\.ya?ml$",
        p,
        re.IGNORECASE
    ):
        review.append(p)


if not roots:
    sys.exit(
        "No matching wbr_actions directories found. "
        "Check repository and branch."
    )


print(f"Deployment candidates discovered: {len(groups)}")


# ============================================================
# Create output directory
# ============================================================

out = Path(
    tempfile.mkdtemp(
        prefix="wbr-",
        dir="."
    )
).resolve()


def save(filename, lines):

    (out / filename).write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8"
    )


# ============================================================
# Initialize management summary
# ============================================================

index = [
    "# WBR Deployment Analysis",
    "",
    f"Git Commit: `{rev}`",
    "",
    "## Scope",
    "",
    "- Directory totals include all tracked files.",
    "- Physical lines include comments and blank lines.",
    "- Binary and non-UTF8 files are excluded from LOC.",
    "- External CADP wrapper repositories are excluded.",
    "- External shared role totals are excluded.",
    "",
    "## Deployment Inventory",
    "",
    "| Service | Roots | Files | LOC | Jinja Templates | Status |",
    "|---|---:|---:|---:|---:|---|"
]


used = set()


# ============================================================
# Analyze each microservice
# ============================================================

for name, entries in sorted(groups.items()):

    print(f"Analyzing: {name}")

    # Deduplicate deployment directories

    directories = sorted(
        set(directory for directory, _ in entries)
    )

    used.update(directories)

    # Determine migration status

    if name == REFERENCE_SERVICE:

        status = "WBRNS migration completed (owner confirmed)"

    else:

        status = "AAP projection only"

    if len(entries) > 1:

        status += " / verify active entry"

    # Collect all service-specific files

    files = sorted(
        p
        for directory in directories
        for p in roots[directory]
    )

    rows = []
    total_lines = 0

    # ========================================================
    # Calculate lines of code
    # ========================================================

    for p in files:

        content = git(
            "cat-file",
            "blob",
            rev + ":" + p
        )

        try:

            if b"\0" in content:

                line_count = None

            else:

                line_count = len(
                    content.decode("utf-8").splitlines()
                )

        except UnicodeDecodeError:

            line_count = None

        total_lines += line_count or 0

        display_count = (
            "Excluded"
            if line_count is None
            else str(line_count)
        )

        rows.append(
            f"| {p} | {display_count} |"
        )

    # ========================================================
    # Count Jinja2 templates
    # ========================================================

    template_count = sum(
        p.endswith(".j2")
        for p in files
    )

    # ========================================================
    # Add service to summary
    # ========================================================

    index.append(
        f"| [{name}]({name}.md) "
        f"| {len(directories)} "
        f"| {len(files)} "
        f"| {total_lines} "
        f"| {template_count} "
        f"| {status} |"
    )

    # ========================================================
    # Generate individual service report
    # ========================================================

    report = [
        f"# {name}",
        "",
        f"Git Commit: `{rev}`",
        "",
        f"Migration Status: {status}",
        "",
        "## Deployment Entry Points",
        ""
    ]

    report.extend(
        f"- `{p}`"
        for _, p in entries
    )

    report.extend([
        "",
        "## Current Implementation Metrics",
        "",
        "| Metric | Measured Value |",
        "|---|---:|",
        f"| Deployment Directories | {len(directories)} |",
        f"| Files | {len(files)} |",
        f"| Lines of Code | {total_lines} |",
        f"| Local Jinja2 Templates | {template_count} |",
        "",
        "Metrics include all identified service directories.",
        "Verify the active deployment scope before reporting.",
        "",
        "## File Breakdown",
        "",
        "| File Path | Lines |",
        "|---|---:|"
    ])

    report.extend(rows)

    report.extend([
        "",
        "---",
        "",
        "## Business Justification — Working Draft",
        "",
        "WBRNS is the only confirmed AAP migration.",
        "Its migration results are reference data.",
        "",
        "The current deployment baseline requires",
        "workflow evidence or a manual runbook.",
        "",
        "### 1. Deployment Time Savings",
        "",
        "| Metric | Current | Proposed AAP | Improvement |",
        "|---|---|---|---|",
        "| Execution Model | TBD | TBD | TBD |",
        "| Deployment Layers | TBD | TBD | TBD |",
        "| Manual Intervention | TBD | TBD | TBD |",
        "| Deployment Duration | TBD | TBD | TBD |",
        "| Engineer Hands-on Time | TBD | TBD | TBD |",
        "| Annual Hours Saved | TBD | TBD | TBD |",
        "",
        "### 2. Maintenance Time Savings",
        "",
        "| Routine Change | Current | Proposed AAP |",
        "|---|---|---|",
        "| Add/remove server | TBD | TBD |",
        "| Deployment logic changes | TBD | TBD |",
        "| Configuration changes | TBD | TBD |",
        "| Template maintenance | TBD | TBD |",
        "| Environment onboarding | TBD | TBD |",
        "| Dependency upgrades | TBD | TBD |",
        "",
        "### 3. Code Reduction or Manual Work Removed",
        "",
        "| Metric | Current | Proposed AAP | Reduction |",
        "|---|---:|---:|---:|",
        f"| Files | {len(files)} | TBD | TBD |",
        f"| Lines of Code | {total_lines} | TBD | TBD |",
        f"| Local Templates | {template_count} | TBD | TBD |",
        "| Direct Role Calls | TBD | TBD | TBD |",
        "| Wrapper Layers | TBD | TBD | TBD |",
        "",
        "For CADP migration, include verified wrapper",
        "repository metrics separately.",
        "",
        "For manual deployment, identify manual SOP steps",
        "and corresponding automated actions.",
        "",
        "### 4. Migration Complexity",
        "",
        "- Shared role compatibility: TBD",
        "- Service-specific requirements: TBD",
        "- Migration complexity: TBD",
        "- Additional dependencies: TBD",
        "",
        "### 5. Leadership Summary",
        "",
        "Pending workflow and architecture validation."
    ])

    save(
        name + ".md",
        report
    )


# ============================================================
# Save summary report
# ============================================================

index.extend([
    "",
    "---",
    "",
    f"Total unique deployment candidates: **{len(groups)}**",
    "",
    "See review.txt for unmatched directories",
    "and additional deployment paths."
])


save(
    "index.md",
    index
)


# ============================================================
# Save unmatched directories for manual review
# ============================================================

save(
    "review.txt",
    sorted(set(roots) - used) + review
)


# ============================================================
# Print execution summary
# ============================================================

print()
print("=" * 60)
print("WBR DEPLOYMENT ANALYSIS COMPLETED")
print("=" * 60)
print(f"Git commit: {rev}")
print(f"Services discovered: {len(groups)}")
print(f"Output directory: {out}")
print(f"Summary report: {out / 'index.md'}")
print(f"Review file: {out / 'review.txt'}")
print("=" * 60)