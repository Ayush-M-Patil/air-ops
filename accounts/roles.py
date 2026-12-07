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

# The sidebar is built from this list. "roles" decides who sees (and may open) each item.
# Items with "url" point to a real page; items with "slug" open a "coming soon" page for now.
NAV = [
    {"label": "Missions",       "icon": "ti-target",         "url": "mission_select",                "roles": ALL},
    {"label": "Resources",      "icon": "ti-plane",          "slug": "resources",   "roles": ("planner", "commander", "admin")},
    {"label": "Schedule",       "icon": "ti-timeline",       "slug": "schedule",    "roles": ALL},
    {"label": "Disruptions",    "icon": "ti-alert-triangle", "slug": "disruptions", "roles": ("planner", "commander", "admin")},
    {"label": "Re-plan studio", "icon": "ti-adjustments",    "slug": "replan",      "roles": ("planner", "admin")},
    {"label": "Approvals",      "icon": "ti-checklist",      "slug": "approvals",   "roles": ("planner", "commander", "admin")},
    {"label": "Weather",        "icon": "ti-cloud-storm",    "slug": "weather",     "roles": ("planner", "commander", "admin")},
    {"label": "Simulation",     "icon": "ti-player-play",    "slug": "simulation",  "roles": ("planner", "admin")},
    {"label": "Analytics",      "icon": "ti-chart-bar",      "slug": "analytics",   "roles": ("planner", "commander", "admin")},
    {"label": "My tasks",       "icon": "ti-list-check",     "slug": "mytasks",     "roles": ("soldier",)},
    {"label": "Audit log",      "icon": "ti-file-text",      "slug": "audit",       "roles": ("commander", "admin")},
]