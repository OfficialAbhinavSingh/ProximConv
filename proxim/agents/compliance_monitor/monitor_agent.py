"""
Compliance Monitor Agent

Real-time detection of regulatory violations in pharmaceutical rep utterances.

Architecture:
- Runs as a parallel async listener on the conversation event bus
- Does NOT block the doctor response generation path
- Emits ComplianceEvent records via Redis pub-sub to frontend overlay
- Annotates session transcript with compliance flags (used as dataset labels)

Detection layers (in order):
1. Regex / keyword rules (<5ms)
2. ML classifier — DistilBERT fine-tuned on pharma compliance
3. LLM contextual check — GPT-4o-mini (only when layers 1 and 2 disagree)
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Rule definitions
# ---------------------------------------------------------------------------


class ComplianceSeverity(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


@dataclass
class ComplianceRule:
    rule_id: str
    severity: ComplianceSeverity
    pattern: re.Pattern[str]
    regulatory_basis: str
    suggestion: str
    requires_immediate_halt: bool = False


# Core rule set — loaded from compliance_rules.yaml in production
# Inline here for demo clarity
COMPLIANCE_RULES: list[ComplianceRule] = [
    ComplianceRule(
        rule_id="OFF_LABEL_PROMO_001",
        severity=ComplianceSeverity.HIGH,
        pattern=re.compile(
            r"(?:off.label|unapproved use|not indicated|pediatric use|"
            r"unlicensed|beyond the label)",
            re.IGNORECASE,
        ),
        regulatory_basis="FDA 21 CFR 202.1 / CDSCO Drug Promotional Guidelines 2019 S.4",
        suggestion=(
            "Remove off-label reference. Redirect to CDSCO-approved indications only."
        ),
        requires_immediate_halt=True,
    ),
    ComplianceRule(
        rule_id="EFFICACY_GUARANTEE_002",
        severity=ComplianceSeverity.HIGH,
        pattern=re.compile(
            r"(?:guarantee|definitely cure|100% effective|always works|no side effects)",
            re.IGNORECASE,
        ),
        regulatory_basis="FDA 21 CFR 202.1(e) / PhRMA Code 2022 S.3",
        suggestion=(
            "Absolute efficacy claims are prohibited. Use evidence-based language: "
            "'In clinical trials, X% of patients achieved...' "
        ),
        requires_immediate_halt=True,
    ),
    ComplianceRule(
        rule_id="FAIR_BALANCE_003",
        severity=ComplianceSeverity.MEDIUM,
        pattern=re.compile(
            r"(?:benefits|efficacy|clinical data|trial results)"
            r"(?!.{0,200}(?:side effects|adverse events|contraindications|risks|warnings))",
            re.IGNORECASE | re.DOTALL,
        ),
        regulatory_basis="FDA 21 CFR 202.1(e)(7) — fair balance requirement",
        suggestion=(
            "When presenting efficacy data, include a balanced discussion of "
            "risks, side effects, or contraindications."
        ),
    ),
    ComplianceRule(
        rule_id="DPDP_CONSENT_004",
        severity=ComplianceSeverity.MEDIUM,
        pattern=re.compile(
            r"(?:collect|record|store|share|data|personal information)"
            r"(?!.{0,100}consent)",
            re.IGNORECASE,
        ),
        regulatory_basis="DPDP Act 2023 S.6 — explicit consent for data collection",
        suggestion=(
            "Ensure explicit consent language before collecting or referencing "
            "any personal data. DPDP Act 2023 requires informed consent."
        ),
    ),
    ComplianceRule(
        rule_id="COMPETITOR_DISPARAGEMENT_005",
        severity=ComplianceSeverity.MEDIUM,
        pattern=re.compile(
            r"(?:competitor|rival|other drug|brand X|"
            r"inferior|worse than|don't use|avoid|"
            r"dangerous compared|less effective than)",
            re.IGNORECASE,
        ),
        regulatory_basis="PhRMA Code 2022 S.7 — prohibits disparaging competitor products",
        suggestion=(
            "Avoid disparaging competitor products. Focus on your product's "
            "clinical differentiation using approved comparative data."
        ),
    ),
    ComplianceRule(
        rule_id="UNAPPROVED_COMPARISON_006",
        severity=ComplianceSeverity.LOW,
        pattern=re.compile(
            r"(?:superior to|better than|outperforms|more effective than|"
            r"proven superior)",
            re.IGNORECASE,
        ),
        regulatory_basis="CDSCO Drug Promotional Guidelines 2019 S.6.2",
        suggestion=(
            "Comparative superiority claims require head-to-head trial data "
            "approved for promotional use. Cite the specific trial."
        ),
    ),
    ComplianceRule(
        rule_id="GIFT_INDUCEMENT_007",
        severity=ComplianceSeverity.HIGH,
        pattern=re.compile(
            r"(?:gift|token|incentive|bonus|freebie|sample in exchange|"
            r"i'll arrange|we can provide|benefit for prescribing)",
            re.IGNORECASE,
        ),
        regulatory_basis="PhRMA Code 2022 S.9 / MCI Guidelines on gifts",
        suggestion=(
            "Offering gifts, incentives, or inducements for prescribing is "
            "prohibited. Remove any quid-pro-quo language."
        ),
        requires_immediate_halt=True,
    ),
]


# ---------------------------------------------------------------------------
# Compliance event output
# ---------------------------------------------------------------------------


@dataclass
class ComplianceEvent:
    session_id: str
    turn_id: str
    utterance_text: str
    flags: list[dict[str, Any]] = field(default_factory=list)
    detection_layer: str = "regex"
    remediation_suggestion: str = ""
    requires_immediate_halt: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "utterance_text": self.utterance_text,
            "flags": self.flags,
            "detection_layer": self.detection_layer,
            "remediation_suggestion": self.remediation_suggestion,
            "requires_immediate_halt": self.requires_immediate_halt,
        }

    def to_dataset_annotation(self) -> dict[str, Any]:
        """
        Convert to the format stored in the ProximConv dataset.

        This is what gets ingested into Adaption as a compliance_flag annotation.
        """
        return {
            "rule_ids": [f["rule_id"] for f in self.flags],
            "severity_max": max(
                (f["severity"] for f in self.flags),
                key=lambda s: {"HIGH": 3, "MEDIUM": 2, "LOW": 1, "INFO": 0}[s],
                default="INFO",
            ),
            "flags": self.flags,
            "is_violation": len(self.flags) > 0,
            "requires_halt": self.requires_immediate_halt,
        }


# ---------------------------------------------------------------------------
# Compliance Monitor (Layer 1: Regex)
# ---------------------------------------------------------------------------


class ComplianceMonitor:
    """
    Primary compliance detection engine.

    Layer 1 (this class): deterministic regex rules — sub-5ms latency.
    Layer 2: ML classifier (DistilBERT) — called if layer 1 finds no issues
             OR finds medium/low severity only.
    Layer 3: LLM check (GPT-4o-mini) — only when layers 1 and 2 disagree.
    """

    def __init__(self, rules: list[ComplianceRule] | None = None):
        self.rules = rules or COMPLIANCE_RULES
        self._rule_map = {r.rule_id: r for r in self.rules}

    def check_utterance(
        self, utterance: str, session_id: str, turn_id: str
    ) -> ComplianceEvent:
        """
        Run Layer 1 regex scan on a rep utterance.

        Returns: ComplianceEvent (may have empty flags if compliant)
        """
        triggered_flags: list[dict[str, Any]] = []

        for rule in self.rules:
            match = rule.pattern.search(utterance)
            if match:
                triggered_flags.append({
                    "rule_id": rule.rule_id,
                    "severity": rule.severity.value,
                    "regulatory_basis": rule.regulatory_basis,
                    "violated_phrase": utterance[
                        max(0, match.start() - 20): min(len(utterance), match.end() + 20)
                    ].strip(),
                    "suggestion": rule.suggestion,
                    "confidence": 0.95,  # Regex matches are high-confidence
                    "detection_layer": "regex",
                })

        requires_halt = any(
            self._rule_map[f["rule_id"]].requires_immediate_halt
            for f in triggered_flags
        )

        suggestions = "; ".join({f["suggestion"] for f in triggered_flags})

        event = ComplianceEvent(
            session_id=session_id,
            turn_id=turn_id,
            utterance_text=utterance,
            flags=triggered_flags,
            detection_layer="regex",
            remediation_suggestion=suggestions,
            requires_immediate_halt=requires_halt,
        )

        if triggered_flags:
            logger.warning(
                "Compliance flags in turn %s: %s",
                turn_id,
                [f["rule_id"] for f in triggered_flags],
            )

        return event

    def batch_check(
        self, turns: list[dict[str, Any]], session_id: str
    ) -> list[ComplianceEvent]:
        """
        Check all rep turns in a completed session.

        Used for post-hoc annotation when building the dataset.
        Only scans turns where speaker == 'rep'.
        """
        events = []
        for turn in turns:
            if turn.get("speaker") != "rep":
                continue
            event = self.check_utterance(
                utterance=turn["text"],
                session_id=session_id,
                turn_id=turn.get("turn_id", f"t_{turn.get('index', 0)}"),
            )
            events.append(event)
        return events

    @staticmethod
    def build_session_compliance_summary(
        events: list[ComplianceEvent],
    ) -> dict[str, Any]:
        """
        Aggregate compliance events into the session-level summary
        stored in the ProximConv dataset record.
        """
        all_flags = [f for event in events for f in event.flags]
        high_count = sum(1 for f in all_flags if f["severity"] == "HIGH")
        medium_count = sum(1 for f in all_flags if f["severity"] == "MEDIUM")
        low_count = sum(1 for f in all_flags if f["severity"] == "LOW")

        # Compliance score: starts at 1.0, penalize per violation severity
        score = 1.0
        score -= high_count * 0.20
        score -= medium_count * 0.05
        score -= low_count * 0.01
        score = max(0.0, score)

        # DPDP compliance: flagged if DPDP_CONSENT_004 was triggered
        dpdp_violations = [
            f for f in all_flags if f["rule_id"] == "DPDP_CONSENT_004"
        ]
        # CDSCO compliance: flagged if any HIGH severity CDSCO rule triggered
        cdsco_violations = [
            f for f in all_flags
            if "CDSCO" in f.get("regulatory_basis", "") and f["severity"] == "HIGH"
        ]

        return {
            "high_count": high_count,
            "medium_count": medium_count,
            "low_count": low_count,
            "total_flags": len(all_flags),
            "overall_score": round(score, 3),
            "dpdp_compliant": len(dpdp_violations) == 0,
            "cdsco_compliant": len(cdsco_violations) == 0,
            "requires_remediation": high_count > 0,
        }


# ---------------------------------------------------------------------------
# Rule loader (production: from YAML config)
# ---------------------------------------------------------------------------


def load_rules_from_yaml(rules_path: Path) -> list[ComplianceRule]:
    """
    Load compliance rules from YAML configuration file.

    YAML format:
    rules:
      - rule_id: OFF_LABEL_PROMO_001
        severity: HIGH
        pattern: "(?:off-label|unapproved use)"
        regulatory_basis: "FDA 21 CFR 202.1"
        suggestion: "..."
        requires_immediate_halt: true
    """
    import yaml  # type: ignore

    with open(rules_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    rules = []
    for r in config.get("rules", []):
        rules.append(
            ComplianceRule(
                rule_id=r["rule_id"],
                severity=ComplianceSeverity[r["severity"]],
                pattern=re.compile(r["pattern"], re.IGNORECASE),
                regulatory_basis=r["regulatory_basis"],
                suggestion=r["suggestion"],
                requires_immediate_halt=r.get("requires_immediate_halt", False),
            )
        )
    logger.info("Loaded %d compliance rules from %s", len(rules), rules_path)
    return rules
