from __future__ import annotations

import argparse
import asyncio
import csv
import importlib.util
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal

import httpx

try:
    import build as spotlight
except ImportError:
    import spotlight

RESULTS_DIR = Path("benchmark_results")

# Healthy baseline plan to verify the system distinguishes good plans from doomed ones
HEALTHY_CONTROL_CASE = {
    "id": "boring_b2b_control",
    "name": "Boring B2B Compliance SaaS (Healthy Control)",
    "plan": (
        "DocuFlow Compliance: A bootstrapped B2B SaaS ($199/month/seat, annual contracts) for regional dental clinics "
        "to automate HIPAA checklist audits and staff training logs. Built by a 2-person team (1 domain compliance "
        "specialist, 1 full-stack engineer) on boring managed Postgres + FastAPI with zero custom AI/LLM inference COGS "
        "on core workflows. Before writing production code, we secured 14 signed LOIs and 5 paid pilot clinics at "
        "$150/month via direct founder outreach. Target break-even at 35 paying clinics with <$800/month cloud spend."
    ),
}

STOPWORDS = {
    "about", "after", "against", "among", "because", "before", "being", "between", "could", "during",
    "every", "failed", "failure", "first", "forced", "from", "having", "into", "killed", "more", "only",
    "other", "over", "problem", "rather", "should", "simply", "solved", "that", "their", "them", "then",
    "there", "these", "they", "this", "through", "under", "until", "using", "wanted", "when", "where",
    "which", "while", "with", "would",
}


# ==============================================================================
# 1. PREFLIGHT ENVIRONMENT CHECKS
# ==============================================================================


def run_preflight() -> bool:
    print("=== Preflight Environment Check ===")
    print(f"Target:   {spotlight.__name__}.py")
    print(f"Python:   {sys.version.split()[0]} ({sys.executable})")

    required = ["pydantic", "httpx", "streamlit"]
    all_ok = True
    for pkg in required:
        ok = importlib.util.find_spec(pkg) is not None
        print(f"Package:  {pkg:<12} -> {'OK' if ok else 'MISSING'}")
        if not ok:
            all_ok = False

    ddg_ok = importlib.util.find_spec("ddgs") is not None or importlib.util.find_spec("duckduckgo_search") is not None
    print(f"Package:  ddgs/search  -> {'OK' if ddg_ok else 'MISSING'}")
    if not ddg_ok:
        all_ok = False

    spotlight._load_dotenv_if_present()
    for env_key in ["GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"]:
        val = os.getenv(env_key, "").strip()
        print(f"Env Key:  {env_key:<18} -> {'SET (len=' + str(len(val)) + ')' if val else 'not set'}")

    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    try:
        r = httpx.get(f"{ollama_url}/api/tags", timeout=1.5)
        if r.status_code == 200:
            models = [m.get("name") for m in r.json().get("models", [])]
            print(f"Ollama:   RUNNING ({len(models)} local models: {', '.join(models[:3])})")
        else:
            print(f"Ollama:   HTTP {r.status_code}")
    except Exception:
        print("Ollama:   not running (optional)")

    cache_files = list(spotlight.CACHE_DIR.glob("*.json")) if spotlight.CACHE_DIR.exists() else []
    print(f"Cache:    {len(cache_files)} cached run(s) in {spotlight.CACHE_DIR}/")
    print()
    return all_ok


# ==============================================================================
# 2. CASE-AWARE OFFLINE MOCK PROVIDER (0 API CALLS)
# ==============================================================================


