"""Host-only HTTP transport. The model never sees credentials or controls scope."""

import os
import secrets
from pathlib import Path

from ..agent import LoopError, ToolInputError


class RemoteBank:
    def __init__(self, client):
        self.client = client
        self.access = self.request("GET", "/v1/ontology/version")
        self.aggregate = self.access["role"] == "aggregate"

    def request(self, method, path, **kwargs):
        try:
            res = self.client.request(method, path, **kwargs)
            if res.status_code == 422:
                raise ToolInputError("Invalid request or conflicting source evidence.")
            if res.status_code == 403:
                raise LoopError("Access denied.")
            res.raise_for_status()
            return res.json()
        except (ToolInputError, LoopError):
            raise
        except Exception:  # noqa: BLE001 - keep private driver diagnostics off the wire
            raise LoopError("Harbor Credit service unavailable.") from None

    def find(self, query):
        return self.request("GET", "/v1/entities", params={"query": query})

    def analyze(self, group_id, collateral_haircut_pct):
        return self.request(
            "POST",
            "/v1/exposure/analyze",
            json={
                "group_id": group_id,
                "collateral_haircut_pct": collateral_haircut_pct,
            },
        )

    def project(self, report, additional_usd, proposed_limit_usd):
        return self.request(
            "POST",
            "/v1/credit/project",
            json={
                "analysis_ref": report["analysis_ref"],
                "additional_usd": additional_usd,
                "proposed_limit_usd": proposed_limit_usd,
            },
        )

    def confirm(self, report):
        ref = report.get("evidence_ref", report.get("analysis_ref"))
        if self.request("GET", "/v1/confirmation/" + ref) != report:
            raise LoopError("Analysis no longer authorized.")

    @staticmethod
    def render(report, projection=None):
        """Only confirmed service fields can supply the final analyst figures."""
        status = report["status"]
        title = f"{report['group']} · {report.get('as_of', 'Fixed close')}"
        if status == "incomplete_review_required":
            subtotal = report["matched_subtotal_usd"]["gross_commitment_exposure"]
            return (
                f"{title}\nMatched subtotal only ${subtotal:,} USD. Review required. "
                "Group total, limit decision and projection withheld."
            )
        if status not in {"resolved_scope", "missing_current_limit"}:
            raise LoopError("Analysis unavailable.")
        parts = report["exposure_usd"]
        lines = [
            title,
            f"Gross commitment exposure ${parts['gross_commitment_exposure']:,} USD.",
        ]
        if status == "resolved_scope":
            lines.append(
                f"Approved limit ${report['risk_limit_usd']:,}. "
                f"Excess ${report['limit_breach_usd']:,}."
            )
            if projection:
                lines.append(
                    f"Illustrative increase of ${projection['additional_usd']:,} gives "
                    f"${projection['projected_usage_usd']:,} against "
                    f"${projection['comparison_limit_usd']:,}, with "
                    f"${projection['projected_excess_usd']:,} excess."
                )
        else:
            lines.append("Current limit unavailable. Breach and projection withheld.")
        lines.append(
            " + ".join(
                f"${parts[k]:,} {k}"
                for k in ("drawn", "undrawn", "derivatives", "guarantees")
                if k in parts
            )
        )
        for row in report.get("by_company", []):
            lines.append(
                f"{row['name']} ({row['control']}) ${row['total_usd']:,} [{row['kyc_id']}]"
            )
        for edge in report.get("control_sources", []):
            lines.append(
                f"{edge['parent']} controls {edge['child']} [{edge['source_id']}]"
            )
        if "unique_collateral_usd" in report:
            lines.append(
                f"Separate collateral ${report['unique_collateral_usd']:,}, "
                f"${report['stressed_collateral_usd']:,} after a {report['haircut_pct']}% haircut."
            )
        for source in sorted({row["source"] for row in report["evidence"]}):
            lines.append(
                source
                + " · "
                + ", ".join(
                    row["id"] for row in report["evidence"] if row["source"] == source
                )
            )
        return "\n".join(filter(None, lines))

    def close(self):
        self.client.close()


def configured(embedded):
    if "HARBOR_URL" not in os.environ:
        return embedded
    import httpx

    url = os.environ["HARBOR_URL"].rstrip("/")
    if embedded.db.name != "bank" or url not in (
        "http://localhost:8094",
        "http://127.0.0.1:8094",
    ):
        raise LoopError("Harbor Credit requires the pinned local bank service.")
    client = httpx.Client(
        base_url=url,
        trust_env=False,
        timeout=60,
        headers={
            "X-Interaction": secrets.token_urlsafe(24),
            "X-Service-Key": Path(os.environ["HARBOR_SERVICE_FILE"])
            .read_text()
            .strip(),
            "Authorization": "Bearer " + os.environ["HARBOR_TOKEN"],
        },
    )
    try:
        return RemoteBank(client)
    except Exception:
        client.close()
        raise
