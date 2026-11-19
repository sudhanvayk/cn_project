#!/usr/bin/env python3
"""
Diagnostic and Path Analysis Report Generator
Part of the Socket-Based Network Diagnostic and Path Analysis Tool for SDN.

Generates comprehensive human-readable Markdown (report.md) and styled
HTML (report.html) reports from correlation reports and diagnostic results.
Optionally generates latency time-series PNG charts via matplotlib.
"""

import argparse
import base64
import json
import logging
import os
import sys
from html import escape

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


def setup_logger(verbose: bool = False) -> logging.Logger:
    logger = logging.getLogger("report_generator")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        fmt = logging.Formatter("[%(levelname)s] %(message)s")
        handler.setFormatter(fmt)
        logger.addHandler(handler)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    return logger


def generate_ascii_path_diagram(active_path: list, suspected_links: list, backup_path: list) -> str:
    """Generate high-clarity ASCII diagram illustrating active, degraded/failed, and backup routes."""
    active_str = " -> ".join(active_path) if active_path else "None"
    backup_str = " -> ".join(backup_path) if backup_path else "None"
    suspect_strs = [s.get("link_str", "") for s in suspected_links]

    diagram = f"""
+---------------------------------------------------------------------------------+
|                       SDN TOPOLOGY AND FORWARDING PATH MAP                      |
+---------------------------------------------------------------------------------+
|                                                                                 |
|  ACTIVE FORWARDING ROUTE:                                                       |
|    [ {active_str} ]                                                             |
|                                                                                 |
|  SUSPECTED BROKEN/DEGRADED LINKS:                                               |
|    {', '.join(suspect_strs) if suspect_strs else 'None (All path links operational)'}
|                                                                                 |
|  RECOMMENDED FAILOVER BACKUP ROUTE:                                             |
|    [ {backup_str} ]                                                             |
|                                                                                 |
+---------------------------------------------------------------------------------+
"""
    return diagram.strip()


def generate_charts(diag_data: dict, output_dir: str) -> str:
    """Generate RTT time-series plot if matplotlib is available."""
    if not HAS_MATPLOTLIB:
        return None

    probes = diag_data.get("probes", [])
    if not probes:
        return None

    successful = [p for p in probes if p.get("status") == "SUCCESS" and p.get("rtt_ms") is not None]
    if not successful:
        return None

    seqs = [p.get("seq", idx) for idx, p in enumerate(probes, 1)]
    rtts = [p.get("rtt_ms") if p.get("status") == "SUCCESS" else None for p in probes]

    os.makedirs(output_dir, exist_ok=True)
    chart_path = os.path.join(output_dir, "rtt_timeseries.png")

    fig, ax = plt.subplots(figsize=(9, 4.2), facecolor="white")
    ax.set_facecolor("white")
    ax.plot(seqs, rtts, marker="o", markersize=4.5, color="#0284c7",
            linewidth=2.2, label="Probe RTT (ms)")
    ax.axhline(y=50.0, color="#ef4444", linestyle="--", linewidth=1.6,
               label="Degraded RTT threshold (50 ms)")
    ax.set_title(f"UDP probe RTT time-series · {diag_data.get('target_ip')}",
                 fontsize=13, fontweight="bold", color="#0f172a", pad=14)
    ax.set_xlabel("Probe sequence number", fontsize=10, color="#475569")
    ax.set_ylabel("RTT (ms)", fontsize=10, color="#475569")
    ax.grid(True, linestyle=":", color="#cbd5e1", alpha=0.9)
    ax.tick_params(colors="#64748b", labelsize=9)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#cbd5e1")
    ax.legend(fontsize=9, loc="upper right", frameon=True, framealpha=1.0,
              facecolor="white", edgecolor="#e2e8f0", borderpad=0.7)
    fig.tight_layout()
    fig.savefig(chart_path, dpi=160, facecolor="white")
    plt.close(fig)

    return chart_path


def fmt_ms(val) -> str:
    """Safely format millisecond float value, handling None gracefully."""
    if val is None:
        return "N/A"
    try:
        return f"{float(val):.2f} ms"
    except (ValueError, TypeError):
        return str(val)


def fmt_pct(val) -> str:
    """Safely format percentage float value, handling None gracefully."""
    if val is None:
        return "N/A"
    try:
        return f"{float(val):.2f}%"
    except (ValueError, TypeError):
        return str(val)


