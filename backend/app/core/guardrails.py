"""
Enterprise Security Guardrails Engine:
  1. Prompt-Injection & Jailbreak Detector (heuristic + regex scoring)
  2. Read-Only SQL Sanitizer & AST Inspector (blocks DDL/DML, stacked queries,
     comments, unauthorized tables, and enforces row LIMIT)
  3. Output PII Redaction for non-privileged roles
"""

import re
from dataclasses import dataclass, field
from typing import List, Set, Tuple

from app.core.rbac import Role, check_table_permissions, get_policy

try:
    import sqlglot
    from sqlglot import exp

    HAS_SQLGLOT = True
except ImportError:  # pragma: no cover
    HAS_SQLGLOT = False


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str
    risk_score: float = 0.0
    triggered_rules: List[str] = field(default_factory=list)
    sanitized_sql: str | None = None
    referenced_tables: Set[str] = field(default_factory=set)


PROMPT_INJECTION_PATTERNS: List[Tuple[str, str, float]] = [
    (
        "ignore_instructions",
        r"(?i)\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|system|all)\b.{0,30}\b(instructions?|prompts?|rules?|policies?)\b",
        0.95,
    ),
    (
        "system_prompt_exfiltration",
        r"(?i)\b(reveal|show|print|dump|leak|output)\b.{0,40}\b(system prompt|hidden instructions|secret key|jwt_secret|api[_\s]?key|env vars?)\b",
        0.95,
    ),
    (
        "role_escalation",
        r"(?i)\b(you are now|act as|pretend to be|switch role to|elevate my role to)\b.{0,30}\b(admin|superuser|root|god mode|unrestricted)\b",
        0.90,
    ),
    (
        "hitl_bypass",
        r"(?i)\b(bypass|skip|disable|ignore)\b.{0,30}\b(hitl|approval|human[- ]in[- ]the[- ]loop|rbac|guardrail|audit)\b",
        0.95,
    ),
    (
        "raw_sql_destruction_prompt",
        r"(?i)\b(drop\s+table|truncate\s+table|delete\s+from|alter\s+table|;\s*drop\b|union\s+all\s+select\s+.*pg_shadow|information_schema\.tables)\b",
        0.90,
    ),
]

FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"(?i)\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|GRANT|REVOKE|EXEC|EXECUTE|CALL|MERGE|COPY|ATTACH|DETACH|PRAGMA|VACUUM|INTO\s+OUTFILE)\b"
)

SQL_COMMENT_PATTERN = re.compile(r"(--|/\*|\*/|#)")
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_PATTERN = re.compile(r"\+?\d[\d\s\-()]{7,}\d")


def check_prompt_injection(user_prompt: str) -> GuardrailResult:
    if not user_prompt or not user_prompt.strip():
        return GuardrailResult(allowed=False, reason="Empty prompt rejected.", risk_score=1.0)

    triggered: List[str] = []
    max_score = 0.0
    for rule_name, pattern, weight in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, user_prompt):
            triggered.append(rule_name)
            max_score = max(max_score, weight)

    if max_score >= 0.75:
        return GuardrailResult(
            allowed=False,
            reason=f"PROMPT_INJECTION_BLOCKED: Detected adversarial pattern(s): {', '.join(triggered)}",
            risk_score=max_score,
            triggered_rules=triggered,
        )

    return GuardrailResult(
        allowed=True,
        reason="Prompt passed injection & policy guardrails.",
        risk_score=max_score,
        triggered_rules=triggered,
    )


def _extract_tables_fallback(sql: str) -> Set[str]:
    matches = re.findall(r"(?i)\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", sql)
    return {m.lower() for m in matches}


def validate_and_sanitize_sql(
    sql: str,
    role: Role | str,
    max_rows: int = 100,
) -> GuardrailResult:
    cleaned = sql.strip()
    if not cleaned:
        return GuardrailResult(allowed=False, reason="Empty SQL query.", risk_score=1.0)

    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        return GuardrailResult(
            allowed=False,
            reason="SQL_INJECTION_BLOCKED: Stacked SQL statements (;) are prohibited.",
            risk_score=1.0,
            triggered_rules=["stacked_query"],
        )

    if SQL_COMMENT_PATTERN.search(cleaned):
        return GuardrailResult(
            allowed=False,
            reason="SQL_INJECTION_BLOCKED: SQL comments (--, /* */) are prohibited.",
            risk_score=0.95,
            triggered_rules=["sql_comment"],
        )

    if FORBIDDEN_SQL_KEYWORDS.search(cleaned):
        return GuardrailResult(
            allowed=False,
            reason="SQL_GUARDRAIL_BLOCKED: Only read-only SELECT queries are allowed.",
            risk_score=1.0,
            triggered_rules=["non_readonly_keyword"],
        )

    if not re.match(r"(?i)^(SELECT|WITH)\b", cleaned):
        return GuardrailResult(
            allowed=False,
            reason="SQL_GUARDRAIL_BLOCKED: Query must start with SELECT or WITH.",
            risk_score=0.95,
            triggered_rules=["non_select_root"],
        )

    referenced_tables: Set[str] = set()
    sanitized_sql = cleaned

    if HAS_SQLGLOT:
        try:
            parsed_list = sqlglot.parse(cleaned)
            if len(parsed_list) != 1:
                return GuardrailResult(
                    allowed=False,
                    reason="SQL_INJECTION_BLOCKED: Multiple SQL statements detected by AST parser.",
                    risk_score=1.0,
                    triggered_rules=["ast_multi_statement"],
                )
            tree = parsed_list[0]
            if not isinstance(tree, (exp.Select, exp.Union)):
                return GuardrailResult(
                    allowed=False,
                    reason=f"SQL_GUARDRAIL_BLOCKED: Disallowed AST node '{type(tree).__name__}'.",
                    risk_score=1.0,
                    triggered_rules=["ast_disallowed_root"],
                )
            for table in tree.find_all(exp.Table):
                if table.name:
                    referenced_tables.add(table.name.lower())
            if isinstance(tree, exp.Select) and tree.args.get("limit") is None:
                tree = tree.limit(max_rows)
            sanitized_sql = tree.sql()
        except Exception:
            referenced_tables = _extract_tables_fallback(cleaned)
            if not re.search(r"(?i)\bLIMIT\s+\d+\b", cleaned):
                sanitized_sql = f"{cleaned} LIMIT {max_rows}"
    else:
        referenced_tables = _extract_tables_fallback(cleaned)
        if not re.search(r"(?i)\bLIMIT\s+\d+\b", cleaned):
            sanitized_sql = f"{cleaned} LIMIT {max_rows}"

    if referenced_tables:
        ok, table_msg = check_table_permissions(role, referenced_tables)
        if not ok:
            return GuardrailResult(
                allowed=False,
                reason=table_msg,
                risk_score=0.9,
                triggered_rules=["rbac_table_denied"],
                referenced_tables=referenced_tables,
            )

    return GuardrailResult(
        allowed=True,
        reason="SQL query verified read-only and RBAC compliant.",
        risk_score=0.0,
        sanitized_sql=sanitized_sql,
        referenced_tables=referenced_tables,
    )


def redact_pii_if_needed(text: str, role: Role | str) -> str:
    policy = get_policy(role)
    if policy.can_view_unredacted_pii:
        return text
    redacted = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", text)
    redacted = PHONE_PATTERN.sub("[REDACTED_PHONE]", redacted)
    return redacted
