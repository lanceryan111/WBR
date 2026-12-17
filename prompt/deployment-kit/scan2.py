# ============================================================
# Phase 2 - Ansible Role Analysis
# ============================================================

import yaml


print()
print("Starting Ansible role analysis...")


def load_yaml_file(path):

    content = git(
        "cat-file",
        "blob",
        rev + ":" + path
    )

    return list(
        yaml.load_all(
            content.decode("utf-8"),
            Loader=yaml.BaseLoader
        )
    )


def extract_role_name(item):

    if isinstance(item, str):
        return item.strip()

    if isinstance(item, dict):
        return (
            item.get("role")
            or item.get("name")
        )

    return None


def extract_roles(data, calls, warnings, active=None):

    if active is None:
        active = set()

    if not isinstance(data, (list, dict)):
        return

    if id(data) in active:
        warnings.append("Recursive YAML alias")
        return

    active.add(id(data))

    if isinstance(data, list):

        for item in data:
            extract_roles(
                item, calls, warnings, active
            )

    elif isinstance(data, dict):

        for key, value in data.items():

            if key == "roles":

                if isinstance(value, list):

                    for role in value:

                        name = extract_role_name(role)

                        if isinstance(name, str):
                            calls.append(name)
                        else:
                            warnings.append(
                                "Unresolved roles entry"
                            )

                else:
                    warnings.append(
                        "Non-list roles declaration"
                    )

            elif key in [
                "include_role",
                "import_role",
                "ansible.builtin.include_role",
                "ansible.builtin.import_role"
            ]:

                name = extract_role_name(value)

                if isinstance(name, str):
                    calls.append(name)

                else:
                    warnings.append(
                        f"Unresolved {key}"
                    )

            elif key in [
                "include_tasks",
                "import_tasks",
                "import_playbook",
                "ansible.builtin.include_tasks",
                "ansible.builtin.import_tasks",
                "ansible.builtin.import_playbook"
            ]:

                warnings.append(
                    f"External dependency: {key}"
                )

            elif key in [
                "tasks",
                "pre_tasks",
                "post_tasks",
                "handlers",
                "block",
                "rescue",
                "always"
            ]:

                extract_roles(
                    value, calls, warnings, active
                )

    active.remove(id(data))


analysis = {}


# ============================================================
# Collect role information for each service
# ============================================================

for name, entries in sorted(groups.items()):

    directories = sorted(
        set(directory for directory, _ in entries)
    )

    files = sorted(
        p
        for directory in directories
        for p in roots[directory]
    )

    role_calls = []
    warnings = []

    group_vars = [
        p for p in files
        if "/group_vars/" in p
    ]

    inventories = [
        p for p in files
        if (
            Path(p).name.lower().startswith("inventory")
            or "/inventories/" in p
        )
    ]

    task_files = [
        p for p in files
        if "/tasks/" in p
        and p.lower().endswith((".yml", ".yaml"))
    ]

    templates = [
        p for p in files
        if p.endswith(".j2")
    ]

    for _, deployment_file in entries:

        try:

            documents = load_yaml_file(
                deployment_file
            )

            for document in documents:

                extract_roles(
                    document,
                    role_calls,
                    warnings
                )

        except (
            yaml.YAMLError,
            UnicodeDecodeError
        ) as error:

            warnings.append(
                f"YAML parsing failed: "
                f"{deployment_file} "
                f"({type(error).__name__})"
            )

    static_roles = {
        role for role in role_calls
        if "{{" not in role
        and "{%" not in role
    }

    dynamic_roles = [
        role for role in role_calls
        if "{{" in role
        or "{%" in role
    ]

    if dynamic_roles:
        warnings.append(
            "Dynamic role names require review"
        )

    if len(entries) > 1:
        warnings.append(
            "Multiple deployment entries"
        )

    if not role_calls:
        warnings.append(
            "No direct role references identified"
        )

    analysis[name] = {
        "calls": role_calls,
        "roles": static_roles,
        "dynamic": dynamic_roles,
        "group_vars": group_vars,
        "inventories": inventories,
        "tasks": task_files,
        "templates": templates,
        "warnings": warnings
    }


# ============================================================
# Compare each service against WBRNS
# ============================================================

reference = analysis.get(
    REFERENCE_SERVICE, {}
)