def generate_markdown_report(report_data: dict, diag_data: dict = None, chart_file: str = None) -> str:
    """Render full markdown analysis document."""
    status = report_data.get("path_status", "UNKNOWN")
    src = report_data.get("source_node", "h1")
    dst = report_data.get("destination_node", "h2")
    dst_ip = report_data.get("destination_ip", "10.0.0.2")
    metrics = report_data.get("detailed_metrics", {})
    active = report_data.get("active_path", {})
    suspects = report_data.get("suspected_links", [])
    backups = report_data.get("ranked_backup_paths", [])
    rec_backup = report_data.get("recommended_backup_path")

    status_badge = "🟩 **HEALTHY**" if status == "HEALTHY_PATH" else ("🟨 **DEGRADED**" if status == "DEGRADED_PATH" else "🟥 **FAILED**")

    md = f"""# SDN Network Diagnostic and Path Analysis Report

**Timestamp:** `{report_data.get('timestamp')}`  
**Overall Path Health:** {status_badge} (`{status}`)  
**Endpoint Target:** `{src}` -> `{dst}` (`{dst_ip}`)  
**Path Identification Method:** `{active.get('source', 'unknown').upper()}`  

---

## 1. Executive Summary & Diagnostic Notice

> **Primary Path Status:** `{status}`  
> **Diagnostic Finding:** {report_data.get('failed_path_reason')}

### Active Forwarding Route
`{active.get('path_str')}` ({active.get('hop_count')} hops)

```
{generate_ascii_path_diagram(active.get('path', []), suspects, rec_backup.get('path', []) if rec_backup else [])}
```

---

## 2. Quantitative Performance Telemetry

| Performance Metric | Measured Value | Nominal / Threshold Baseline | Health Evaluation |
|---|---|---|---|
| **Probes Sent / Received** | `{metrics.get('probes_sent', 0)}` sent / `{metrics.get('probes_received', 0)}` received | `{metrics.get('probes_sent', 0)}` / `{metrics.get('probes_sent', 0)}` | {'OK' if metrics.get('probes_lost') == 0 else 'Drops Detected'} |
| **Packet Loss Rate** | `{fmt_pct(metrics.get('packet_loss_percentage'))}` | `<= 0.0%` (Fail: `>= 50.0%`) | {'Normal' if (metrics.get('packet_loss_percentage') or 0.0) == 0 else 'Threshold Exceeded'} |
| **Mean RTT** | `{fmt_ms(metrics.get('mean_rtt_ms'))}` | `<= 50.0 ms` | {'Normal' if ((metrics.get('mean_rtt_ms') or 0.0) <= 50.0 and metrics.get('mean_rtt_ms') is not None) else ('Failed' if metrics.get('mean_rtt_ms') is None else 'High Latency')} |
| **Minimum / Maximum RTT** | `{fmt_ms(metrics.get('min_rtt_ms'))}` / `{fmt_ms(metrics.get('max_rtt_ms'))}` | N/A | Range Spread |
| **Median RTT** | `{fmt_ms(metrics.get('median_rtt_ms'))}` | N/A | Central Tendency |
| **95th Percentile RTT (p95)** | `{fmt_ms(metrics.get('p95_rtt_ms'))}` | N/A | Tail Latency Indicator |
| **Standard Deviation Jitter** | `{fmt_ms(metrics.get('stddev_rtt_ms'))}` | Low variation | Sample Deviation |
| **RFC 3550 Inter-Arrival Jitter** | `{fmt_ms(metrics.get('rfc3550_jitter_ms'))}` | Smoothed $J = J + (|D|-J)/16$ | Statistical Standard |

"""
    if chart_file and os.path.exists(chart_file):
        md += f"\n### RTT Time-Series Chart\n![RTT Time-Series Chart]({chart_file})\n"

    md += """
---

## 3. Failure Localization & Evidence Sources

"""
    if not suspects:
        md += "No links exhibited packet loss, port drop counters, or topology churn.\n"
    else:
        md += "| Rank | Suspected Link | Combined Confidence | Localization Evidence Sources |\n"
        md += "|---|---|---|---|\n"
        for idx, s in enumerate(suspects, 1):
            ev_list = s.get("evidence", s.get("reasons", []))
            ev_str = "; ".join(ev_list) if ev_list else "Telemetry anomaly"
            md += f"| {idx} | `{s.get('link_str', '')}` | `{s.get('confidence', 0.0)*100:.1f}%` | {ev_str} |\n"

    md += """
---

## 4. Alternative Backup Routes & Failover Recommendation

"""
    if not backups:
        md += "No alternative routes available in current topology.\n"
    else:
        md += "| Rank | Route Status | Hop Count | Hop Penalty | Forwarding Path Route |\n"
        md += "|---|---|---|---|---|\n"
        for b in backups:
            md += f"| {b.get('rank')} | `{b.get('status')}` | {b.get('hop_count')} | +{b.get('extra_hops')} | `{b.get('path_str')}` |\n"

    if rec_backup:
        extra_h = rec_backup.get('extra_hops', 0)
        p_str = rec_backup.get('path_str', ' -> '.join(rec_backup.get('path', [])))
        md += f"""
### Actionable Rerouting Recommendation
> **Recommended Action:** Failover traffic to backup route **`{p_str}`** (+{extra_h} extra hop penalty).  
> **Deployment Command:** `python3 sdnscope.py reroute --apply` (or `python3 reroute_helper.py --apply`)
"""
    return md