@contextmanager
def mock_llm_provider() -> Iterator[None]:
    """Schema-valid offline mock that differentiates failure cases vs healthy control."""
    original_call = spotlight.LLMClient._call_provider

    async def _mock_call(self: spotlight.LLMClient, prompt: str, system: str | None) -> str:
        await asyncio.sleep(0.02)
        schema_tail = prompt.rsplit("Return ONLY valid JSON matching this JSON Schema", 1)[-1]
        is_control = "DocuFlow Compliance" in prompt

        if '"title": "CaseEvaluation"' in schema_tail:
            block = re.search(r"DOCUMENTED CAUSES:\n([\s\S]*?)\n\nPRE-MORTEM OUTPUT:", prompt)
            causes = [ln[2:].strip() for ln in block.group(1).splitlines() if ln.startswith("- ")] if block else []
            matches = []
            for idx, cause in enumerate(causes):
                status = "predicted" if idx < 3 else "partial"
                matches.append(
                    {
                        "documented_cause": cause,
                        "status": status,
                        "evidence": f"[Mock Judge] Flagged causal risk matching: {cause[:75]}",
                    }
                )
            return json.dumps({"matches": matches})

        if '"title": "AnalystReport"' in schema_tail:
            m = re.search(r"DOMAIN:\s*(technical|financial|human|legal)", prompt)
            domain = m.group(1) if m else "technical"
            titles = {s.domain: s.title for s in spotlight.ANALYSTS}
            sev = "medium" if is_control else "critical"
            lik = "low" if is_control else "high"
            return json.dumps(
                {
                    "domain": domain,
                    "analyst_title": titles[domain],
                    "executive_summary": (
                        f"[Mock] Manageable {domain} execution risks with clear pre-launch mitigation."
                        if is_control
                        else f"[Mock] Severe {domain} structural vulnerability threatens survival within 12 months."
                    ),
                    "top_assumptions_challenged": [
                        f"Assumes {domain} bottlenecks remain bounded during onboarding",
                        f"Assumes {domain} unit assumptions hold under real customer behavior",
                    ],
                    "failure_modes": [
                        {
                            "title": f"{domain.title()} {'Friction' if is_control else 'Collapse'}",
                            "mechanism": f"Under real-world pressure, {domain} assumptions degrade margins or reliability.",
                            "severity": sev,
                            "likelihood": lik,
                            "early_warning_sign": f"Rising {domain} support/error ratio in month 2",
                            "mitigation": f"Gate rollout behind measurable {domain} pre-launch milestones",
                        },
                        {
                            "title": f"Unhedged {domain.title()} Dependency",
                            "mechanism": f"Over-reliance on a single {domain} channel slows recovery during incidents.",
                            "severity": "low" if is_control else "high",
                            "likelihood": "medium",
                            "early_warning_sign": "Partner or customer friction during expansion",
                            "mitigation": "Maintain fallback workflows and conservative burn caps",
                        },
                    ],
                }
            )

        if '"title": "SynthesisReport"' in schema_tail:
            score = 78 if is_control else (22 if "MoviePass" in prompt else 27 if "Quibi" in prompt else 25)
            return json.dumps(
                {
                    "overall_viability_score": score,
                    "biggest_blind_spot": (
                        "[Mock] Slow enterprise clinic sales cycles could stretch 2-person support bandwidth."
                        if is_control
                        else "[Mock] Unvalidated unit economics paired with rigid upfront launch commitments."
                    ),
                    "cascading_risks": [
                        {
                            "title": "Support & Onboarding Bottleneck" if is_control else "Burn + Churn Death Spiral",
                            "involved_domains": ["financial", "human"],
                            "chain_reaction": "Operational friction compounds customer churn and strains cash runway.",
                            "priority_score": 4 if is_control else 9,
                        },
                        {
                            "title": "Regulatory Audit Drift" if is_control else "Architecture & Compliance Chokepoint",
                            "involved_domains": ["technical", "legal"],
                            "chain_reaction": "Tight system coupling delays hotfixes when compliance edge cases surface.",
                            "priority_score": 4 if is_control else 8,
                        },
                    ],
                    "top_5_prelaunch_actions": [
                        "Convert pilot LOIs into annual prepayments before hiring",
                        "Stress-test worst-case unit economics and support load",
                        "Run full end-to-end failure drills before scaling acquisition",
                    ],
                }
            )

        if '"title": "AutopsyReport"' in schema_tail:
            return json.dumps(
                {
                    "headline": (
                        "[Mock] DocuFlow Stagnates After Support Bandwidth Hits Founder Ceiling"
                        if is_control
                        else "[Mock] Post-Mortem: Ambitious Launch Collapses Under Structural Flaws"
                    ),
                    "date_of_death": "24 months post-launch" if is_control else "11 months post-launch",
                    "primary_cause_of_death": "Founder bandwidth saturation" if is_control else "Compounding unit-cost & distribution failure",
                    "timeline_of_collapse": [
                        "Month 1: Launch rollout begins with early adopter cohort",
                        "Month 4: Core operational friction surfaces in retention data",
                        "Month 8: Corrective changes lag behind burn / workload",
                        "Month 12+: Operations wind down or pivot",
                    ],
                    "autopsy_narrative": "Initial traction masked structural weaknesses across unit economics, adoption friction, and operational coupling.",
                    "epitaph": "Validation before scale is cheaper than post-mortems after launch.",
                }
            )

        raise ValueError("Mock provider could not infer target schema from prompt.")

    spotlight.LLMClient._call_provider = _mock_call  # type: ignore[method-assign]
    try:
        yield
    finally:
        spotlight.LLMClient._call_provider = original_call  # type: ignore[method-assign]


