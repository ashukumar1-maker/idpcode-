"""Run detection in a worker process that can be killed. Native calls cannot be interrupted, so the deadline is
enforced from outside: pages finished before the deadline are returned, the rest become not_processed.

A spare worker is kept warm (already imported) so a request does not pay the ~2 s process start-up.
"""
from __future__ import annotations

import multiprocessing as mp
import threading
import time
from dataclasses import asdict

from .config import BDError, Config
from .pii import PiiRequest
from .pipeline import assemble, detect, iter_pages

_ctx = mp.get_context("spawn")
_warm_lock = threading.Lock()
_warm: tuple | None = None          # (process, connection) of an idle, pre-imported worker


def _run_job(conn, data: bytes, cfg_dict: dict, pii_dict: dict | None = None) -> None:
    cfg = Config(**{**cfg_dict, "other_font_patterns": tuple(cfg_dict["other_font_patterns"])})
    pii = PiiRequest.from_dict(pii_dict)
    try:
        for kind, payload in iter_pages(data, cfg, pii):
            conn.send((kind, payload))
        conn.send(("done", None))
    except BDError as e:
        conn.send(("bderror", (e.code, e.message, e.status)))
    except BaseException:   # no text: exception messages can contain document content
        conn.send(("fatal", None))
    finally:
        conn.close()


def _worker(conn) -> None:
    """Imports are already done (module import); wait for one job."""
    try:
        data, cfg_dict, pii_dict = conn.recv()
    except (EOFError, OSError):
        return
    _run_job(conn, data, cfg_dict, pii_dict)


def _spawn() -> tuple:
    parent, child = _ctx.Pipe(duplex=True)
    proc = _ctx.Process(target=_worker, args=(child,), daemon=True)
    proc.start()
    child.close()
    return proc, parent


def prewarm() -> None:
    """Start a spare worker if none is waiting (cheap, non-blocking)."""
    global _warm
    with _warm_lock:
        if _warm is not None and _warm[0].is_alive():
            return
        _warm = _spawn()


def _take() -> tuple:
    global _warm
    with _warm_lock:
        w, _warm = _warm, None
    if w is not None and w[0].is_alive():
        return w
    return _spawn()


def detect_isolated(data: bytes, cfg: Config | None = None, pii: PiiRequest | None = None) -> dict:
    cfg = cfg or Config.from_env()
    if not cfg.isolate:
        return detect(data, cfg, pii)
    proc, conn = _take()
    t0 = time.monotonic()
    count, pages = 0, []
    try:
        conn.send((data, asdict(cfg), pii.to_dict() if pii else None))
        while True:
            remaining = cfg.deadline_s - (time.monotonic() - t0)
            if remaining <= 0:
                break
            if conn.poll(min(remaining, 0.25)):
                try:
                    kind, payload = conn.recv()
                except EOFError:
                    break           # worker died (crash): keep what we have
                if kind == "meta":
                    count = payload["page_count"]
                elif kind == "page":
                    pages.append(payload)
                elif kind == "done":
                    break
                elif kind == "bderror":
                    raise BDError(*payload)
                elif kind == "fatal":
                    raise BDError("internal_error", "The document could not be processed.", 500)
            elif not proc.is_alive() and not conn.poll(0):
                break
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        conn.close()
        prewarm()               # have the next worker ready
    if count == 0:
        if time.monotonic() - t0 >= cfg.deadline_s:
            raise BDError("deadline_exceeded", "The request exceeded its time limit.", 504)
        raise BDError("internal_error", "The document could not be processed.", 500)
    # pages the worker did not finish (deadline or worker loss) stay not_processed
    return assemble(count, pages, cfg, time.monotonic() - t0, pii)