_REPORT_CSS = """
:root {
  --ink: #0f172a;
  --muted: #64748b;
  --line: #e2e8f0;
  --surface: #ffffff;
  --brand: #0284c7;
  --good: #059669;
  --warn: #d97706;
  --bad: #dc2626;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: #eef2f7;
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
.page { max-width: 1080px; margin: 32px auto 20px; padding: 0 20px; }
.hero {
  position: relative;
  overflow: hidden;
  border: 1px solid rgba(255,255,255,.08);
  border-radius: 24px;
  padding: 30px 34px 26px;
  color: #e2e8f0;
  background:
    radial-gradient(900px 380px at 92% -12%, rgba(14,165,233,.30), transparent 62%),
    radial-gradient(700px 300px at 8% 120%, rgba(99,102,241,.24), transparent 62%),
    linear-gradient(135deg, #0b1220 0%, #111c33 58%, #0b2237 100%);
  box-shadow: 0 24px 60px rgba(15,23,42,.22);
  --accent: #38bdf8;
}
.hero.healthy { --accent: #34d399; }
.hero.degraded { --accent: #fbbf24; }
.hero.failed { --accent: #fb7185; }
.hero-top { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; }
.brand { font-size: 14px; font-weight: 800; letter-spacing: .02em; }
.brand-mark { color: var(--accent); margin-right: 4px; }
.brand-sub { color: #94a3b8; font-weight: 500; margin-left: 8px; }
.hero h1 { margin: 14px 0 4px; font-size: 32px; line-height: 1.15; letter-spacing: -.02em; color: #f8fafc; }
.hero-sub { margin: 0; color: #cbd5e1; font-size: 14px; }
.hero-note { margin: 10px 0 0; max-width: 760px; color: #94a3b8; font-size: 14px; }
.hero-meta { display: flex; flex-wrap: wrap; gap: 8px 22px; margin-top: 20px; padding-top: 16px; border-top: 1px solid rgba(255,255,255,.10); color: #94a3b8; font-size: 12px; }
.hero-meta b { color: #e2e8f0; font-weight: 700; }
.status-pill {
  display: inline-flex; align-items: center; gap: 7px;
  border-radius: 999px; padding: 7px 12px;
  font-size: 11px; font-weight: 800; letter-spacing: .09em;
  color: #0b1220; background: var(--accent);
  box-shadow: 0 0 0 1px rgba(255,255,255,.14), 0 8px 24px rgba(0,0,0,.18);
}
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 18px; }
.kpi, .card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 18px;
  box-shadow: 0 10px 30px rgba(15,23,42,.05);
}
.kpi { padding: 18px 20px; }
.kpi .label { font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.kpi .value { margin: 7px 0 1px; font-size: 25px; font-weight: 800; letter-spacing: -.02em; }
.kpi .sub { font-size: 12px; color: #94a3b8; }
.kpi.good .value { color: var(--good); }
.kpi.warn .value { color: var(--warn); }
.kpi.bad .value { color: var(--bad); }
.card { margin-top: 18px; padding: 24px 26px; }
.section-head { display: flex; align-items: center; gap: 11px; margin-bottom: 10px; }
.section-head .num {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 30px; height: 24px; padding: 0 8px;
  border-radius: 999px; background: #e0f2fe; color: #0369a1;
  font-size: 11px; font-weight: 800; letter-spacing: .06em;
}
h2 { margin: 0; font-size: 18px; letter-spacing: -.01em; }
.muted { color: var(--muted); }
.finding { margin: 10px 0 18px; padding: 12px 14px; border-radius: 12px; background: #f8fafc; border: 1px solid var(--line); color: #334155; font-size: 14px; }
.path-label { font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); margin-bottom: 8px; }
.path { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.node {
  display: inline-flex; align-items: center; justify-content: center;
  min-width: 52px; padding: 9px 13px;
  border-radius: 11px; font-size: 14px; font-weight: 800;
  border: 1px solid transparent;
}
.node.host { color: #0e7490; background: #ecfeff; border-color: #a5f3fc; }
.node.switch { color: #3730a3; background: #eef2ff; border-color: #c7d2fe; }
.arrow { color: #94a3b8; font-size: 18px; font-weight: 800; }
.arrow.bad { color: var(--bad); }
.legend { display: flex; flex-wrap: wrap; gap: 16px; margin-top: 14px; color: var(--muted); font-size: 12px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.dot { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }
.dot.host { background: #22d3ee; }
.dot.switch { background: #818cf8; }
.dot.bad { background: #ef4444; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
thead th { padding: 10px 10px; text-align: left; font-size: 11px; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); border-bottom: 1px solid var(--line); }
tbody td { padding: 12px 10px; border-bottom: 1px solid #f1f5f9; vertical-align: top; }
tbody tr:last-child td { border-bottom: 0; }
td.good { color: var(--good); font-weight: 700; }
td.warn { color: var(--warn); font-weight: 700; }
td.bad { color: var(--bad); font-weight: 700; }
.evidence { margin-top: 12px; padding: 16px 18px; border: 1px solid var(--line); border-radius: 14px; background: #f8fafc; }
.ev-top { display: flex; align-items: center; justify-content: space-between; gap: 14px; }
.ev-rank { color: #94a3b8; font-size: 12px; font-weight: 800; margin-right: 4px; }
.ev-conf { font-size: 18px; font-weight: 800; color: var(--bad); }
.bar { height: 8px; margin: 10px 0; border-radius: 999px; background: #e2e8f0; overflow: hidden; }
.bar i { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, #f59e0b, #ef4444); }
.ev-list { margin: 8px 0 0; padding-left: 18px; color: #475569; font-size: 13px; }
.ev-list li { margin: 3px 0; }
.empty { padding: 18px; border: 1px dashed #cbd5e1; border-radius: 14px; color: var(--muted); background: #f8fafc; font-size: 14px; }
.callout { margin-top: 16px; padding: 16px 18px; border-radius: 0 14px 14px 0; border-left: 4px solid var(--brand); background: #f0f9ff; }
.callout .k { font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: #0369a1; }
.callout p { margin: 5px 0 8px; color: #0f172a; }
.callout code { display: inline-block; padding: 8px 11px; border-radius: 8px; background: #0f172a; color: #e2e8f0; font-size: 12px; }
.chart-card img { display: block; width: 100%; height: auto; margin-top: 8px; border-radius: 12px; border: 1px solid var(--line); background: #fff; }
.foot { max-width: 1080px; margin: 22px auto 38px; padding: 0 20px; display: flex; justify-content: space-between; gap: 14px; flex-wrap: wrap; color: #94a3b8; font-size: 12px; }
.legacy pre { margin: 0; white-space: pre-wrap; font-family: "SFMono-Regular", Consolas, monospace; font-size: 12.5px; color: #334155; }
.overview-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-top: 18px; }
.scenario {
  --accent: #38bdf8;
  position: relative;
  padding: 20px 22px;
  border: 1px solid var(--line);
  border-top: 4px solid var(--accent);
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 10px 30px rgba(15,23,42,.05);
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.scenario.healthy, .scenario.recovery { --accent: var(--good); }
.scenario.degraded { --accent: var(--warn); }
.scenario.failed { --accent: var(--bad); }
.sc-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.sc-title { font-size: 17px; font-weight: 800; letter-spacing: -.01em; }
.sc-label { font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.chip {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 4px 10px; border-radius: 999px;
  font-size: 10px; font-weight: 800; letter-spacing: .07em;
}
.chip.healthy, .chip.recovery { color: #065f46; background: #d1fae5; }
.chip.degraded { color: #92400e; background: #fef3c7; }
.chip.failed { color: #991b1b; background: #fee2e2; }
.chip.unknown { color: #475569; background: #f1f5f9; }
.sc-metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.sc-metrics div { padding: 10px 12px; border-radius: 11px; background: #f8fafc; border: 1px solid #f1f5f9; }
.sc-metrics b { display: block; font-size: 19px; letter-spacing: -.02em; color: var(--ink); }
.sc-metrics span { display: block; margin-top: 2px; font-size: 10px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.sc-metrics b.tone-good { color: var(--good); }
.sc-metrics b.tone-warn { color: var(--warn); }
.sc-metrics b.tone-bad { color: var(--bad); }
.sc-row { display: flex; gap: 8px; font-size: 12.5px; color: #475569; }
.sc-row .k { min-width: 72px; font-size: 10px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); padding-top: 2px; }
.sc-row .v { font-weight: 600; color: #334155; }
.sc-link { margin-top: auto; font-size: 12.5px; font-weight: 700; color: #0369a1; text-decoration: none; }
.sc-link:hover { text-decoration: underline; }
.sc-empty { color: var(--muted); font-size: 13px; }
.compare { margin-top: 6px; }
.compare td, .compare th { font-size: 13px; }
.compare .cond { font-weight: 700; white-space: nowrap; }
@media (max-width: 820px) { .overview-grid { grid-template-columns: 1fr; } }
@media (max-width: 820px) { .kpis { grid-template-columns: repeat(2, 1fr); } .hero { padding: 24px; } .hero h1 { font-size: 27px; } }
@media (max-width: 520px) { .kpis { grid-template-columns: 1fr; } .card { padding: 20px; } .page { margin-top: 16px; } }
@media print {
  body { background: #fff; }
  .page { max-width: none; margin: 0; padding: 0; }
  .hero { border-radius: 0; box-shadow: none; }
  .card, .kpi { box-shadow: none; break-inside: avoid; }
  .foot { margin: 18px 0; }
}
"""


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _status_meta(status):
    key = (status or "UNKNOWN").upper()
    if key == "HEALTHY_PATH":
        return {
            "key": "healthy",
            "label": "Healthy path",
            "desc": "All probes completed and the measured metrics are within nominal thresholds.",
        }
    if key == "DEGRADED_PATH":
        return {
            "key": "degraded",
            "label": "Degraded path",
            "desc": "The path is still reachable, but latency or packet loss exceeds the nominal baseline.",
        }
    if key == "FAILED_PATH":
        return {
            "key": "failed",
            "label": "Failed path",
            "desc": "The primary path is unusable. Traffic must be moved to a viable backup route.",
        }
    return {
        "key": "unknown",
        "label": "Unknown status",
        "desc": "No diagnostic verdict was recorded for this run.",
    }


