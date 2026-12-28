"""Logs time and tokens for each model call, each request and each report."""
import logging, time
from contextlib import contextmanager
from contextvars import ContextVar

log = logging.getLogger("usage")
_request = ContextVar("llm_request", default=None)
_reports = {}  # (employee_id, date) -> running totals, kept in memory only

def _new():
    return dict(calls=0, failed=0, tokens_in=0, tokens_out=0, llm_seconds=0.0, started=time.perf_counter())

def _line(t):
    return (f"llm_calls={t['calls']} failed={t['failed']} tokens_in={t['tokens_in']} tokens_out={t['tokens_out']} "
            f"tokens_total={t['tokens_in'] + t['tokens_out']} llm_time={t['llm_seconds']:.1f}s "
            f"total_time={time.perf_counter() - t['started']:.1f}s")

def record(name, attempt, seconds, reply):
    """One call to the model. reply is Ollama's JSON, or {} when the call failed."""
    tokens_in, tokens_out = reply.get("prompt_eval_count", 0), reply.get("eval_count", 0)
    log.info("CALL    %s attempt=%d %s tokens_in=%d tokens_out=%d time=%.1fs model_load=%.1fs",
             name, attempt, "ok" if reply else "FAILED", tokens_in, tokens_out, seconds,
             reply.get("load_duration", 0) / 1e9)
    t = _request.get()
    if t is None: return
    t["calls"] += 1
    t["failed"] += not reply
    t["tokens_in"] += tokens_in
    t["tokens_out"] += tokens_out
    t["llm_seconds"] += seconds

@contextmanager
def track(group, key):
    """Wraps one request. "figures" starts a report and "closing" is its last request."""
    if group == "figures": _reports[key] = _new()
    total = _new()
    token = _request.set(total)
    try:
        yield
    finally:
        _request.reset(token)
        log.info("REQUEST %s employee=%s date=%s %s", group, *key, _line(total))
        report = _reports.get(key)
        if report:
            for k in ("calls", "failed", "tokens_in", "tokens_out", "llm_seconds"): report[k] += total[k]
            if group == "closing": log.info("REPORT  employee=%s date=%s %s", *key, _line(_reports.pop(key)))
