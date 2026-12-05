"""M1 home-country and mechanical-status mappings (notebook step 8), copied verbatim.

These are documented M1 project conventions. Unknown labels raise instead of
being guessed, matching the notebook's coverage assertions.
"""

from __future__ import annotations

import pandas as pd

NATIONALITY_COUNTRY_VALUES: dict[str, tuple[str, ...]] = {
    "American": ("United States",), "American-Italian": ("United States", "Italy"),
    "Argentine": ("Argentina",), "Argentine-Italian": ("Argentina", "Italy"),
    "Argentinian": ("Argentina",), "Australian": ("Australia",),
    "Austrian": ("Austria",), "Belgian": ("Belgium",), "Brazilian": ("Brazil",),
    "British": ("United Kingdom",), "Canadian": ("Canada",), "Chilean": ("Chile",),
    "Chinese": ("China",), "Colombian": ("Colombia",), "Czech": ("Czech Republic",),
    "Danish": ("Denmark",), "Dutch": ("Netherlands",), "East German": ("Germany",),
    "Finnish": ("Finland",), "French": ("France",), "German": ("Germany",),
    "Hungarian": ("Hungary",), "Indian": ("India",), "Indonesian": ("Indonesia",),
    "Irish": ("Ireland",), "Italian": ("Italy",), "Japanese": ("Japan",),
    "Liechtensteiner": ("Liechtenstein",), "Malaysian": ("Malaysia",),
    "Mexican": ("Mexico",), "Monegasque": ("Monaco",), "New Zealander": ("New Zealand",),
    "Polish": ("Poland",), "Portuguese": ("Portugal",), "Rhodesian": (),
    "Russian": ("Russia",), "South African": ("South Africa",), "Spanish": ("Spain",),
    "Swedish": ("Sweden",), "Swiss": ("Switzerland",), "Thai": ("Thailand",),
    "Uruguayan": ("Uruguay",), "Venezuelan": ("Venezuela",),
}
CIRCUIT_COUNTRY_ALIASES: dict[str, str] = {
    "UK": "United Kingdom", "USA": "United States", "United States": "United States",
    "UAE": "United Arab Emirates", "Korea": "South Korea",
}

MECHANICAL_STATUS_GROUPS: tuple[tuple[str, str, str], ...] = (
    ("mechanical", "Reported component/system fault",
     "Engine|Gearbox|Transmission|Clutch|Hydraulics|Electrical|Radiator|Suspension|Brakes|Differential|Overheating|Driveshaft|Fuel pressure|Water pressure|Throttle|Steering|Electronics|Heat shield fire|Exhaust|Oil leak|Water leak|Fuel pump|Track rod|Oil pressure|Engine fire|Engine misfire|Pneumatics|Wheel bearing|Fuel system|Oil line|Launch control|Drivetrain|Ignition|Battery|Halfshaft|Crankshaft|Alternator|Oil pump|Fuel leak|Injection|Distributor|Turbo|CV joint|Water pump|Spark plugs|Fuel pipe|Oil pipe|Axle|Water pipe|Magneto|Supercharger|Power Unit|ERS|Cooling system"),
    ("mechanical", "Reported generic technical fault", "Mechanical|Technical"),
    ("non_mechanical", "Crash/contact/driving incident",
     "Accident|Collision|Spun off|Fatal accident|Collision damage|Debris"),
    ("non_mechanical", "Driver health",
     "Physical|Injured|Injury|Driver unwell|Eye injury|Illness"),
    ("non_mechanical", "Regulatory", "Disqualified|107% Rule|Underweight|Excluded"),
    ("non_mechanical", "Withdrawal/qualifying failure", "Withdrew|Did not qualify|Did not prequalify"),
    ("non_mechanical", "Refuelling operation", "Refuelling|Fuel rig"),
    ("uncertain", "Tyre/wheel/bodywork/safety equipment",
     "Tyre|Driver Seat|Puncture|Front wing|Wheel|Broken wing|Wheel rim|Tyre puncture|Wheel nut|Rear wing|Chassis|Safety belt|Brake duct|Seat|Undertray"),
    ("uncertain", "Unspecified cause or symptom",
     "Retired|Not classified|Handling|Fire|Fuel|Power loss|Vibrations|Safety|Stalled|Safety concerns|Not restarted|Damage|Out of fuel"),
)


def _status_policy() -> dict[str, str]:
    policy: dict[str, str] = {}
    for category, _group, labels in MECHANICAL_STATUS_GROUPS:
        for label in labels.split("|"):
            if label in policy:
                raise ValueError(f"Duplicate status rule: {label}")
            policy[label] = category
    return policy


_STATUS_POLICY = _status_policy()


def classify_mechanical_status(label: object) -> tuple[str, bool]:
    """Return (mechanical_class, rule_covered); uncertain/unknown is never forced."""
    if pd.isna(label):
        return "uncertain", False
    if label == "Finished" or pd.Series([label], dtype="string").str.fullmatch(
            r"\+\d+ Laps?", na=False).iloc[0]:
        return "non_mechanical", True
    if label in _STATUS_POLICY:
        return _STATUS_POLICY[label], True
    return "uncertain", False


def mechanical_status_mapping(status: pd.DataFrame) -> pd.DataFrame:
    mapping = status[["statusId", "status"]].copy()
    classified = [classify_mechanical_status(label) for label in mapping["status"]]
    mapping["mechanical_class"] = [category for category, _ in classified]
    covered = [rule for _, rule in classified]
    if not all(covered):
        unmapped = mapping.loc[[not rule for rule in covered], "status"].tolist()
        raise ValueError(f"Review new status labels before proceeding: {unmapped}")
    mapping["is_mechanical"] = pd.array(
        mapping["mechanical_class"].map({"mechanical": True, "non_mechanical": False}),
        dtype="boolean")
    return mapping


def driver_country_lookup(drivers: pd.DataFrame) -> pd.DataFrame:
    unmapped = sorted(set(drivers["nationality"].dropna()) - set(NATIONALITY_COUNTRY_VALUES))
    if unmapped or drivers["nationality"].isna().any():
        raise ValueError(f"Review new or missing nationality labels: {unmapped}")
    lookup = drivers[["driverId", "nationality"]].copy()
    # Build an object column explicitly: Series.map would convert tuples to lists.
    lookup["home_countries"] = pd.Series(
        [NATIONALITY_COUNTRY_VALUES[label] for label in lookup["nationality"]],
        index=lookup.index, dtype=object)
    return lookup


def circuit_country_lookup(circuits: pd.DataFrame) -> pd.DataFrame:
    if circuits["country"].isna().any():
        raise ValueError("Review missing circuit countries.")
    lookup = circuits[["circuitId", "country"]].copy()
    lookup["circuit_country"] = lookup["country"].map(
        lambda country: CIRCUIT_COUNTRY_ALIASES.get(country, country))
    return lookup


def classify_home_country(home_countries: object, circuit_country: object) -> object:
    """True/False when resolvable; pd.NA for unresolved labels (never 'away')."""
    if not isinstance(home_countries, tuple) or not home_countries or pd.isna(circuit_country):
        return pd.NA
    return circuit_country in home_countries