def _tone_for_loss(loss):
    if loss is None:
        return ""
    if loss >= 50.0:
        return "bad"
    if loss > 0.0:
        return "warn"
    return "good"


def _tone_for_rtt(rtt):
    if rtt is None:
        return "bad"
    return "warn" if rtt > 50.0 else "good"


def _render_path(path, suspects):
    if isinstance(path, str):
        path = [p.strip() for p in path.split("->") if p.strip()]
    if not path:
        return '<span class="muted">No active path recorded.</span>'

    bad_pairs = set()
    for item in suspects or []:
        link = item.get("link") or []
        if len(link) == 2:
            bad_pairs.add(frozenset((str(link[0]), str(link[1]))))

    parts = []
    for idx, node in enumerate(path):
        node_text = str(node)
        if idx:
            prev = str(path[idx - 1])
            is_bad = frozenset((prev, node_text)) in bad_pairs
            label = "Suspected link" if is_bad else ""
            parts.append(
                f'<span class="arrow{" bad" if is_bad else ""}" title="{label}">&#8594;</span>'
            )
        kind = "host" if node_text.lower().startswith("h") else "switch"
        parts.append(f'<span class="node {kind}">{escape(node_text)}</span>')
    return '<div class="path">' + "".join(parts) + "</div>"


def _kpi(label, value, sub, tone=""):
    return (
        f'<div class="kpi {tone}"><div class="label">{escape(label)}</div>'
        f'<div class="value">{escape(str(value))}</div>'
        f'<div class="sub">{escape(str(sub))}</div></div>'
    )


def _table_row(label, value, baseline, evaluation, tone=""):
    return (
        "<tr>"
        f"<td>{escape(str(label))}</td>"
        f"<td><strong>{escape(str(value))}</strong></td>"
        f"<td>{escape(str(baseline))}</td>"
        f'<td class="{tone}">{escape(str(evaluation))}</td>'
        "</tr>"
    )


def _render_evidence(suspects):
    if not suspects:
        return '<div class="empty">No suspected links. All observed path links are healthy.</div>'

    blocks = []
    for idx, suspect in enumerate(suspects, 1):
        confidence = _as_float(suspect.get("confidence")) or 0.0
        pct = max(0.0, min(1.0, confidence)) * 100.0
        evidence = suspect.get("evidence") or suspect.get("reasons") or ["Telemetry anomaly"]
        if isinstance(evidence, str):
            evidence = [evidence]
        items = "".join(f"<li>{escape(str(item))}</li>" for item in evidence)
        blocks.append(
            '<div class="evidence">'
            '<div class="ev-top">'
            f'<div><span class="ev-rank">#{idx}</span>'
            f'<b>{escape(str(suspect.get("link_str") or suspect.get("link") or "Unknown link"))}</b></div>'
            f'<span class="ev-conf">{pct:.1f}%</span>'
            "</div>"
            f'<div class="bar"><i style="width:{pct:.1f}%"></i></div>'
            f'<ul class="ev-list">{items}</ul>'
            "</div>"
        )
    return "".join(blocks)