reference_roles = reference.get(
    "roles", set()
)


matrix = [
    "# WBR AAP Migration Assessment",
    "",
    f"Git Commit: `{rev}`",
    "",
    f"Reference Service: `{REFERENCE_SERVICE}`",
    "",
    "Role overlap is based on direct static role names.",
    "It does not establish AAP compatibility.",
    "",
    "| Service | Calls | Unique Roles | Shared | Additional | Missing | Overlap | Group Vars | Inventory | Tasks | J2 |",
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
]


for name, data in sorted(analysis.items()):

    service_roles = data["roles"]

    common_roles = (
        service_roles & reference_roles
    )

    additional_roles = (
        service_roles - reference_roles
    )

    missing_roles = (
        reference_roles - service_roles
    )

    combined_roles = (
        service_roles | reference_roles
    )

    if reference_roles and service_roles:

        overlap = (
            len(common_roles)
            / len(combined_roles)
            * 100
        )

        overlap_text = f"{overlap:.1f}%"

    else:

        overlap_text = "N/A"

    if data["warnings"] or reference.get("warnings"):
        overlap_text += "*"

    matrix.append(
        f"| [{name}]({name}.md) "
        f"| {len(data['calls'])} "
        f"| {len(service_roles)} "
        f"| {len(common_roles)} "
        f"| {len(additional_roles)} "
        f"| {len(missing_roles)} "
        f"| {overlap_text} "
        f"| {len(data['group_vars'])} "
        f"| {len(data['inventories'])} "
        f"| {len(data['tasks'])} "
        f"| {len(data['templates'])} |"
    )

    # Append detailed analysis to existing service report

    detail = [
        "",
        "---",
        "",
        "## Ansible Role Analysis",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Direct Role Calls | {len(data['calls'])} |",
        f"| Unique Static Roles | {len(service_roles)} |",
        f"| Shared with WBRNS | {len(common_roles)} |",
        f"| Additional Roles | {len(additional_roles)} |",
        f"| Missing Reference Roles | {len(missing_roles)} |",
        f"| Role Overlap | {overlap_text} |",
        f"| Group Vars Files | {len(data['group_vars'])} |",
        f"| Inventory Files | {len(data['inventories'])} |",
        f"| Task Files | {len(data['tasks'])} |",
        "",
        "### Direct Role Calls in Declaration Order",
        ""
    ]

    detail.extend(
        f"{i}. `{role}`"
        for i, role in enumerate(
            data["calls"], start=1
        )
    )

    for title, values in [
        ("Roles Shared with WBRNS", common_roles),
        ("Additional Roles", additional_roles),
        ("Missing Reference Roles", missing_roles),
        ("Dynamic Roles", data["dynamic"]),
        ("Inventory Files", data["inventories"]),
        ("Group Variables", data["group_vars"]),
        ("Task Files", data["tasks"]),
        ("Local Templates", data["templates"]),
        ("Review Required", data["warnings"])
    ]:

        detail.extend([
            "",
            f"### {title}",
            ""
        ])

        if values:

            detail.extend(
                f"- `{value}`"
                for value in sorted(values)
            )

        else:

            detail.append("- None identified")

    with (out / f"{name}.md").open(
        "a",
        encoding="utf-8"
    ) as report_file:

        report_file.write(
            "\n".join(detail) + "\n"
        )


matrix.extend([
    "",
    "## Methodology",
    "",
    "- Calls count direct role declarations.",
    "- Unique roles exclude dynamic names.",
    "- Shared roles are also present in WBRNS.",
    "- Additional roles are absent from WBRNS.",
    "- Missing roles are only present in WBRNS.",
    "- Overlap uses Jaccard similarity.",
    "- An asterisk indicates review is required.",
    "- Imported task contents are not recursively analyzed.",
    "- Role overlap does not establish migration effort.",
    "- Runtime conditions and role parameters require review."
])


save(
    "migration-matrix.md",
    matrix
)


print()
print("=" * 60)
print("ANSIBLE ROLE ANALYSIS COMPLETED")
print("=" * 60)
print(f"Reference roles: {len(reference_roles)}")
print(f"Services analyzed: {len(analysis)}")
print(f"Report: {out / 'migration-matrix.md'}")
print("=" * 60)