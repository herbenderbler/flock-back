"""
Tests for the TOCTOU race condition in DataBase.push_device / push_packet.

Proof test:  demonstrates that the old exists()+open("w")+open("a") pattern
             loses data when two threads race on file creation.

Regression:  confirms the fixed open("a")-only path is safe under the same
             concurrent load.
"""

import json
import threading
import tempfile
import os
from pathlib import Path
from unittest.mock import patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _old_push(path: Path, save_data: dict):
    """Reproduces the pre-fix logic verbatim."""
    if not path.exists():
        with open(str(path), "w") as f:
            f.write("")
    with open(str(path), "a") as f:
        f.write(json.dumps(save_data) + "\n")


def _new_push(path: Path, save_data: dict):
    """The fixed logic — single open("a") call."""
    with open(str(path), "a") as f:
        f.write(json.dumps(save_data) + "\n")


def _run_concurrent_new(path: Path, n: int):
    """Spawn n threads all calling _new_push simultaneously."""
    barrier = threading.Barrier(n)
    errors  = []

    def worker(i):
        try:
            barrier.wait()
            _new_push(path, {"id": i})
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads: t.start()
    for t in threads: t.join()
    return errors



def _read_records(path: Path):
    records = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            records.append(json.loads(line))
    return records


# ---------------------------------------------------------------------------
# Proof test — old code loses records under concurrent creation
# ---------------------------------------------------------------------------

def test_proof_old_code_loses_records_under_race():
    """
    The old exists()+open("w")+open("a") pattern allows two threads to both
    see the file as absent, then both truncate it with open("w"), so the
    first writer's record is silently dropped.

    We force the race deterministically: thread A checks exists(), then
    pauses; thread B runs to completion (creating + writing the file);
    then thread A resumes and truncates the file with open("w"), wiping
    B's record before appending its own.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "flocks.json"

        a_checked_exists = threading.Event()
        b_finished       = threading.Event()

        def push_a(save_data):
            if not path.exists():
                a_checked_exists.set()
                b_finished.wait()
                with open(str(path), "w") as f:
                    f.write("")
            with open(str(path), "a") as f:
                f.write(json.dumps(save_data) + "\n")

        def push_b(save_data):
            a_checked_exists.wait()
            _old_push(path, save_data)
            b_finished.set()

        ta = threading.Thread(target=lambda: push_a({"id": "A"}))
        tb = threading.Thread(target=lambda: push_b({"id": "B"}))
        ta.start(); tb.start()
        ta.join();  tb.join()

        records = _read_records(path)
        assert len(records) == 1, (
            f"Expected B's record to be lost (1 survivor) but got {len(records)}: {records}"
        )
        assert records[0]["id"] == "A", (
            f"Expected only A's record to survive but got: {records}"
        )


# ---------------------------------------------------------------------------
# Regression test — fixed code preserves every record
# ---------------------------------------------------------------------------

def test_regression_fixed_code_preserves_all_records():
    """
    open("a") is atomic for creation: the OS guarantees only one opener
    creates the file, so no records can be silently dropped.
    All N concurrent writes must produce exactly N valid JSON records.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "flocks.json"
        n = 50

        errors = _run_concurrent_new(path, n)
        assert not errors, f"Unexpected errors: {errors}"

        records = _read_records(path)
        assert len(records) == n, (
            f"Expected {n} records but got {len(records)} — data was lost."
        )
        ids = {r["id"] for r in records}
        assert ids == set(range(n)), "One or more thread IDs are missing from output."


# ---------------------------------------------------------------------------
# Regression test — DataBase.push_device uses open("a") without exists() guard
# ---------------------------------------------------------------------------

def test_regression_push_device_has_no_exists_check():
    """
    Structural guard: DataBase.push_device must not contain a path.exists()
    call, which is the root cause of the TOCTOU window.
    """
    import inspect
    from database import DataBase

    src = inspect.getsource(DataBase.push_device)
    assert "path.exists()" not in src, (
        "push_device still contains a path.exists() check — TOCTOU risk is back."
    )

    src_pkt = inspect.getsource(DataBase.push_packet)
    assert "path.exists()" not in src_pkt, (
        "push_packet still contains a path.exists() check — TOCTOU risk is back."
    )
