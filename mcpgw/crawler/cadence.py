"""Cadence workflow mock'u: AutoCrawler'ın çalıştırma ve olay geçmişi.

Uber'de AutoCrawler, sabit aralıklı bir cron'un tetiklediği bir Cadence workflow'udur. Burada aynı
kavramlar küçük bir in-process motorla taklit edilir:

  - WorkflowRun: workflow_id (sabit, cron), run_id (her çalıştırma), tetikleyici (cron | signal)
  - activity(): her adım ActivityTaskScheduled / Started / Completed | Failed olaylarıyla kaydedilir;
    retry politikası (maksimum deneme + üstel bekleme) uygulanır
  - Geçmiş (history) registry'ye yazılır ve Auto Discovery ekranında olay olay görünür

Gerçek Cadence'tan farkı: kalıcı durum, worker havuzu ve deterministik yeniden oynatma yok.
"""

import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable

WORKFLOW_TYPE = "AutoCrawlerWorkflow"
WORKFLOW_ID = "mcp-autocrawler-cron"
TASK_LIST = "mcp-discovery"


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


class WorkflowRun:
    def __init__(self, trigger: str = "cron", cron: str = "@every 30s") -> None:
        self.workflow_id = WORKFLOW_ID
        self.run_id = uuid.uuid4().hex[:12]
        self.trigger = trigger
        self.started_at = _ts()
        self.finished_at: str | None = None
        self.status = "running"
        self.history: list[dict[str, Any]] = []
        self._event("WorkflowExecutionStarted", workflow_type=WORKFLOW_TYPE, task_list=TASK_LIST,
                    cron_schedule=cron, trigger=trigger)

    def _event(self, event_type: str, **attrs: Any) -> dict:
        ev = {"id": len(self.history) + 1, "ts": _ts(), "type": event_type, **attrs}
        self.history.append(ev)
        return ev

    def signal(self, name: str) -> None:
        self._event("WorkflowExecutionSignaled", signal=name)

    def activity(self, name: str, fn: Callable[[], Any], *, max_attempts: int = 3,
                 backoff: float = 0.5, **input_attrs: Any) -> Any:
        """Bir activity'yi retry politikasıyla çalıştırır; başarısız olursa son hatayı fırlatır."""
        sched = self._event("ActivityTaskScheduled", activity=name, input=input_attrs, max_attempts=max_attempts)
        for attempt in range(1, max_attempts + 1):
            started = self._event("ActivityTaskStarted", activity=name, scheduled_id=sched["id"], attempt=attempt)
            t0 = time.perf_counter()
            try:
                result = fn()
            except Exception as e:  # noqa: BLE001
                self._event("ActivityTaskFailed", activity=name, started_id=started["id"], attempt=attempt,
                            reason=f"{type(e).__name__}: {str(e)[:200]}")
                if attempt == max_attempts:
                    raise
                time.sleep(backoff * 2 ** (attempt - 1))
                continue
            self._event("ActivityTaskCompleted", activity=name, started_id=started["id"],
                        duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                        result=_summarize(result))
            return result
        return None  # pragma: no cover

    @contextmanager
    def child(self, name: str, **attrs: Any):
        """Bir servis için alt adımlar grubu (ChildWorkflow benzeri işaretleme)."""
        self._event("MarkerRecorded", marker=f"service:{name}", **attrs)
        yield self

    def complete(self, results: dict) -> None:
        self.status = "completed"
        self.finished_at = _ts()
        self._event("WorkflowExecutionCompleted", result=_summarize(results))

    def fail(self, reason: str) -> None:
        self.status = "failed"
        self.finished_at = _ts()
        self._event("WorkflowExecutionFailed", reason=reason[:300])

    def record(self, results: dict) -> dict:
        return {"workflow_id": self.workflow_id, "run_id": self.run_id, "trigger": self.trigger,
                "status": self.status, "started_at": self.started_at, "finished_at": self.finished_at,
                "history": self.history, "results": results}


def _summarize(v: Any) -> Any:
    """Olay geçmişinde büyük değerleri taşımayalım."""
    if isinstance(v, dict):
        return {k: _summarize(x) for k, x in list(v.items())[:12]}
    if isinstance(v, (list, tuple)):
        return f"{len(v)} item(s)"
    if isinstance(v, str) and len(v) > 120:
        return v[:117] + "..."
    return v
