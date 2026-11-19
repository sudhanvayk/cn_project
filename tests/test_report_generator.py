"""
Unit tests for report_generator.py
"""

import os
import tempfile

from report_generator import (
    build_overview,
    generate_ascii_path_diagram,
    generate_charts,
    generate_html_report,
    generate_markdown_report,
    generate_overview_report,
)


def test_generate_ascii_path_diagram():
    active = ["h1", "s1", "s2", "h2"]
    suspects = [{"link": ["s1", "s2"], "link_str": "s1 <-> s2", "confidence": 0.95}]
    backup = ["h1", "s1", "s3", "s2", "h2"]

    diagram = generate_ascii_path_diagram(active, suspects, backup)
    assert "h1 -> s1 -> s2 -> h2" in diagram
    assert "s1 <-> s2" in diagram
    assert "h1 -> s1 -> s3 -> s2 -> h2" in diagram


def test_generate_markdown_report_with_none_metrics():
    """Verify report generation handles 100% loss where all RTT metrics are None."""
    report_data = {
        "path_status": "FAILED_PATH",
        "source_node": "h1",
        "destination_node": "h2",
        "destination_ip": "10.0.0.2",
        "timestamp": "2026-10-23T18:00:00Z",
        "detailed_metrics": {
            "probes_sent": 20,
            "probes_received": 0,
            "probes_lost": 20,
            "packet_loss_percentage": 100.0,
            "min_rtt_ms": None,
            "max_rtt_ms": None,
            "mean_rtt_ms": None,
            "median_rtt_ms": None,
            "p95_rtt_ms": None,
            "stddev_rtt_ms": None,
            "rfc3550_jitter_ms": None,
        },
        "active_path": {"path": ["h1", "s1", "s2", "h2"], "hop_count": 3},
        "suspected_links": [],
        "ranked_backup_paths": [],
    }
    md = generate_markdown_report(report_data)
    assert "100.00%" in md
    assert "N/A" in md


def test_generate_markdown_and_html_report():
    report_data = {
        "path_status": "DEGRADED_PATH",
        "source_node": "h1",
        "destination_node": "h2",
        "destination_ip": "10.0.0.2",
        "timestamp": "2026-10-19T22:00:00Z",
        "detailed_metrics": {
            "probes_sent": 10,
            "probes_received": 9,
            "packet_loss_pct": 10.0,
            "min_rtt_ms": 61.2,
            "avg_rtt_ms": 64.5,
            "max_rtt_ms": 70.1,
            "median_rtt_ms": 63.8,
            "p95_rtt_ms": 69.5,
            "rfc3550_jitter_ms": 2.1,
            "stddev_jitter_ms": 2.8,
        },
        "active_path": {
            "path": ["h1", "s1", "s2", "h2"],
            "hop_count": 3,
            "path_source": "flow_table",
        },
        "suspected_links": [
            {
                "link": ["s1", "s2"],
                "link_str": "s1 <-> s2",
                "confidence": 0.85,
                "reasons": ["Core link with 10% packet drop"],
            }
        ],
        "ranked_backup_paths": [
            {
                "rank": 1,
                "path": ["h1", "s1", "s3", "s2", "h2"],
                "path_str": "h1 -> s1 -> s3 -> s2 -> h2",
                "hop_count": 4,
                "status": "OPERATIONAL",
                "has_suspect_link": False,
            }
        ],
        "recommended_backup_path": {
            "rank": 1,
            "path": ["h1", "s1", "s3", "s2", "h2"],
            "path_str": "h1 -> s1 -> s3 -> s2 -> h2",
            "hop_count": 4,
        },
    }

    diag_data = {
        "target_ip": "10.0.0.2",
        "probes": [
            {"seq": 1, "status": "SUCCESS", "rtt_ms": 62.0},
            {"seq": 2, "status": "SUCCESS", "rtt_ms": 65.0},
            {"seq": 3, "status": "LOST", "rtt_ms": None},
        ],
    }

    md = generate_markdown_report(report_data, diag_data)
    assert "# SDN Network Diagnostic and Path Analysis Report" in md
    assert "DEGRADED_PATH" in md
    assert "s1 <-> s2" in md
    assert "h1 -> s1 -> s3 -> s2 -> h2" in md

    html = generate_html_report(md)
    assert "<!DOCTYPE html>" in html
    assert "SDN Diagnostic Report" in html
    assert "DEGRADED_PATH" in html
    assert "s1 <-> s2" in html


def test_generate_charts():
    diag_data = {
        "target_ip": "10.0.0.2",
        "probes": [
            {"seq": 1, "status": "SUCCESS", "rtt_ms": 10.0},
            {"seq": 2, "status": "SUCCESS", "rtt_ms": 12.0},
        ],
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        chart_path = generate_charts(diag_data, tmpdir)
        if chart_path:
            assert os.path.exists(chart_path)


def test_generate_overview_report_covers_all_four_conditions():
    import json

    def scenario(status, loss, rtt, received=50, sent=50):
        return {
            "path_status": status,
            "detailed_metrics": {
                "probes_sent": sent,
                "probes_received": received,
                "packet_loss_percentage": loss,
                "mean_rtt_ms": rtt,
            },
            "active_path": {"path_str": "h1 -> s1 -> s2 -> h2", "path": ["h1", "s1", "s2", "h2"]},
            "suspected_links": [],
        }

    with tempfile.TemporaryDirectory() as tmpdir:
        data = {
            "healthy": scenario("HEALTHY_PATH", 0.0, 8.9),
            "degraded": scenario("DEGRADED_PATH", 8.0, 65.4, received=92),
            "failed": scenario("FAILED_PATH", 100.0, None, received=0, sent=20),
            "recovery": scenario("FAILED_PATH", 100.0, None, received=0, sent=20),
        }
        for name, payload in data.items():
            folder = os.path.join(tmpdir, name)
            os.makedirs(folder)
            with open(os.path.join(folder, "correlation_report.json"), "w", encoding="utf-8") as handle:
                json.dump(payload, handle)

        recovered = scenario("HEALTHY_PATH", 0.0, 13.06)
        with open(os.path.join(tmpdir, "recovery", "correlation_report_recovered.json"), "w", encoding="utf-8") as handle:
            json.dump(recovered, handle)

        html = generate_overview_report(tmpdir)
        assert "All four path conditions" in html
        assert "HEALTHY PATH" in html
        assert "DEGRADED PATH" in html
        assert "FAILED PATH" in html
        assert "13.06 ms" in html
        assert "healthy/report.html" in html
        assert "recovery/report_recovered.html" in html

        output = build_overview(tmpdir)
        assert os.path.exists(output)
