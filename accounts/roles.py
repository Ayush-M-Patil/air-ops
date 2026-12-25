# One place that defines every role and every menu item.
ROLES = {
    "planner": {
        "label": "Planner", "icon": "ti-route",
        "tagline": "Build and re-plan schedules",
        "can": ["Run baseline and stable re-optimisation",
                "Inject disruptions and replay scenarios",
                "Submit plans for commander approval"],
    },
    "commander": {
        "label": "Commander", "icon": "ti-shield-check",
        "tagline": "Review and approve plans",
        "can": ["Approve or reject submitted schedules",
                "Review before and after differences",
                "Read KPI analytics"],
    },
    "soldier": {
        "label": "Soldier", "icon": "ti-user",
        "tagline": "See your assignments",
        "can": ["View your approved tasks and timings",
                "See which tasks changed since the last plan"],
    },
    "admin": {
        "label": "Admin", "icon": "ti-settings",
        "tagline": "Manage mission data",
        "can": ["Edit premade mission and resource data",
                "Upload resource images",
                "Access every dashboard"],
    },
}

ALL = tuple(ROLES.keys())

# Classification levels: a higher number means more sensitive.
LEVELS = {1: "RESTRICTED", 2: "CONFIDENTIAL", 3: "SECRET"}
LEVEL_NUMBER = {name: number for number, name in LEVELS.items()}

# The sidebar is built from this list. "roles" decides who sees (and may open) each item.
# Items with "url" point to a real page; items with "slug" open a "coming soon" page for now.
NAV = [
    {"label": "Missions",       "icon": "ti-target",         "url": "mission_select",                "roles": ALL},
    {"label": "Disruptions",    "icon": "ti-alert-triangle", "url": "disruptions", "roles": ("planner", "commander", "admin")},
    {"label": "Re-plan studio", "icon": "ti-adjustments",    "url": "replan",      "roles": ("planner", "admin")},
    {"label": "Approvals",      "icon": "ti-checklist",      "url":"approvals",   "roles": ("planner", "commander", "admin")},
    {"label": "Weather",        "icon": "ti-cloud-storm",    "url": "weather",     "roles": ("planner", "commander", "admin")},
    {"label": "Simulation",     "icon": "ti-player-play",    "url": "simulation",  "roles": ("planner", "admin")},
    {"label": "Analytics",      "icon": "ti-chart-bar",      "url": "analytics",   "roles": ("planner", "commander", "admin")},
    {"label": "My tasks",       "icon": "ti-list-check",     "url": "my_tasks",     "roles": ("soldier",)},
    {"label": "Audit log",      "icon": "ti-file-text",      "url": "audit_log",                     "roles": ("commander", "admin")},
]
