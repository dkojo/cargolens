"""Synthetic trade context: countries, ports, routes and traders with a hidden risk structure.

Ethics note: every country, port and company name here is FICTIONAL. Using real country names
with made-up risk levels would bake an arbitrary (and potentially discriminatory) bias into
the model and the dissertation figures. The latent risk values below are illustrative
parameters, not claims about any real place or organisation.

How risk is planted (and what the model should later rediscover):
  * each shipper has a hidden propensity to misdeclare (most are near zero, a few are high)
  * some origins and transshipment routes carry modestly higher risk
  * new traders are riskier; AEO-certified (trusted) traders are much less risky
  * observable history (prior inspections and findings) is a NOISY reflection of the hidden propensity
The risk model never sees the hidden values, only the observable features, as in reality.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from ..catalog import CATEGORY_KEYS, CATEGORY_PRIOR

# name -> (port of loading, illustrative origin risk in [-1, 1])
COUNTRIES: dict[str, tuple[str, float]] = {
    "Valdoria": ("Port Aurel", -0.6),
    "Kestrana": ("Kestra Bay", -0.3),
    "Morvania": ("Morvik", 0.1),
    "Ostrevia": ("Ostrel Harbour", 0.4),
    "Talamar": ("Talamar Docks", -0.2),
    "Brenmark": ("Brenhaven", -0.5),
    "Zephyria": ("Port Zephyr", 0.7),
    "Quellan": ("Quell Point", 0.2),
    "Arvenland": ("Arvenport", -0.4),
    "Sorrentia": ("Sorren Quay", 0.5),
    "Lunaris": ("Lunar Harbour", 0.0),
    "Corvalis": ("Corva Terminal", 0.3),
}

# Transshipment hubs: illustrative extra risk when a route passes through them.
HUBS: dict[str, float] = {"Hub Calder": 0.1, "Hub Sinmara": 0.6, "Hub Ostrel": 0.3}

PORT_OF_DISCHARGE = "Port Meridian"   # the (fictional) border post running CargoLens

_NAME_A = ["Amber", "Blue Harbor", "Cedar", "Delta Ridge", "Evergreen", "Falcon", "Granite", "Horizon",
           "Ironbridge", "Juniper", "Kingsway", "Lakeside", "Maple", "Northgate", "Oakfield", "Pinecrest",
           "Quarry", "Riverstone", "Silverline", "Tidewater", "Upland", "Vantage", "Westbrook", "Yellowfield"]
_NAME_B = ["Trading", "Imports", "Exports", "Logistics", "Supply", "Commerce", "Industries", "Global", "Merchants"]
_NAME_C = ["Co.", "Ltd", "LLC", "Group", "& Sons", "Partners"]


@dataclass
class Trader:
    trader_id: str
    name: str
    country: str
    role: str                     # "shipper" or "consignee"
    kind: str                     # "company" or "individual" (private importer of personal effects)
    years_trading: int
    aeo_certified: bool           # Authorised Economic Operator: vetted, trusted trader
    prior_shipments: int
    prior_inspections: int
    prior_findings: int           # inspections that found an irregularity
    specialties: list[str]        # goods categories this trader normally handles
    # Personal-effects declarations by this importer in the last 12 months (excluding this one).
    # Returning-resident relief is normally claimed once; repeated claims are the pattern by which
    # small quantities of identical high-value goods (e.g. one or two laptops per trip) are
    # imported duty-free while each single shipment looks innocent.
    personal_declarations_12m: int
    hidden_risk: float            # LATENT: never shown to the model or the UI

    def public(self) -> dict:
        """Everything except the latent risk: what a real system would actually know."""
        out = asdict(self)
        out.pop("hidden_risk")
        return out


def _company_name(rng: np.random.Generator, used: set[str]) -> str:
    while True:
        n = f"{rng.choice(_NAME_A)} {rng.choice(_NAME_B)} {rng.choice(_NAME_C)}"
        if n not in used:
            used.add(n)
            return n


def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def make_traders(rng: np.random.Generator, n: int, role: str, used_names: set[str]) -> list[Trader]:
    names = list(COUNTRIES)
    cats = list(CATEGORY_KEYS)
    prior = np.array([CATEGORY_PRIOR[c] for c in cats])
    traders = []
    for i in range(n):
        country = str(rng.choice(names)) if role == "shipper" else "Domestic"
        # Heavy-tailed risk: most traders are honest, a small minority are not.
        hidden = float(rng.standard_normal() * 0.6 + (2.2 if rng.random() < 0.06 else 0.0))
        years = int(np.clip(rng.gamma(2.0, 4.0), 0, 40))
        aeo = bool(years >= 3 and hidden < 0.8 and rng.random() < 0.25)
        prior_ship = int(rng.poisson(6 + 5 * years))
        prior_insp = int(rng.binomial(prior_ship, 0.12)) if prior_ship else 0
        p_find = float(_sigmoid(-3.0 + 1.4 * hidden))
        prior_find = int(rng.binomial(prior_insp, p_find)) if prior_insp else 0
        k = 1 if rng.random() < 0.7 else 2
        specialties = list(rng.choice(cats, size=k, replace=False, p=prior))
        traders.append(Trader(
            trader_id=f"{'SHP' if role == 'shipper' else 'CNS'}-{i + 1:04d}",
            name=_company_name(rng, used_names), country=country, role=role, kind="company",
            years_trading=years, aeo_certified=aeo, prior_shipments=prior_ship,
            prior_inspections=prior_insp, prior_findings=prior_find,
            specialties=[str(s) for s in specialties], personal_declarations_12m=0, hidden_risk=hidden,
        ))
    return traders


def make_individuals(rng: np.random.Generator, n: int) -> list[Trader]:
    """Private importers (consignees of personal-effects shipments).

    Deliberately identified by ID only (no invented personal names), as a real system would
    pseudonymise individuals in analytics.
    """
    people = []
    for i in range(n):
        abuser = rng.random() < 0.10
        hidden = float(rng.standard_normal() * 0.5 + (2.4 if abuser else 0.0))
        declarations = int(rng.poisson(4.0) + 2) if abuser else int(rng.poisson(0.15))
        insp = int(rng.binomial(declarations, 0.3)) if declarations else 0
        finds = int(rng.binomial(insp, float(_sigmoid(-2.5 + 1.2 * hidden)))) if insp else 0
        people.append(Trader(
            trader_id=f"IND-{i + 1:04d}", name=f"Private importer IND-{i + 1:04d}", country="Domestic",
            role="consignee", kind="individual", years_trading=0, aeo_certified=False,
            prior_shipments=declarations, prior_inspections=insp, prior_findings=finds,
            specialties=["personal_effects"], personal_declarations_12m=declarations, hidden_risk=hidden,
        ))
    return people


def make_route(rng: np.random.Generator, origin: str) -> list[str]:
    """Transshipment ports between loading and discharge (0-2 hubs)."""
    k = int(rng.choice([0, 1, 2], p=[0.55, 0.35, 0.10]))
    return [str(h) for h in rng.choice(list(HUBS), size=k, replace=False)] if k else []


def risk_logit(shipper: Trader, consignee: Trader, origin: str, route: list[str]) -> float:
    """Latent log-odds that a shipment is irregular (before calibration to the target prevalence)."""
    origin_risk = COUNTRIES[origin][1]
    hub_risk = max((HUBS[h] for h in route), default=0.0)
    new_trader = 1.0 if shipper.years_trading < 2 else 0.0
    # For personal-effects shipments the importer, not the forwarder, drives the risk.
    w_cons = 1.3 if consignee.kind == "individual" else 0.5
    w_ship = 0.4 if consignee.kind == "individual" else 1.3
    return (w_ship * shipper.hidden_risk + w_cons * consignee.hidden_risk + 0.6 * origin_risk
            + 0.7 * hub_risk + 0.6 * new_trader - 1.2 * float(shipper.aeo_certified))


def calibrate_intercept(logits: np.ndarray, target_rate: float) -> float:
    """Find intercept a so that mean(sigmoid(a + logits)) == target_rate (bisection)."""
    lo, hi = -15.0, 15.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if _sigmoid(mid + logits).mean() > target_rate:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2
