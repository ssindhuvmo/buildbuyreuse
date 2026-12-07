"""Step 5 - Cost engine. No AI: plain arithmetic you can check by hand.

Works out the five-year cost of every option (reuse, each buy product, build), line by line:

    upfront      year 0   setup days (reuse, buy) or the build estimate (build)
    integration  year 0   days per system in the brief's integrations list
    licences     years 1+ per-user price x 12 x (editors + viewers x viewer_price_share),
                          rising each year (buy); extra seats (reuse)
    run          years 1+ admin days (reuse, buy); hosting (build)
    maintenance  years 1+ a share of the build effort (build)
    exit         last year  days to export data and switch off

Effort is always days x day_rate x (1 + risk_buffer). Each line has a low and a high value:
build's range comes from its low / high estimate, licences' range from the price label
(list / estimated / given). A line with no figure stays unknown, and so does the option's
total; it is never guessed. Present value discounts year t by (1 + discount_rate) ** t.

All money is in the reporting currency set in rates.yaml. A price in another currency (a
step 3 vendor price, or a figure in the estimates file) is converted with exchange_rates.

Usage:
    python cost.py output/brief_example.requirements.json [more ...]

Reads the brief's reuse.json and market.json next to it, config/rates.yaml and, if it
exists, data/<brief>.estimates.yaml (build estimate, editors / viewers, prices you know). Writes
<brief>.cost.json. Step 4 reads it to score total cost of ownership (run cost.py first,
or re-run step 4 with --rescore afterwards).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from step4_score import build_options

DEFAULT_RATES = Path("config/rates.yaml")
DATA_DIR = Path("data")
CATEGORIES = ["upfront", "integration", "licences", "run", "maintenance", "exit"]
KINDS = ("reuse", "buy", "build")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def load_rates(path: Path = DEFAULT_RATES) -> dict:
    rates = yaml.safe_load(path.read_text(encoding="utf-8"))
    for key in ("years", "day_rate", "risk_buffer", "discount_rate", "licence_increase_per_year"):
        if key not in rates or float(rates[key]) < 0:
            raise ValueError(f"{path}: '{key}' is missing or negative")
    for key in ("setup_days", "integration_days_per_system", "admin_days_per_year", "exit_days"):
        missing = [k for k in KINDS if k not in rates.get(key, {})]
        if missing:
            raise ValueError(f"{path}: '{key}' needs a value for {', '.join(missing)}")
    for code, rate in (rates.get("exchange_rates") or {}).items():
        if float(rate) <= 0:
            raise ValueError(f"{path}: exchange rate for {code} must be above 0")
    if not 0 <= float(rates.get("viewer_price_share", 1.0)) <= 1:
        raise ValueError(f"{path}: 'viewer_price_share' must be between 0 and 1")
    if int(rates["years"]) < 1:
        raise ValueError(f"{path}: 'years' must be at least 1")
    return rates


def load_estimates(path: Path | None) -> dict:
    """Optional per-brief inputs. Missing file = no estimates."""
    if path is None or not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------

def currency(rates: dict) -> str:
    return rates.get("currency", "USD")


def fx_rate(code: str | None, rates: dict) -> float | None:
    """Multiplier from `code` to the reporting currency: 1 if it is the reporting currency,
    None if rates.yaml has no exchange rate for it."""
    code = (code or "USD").upper()
    if code == currency(rates):
        return 1.0
    rate = (rates.get("exchange_rates") or {}).get(code)
    return None if rate is None else float(rate)


def effort_cost(days: float, rates: dict) -> float:
    return days * float(rates["day_rate"]) * (1 + float(rates["risk_buffer"]))


def _line(category: str, year: int, low: float | None, high: float | None, basis: str) -> dict:
    return {"category": category, "year": year,
            "low": None if low is None else round(low, 2),
            "high": None if high is None else round(high, 2),
            "basis": basis}


def _days(key: str, kind: str, overrides: dict, rates: dict) -> float:
    return float(overrides.get(key, rates[key][kind]))


def licence_per_year(option: dict, product: dict | None, seats: dict,
                     overrides: dict, rates: dict) -> tuple[float | None, float | None, str, str]:
    """Year-1 licence cost as (low, high, basis, price_confidence)."""
    cur = currency(rates)
    if "licence_per_year" in overrides:
        code = str(overrides.get("licence_currency", cur)).upper()
        fx = fx_rate(code, rates)
        if fx is None:
            return None, None, f"No exchange rate for {code} in rates.yaml", "given"
        lo, hi = rates["price_range"]["given"]
        amount = float(overrides["licence_per_year"])
        fx_text = "" if fx == 1 else f" x {fx:g} {cur}/{code}"
        return (amount * fx * lo, amount * fx * hi,
                f"{code} {amount:,.0f} per year{fx_text}, from the estimates file", "given")
    if option["kind"] == "reuse":
        return 0.0, 0.0, "Already paid for; no extra licences assumed", "owned"

    price = (product or {}).get("price", {})
    label = price.get("label", "not_published")
    # Older market scans have only per_user_per_month_usd.
    per_user = price.get("per_user_per_month", price.get("per_user_per_month_usd"))
    code = str(price.get("currency") or "USD").upper()
    if per_user is None or label not in rates["price_range"]:
        return None, None, f"No usable price ({label}): {price.get('text', 'none found')}", label
    fx = fx_rate(code, rates)
    if fx is None:
        return None, None, f"Price in {code} but no exchange rate for {code} in rates.yaml", label
    editors, viewers = seats.get("editors"), seats.get("viewers")
    if editors is None and viewers is None:
        return None, None, "Per-user price known but the number of users is not", label

    share = float(overrides.get("viewer_price_share", rates.get("viewer_price_share", 1.0)))
    seat_count = (editors or 0) + (viewers or 0) * share
    lo, hi = rates["price_range"][label]
    base = float(per_user) * 12 * seat_count * fx
    fx_text = "" if fx == 1 else f" x {fx:g} {cur}/{code}"
    seat_text = f"{editors or 0} editors" + (f" + {viewers} viewers x {share:g}" if viewers else "")
    return (base * lo, base * hi,
            f"{code} {per_user:g} per user per month x 12 x ({seat_text}){fx_text} ({label} price)", label)


def option_lines(option: dict, product: dict | None, n_integrations: int, seats: dict,
                 estimates: dict, rates: dict) -> tuple[list[dict], str, list[str]]:
    """All cost lines for one option, its price confidence and anything missing."""
    kind = option["kind"]
    years = int(rates["years"])
    given = estimates.get("options") or {}
    overrides = given.get(option["name"]) or given.get(option["id"]) or {}   # by product name or id
    lines, missing = [], []

    # Upfront
    if kind == "build":
        build = estimates.get("build") or {}
        if "days_low" in build and "days_high" in build:
            d_lo, d_hi = float(build["days_low"]), float(build["days_high"])
            lines.append(_line("upfront", 0, effort_cost(d_lo, rates), effort_cost(d_hi, rates),
                               f"Build estimate {d_lo:g}-{d_hi:g} days"))
            confidence = "estimate"
        else:
            d_lo = d_hi = None
            lines.append(_line("upfront", 0, None, None, "No build estimate given"))
            missing.append("build estimate (days_low, days_high)")
            confidence = "missing"
    else:
        d = _days("setup_days", kind, overrides, rates)
        lines.append(_line("upfront", 0, effort_cost(d, rates), effort_cost(d, rates), f"Setup {d:g} days"))

    # Integration
    if "integration_days" in overrides:
        d, basis = float(overrides["integration_days"]), "from the estimates file"
    else:
        per = float(rates["integration_days_per_system"][kind])
        d, basis = per * n_integrations, f"{per:g} days x {n_integrations} systems"
    lines.append(_line("integration", 0, effort_cost(d, rates), effort_cost(d, rates),
                       f"Integration {d:g} days ({basis})"))

    # Licences
    if kind != "build":
        lo, hi, basis, confidence = licence_per_year(option, product, seats, overrides, rates)
        if lo is None:
            missing.append(f"licence price: {basis}")
        growth = float(rates["licence_increase_per_year"])
        for y in range(1, years + 1):
            factor = (1 + growth) ** (y - 1)
            lines.append(_line("licences", y, None if lo is None else lo * factor,
                               None if hi is None else hi * factor, basis))

    # Run and maintenance
    for y in range(1, years + 1):
        if kind == "build":
            hosting = float(overrides.get("hosting_per_year", rates["build"]["hosting_per_year"]))
            lines.append(_line("run", y, hosting, hosting, "Hosting and tooling"))
            share = float(rates["build"]["maintenance_share"])
            if d_lo is None:
                lines.append(_line("maintenance", y, None, None, "No build estimate given"))
            else:
                lines.append(_line("maintenance", y, effort_cost(d_lo * share, rates),
                                   effort_cost(d_hi * share, rates),
                                   f"{share:.0%} of build effort per year"))
        else:
            d = _days("admin_days_per_year", kind, overrides, rates)
            lines.append(_line("run", y, effort_cost(d, rates), effort_cost(d, rates), f"Admin {d:g} days a year"))

    # Exit
    d = _days("exit_days", kind, overrides, rates)
    lines.append(_line("exit", years, effort_cost(d, rates), effort_cost(d, rates), f"Exit {d:g} days"))
    return lines, confidence, missing


def summarise(lines: list[dict], rates: dict) -> dict:
    """Totals by category, nominal and present value. Any unknown line makes the total unknown."""
    r = float(rates["discount_rate"])
    complete = all(l["low"] is not None for l in lines)

    def total(rows, pv=False):
        if any(l["low"] is None for l in rows):
            return {"low": None, "high": None}
        disc = (lambda l: (1 + r) ** l["year"]) if pv else (lambda l: 1)
        return {"low": round(sum(l["low"] / disc(l) for l in rows), 2),
                "high": round(sum(l["high"] / disc(l) for l in rows), 2)}

    by_category = {c: total([l for l in lines if l["category"] == c]) for c in CATEGORIES
                   if any(l["category"] == c for l in lines)}
    return {"complete": complete, "by_category": by_category,
            "total_nominal": total(lines), "total_pv": total(lines, pv=True)}


def licensed_seats(requirements: dict, estimates: dict) -> dict:
    """Editors and viewers, from the estimates file first, then the brief.

    External participants (e.g. guests on a call) are not licensed. An estimates file may give
    `users` instead of `editors`; a brief with only a total counts it as editors.
    """
    users = requirements.get("users") or {}
    editors = estimates.get("editors", estimates.get("users", users.get("editors")))
    viewers = estimates.get("viewers", users.get("viewers"))
    if editors is None and viewers is None:
        editors = requirements.get("total_users")
    return {"editors": editors, "viewers": viewers}


def cost_options(requirements: dict, reuse: dict | None, market: dict | None,
                 rates: dict, estimates: dict) -> dict:
    products = (market or {}).get("products", [])
    n_integrations = len(requirements.get("constraints", {}).get("integrations", []))
    seats = licensed_seats(requirements, estimates)

    options = []
    for o in build_options(requirements, reuse, market):
        product = products[int(o["id"].split("_")[1]) - 1] if o["kind"] == "buy" else None
        lines, confidence, missing = option_lines(o, product, n_integrations, seats, estimates, rates)
        options.append({"id": o["id"], "kind": o["kind"], "name": o["name"],
                        "price_confidence": confidence, "missing": missing,
                        **summarise(lines, rates), "lines": lines})

    return {
        "need_summary": requirements.get("need_summary"),
        "currency": currency(rates),
        "seats": seats,
        "integrations": n_integrations,
        "rates": rates,
        "estimates": estimates,
        "options": options,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _brief_name(requirements_path: Path) -> str:
    return requirements_path.name.replace(".requirements.json", "")


def _load_optional(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _money(v: dict) -> str:
    if v["low"] is None:
        return "unknown"
    return f"{v['low']:>10,.0f}" if v["low"] == v["high"] else f"{v['low']:,.0f}-{v['high']:,.0f}"


def _print_result(result: dict) -> None:
    for o in result["options"]:
        print(f"    {o['name'][:40]:<40} ({o['kind']:<5}) 5-yr PV: {_money(o['total_pv']):>18}"
              f"  nominal: {_money(o['total_nominal']):>18}  [{o['price_confidence']}]")
        for m in o["missing"]:
            print(f"        missing: {m}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Step 5: five-year cost of each option (no AI).")
    parser.add_argument("requirements", nargs="+", type=Path, help="Path(s) to *.requirements.json from step 1")
    parser.add_argument("--rates", type=Path, default=DEFAULT_RATES, help="Rates file (default: config/rates.yaml)")
    args = parser.parse_args(argv)

    rates = load_rates(args.rates)
    for req_path in args.requirements:
        if not req_path.name.endswith(".requirements.json") or not req_path.exists():
            print(f"Skipping {req_path}: not an existing *.requirements.json file")
            continue
        name = _brief_name(req_path)
        requirements = json.loads(req_path.read_text(encoding="utf-8"))
        reuse = _load_optional(req_path.with_name(f"{name}.reuse.json"))
        market = _load_optional(req_path.with_name(f"{name}.market.json"))
        est_path = DATA_DIR / f"{name}.estimates.yaml"
        result = cost_options(requirements, reuse, market, rates, load_estimates(est_path))

        out_path = req_path.with_name(f"{name}.cost.json")
        out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        used = est_path.name if est_path.exists() else "no estimates file"
        print(f"{req_path.name}: {len(result['options'])} options -> {out_path.name} "
              f"({used}; {result['currency']})")
        _print_result(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