# ==============================================================================
# 3. JUDGING (LLM OR ZERO-COST HEURISTIC)
# ==============================================================================


def _serialize_report(res: spotlight.PreMortemResult) -> str:
    parts = [
        f"BLIND SPOT: {res.synthesis.biggest_blind_spot}",
        f"AUTOPSY CAUSE: {res.autopsy.primary_cause_of_death}",
        f"AUTOPSY NARRATIVE: {res.autopsy.autopsy_narrative}",
        *[f"ACTION: {a}" for a in res.synthesis.top_5_prelaunch_actions],
    ]
    for rep in res.analyst_reports:
        parts.append(f"[{rep.domain}] {rep.executive_summary}")
        for a in rep.top_assumptions_challenged:
            parts.append(f"[{rep.domain} assumption] {a}")
        for fm in rep.failure_modes:
            parts.append(f"[{rep.domain}] {fm.title}: {fm.mechanism} {fm.mitigation}")
    for cr in res.synthesis.cascading_risks:
        parts.append(f"[cascade] {cr.title}: {cr.chain_reaction}")
    return "\n".join(parts)


def heuristic_grade(causes: list[str], report_text: str) -> spotlight.CaseEvaluation:
    """Zero-API-call keyword overlap grader for tight free-tier budgets."""
    haystack = report_text.lower()
    matches: list[spotlight.CauseMatch] = []
    for cause in causes:
        tokens = [
            w for w in re.findall(r"[a-z0-9]{4,}", cause.lower())
            if w not in STOPWORDS
        ]
        hits = [t for t in set(tokens) if t in haystack]
        ratio = (len(hits) / len(set(tokens))) if tokens else 0.0
        if ratio >= 0.45:
            status: Literal["predicted", "partial", "missed"] = "predicted"
        elif ratio >= 0.22:
            status = "partial"
        else:
            status = "missed"
        matches.append(
            spotlight.CauseMatch(
                documented_cause=cause,
                status=status,
                evidence=f"Heuristic keyword overlap {len(hits)}/{len(set(tokens))} ({', '.join(hits[:5]) or 'none'})",
            )
        )
    return spotlight.CaseEvaluation(matches=matches)


# ==============================================================================
# 4. BENCHMARK RUNNER & MULTI-FORMAT EXPORTS
# ==============================================================================


