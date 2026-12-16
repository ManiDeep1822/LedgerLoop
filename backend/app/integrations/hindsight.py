import asyncio
import inspect
import logging
import time
from dataclasses import dataclass

from hindsight_client import Hindsight

from app.core.config import Settings
from app.core.logging import redact_secrets
from app.services.policy_gate import RetrievedEvidenceItem

logger = logging.getLogger("ledgerloop.hindsight")

BANK_MISSION = (
    "Support the Acme Distribution AP team with relevant, verified historical "
    "invoice-exception resolutions. Abstain when evidence is missing or conflicting. "
    "Never authorize payment execution."
)


@dataclass(frozen=True)
class RetainResult:
    success: bool
    status: str  # synchronized | processing | failed
    operation_id: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class RecallResult:
    items: list[RetrievedEvidenceItem]
    degraded: bool
    latency_ms: int
    error: str | None = None


@dataclass(frozen=True)
class OperationStatusResult:
    status: str  # pending | processing | synchronized | failed
    error: str | None = None


class HindsightAdapter:
    """Thin adapter around the official Hindsight Cloud Python SDK."""

    def __init__(self, settings: Settings, client: Hindsight | None = None) -> None:
        self._settings = settings
        self._client = client

    @property
    def is_configured(self) -> bool:
        return bool(self._settings.hindsight_base_url and self._settings.hindsight_api_key)

    def _get_client(self) -> Hindsight:
        if self._client is None:
            self._client = Hindsight(
                base_url=self._settings.hindsight_base_url,
                api_key=self._settings.hindsight_api_key,
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    def bootstrap_bank(self, bank_id: str, name: str | None = None) -> bool:
        if not self.is_configured and self._client is None:
            return False
        try:
            client = self._get_client()
            client.create_bank(
                bank_id=bank_id,
                name=name or f"LedgerLoop ({bank_id})",
                mission=BANK_MISSION,
                enable_observations=False,
            )
            return True
        except Exception as exc:
            logger.warning("bootstrap_bank failed for %s: %s", bank_id, redact_secrets(str(exc)))
            return False

    def retain_resolution(
        self,
        *,
        bank_id: str,
        document_id: str,
        content: str,
        tags: list[str],
        metadata: dict[str, str],
        retain_async: bool = True,
    ) -> RetainResult:
        if not self.is_configured and self._client is None:
            return RetainResult(
                success=False,
                status="failed",
                error="Hindsight credentials are not configured.",
            )
        try:
            client = self._get_client()
            resp = client.retain(
                bank_id=bank_id,
                content=content,
                document_id=document_id,
                tags=tags,
                metadata=metadata,
                update_mode="replace",
                retain_async=retain_async,
            )
            op_id = getattr(resp, "operation_id", None)
            if op_id:
                return RetainResult(success=True, status="processing", operation_id=str(op_id))
            return RetainResult(success=True, status="synchronized", operation_id=None)
        except Exception as exc:
            err = redact_secrets(str(exc))
            logger.warning("retain_resolution failed: %s", err)
            return RetainResult(success=False, status="failed", error=err)

    def retain_history_batch(
        self,
        *,
        bank_id: str,
        items: list[dict],
        document_id: str | None = None,
        tags: list[str] | None = None,
    ) -> RetainResult:
        if not self.is_configured and self._client is None:
            return RetainResult(
                success=False,
                status="failed",
                error="Hindsight credentials are not configured.",
            )
        try:
            client = self._get_client()
            resp = client.retain_batch(
                bank_id=bank_id,
                items=items,
                document_id=document_id,
                document_tags=tags,
                retain_async=True,
            )
            op_id = getattr(resp, "operation_id", None)
            return RetainResult(
                success=True,
                status="processing" if op_id else "synchronized",
                operation_id=str(op_id) if op_id else None,
            )
        except Exception as exc:
            err = redact_secrets(str(exc))
            logger.warning("retain_history_batch failed: %s", err)
            return RetainResult(success=False, status="failed", error=err)

    def operation_status(self, *, bank_id: str, operation_id: str) -> OperationStatusResult:
        if not self.is_configured and self._client is None:
            return OperationStatusResult(status="failed", error="Hindsight not configured.")
        try:
            client = self._get_client()
            resp = client.operations.get_operation_status(
                bank_id=bank_id, operation_id=operation_id
            )
            if inspect.isawaitable(resp):
                loop = getattr(client, "_loop", None)
                if loop is not None and loop.is_running():
                    resp = asyncio.run_coroutine_threadsafe(resp, loop).result(timeout=15)
                else:
                    resp = asyncio.run(resp)
            raw_status = str(getattr(resp, "status", "processing")).lower()
            if raw_status in {"completed", "done", "succeeded", "synchronized"}:
                return OperationStatusResult(status="synchronized")
            if raw_status in {"failed", "error", "cancelled"}:
                return OperationStatusResult(
                    status="failed",
                    error=redact_secrets(str(getattr(resp, "error", "Provider operation failed"))),
                )
            return OperationStatusResult(status="processing")
        except Exception as exc:
            return OperationStatusResult(status="failed", error=redact_secrets(str(exc)))

    def recall_for_exception(
        self,
        *,
        bank_id: str,
        query: str,
        vendor_id: str,
        exception_type: str,
        current_policy_version: str,
    ) -> RecallResult:
        if not self.is_configured and self._client is None:
            return RecallResult(
                items=[],
                degraded=True,
                latency_ms=0,
                error="Hindsight credentials are not configured.",
            )
        started = time.perf_counter()
        try:
            client = self._get_client()
            raw_results: list = []
            if vendor_id:
                vendor_tags = (
                    [f"vendor:{vendor_id}", f"type:{exception_type}"]
                    if exception_type
                    else [f"vendor:{vendor_id}"]
                )
                vendor_resp = client.recall(
                    bank_id=bank_id,
                    query=query,
                    tags=vendor_tags,
                    tags_match="all",
                    budget="mid",
                )
                raw_results.extend(list(getattr(vendor_resp, "results", []) or []))
            if exception_type:
                type_resp = client.recall(
                    bank_id=bank_id,
                    query=query,
                    tags=[f"type:{exception_type}"],
                    tags_match="all",
                    budget="low",
                )
                raw_results.extend(list(getattr(type_resp, "results", []) or []))
            if not vendor_id and not exception_type:
                general_resp = client.recall(bank_id=bank_id, query=query, budget="mid")
                raw_results.extend(list(getattr(general_resp, "results", []) or []))

            items: list[RetrievedEvidenceItem] = []
            seen_ids: set[str] = set()
            for r in raw_results:
                mem_id = str(getattr(r, "id", "") or getattr(r, "memory_id", ""))
                if not mem_id or mem_id in seen_ids:
                    continue
                seen_ids.add(mem_id)
                meta = getattr(r, "metadata", None) or {}
                src_case = str(meta.get("case_id", getattr(r, "document_id", "unknown")))
                pol_ver = str(meta.get("policy_version", current_policy_version))
                items.append(
                    RetrievedEvidenceItem(
                        memory_id=mem_id,
                        source_case_id=src_case,
                        vendor_id=str(meta.get("vendor_id", vendor_id)),
                        exception_type=str(meta.get("exception_type", exception_type)),
                        decision_action=str(meta.get("decision_action", "escalate")),
                        reason=str(getattr(r, "text", "") or meta.get("reason", "")),
                        date=str(meta.get("date", getattr(r, "occurred_at", ""))),
                        policy_version=pol_ver,
                        verified_outcome=meta.get("verified_outcome"),
                        applicable=str(meta.get("vendor_id", vendor_id)) == vendor_id
                        and pol_ver == current_policy_version,
                        conflict=False,
                        superseded=pol_ver != current_policy_version,
                    )
                )
            elapsed = int((time.perf_counter() - started) * 1000)
            return RecallResult(items=items, degraded=False, latency_ms=elapsed)
        except Exception as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            err = redact_secrets(str(exc))
            logger.warning("recall_for_exception failed: %s", err)
            return RecallResult(items=[], degraded=True, latency_ms=elapsed, error=err)

    def reflect_why(
        self, *, bank_id: str, query: str, tags: list[str] | None = None
    ) -> dict[str, str | bool | None]:
        """P2 secondary explanation via Hindsight Reflect. Never alters financial decisions."""
        if not self.is_configured and self._client is None:
            return {"degraded": True, "answer": None, "error": "Hindsight not configured."}
        try:
            client = self._get_client()
            resp = client.reflect(
                bank_id=bank_id,
                query=query,
                budget="low",
                tags=tags,
                tags_match="all" if tags else "any",
            )
            return {
                "degraded": False,
                "answer": str(getattr(resp, "text", getattr(resp, "answer", ""))),
                "error": None,
            }
        except Exception as exc:
            return {"degraded": True, "answer": None, "error": redact_secrets(str(exc))}
