"""Accuracy benchmark: score a package review against the answer keys in data/packages/<package>/truth/.

`plumb bench alpha` runs a review and scores it. `plumb bench alpha --saved out/reviews/alpha.json`
scores a saved review without calling any model, so anyone can re-check the published numbers.

The answer keys are written by the scripts that generate the documents, from the same manifest,
so they are exact: every price, exclusion, deviation and page is known. Alpha is the package the
prompts were developed on; beta is held out.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml
from rapidfuzz import fuzz

from .config import REPO_ROOT
from .ingest import slug

ROOT = Path(REPO_ROOT)
PACKAGES = ROOT / "data" / "packages"
CALIBRATION = Path(__file__).parent / "data" / "calibration.json"
STAMPS = {"approved": "APPROVED", "approved as noted": "APPROVED_AS_NOTED", "revise and resubmit": "REVISE_AND_RESUBMIT",
          "rejected": "REJECTED", "needs review": "NEEDS_REVIEW"}
WORST_FIRST = {"DEVIATES": 3, "MISSING": 2, "NEEDS_REVIEW": 1, "COMPLIES": 0}
STAMP_SEVERITY = {stamp: i for i, stamp in enumerate(("APPROVED", "APPROVED_AS_NOTED", "NEEDS_REVIEW", "REVISE_AND_RESUBMIT", "REJECTED"))}


def _package_dir(package: str) -> Path:
    root = PACKAGES.resolve()
    path = (root / package).resolve()
    if Path(package).name != package or path.parent != root:
        raise ValueError("Choose a package by name from data/packages.")
    return path


def truth_for(package: str) -> dict:
    d = _package_dir(package) / "truth"
    load = lambda p: yaml.safe_load(p.read_text()) if p.is_file() else None  # noqa: E731
    return {"bids": load(d / "bids_truth.yaml"), "compliance": load(d / "compliance_gold.yaml")}


def _rate(hits: int, n: int) -> dict:
    return {"rate": round(hits / n, 4) if n else None, "hits": hits, "n": n}


def _pr(c: Counter) -> dict:
    tp, fp, fn = c["tp"], c["fp"], c["fn"]
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else None
    return {"precision": None if p is None else round(p, 4), "recall": None if r is None else round(r, 4),
            "f1": None if f1 is None else round(f1, 4), "tp": tp, "fp": fp, "fn": fn}


def _count(c: Counter, got: bool, want: bool) -> None:
    if got and want:
        c["tp"] += 1
    elif got:
        c["fp"] += 1
    elif want:
        c["fn"] += 1


def _eq(a, b, tol: float = 1.0) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


# ----------------------------------------------------------------------------- bid leveling


def map_bidders(bids: list[dict], truth_bidders: dict) -> dict[str, str]:
    """Our bidder name -> answer-key letter: by source file first, then letter, then company name."""
    by_file = {slug(Path(t["file"]).stem): k for k, t in truth_bidders.items()}
    out = {}
    for b in bids:
        k = by_file.get(b.get("doc_id", ""))
        if k is None and b["bidder"] in truth_bidders:
            k = b["bidder"]
        if k is None:
            name = (b["bidder"] or "").lower()
            best = max(truth_bidders, key=lambda x: fuzz.token_set_ratio(name, truth_bidders[x]["name"].lower()))
            if fuzz.token_set_ratio(name, truth_bidders[best]["name"].lower()) >= 80:
                k = best
        if k is not None:
            out[b["bidder"]] = k
    return out


def _our_status(cov: dict | None) -> str:
    if cov is None:
        return "missing"
    s, priced = cov["status"], (cov.get("price") or 0) > 0
    if s in ("INCLUDED", "QUALIFIED"):
        return "priced" if priced else "included"
    return {"EXCLUDED": "excluded", "SILENT": "silent", "BY_OTHERS": "by_others"}.get(s, s.lower())


def _true_status(s: str) -> str:
    return "included" if s.startswith("included") else s


def score_leveling(lev: dict, truth: dict) -> tuple[dict, list[tuple[float, bool]]]:
    tb = truth["bidders"]
    m = map_bidders(lev["bids"], tb)
    scope_ids = [s["id"] for s in truth["scope_items"]]
    hits = Counter()
    n = Counter()
    excl, silent, arith, esc, qual, lapse = (Counter() for _ in range(6))
    invented, errors, total_err, pairs = [], [], [], []
    for b in lev["bids"]:
        k = m.get(b["bidder"])
        if k is None:
            continue
        t = tb[k]
        ok_base = _eq(b.get("base_total"), t["base_total_stated"])
        ok_level = _eq(b.get("leveled_total"), t["leveled_total"])
        n["base"] += 1
        hits["base"] += ok_base
        n["leveled"] += 1
        hits["leveled"] += ok_level
        if b.get("leveled_total") is not None:
            total_err.append(abs(b["leveled_total"] - t["leveled_total"]))
        if not ok_level:
            errors.append(f"{k}: leveled {b.get('leveled_total')} vs {t['leveled_total']}")
        pairs.append((float(b.get("confidence") or 0.0), ok_base and ok_level))

        cov = {c["scope_id"]: c for c in b.get("coverage", [])}
        for sid in scope_ids:
            want = _true_status(t["scope_status"].get(sid, "silent"))
            c = cov.get(sid)
            got = _our_status(c)
            n["status"] += 1
            hits["status"] += got == want
            if got != want:
                errors.append(f"{k} {sid}: {got} vs {want}")
            _count(excl, got == "excluded", want == "excluded")
            _count(silent, got == "silent", want == "silent")
            price = (t.get("line_items_by_scope_id") or {}).get(sid)
            if price:  # an explicit nonzero price printed in the bid
                n["price"] += 1
                hits["price"] += _eq(c.get("price") if c else None, price)
            elif c and (c.get("price") or 0) > 0 and want != "excluded":
                invented.append(f"{k} {sid}: price {c['price']:,.0f} that the bid does not state")

        ours = {p["scope_id"]: p.get("amount") for p in b.get("plugs", [])}
        theirs = t.get("plugs") or {}
        for sid in set(ours) | set(theirs):
            n["plug"] += 1
            hits["plug"] += _eq(ours.get(sid), theirs.get(sid))

        flags = [f.lower() for f in b.get("risk_flags", [])]
        _count(arith, b.get("arithmetic_flag") is not None, t.get("arithmetic_discrepancy") is not None)
        _count(esc, any("not firm" in f for f in flags), bool((t.get("escalation_clause") or {}).get("present")))
        _count(qual, any(f.startswith("qualification") for f in flags), bool(t.get("qualifications")))
        _count(lapse, any("before the planned award" in f for f in flags), bool(t["validity"].get("expires_before_planned_award")))
        n["validity"] += 1
        hits["validity"] += str(b.get("validity_expires")) == str(t["validity"]["expiry_date"])
        lt, tlt = b.get("lead_time") or {}, t.get("lead_time") or {}
        n["lead_time"] += 1
        hits["lead_time"] += _eq(lt.get("low_weeks"), tlt.get("weeks_low"), 0.01) and _eq(lt.get("high_weeks"), tlt.get("weeks_high"), 0.01)

    out = {
        "bidders_matched": _rate(len(set(m.values())), len(tb)),
        "stated_total_exact": _rate(hits["base"], n["base"]),
        "leveled_total_exact": _rate(hits["leveled"], n["leveled"]),
        "leveled_total_mean_abs_error_usd": round(sum(total_err) / len(total_err), 2) if total_err else None,
        "scope_status_accuracy": _rate(hits["status"], n["status"]),
        "line_price_exact": _rate(hits["price"], n["price"]),
        "plug_exact": _rate(hits["plug"], n["plug"]),
        "exclusions": _pr(excl),
        "silent_items": _pr(silent),
        "arithmetic_errors": _pr(arith),
        "escalation_clauses": _pr(esc),
        "spec_qualifications": _pr(qual),
        "validity_lapses_before_award": _pr(lapse),
        "validity_date_exact": _rate(hits["validity"], n["validity"]),
        "lead_time_weeks_exact": _rate(hits["lead_time"], n["lead_time"]),
        "invented_prices": invented,
        "unmatched_bidders": [b["bidder"] for b in lev["bids"] if b["bidder"] not in m],
        "errors": errors,
    }
    return out, pairs


# ----------------------------------------------------------------------------- submittal compliance


def clause_key(c: str) -> str:
    c = (c or "").lower().strip().rstrip(".")
    c = re.sub(r"^(article|section|paragraph|para|clause)\s+", "", c)
    c = re.sub(r"[\s()]+", ".", c)
    return re.sub(r"\.+", ".", c).strip(".")


def match_requirement(req: dict, gold_reqs: list[dict]) -> dict | None:
    """The answer-key requirement an extracted requirement corresponds to.

    Requirement text is verbatim from the spec on both sides, so near-identical text wins; the clause
    number is the fallback, because nested spec numbering (2.2.3.a vs 2.2.2.3.a) is easy to misread.
    """
    if not gold_reqs:
        return None
    text = (req.get("text") or "").lower()
    sim = lambda g: fuzz.ratio(text, g["text"].lower())  # noqa: E731  (whole-text, so a fragment cannot match a long clause)
    best = max(gold_reqs, key=sim)
    if sim(best) >= 85:
        return best
    same = [g for g in gold_reqs if clause_key(g["clause"]) == clause_key(req.get("clause", ""))]
    if same:
        best_same = max(same, key=lambda g: fuzz.token_set_ratio(text, g["text"].lower()))
        if len(same) == 1 or fuzz.token_set_ratio(text, best_same["text"].lower()) >= 60:
            return best_same
    return None


def score_compliance(compliance: dict, gold: dict) -> tuple[dict, list[tuple[float, bool]]]:
    by_file = {Path(s["file"]).name: code for code, s in gold["submittals"].items()}
    gold_reqs = gold["requirements"]
    found_ids: set[str] = set()
    extra = 0
    hits, n = Counter(), Counter()
    dev_auto, dev_flagged, miss = Counter(), Counter(), Counter()
    stamps, errors, pairs = {}, [], []
    reports = {code: [] for code in gold["submittals"]}
    for rep in compliance.values():
        code = by_file.get(Path(rep["submittal_doc"]).name)
        if code is not None:
            reports[code].append(rep)
    for code, submitted in reports.items():
        matched: dict[str, list[dict]] = {}
        if not submitted:
            errors.append(f"{code}: no report for {gold['submittals'][code]['file']}")
        for report in submitted:
            for f in report["findings"]:
                g = match_requirement(f["requirement"], gold_reqs)
                if g is None:
                    extra += 1
                else:
                    matched.setdefault(g["id"], []).append(f)
        found_ids |= set(matched)
        for g in gold_reqs:
            want = (g.get("expected") or {}).get(code)
            if not want:
                continue
            wv = want["verdict"]
            expected_page = want.get("page") if wv != "MISSING" else None
            n["expected"] += 1
            n["page"] += bool(expected_page)
            fs = matched.get(g["id"])
            if not fs:  # requirement never extracted: its verdict is a miss
                n["verdict"] += 1
                _count(dev_auto, False, wv == "DEVIATES")
                _count(dev_flagged, False, wv == "DEVIATES")
                _count(miss, False, wv == "MISSING")
                errors.append(f"{code} {g['clause']}: not extracted (expected {wv})")
                continue
            f = max(fs, key=lambda x: WORST_FIRST[x["verdict"]])
            got = f["verdict"]
            handoff = got == "NEEDS_REVIEW" or (f.get("handoff") or {}).get("needs_human", False)
            n["handoff"] += handoff
            _count(dev_flagged, got == "DEVIATES" or handoff, wv == "DEVIATES")
            _count(dev_auto, got == "DEVIATES", wv == "DEVIATES")
            _count(miss, got == "MISSING", wv == "MISSING")
            ev = f.get("submittal_evidence") or {}
            if expected_page:
                hits["page"] += bool(ev.get("verified") and ev.get("page") == expected_page)
            if got == "NEEDS_REVIEW":
                continue
            n["verdict"] += 1
            ok = got == wv
            hits["verdict"] += ok
            pairs.append((float(f.get("confidence") or 0.0), ok))
            if not ok:
                errors.append(f"{code} {g['clause']}: {got} vs {wv}")
        expected = STAMPS[gold["submittals"][code]["expected_review_code"].lower()]
        actual = max((report["action_code"] for report in submitted), key=STAMP_SEVERITY.__getitem__, default=None)
        stamps[code] = {"ours": actual, "expected": expected, "correct": actual == expected}
    return {
        "submittal_reports_found": _rate(sum(bool(matches) for matches in reports.values()), len(reports)),
        "requirements_found": _rate(len(found_ids), len(gold_reqs)),
        "extracted_not_in_key": extra,
        "verdict_accuracy": _rate(hits["verdict"], n["verdict"]),
        "end_to_end_verdict_accuracy": _rate(hits["verdict"], n["expected"]),
        "sent_to_a_person": _rate(n["handoff"], n["expected"]),
        "deviations_caught_automatically": _pr(dev_auto),
        "deviations_caught_or_sent_to_a_person": _pr(dev_flagged),
        "missing_items": _pr(miss),
        "evidence_page_exact": _rate(hits["page"], n["page"]),
        "review_stamp_correct": _rate(sum(s["correct"] for s in stamps.values()), len(stamps)),
        "stamps": stamps,
        "errors": errors,
    }, pairs


# ----------------------------------------------------------------------------- trust, calibration, cost


def _evidence(x):
    if isinstance(x, dict):
        if {"doc_id", "page", "quote", "verified"} <= x.keys():
            yield x
        for v in x.values():
            yield from _evidence(v)
    elif isinstance(x, list):
        for v in x:
            yield from _evidence(v)


def score_trust(review: dict) -> dict:
    """Citations checked by code, and answers given without a verified source and without a handoff (target: none)."""
    unique = {(e["doc_id"], e["page"], e["quote"]): e for e in _evidence(review)}
    unsupported, handoffs = [], 0
    for name, rep in review.get("compliance", {}).items():
        for f in rep["findings"]:
            handoffs += f["handoff"]["needs_human"]
            if f["verdict"] in ("COMPLIES", "DEVIATES") and not (f.get("submittal_evidence") or {}).get("verified") \
                    and not f["handoff"]["needs_human"]:
                unsupported.append(f"{name} {f['requirement']['clause']}: {f['verdict']} without a verified quote")
    for b in review["leveling"]["bids"]:
        handoffs += b["handoff"]["needs_human"]
        if b.get("base_total") is not None and not (b.get("base_evidence") or {}).get("verified") and not b["handoff"]["needs_human"]:
            unsupported.append(f"{b['bidder']}: total without a verified quote")
    return {"citations": len(unique), "citations_verified": _rate(sum(e["verified"] for e in unique.values()), len(unique)),
            "unsupported_answers": unsupported, "handoffs": handoffs}


def ece(pairs: list[tuple[float, bool]], bins: int = 5) -> float | None:
    """Expected calibration error: how far stated confidence is from observed accuracy, weighted by bin size."""
    if not pairs:
        return None
    err = 0.0
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        b = [(c, ok) for c, ok in pairs if lo <= c < hi or (i == bins - 1 and c >= 1.0)]
        if b:
            err += len(b) / len(pairs) * abs(sum(c for c, _ in b) / len(b) - sum(ok for _, ok in b) / len(b))
    return round(err, 4)


def fit_platt(pairs: list[tuple[float, bool]], steps: int = 3000, lr: float = 0.1, l2: float = 0.05) -> dict:
    """Fit p = sigmoid(a * logit(c) + b), pulled toward the identity (a=1, b=0) so a small sample cannot overfit."""
    xs = [math.log(min(max(c, 1e-4), 1 - 1e-4) / (1 - min(max(c, 1e-4), 1 - 1e-4))) for c, _ in pairs]
    ys = [1.0 if ok else 0.0 for _, ok in pairs]
    a, b = 1.0, 0.0
    for _ in range(steps):
        ga = gb = 0.0
        for x, y in zip(xs, ys):
            p = 1 / (1 + math.exp(-(a * x + b)))
            ga += (p - y) * x
            gb += p - y
        a -= lr * (ga / len(xs) + l2 * (a - 1))
        b -= lr * (gb / len(xs) + l2 * b)
    return {"a": round(a, 4), "b": round(b, 4), "n": len(pairs)}


def score_review(review: dict, package: str) -> tuple[dict, list[tuple[float, bool]]]:
    t = truth_for(package)
    meta = review["meta"]
    out: dict = {"package": package, "provider": meta["provider"], "model": meta["model"]}
    pairs: list[tuple[float, bool]] = []
    if t["bids"]:
        out["leveling"], p = score_leveling(review["leveling"], t["bids"])
        pairs += p
        m = map_bidders(review["leveling"]["bids"], t["bids"]["bidders"])
        rec = review["recommendation"]
        ours = m.get(rec["choice"], rec["choice"])
        expected = (t["bids"].get("recommended_award") or {}).get("bidder")  # a key may leave the award open
        out["recommendation"] = {"ours": ours, "expected": expected, "correct": (ours == expected) if expected else None,
                                 "sent_to_a_person": rec["handoff"]["needs_human"]}
    if t["compliance"]:
        out["compliance"], p = score_compliance(review.get("compliance", {}), t["compliance"])
        pairs += p
    out["trust"] = score_trust(review)
    out["calibration"] = {"n": len(pairs), "ece": ece(pairs),
                          "mean_confidence": round(sum(c for c, _ in pairs) / len(pairs), 4) if pairs else None,
                          "accuracy": round(sum(ok for _, ok in pairs) / len(pairs), 4) if pairs else None}
    out["cost"] = {k: meta.get(k) for k in ("llm_calls", "cache_hits", "input_tokens", "output_tokens", "cost_usd", "seconds")}
    return out, pairs


# ----------------------------------------------------------------------------- running and reporting


def run_review(package: str) -> dict:
    """Run the full review on a package, save it where the web app finds it, and return it as JSON."""
    from . import outbox as ob
    from .agents.conductor import review_package
    from .web.app import _package_inputs, _package_snapshot, _save_review, _saved_report

    pkg = _package_dir(package)
    inputs = _package_snapshot(pkg, _package_inputs(pkg))
    r = review_package(pkg)
    data = _saved_report(pkg, r, inputs)
    _save_review(package, data)
    data["outbox"] = [draft.model_dump(mode="json") for draft in ob.queue(r.outbox)]
    return data


def bench(packages: list[str], saved: list[Path] | None = None, fit: bool = False) -> dict:
    results, all_pairs = [], []
    for i, package in enumerate(packages):
        review = json.loads(saved[i].read_text()) if saved else run_review(package)
        res, pairs = score_review(review, package)
        results.append(res)
        all_pairs += pairs
    summary = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "packages": results,
               "calibration_overall": {"n": len(all_pairs), "ece": ece(all_pairs)}}
    if fit:
        if len(all_pairs) >= 30:
            params = fit_platt(all_pairs)
            CALIBRATION.write_text(json.dumps(params, indent=2) + "\n")
            summary["calibration_fit"] = params
        else:
            summary["calibration_fit"] = f"skipped: {len(all_pairs)} scored answers, need at least 30"
    out = ROOT / "out" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def _pct(x) -> str:
    return "n/a" if x is None else f"{x * 100:.0f}%"


def _frac(r: dict) -> str:
    return f"{_pct(r['rate'])} ({r['hits']}/{r['n']})" if r["n"] else "n/a"


def _prf(r: dict) -> str:
    return f"P {_pct(r['precision'])} · R {_pct(r['recall'])} (tp {r['tp']}, fp {r['fp']}, fn {r['fn']})"


def to_markdown(summary: dict) -> str:
    lines = ["| Measure | " + " | ".join(f"{p['package']} ({p['model']})" for p in summary["packages"]) + " |",
             "|---|" + "---|" * len(summary["packages"])]

    def row(label, fn):
        cells = []
        for p in summary["packages"]:
            try:
                cells.append(fn(p))
            except (KeyError, TypeError):
                cells.append("n/a")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    def _award(p):
        r = p["recommendation"]
        verdict = "no award in the key" if r["correct"] is None else "yes" if r["correct"] else "no"
        return f"{verdict} (ours: {r['ours'] or 'none'}{', sent to a person' if r.get('sent_to_a_person') else ''})"

    row("Recommended award matches the key", _award)
    row("Stated totals read exactly", lambda p: _frac(p["leveling"]["stated_total_exact"]))
    row("Leveled totals exact", lambda p: _frac(p["leveling"]["leveled_total_exact"]))
    row("Scope item status (priced / included / excluded / silent)", lambda p: _frac(p["leveling"]["scope_status_accuracy"]))
    row("Line prices exact", lambda p: _frac(p["leveling"]["line_price_exact"]))
    row("Plugs exact", lambda p: _frac(p["leveling"]["plug_exact"]))
    row("Exclusions found", lambda p: _prf(p["leveling"]["exclusions"]))
    row("Silent items found", lambda p: _prf(p["leveling"]["silent_items"]))
    row("Arithmetic errors found", lambda p: _prf(p["leveling"]["arithmetic_errors"]))
    row("Escalation clauses found", lambda p: _prf(p["leveling"]["escalation_clauses"]))
    row("Bids lapsing before award found", lambda p: _prf(p["leveling"]["validity_lapses_before_award"]))
    row("Lead times read exactly", lambda p: _frac(p["leveling"]["lead_time_weeks_exact"]))
    row("Prices invented", lambda p: str(len(p["leveling"]["invented_prices"])))
    row("Expected submittals reviewed", lambda p: _frac(p["compliance"]["submittal_reports_found"]))
    row("Spec requirements found", lambda p: _frac(p["compliance"]["requirements_found"]))
    row("Submittal verdicts correct (excluding abstentions)", lambda p: _frac(p["compliance"]["verdict_accuracy"]))
    row("Submittal verdicts correct (all expected)", lambda p: _frac(p["compliance"]["end_to_end_verdict_accuracy"]))
    row("Verdicts sent to a person", lambda p: _frac(p["compliance"]["sent_to_a_person"]))
    row("Deviations caught automatically", lambda p: _prf(p["compliance"]["deviations_caught_automatically"]))
    row("Deviations caught or sent to a person", lambda p: _prf(p["compliance"]["deviations_caught_or_sent_to_a_person"]))
    row("Review stamps correct", lambda p: _frac(p["compliance"]["review_stamp_correct"]))
    row("Verified submittal citations on expected pages", lambda p: _frac(p["compliance"]["evidence_page_exact"]))
    row("Citations verified on the page", lambda p: _frac(p["trust"]["citations_verified"]))
    row("Answers without a verified source or handoff", lambda p: str(len(p["trust"]["unsupported_answers"])))
    row("Calibration error (ECE, lower is better)", lambda p: "n/a" if p["calibration"]["ece"] is None else f"{p['calibration']['ece']:.3f} (n={p['calibration']['n']})")
    row("Model calls (cache hits)", lambda p: f"{p['cost']['llm_calls']} ({p['cost']['cache_hits']})")
    row("Cost per run", lambda p: f"${p['cost']['cost_usd']:.4f}")
    row("Time per run", lambda p: f"{p['cost']['seconds']:.0f} s")
    return "\n".join(lines) + "\n"