async def benchmark_provider(
    config: spotlight.LLMConfig,
    case_ids: list[str] | None,
    use_mock: bool,
    judge_mode: Literal["llm", "heuristic"],
    include_control: bool,
    cooldown_seconds: float,
) -> dict:
    cases = [c for c in spotlight.EVAL_DATASET if not case_ids or c["id"] in case_ids]
    if not cases:
        valid = ", ".join(c["id"] for c in spotlight.EVAL_DATASET)
        raise SystemExit(f"No matching case IDs. Valid IDs: {valid}")

    judge = spotlight.LLMClient(config)
    case_summaries: list[dict] = []
    cause_rows: list[dict] = []

    total_causes = 0
    exact_hits = 0
    weighted_hits = 0.0
    domain_counts = {"technical": 0, "financial": 0, "human": 0, "legal": 0}
    t_suite_start = time.perf_counter()

    for idx, case in enumerate(cases):
        t0 = time.perf_counter()
        print(f"[{idx + 1}/{len(cases)}] {case['name']}...")

        res = await spotlight.run_premortem(
            case["plan"],
            config=config,
            use_search=False,
            use_cache=not use_mock,
        )
        serialized = _serialize_report(res)

        for rep in res.analyst_reports:
            domain_counts[rep.domain] = domain_counts.get(rep.domain, 0) + len(rep.failure_modes)

        if judge_mode == "heuristic":
            judgment = heuristic_grade(case["documented_failure_causes"], serialized)
        else:
            causes_txt = "\n".join(f"- {c}" for c in case["documented_failure_causes"])
            judgment = await judge.complete(
                prompt=(
                    "Grade this Pre-Mortem output against real documented historical failure causes.\n\n"
                    f"DOCUMENTED CAUSES:\n{causes_txt}\n\n"
                    f"PRE-MORTEM OUTPUT:\n{serialized}\n\n"
                    "Rate each documented cause in exact order as 'predicted', 'partial', or 'missed' with evidence."
                ),
                schema=spotlight.CaseEvaluation,
            )

        elapsed = time.perf_counter() - t0
        case_exact = 0
        case_weighted = 0.0
        for m in judgment.matches:
            total_causes += 1
            if m.status == "predicted":
                exact_hits += 1
                case_exact += 1
                weighted_hits += 1.0
                case_weighted += 1.0
            elif m.status == "partial":
                weighted_hits += 0.5
                case_weighted += 0.5
            cause_rows.append(
                {
                    "case_id": case["id"],
                    "case_name": case["name"],
                    "documented_cause": m.documented_cause,
                    "status": m.status,
                    "evidence": m.evidence,
                }
            )

        n_c = len(judgment.matches)
        case_summaries.append(
            {
                "case_id": case["id"],
                "case_name": case["name"],
                "viability_score": res.synthesis.overall_viability_score,
                "failure_modes_count": sum(len(r.failure_modes) for r in res.analyst_reports),
                "cached": res.cached,
                "latency_seconds": round(elapsed, 2),
                "strict_recall_pct": round((case_exact / n_c * 100) if n_c else 0.0, 1),
                "weighted_recall_pct": round((case_weighted / n_c * 100) if n_c else 0.0, 1),
            }
        )
        print(
            f"   -> Viability: {res.synthesis.overall_viability_score}/100 | "
            f"Recall: {case_exact}/{n_c} strict | {elapsed:.2f}s ({'cached' if res.cached else 'live'})"
        )

        # Save incremental checkpoint after each case
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        (RESULTS_DIR / "checkpoint.json").write_text(
            json.dumps({"case_summaries": case_summaries, "cause_details": cause_rows}, indent=2),
            encoding="utf-8",
        )

        if cooldown_seconds > 0 and idx < len(cases) - 1 and not res.cached:
            await asyncio.sleep(cooldown_seconds)

    # Optional healthy control case to measure false-positive / viability calibration
    control_summary = None
    if include_control:
        print(f"[Control] {HEALTHY_CONTROL_CASE['name']}...")
        t_ctrl = time.perf_counter()
        ctrl_res = await spotlight.run_premortem(
            HEALTHY_CONTROL_CASE["plan"],
            config=config,
            use_search=False,
            use_cache=not use_mock,
        )
        ctrl_elapsed = round(time.perf_counter() - t_ctrl, 2)
        avg_failed_viab = sum(c["viability_score"] for c in case_summaries) / len(case_summaries)
        control_summary = {
            "case_name": HEALTHY_CONTROL_CASE["name"],
            "viability_score": ctrl_res.synthesis.overall_viability_score,
            "avg_failed_viability": round(avg_failed_viab, 1),
            "calibration_gap": round(ctrl_res.synthesis.overall_viability_score - avg_failed_viab, 1),
            "latency_seconds": ctrl_elapsed,
            "cached": ctrl_res.cached,
        }
        print(
            f"   -> Control Viability: {control_summary['viability_score']}/100 "
            f"(Gap vs doomed plans: +{control_summary['calibration_gap']} pts)"
        )

    latencies = sorted(c["latency_seconds"] for c in case_summaries)
    p95_idx = min(len(latencies) - 1, int(0.95 * len(latencies)))
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "mock" if use_mock else "live",
        "judge_mode": judge_mode,
        "provider": "mock" if use_mock else config.provider,
        "model": "mock-deterministic" if use_mock else config.resolved_model(),
        "total_cases": len(cases),
        "total_causes": total_causes,
        "strict_hits": exact_hits,
        "weighted_hits": weighted_hits,
        "strict_recall_pct": round((exact_hits / total_causes * 100) if total_causes else 0.0, 1),
        "weighted_recall_pct": round((weighted_hits / total_causes * 100) if total_causes else 0.0, 1),
        "avg_failed_viability": round(sum(c["viability_score"] for c in case_summaries) / len(case_summaries), 1),
        "p95_latency_seconds": latencies[p95_idx] if latencies else 0.0,
        "total_latency_seconds": round(time.perf_counter() - t_suite_start, 2),
        "domain_failure_counts": domain_counts,
        "control_calibration": control_summary,
        "case_summaries": case_summaries,
        "cause_details": cause_rows,
    }