def _render_backups(backups):
    if not backups:
        return '<div class="empty">No alternative routes were available in the current topology.</div>'

    rows = []
    for backup in backups:
        status = str(backup.get("status") or "UNKNOWN")
        viable = backup.get("is_viable")
        if viable is None:
            viable = status.upper() == "VIABLE_BACKUP"
        tone = "good" if viable else "bad"
        path_str = backup.get("path_str") or " &#8594; ".join(backup.get("path", []))
        rows.append(
            "<tr>"
            f"<td>{escape(str(backup.get('rank', '')))}</td>"
            f'<td class="{tone}">{escape(status.replace("_", " "))}</td>'
            f"<td>{escape(str(backup.get('hop_count', '')))}</td>"
            f"<td>+{escape(str(backup.get('extra_hops', 0)))}</td>"
            f"<td><strong>{escape(str(path_str))}</strong></td>"
            "</tr>"
        )
    return (
        "<table><thead><tr>"
        "<th>Rank</th><th>Status</th><th>Hops</th><th>Penalty</th><th>Path</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def _chart_data_uri(chart_file):
    if not chart_file or not os.path.exists(chart_file):
        return None
    try:
        with open(chart_file, "rb") as handle:
            encoded = base64.b64encode(handle.read()).decode("ascii")
        return "data:image/png;base64," + encoded
    except OSError:
        return None


def _html_document(title, body):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{escape(title)}</title>
<style>{_REPORT_CSS}</style>
</head>
<body>
{body}
</body>
</html>
"""


def generate_html_report_from_data(report_data: dict, diag_data: dict = None,
                                   chart_file: str = None,
                                   title: str = "SDNScope Network Diagnostic Report") -> str:
    """Render a polished, self-contained HTML dashboard from report data."""
    report_data = report_data or {}
    diag_data = diag_data or {}

    status = report_data.get("path_status", "UNKNOWN")
    meta = _status_meta(status)
    src = report_data.get("source_node") or "source"
    dst = report_data.get("destination_node") or "destination"
    dst_ip = report_data.get("destination_ip") or "unknown IP"
    timestamp = report_data.get("timestamp") or "unknown time"
    metrics = report_data.get("detailed_metrics") or {}
    active = report_data.get("active_path") or {}
    suspects = report_data.get("suspected_links") or []
    backups = report_data.get("ranked_backup_paths") or []
    recommended = report_data.get("recommended_backup_path")
    reason = report_data.get("failed_path_reason") or ""
    if not reason or reason.strip().lower().startswith("none"):
        reason = meta["desc"]

    sent = metrics.get("probes_sent", 0) or 0
    received = metrics.get("probes_received", 0) or 0
    loss = _as_float(metrics.get("packet_loss_percentage", metrics.get("packet_loss_pct")))
    mean_rtt = _as_float(metrics.get("mean_rtt_ms", metrics.get("avg_rtt_ms")))
    min_rtt = metrics.get("min_rtt_ms")
    max_rtt = metrics.get("max_rtt_ms")
    median_rtt = metrics.get("median_rtt_ms")
    p95_rtt = metrics.get("p95_rtt_ms")
    stddev = metrics.get("stddev_rtt_ms", metrics.get("stddev_jitter_ms"))
    jitter = metrics.get("rfc3550_jitter_ms", metrics.get("jitter_ms"))

    path = active.get("path") or []
    path_source = active.get("source") or report_data.get("path_source") or "unknown"
    hop_count = active.get("hop_count", max(len(path) - 1, 0) if path else 0)

    max_confidence = max(
        [_as_float(item.get("confidence")) or 0.0 for item in suspects],
        default=0.0,
    )
    confidence_text = f"{max_confidence * 100:.0f}%" if suspects else "—"
    confidence_sub = (
        str(suspects[0].get("link_str") or "localized suspect")
        if suspects else "no suspect link"
    )

    loss_tone = _tone_for_loss(loss)
    rtt_tone = _tone_for_rtt(mean_rtt)
    probe_tone = "good" if received >= sent and sent else ("bad" if received == 0 else "warn")

    kpis = "".join([
        _kpi("Packets received", f"{received} / {sent}", "probes returned", probe_tone),
        _kpi("Packet loss", fmt_pct(loss), "fail threshold ≥ 50%", loss_tone),
        _kpi("Mean RTT", fmt_ms(mean_rtt), "degraded above 50 ms", rtt_tone),
        _kpi("Localization confidence", confidence_text, confidence_sub, "bad" if suspects and max_confidence >= 0.5 else ""),
    ])

    telemetry_rows = "".join([
        _table_row(
            "Probes sent / received",
            f"{sent} / {received}",
            f"{sent} expected",
            "Complete" if sent and received >= sent else "Drops detected",
            probe_tone,
        ),
        _table_row("Packet loss", fmt_pct(loss), "Fail ≥ 50.0%",
                   "Threshold exceeded" if (loss or 0) > 0 else "Normal", loss_tone),
        _table_row("Mean RTT", fmt_ms(mean_rtt), "Degraded > 50.0 ms",
                   "High latency" if mean_rtt is not None and mean_rtt > 50 else ("Failed" if mean_rtt is None else "Normal"),
                   rtt_tone),
        _table_row("Minimum / maximum RTT", f"{fmt_ms(min_rtt)} / {fmt_ms(max_rtt)}", "—", "Range", ""),
        _table_row("Median RTT", fmt_ms(median_rtt), "—", "Central tendency", ""),
        _table_row("95th percentile RTT", fmt_ms(p95_rtt), "—", "Tail latency", ""),
        _table_row("Standard deviation", fmt_ms(stddev), "Low variation", "Sample deviation", ""),
        _table_row("RFC 3550 jitter", fmt_ms(jitter), "Smoothed J = J + (|D| − J) / 16", "Statistical standard", ""),
    ])

    chart_uri = _chart_data_uri(chart_file)
    if chart_uri:
        chart_block = (
            '<section class="card chart-card">'
            '<div class="section-head"><span class="num">03</span><h2>RTT time-series</h2></div>'
            f'<img src="{chart_uri}" alt="RTT time-series chart for {escape(str(dst_ip))}">'
            "</section>"
        )
    else:
        chart_block = (
            '<section class="card chart-card">'
            '<div class="section-head"><span class="num">03</span><h2>RTT time-series</h2></div>'
            '<div class="empty">No RTT samples were recorded — all probes timed out.</div>'
            "</section>"
        )

    recommendation = ""
    if recommended and str(status).upper() != "HEALTHY_PATH":
        rec_path = recommended.get("path_str") or " → ".join(recommended.get("path", []))
        recommendation = (
            '<div class="callout">'
            '<div class="k">Recommended action</div>'
            f"<p>Fail over to <strong>{escape(str(rec_path))}</strong> "
            f"(+{escape(str(recommended.get('extra_hops', 0)))} hop penalty).</p>"
            "<code>python3 sdnscope.py reroute --apply</code>"
            "</div>"
        )

    body = f"""
<main class="page">
  <header class="hero {meta['key']}">
    <div class="hero-top">
      <div class="brand"><span class="brand-mark">◈</span>SDNScope
        <span class="brand-sub">Network Diagnostic Report</span>
      </div>
      <span class="status-pill {meta['key']}">{escape(meta['label'].upper())}</span>
    </div>
    <h1>{escape(meta['label'])}</h1>
    <p class="hero-sub">{escape(str(src))} &#8594; {escape(str(dst))} <span class="muted">·</span>
      {escape(str(dst_ip))} <span class="muted">·</span> {escape(str(timestamp))}</p>
    <p class="hero-note">{escape(meta['desc'])}</p>
    <div class="hero-meta">
      <span>Verdict <b>{escape(str(status))}</b></span>
      <span>Path source <b>{escape(str(path_source).upper())}</b></span>
      <span>Hops <b>{escape(str(hop_count))}</b></span>
      <span>Generated <b>{escape(str(timestamp))}</b></span>
    </div>
  </header>

  <section class="kpis">{kpis}</section>

  <section class="card">
    <div class="section-head"><span class="num">01</span><h2>Diagnostic finding</h2></div>
    <p class="finding">{escape(str(reason))}</p>
    <div class="path-label">Active forwarding path</div>
    {_render_path(path, suspects)}
    <div class="legend">
      <span><i class="dot host"></i>host</span>
      <span><i class="dot switch"></i>switch</span>
      <span><i class="dot bad"></i>suspected link</span>
    </div>
  </section>

  <section class="card">
    <div class="section-head"><span class="num">02</span><h2>Performance telemetry</h2></div>
    <table>
      <thead><tr><th>Metric</th><th>Measured</th><th>Baseline</th><th>Evaluation</th></tr></thead>
      <tbody>{telemetry_rows}</tbody>
    </table>
  </section>

  {chart_block}

  <section class="card">
    <div class="section-head"><span class="num">04</span><h2>Failure localization</h2></div>
    {_render_evidence(suspects)}
  </section>

  <section class="card">
    <div class="section-head"><span class="num">05</span><h2>Alternative backup routes</h2></div>
    {_render_backups(backups)}
    {recommendation}
  </section>
</main>

<footer class="foot">
  <span>SDNScope · UDP probing + OpenFlow flow-table correlation</span>
  <span>UDP 9999 · Ryu REST 8080 · OpenFlow 6653</span>
</footer>
"""
    return _html_document(title, body)


_OVERVIEW_ORDER = [
    ("healthy", "Healthy", "Nominal baseline", "healthy/report.html"),
    ("degraded", "Degraded", "Latency / loss injection", "degraded/report.html"),
    ("failed", "Failed", "Primary link severed", "failed/report.html"),
    ("recovery", "Recovery", "Backup path applied", "recovery/report_recovered.html"),
]


def _load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _scenario_snapshot(run_dir, name):
    """Return (report, pre_report) for one scenario folder."""
    base = os.path.join(run_dir, name)
    report = _load_json(os.path.join(base, "correlation_report.json"))
    if name == "recovery":
        recovered = _load_json(os.path.join(base, "correlation_report_recovered.json"))
        if recovered:
            return recovered, report
    return report, None


def _overview_card(name, title, subtitle, href, report, pre_report):
    if not report:
        return (
            f'<article class="scenario {name}">'
            '<div class="sc-top">'
            f'<div><div class="sc-label">Condition</div><div class="sc-title">{escape(title)}</div></div>'
            '<span class="chip unknown">NO DATA</span>'
            "</div>"
            f'<div class="sc-empty">No artifacts found for this condition in the selected run.</div>'
            f'<a class="sc-link" href="{escape(href)}">Open folder &rarr;</a>'
            "</article>"
        )

    status = report.get("path_status") or "UNKNOWN"
    meta = _status_meta(status)
    metrics = report.get("detailed_metrics") or {}
    sent = metrics.get("probes_sent", 0) or 0
    received = metrics.get("probes_received", 0) or 0
    loss = _as_float(metrics.get("packet_loss_percentage", metrics.get("packet_loss_pct")))
    mean_rtt = _as_float(metrics.get("mean_rtt_ms", metrics.get("avg_rtt_ms")))
    active = report.get("active_path") or {}
    suspects = report.get("suspected_links") or []
    backups = report.get("ranked_backup_paths") or []
    recommended = report.get("recommended_backup_path")

    path_text = active.get("path_str") or " \u2192 ".join(active.get("path") or []) or "not recorded"
    if suspects:
        top = suspects[0]
        conf = _as_float(top.get("confidence")) or 0.0
        suspect_text = f"{top.get('link_str') or top.get('link') or 'unknown'} ({conf * 100:.0f}%)"
    else:
        suspect_text = "none detected"

    if recommended:
        backup_text = recommended.get("path_str") or " \u2192 ".join(recommended.get("path") or [])
    elif backups:
        backup_text = backups[0].get("path_str") or " \u2192 ".join(backups[0].get("path") or [])
    else:
        backup_text = "none available"

    note = subtitle
    if name == "recovery" and pre_report:
        pre_status = pre_report.get("path_status") or "UNKNOWN"
        pre_loss = _as_float((pre_report.get("detailed_metrics") or {}).get("packet_loss_percentage"))
        note = (
            f"Before reroute: {pre_status.replace('_', ' ').lower()} "
            f"({fmt_pct(pre_loss)} loss) \u2192 after reroute: recovered."
        )

    return (
        f'<article class="scenario {name}">'
        '<div class="sc-top">'
        f'<div><div class="sc-label">Condition</div><div class="sc-title">{escape(title)}</div></div>'
        f'<span class="chip {meta["key"]}">{escape(meta["label"].upper())}</span>'
        "</div>"
        '<div class="sc-metrics">'
        f'<div><b class="tone-{_tone_for_loss(loss)}">{fmt_pct(loss)}</b><span>packet loss</span></div>'
        f'<div><b class="tone-{_tone_for_rtt(mean_rtt)}">{fmt_ms(mean_rtt)}</b><span>mean RTT</span></div>'
        f'<div><b>{received} / {sent}</b><span>probes returned</span></div>'
        "</div>"
        f'<div class="sc-row"><span class="k">Path</span><span class="v">{escape(str(path_text))}</span></div>'
        f'<div class="sc-row"><span class="k">Suspect</span><span class="v">{escape(str(suspect_text))}</span></div>'
        f'<div class="sc-row"><span class="k">Backup</span><span class="v">{escape(str(backup_text))}</span></div>'
        f'<div class="sc-row"><span class="k">Note</span><span class="v">{escape(str(note))}</span></div>'
        f'<a class="sc-link" href="{escape(href)}">Open detailed report &rarr;</a>'
        "</article>"
    )


def _overview_row(title, report):
    if not report:
        return (
            "<tr>"
            f"<td class=\"cond\">{escape(title)}</td>"
            "<td colspan=\"6\" class=\"muted\">No data</td>"
            "</tr>"
        )
    status = report.get("path_status") or "UNKNOWN"
    meta = _status_meta(status)
    metrics = report.get("detailed_metrics") or {}
    loss = _as_float(metrics.get("packet_loss_percentage", metrics.get("packet_loss_pct")))
    mean_rtt = _as_float(metrics.get("mean_rtt_ms", metrics.get("avg_rtt_ms")))
    active = report.get("active_path") or {}
    suspects = report.get("suspected_links") or []
    recommended = report.get("recommended_backup_path")
    path_text = active.get("path_str") or " \u2192 ".join(active.get("path") or []) or "\u2014"
    if suspects:
        top = suspects[0]
        suspect_text = top.get("link_str") or str(top.get("link") or "\u2014")
    else:
        suspect_text = "\u2014"
    backup_text = (
        recommended.get("path_str")
        if recommended else "\u2014"
    ) or "\u2014"
    tone = {"healthy": "good", "degraded": "warn", "failed": "bad"}.get(meta["key"], "")
    return (
        "<tr>"
        f'<td class="cond">{escape(title)}</td>'
        f'<td class="{tone}">{escape(meta["label"])}</td>'
        f'<td class="{_tone_for_loss(loss)}">{fmt_pct(loss)}</td>'
        f'<td class="{_tone_for_rtt(mean_rtt)}">{fmt_ms(mean_rtt)}</td>'
        f"<td>{escape(str(path_text))}</td>"
        f"<td>{escape(str(suspect_text))}</td>"
        f"<td>{escape(str(backup_text))}</td>"
        "</tr>"
    )


def generate_overview_report(run_dir: str = "results/latest",
                             title: str = "SDNScope Scenario Overview") -> str:
    """Render one dashboard that compares all four scenario conditions."""
    run_dir = run_dir or "results/latest"
    run_name = os.path.basename(os.path.realpath(run_dir))
    snapshots = []
    for name, label, subtitle, href in _OVERVIEW_ORDER:
        report, pre_report = _scenario_snapshot(run_dir, name)
        snapshots.append((name, label, subtitle, href, report, pre_report))

    cards = "".join(
        _overview_card(name, label, subtitle, href, report, pre_report)
        for name, label, subtitle, href, report, pre_report in snapshots
    )
    rows = "".join(_overview_row(label, report) for _, label, _, _, report, _ in snapshots)

    present = [report for *_, report, _ in snapshots if report]
    scenarios_total = sum(1 for *_, report, _ in snapshots if report)
    losses = [
        _as_float((report.get("detailed_metrics") or {}).get("packet_loss_percentage"))
        for report in present
    ]
    losses = [value for value in losses if value is not None]
    worst_loss = max(losses) if losses else None
    fault_count = sum(1 for report in present if report.get("suspected_links"))
    recovery_report = snapshots[3][4]
    recovery_ok = bool(
        recovery_report
        and str(recovery_report.get("path_status", "")).upper() == "HEALTHY_PATH"
    )

    kpis = "".join([
        _kpi("Conditions", f"{scenarios_total} / 4", "scenarios in this run", ""),
        _kpi("Faults localized", str(fault_count), "with suspected links", "bad" if fault_count else "good"),
        _kpi("Recovery verified", "Yes" if recovery_ok else "No", "backup path reachable", "good" if recovery_ok else "bad"),
        _kpi("Worst packet loss", fmt_pct(worst_loss), "across all conditions", _tone_for_loss(worst_loss)),
    ])

    generated = ""
    for report in present:
        generated = report.get("timestamp") or ""
        if generated:
            break

    body = f"""
<main class="page">
  <header class="hero">
    <div class="hero-top">
      <div class="brand"><span class="brand-mark">◈</span>SDNScope
        <span class="brand-sub">Scenario Overview</span>
      </div>
      <span class="status-pill healthy">4 CONDITIONS</span>
    </div>
    <h1>All four path conditions</h1>
    <p class="hero-sub">Healthy <span class="muted">·</span> Degraded <span class="muted">·</span>
      Failed <span class="muted">·</span> Recovery</p>
    <p class="hero-note">One run, one page. Each card summarizes the measured outcome and links to the full diagnostic report for that condition.</p>
    <div class="hero-meta">
      <span>Run <b>{escape(run_name)}</b></span>
      <span>Artifacts <b>results/{escape(run_name)}</b></span>
      <span>Generated <b>{escape(generated or "unknown")}</b></span>
    </div>
  </header>

  <section class="kpis">{kpis}</section>

  <section class="overview-grid">{cards}</section>

  <section class="card compare">
    <div class="section-head"><span class="num">01</span><h2>Side-by-side comparison</h2></div>
    <table>
      <thead><tr>
        <th>Condition</th><th>Verdict</th><th>Loss</th><th>Mean RTT</th>
        <th>Forwarding path</th><th>Suspected link</th><th>Backup path</th>
      </tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </section>

  <section class="card">
    <div class="section-head"><span class="num">02</span><h2>What this run demonstrates</h2></div>
    <ul class="ev-list">
      <li><b>Healthy</b> establishes the nominal baseline with zero loss and low RTT.</li>
      <li><b>Degraded</b> shows the tool detecting loss and latency before the path fully fails.</li>
      <li><b>Failed</b> shows 100% loss, root-cause localization, and a viable backup route.</li>
      <li><b>Recovery</b> shows the backup flows applied and traffic restored end to end.</li>
    </ul>
    <div class="callout">
      <div class="k">Open the detail</div>
      <p>Every card links to its own report with the full telemetry table, RTT chart, evidence, and backup analysis.</p>
      <code>xdg-open {escape(os.path.join(run_dir, "overview.html"))}</code>
    </div>
  </section>
</main>

<footer class="foot">
  <span>SDNScope · UDP probing + OpenFlow flow-table correlation</span>
  <span>UDP 9999 · Ryu REST 8080 · OpenFlow 6653</span>
</footer>
"""
    return _html_document(title, body)


def build_overview(run_dir: str = "results/latest",
                   output_html: str = None) -> str:
    """Write the multi-condition overview report and return its path."""
    output_html = output_html or os.path.join(run_dir, "overview.html")
    html = generate_overview_report(run_dir)
    parent = os.path.dirname(output_html)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(output_html, "w", encoding="utf-8") as handle:
        handle.write(html)
    return output_html


def generate_html_report(md_content: str, title: str = "SDN Diagnostic Report") -> str:
    """Backward-compatible raw Markdown wrapper used by older callers."""
    body = (
        '<main class="page"><article class="card legacy">'
        f"<pre>{md_content}</pre>"
        "</article></main>"
    )
    return _html_document(title, body)


def build_report(report_file: str, diag_file: str, output_md: str = "report.md",
                 output_html: str = "report.html", output_dir: str = "results") -> tuple:
    """Build both Markdown and HTML report files."""
    with open(report_file, "r", encoding="utf-8") as f:
        report_data = json.load(f)

    diag_data = {}
    if os.path.exists(diag_file):
        with open(diag_file, "r", encoding="utf-8") as f:
            diag_data = json.load(f)

    chart_file = generate_charts(diag_data, output_dir)
    md_text = generate_markdown_report(report_data, diag_data, chart_file)
    html_text = generate_html_report_from_data(report_data, diag_data, chart_file)

    with open(output_md, "w", encoding="utf-8") as f:
        f.write(md_text)
    with open(output_html, "w", encoding="utf-8") as f:
        f.write(html_text)

    return output_md, output_html, chart_file


def main():
    parser = argparse.ArgumentParser(description="Generate Comprehensive Markdown and HTML SDN Diagnostic Reports.")
    parser.add_argument("-r", "--report", default="correlation_report.json", help="Correlation report JSON")
    parser.add_argument("-d", "--diag", default="diagnostic_result.json", help="Diagnostic results JSON")
    parser.add_argument("-m", "--md", default="report.md", help="Output Markdown filepath (default: report.md)")
    parser.add_argument("-H", "--html", default="report.html", help="Output HTML filepath (default: report.html)")
    parser.add_argument("--dir", default="results", help="Directory for charts and artifacts")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose debug logging")

    args = parser.parse_args()

    md_out, html_out, chart = build_report(
        report_file=args.report,
        diag_file=args.diag,
        output_md=args.md,
        output_html=args.html,
        output_dir=args.dir
    )
    print(f"[SUCCESS] Markdown report generated: {md_out}")
    print(f"[SUCCESS] HTML report generated:     {html_out}")
    if chart:
        print(f"[SUCCESS] Telemetry chart saved:     {chart}")


if __name__ == "__main__":
    main()
