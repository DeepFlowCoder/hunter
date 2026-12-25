"""Helpers and fixtures of test_triage.py that other test files share; imported from here, never from the test file."""


def make_profile():
    return {
        "aim": {"title_points": {
            "program manager": 25, "operations manager": 20, "project manager": 15}},
        "lanes": {
            "priority_order": ["spine", "next-step", "adjacent"],
            "definitions": {
                "spine": {"keywords": ["program manager", "continuous improvement"]},
                "next-step": {"keywords": ["director", "head of operations"]},
                "adjacent": {"keywords": ["customer success", "support"]},
            },
        },
        "geography": {
            "tier1_points": 15, "tier1": ["remote us", "mexico"],
            "tier2_points": 13, "tier2": ["latin america"],
            "relocation_ok": ["spain"],
        },
        "comp": {
            "band_min": 80000, "band_max": 140000, "hard_floor": 60000,
            "points": {"in_band": 15, "above_band": 12,
                       "below_band_above_floor": 6, "below_floor": 0, "not_disclosed": 10},
        },
        "seniority": {"points": {"senior": 10, "manager": 8, "lead": 9, "junior": 3}},
        "skills": {"max_points": 20,
                   "keywords": ["sql", "python", "lean", "six sigma", "stakeholder management"]},
        "sector": {"points": {"saas": 15, "fintech": 13, "staffing": 2}},
        "disqualifiers": ["customer service representative", "staffing agency"],
        "deltas": {
            "warm_path_bonus": 5, "adjacent_lane_cap": "CONSIDER",
            "brand_gate": "+8", "brands": ["acme", "stripe"],
        },
    }


def make_two_profiles():
    fde = make_profile()
    fde["name"] = "ai-fde"
    fde["aim"]["title_points"] = {"forward deployed": 25}
    sops = make_profile()
    sops["name"] = "program-strategy-ops"
    return [("ai-fde", fde), ("program-strategy-ops", sops)]