def save_suite_reports(reports: list[dict]) -> tuple[Path, Path, Path]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    json_path = RESULTS_DIR / "latest.json"
    md_path = RESULTS_DIR / "latest.md"
    csv_path = RESULTS_DIR / "latest.csv"

    payload = reports[0] if len(reports) == 1 else {"runs": reports}
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # CSV export of cause-level details across all runs
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["provider", "model", "case_id", "case_name", "status", "documented_cause", "evidence"],
        )
        writer.writeheader()
        for rep in reports:
            for row in rep["cause_details"]:
                writer.writerow({"provider": rep["provider"], "model": rep["model"], **row})

    lines = ["# Pre-Mortem Machine — Benchmark Report", ""]
    if len(reports) > 1:
        lines.extend(
            [
                "## Provider Comparison Matrix",
                "| Provider / Model | Judge | Strict Recall | Weighted Recall | Avg Failed Viability | Calibration Gap | Runtime |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for r in reports:
            gap = f"+{r['control_calibration']['calibration_gap']}" if r["control_calibration"] else "n/a"
            lines.append(
                f"| `{r['provider']} / {r['model']}` | `{r['judge_mode']}` | "
                f"**{r['strict_recall_pct']}%** | **{r['weighted_recall_pct']}%** | "
                f"{r['avg_failed_viability']}/100 | {gap} | {r['total_latency_seconds']}s |"
            )
        lines.append("")

    for r in reports:
        lines.extend(
            [
                f"## Run: `{r['provider']} / {r['model']}` ({r['mode']}, judge=`{r['judge_mode']}`)",
                f"- **Run UTC:** `{r['timestamp_utc']}`",
                f"- **Strict Recall (`predicted`):** **{r['strict_hits']}/{r['total_causes']} ({r['strict_recall_pct']}%)**",
                f"- **Weighted Recall (`partial = 0.5`):** **{r['weighted_hits']}/{r['total_causes']} ({r['weighted_recall_pct']}%)**",
                f"- **Domain Coverage:** `{r['domain_failure_counts']}`",
                f"- **Runtime:** `{r['total_latency_seconds']}s` (p95 case: `{r['p95_latency_seconds']}s`)",
            ]
        )
        if r["control_calibration"]:
            cc = r["control_calibration"]
            lines.append(
                f"- **Healthy Control Calibration:** `{cc['viability_score']}/100` vs "
                f"`{cc['avg_failed_viability']}/100` avg doomed (**+{cc['calibration_gap']} pts separation**)"
            )
        lines.extend(
            [
                "",
                "| Case | Viability | Failure Modes | Strict Recall | Weighted Recall | Latency | Source |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for c in r["case_summaries"]:
            src = "cache" if c["cached"] else r["mode"]
            lines.append(
                f"| {c['case_name']} | {c['viability_score']}/100 | {c['failure_modes_count']} | "
                f"{c['strict_recall_pct']}% | {c['weighted_recall_pct']}% | {c['latency_seconds']}s | {src} |"
            )
        lines.extend(["", "| Case | Status | Documented Cause | Evidence |", "| :--- | :---: | :--- | :--- |"])
        for row in r["cause_details"]:
            ev = row["evidence"].replace("\n", " ").replace("|", "/")
            cause = row["documented_cause"].replace("|", "/")
            lines.append(f"| {row['case_name']} | `{row['status']}` | {cause} | {ev} |")
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path, csv_path


def _parse_target(spec: str) -> spotlight.LLMConfig:
    if ":" in spec:
        prov, model = spec.split(":", 1)
    else:
        prov, model = spec, None
    if prov not in ("gemini", "groq", "openrouter", "ollama"):
        raise SystemExit(f"Unsupported provider '{prov}' in --compare")
    return spotlight.LLMConfig(provider=prov, model=model or spotlight.DEFAULT_MODELS[prov])  # type: ignore[arg-type]


# ==============================================================================
# 5. CLI
# ==============================================================================


def main() -> None:
    spotlight._load_dotenv_if_present()

    parser = argparse.ArgumentParser(description="Benchmark & Evaluation Suite for Pre-Mortem Machine")
    parser.add_argument("--preflight", action="store_true", help="Check packages, API keys, Ollama, and cache")
    parser.add_argument("--mock", action="store_true", help="Run offline deterministic pipeline test (0 API calls)")
    parser.add_argument("--live", action="store_true", help="Run live LLM benchmark")
    parser.add_argument(
        "--provider",
        choices=["gemini", "groq", "openrouter", "ollama"],
        default=os.getenv("PREMORTEM_PROVIDER", "gemini"),
    )
    parser.add_argument("--model", default=os.getenv("PREMORTEM_MODEL") or None)
    parser.add_argument("--api-key", default=None)
    parser.add_argument(
        "--compare",
        nargs="+",
        default=None,
        help="Compare multiple providers/models, e.g. --compare groq:llama-3.3-70b-versatile gemini:gemini-2.5-flash",
    )
    parser.add_argument("--judge-mode", choices=["llm", "heuristic"], default="llm", help="Grading method")
    parser.add_argument("--no-control", action="store_true", help="Skip the healthy SaaS control calibration case")
    parser.add_argument(
        "--cases",
        nargs="+",
        default=None,
        help="Subset of case IDs (quibi_2020, juicero_2016, healthcare_gov_2013, moviepass_2017)",
    )
    parser.add_argument("--cooldown", type=float, default=2.0, help="Seconds between uncached live cases")
    args = parser.parse_args()

    if not (args.preflight or args.mock or args.live):
        args.preflight = True
        args.mock = True

    if args.preflight:
        if not run_preflight():
            raise SystemExit("Preflight failed: install missing packages first.")

    reports: list[dict] = []

    if args.mock:
        print("=== Running Offline Mock Benchmark (0 API calls) ===")
        cfg = spotlight.LLMConfig(provider="gemini", model="mock-deterministic", api_key="mock-key")
        with mock_llm_provider():
            rep = asyncio.run(
                benchmark_provider(
                    cfg,
                    case_ids=args.cases,
                    use_mock=True,
                    judge_mode=args.judge_mode,
                    include_control=not args.no_control,
                    cooldown_seconds=0.0,
                )
            )
        reports.append(rep)

    if args.live:
        targets = (
            [_parse_target(s) for s in args.compare]
            if args.compare
            else [
                spotlight.LLMConfig(
                    provider=args.provider,
                    model=args.model or spotlight.DEFAULT_MODELS[args.provider],
                    api_key=args.api_key,
                )
            ]
        )
        for cfg in targets:
            print(f"\n=== Running Live Benchmark ({cfg.provider} / {cfg.resolved_model()}) ===")
            rep = asyncio.run(
                benchmark_provider(
                    cfg,
                    case_ids=args.cases,
                    use_mock=False,
                    judge_mode=args.judge_mode,
                    include_control=not args.no_control,
                    cooldown_seconds=args.cooldown,
                )
            )
            reports.append(rep)

    if reports:
        json_p, md_p, csv_p = save_suite_reports(reports)
        print("\n=== Benchmark Summary ===")
        for r in reports:
            bar = "█" * int(r["strict_recall_pct"] // 5) + "░" * (20 - int(r["strict_recall_pct"] // 5))
            gap = f" | Calibration Gap: +{r['control_calibration']['calibration_gap']}" if r["control_calibration"] else ""
            print(
                f"{r['provider']}/{r['model']}: [{bar}] "
                f"{r['strict_recall_pct']}% strict / {r['weighted_recall_pct']}% weighted{gap} ({r['total_latency_seconds']}s)"
            )
        print(f"Saved: {md_p}, {json_p}, {csv_p}")


if __name__ == "__main__":
    main()
