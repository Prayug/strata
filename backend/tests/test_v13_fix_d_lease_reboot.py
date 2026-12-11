"""V13 fix (api-db-security-7): after the computer restarts, Strata's own lease from before the restart is not another machine's.

The kernel identity (kern.bootsessionuuid on a Mac, the boot id on Linux) changes at every boot, so the lease this installation
left before a restart looked foreign: about 5 s of claim wait at the first start, and 10-20 s of "in use by another copy of
Strata" if it had run within ten minutes. The lease now also names the computer (a hashed stable machine identity); a lease
of this computer and another boot is taken at once. The previous boot is played with STRATA_INSTANCE_KERNEL and the computer
with STRATA_INSTANCE_MACHINE. The real lease timings are used, so the difference is the one a user sees.
"""
from __future__ import annotations

import json
import time

import pytest


@pytest.fixture()
def lease(tmp_path, monkeypatch):
    from strata.config import get_settings, override_settings
    from strata.core import instance
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    monkeypatch.setenv("STRATA_INSTANCE_GUARD", "1")
    monkeypatch.setenv("STRATA_INSTANCE_KERNEL", "darwin:BOOT-AFTER-THE-RESTART")
    monkeypatch.delenv("STRATA_IN_CONTAINER", raising=False)
    monkeypatch.setattr(instance, "in_container", lambda: False)
    (tmp_path / "app.db").write_bytes(b"")  # the folder has been used before
    instance.forget()
    yield tmp_path
    instance.forget()
    override_settings(data_dir=old)


def _plant(root, beat_age: float, released: bool, machine: str | None, container: bool = False):
    rec = {"kernel": "darwin:BOOT-BEFORE-THE-RESTART", "seq": 500, "beat": time.time() - beat_age, "released": released,
           "holder": {"where": "the app running directly on this Mac", "pid": 4242, "role": "server", "url": "http://localhost:8765"}}
    if machine is not None:
        rec["machine"], rec["container"] = machine, container
    (root / "instance.json").write_text(json.dumps(rec))


def _seconds_to_open(root, wait: float = 30.0) -> float:
    from strata.core import instance
    t0 = time.monotonic()
    instance.ensure(root, wait=wait)
    return time.monotonic() - t0


@pytest.mark.parametrize("beat_age,released", [(120, True), (120, False), (86400, True)], ids=["quit-then-restart", "restart-while-running", "a-day-old"])
def test_the_lease_of_an_earlier_boot_of_this_computer_is_taken_at_once(lease, monkeypatch, beat_age, released):
    from strata.core import instance
    monkeypatch.setenv("STRATA_INSTANCE_MACHINE", "darwin:this-mac")
    _plant(lease, beat_age, released, machine="darwin:this-mac")
    assert _seconds_to_open(lease) < 1.0
    rec = json.loads((lease / "instance.json").read_text())
    assert rec["kernel"] == "darwin:BOOT-AFTER-THE-RESTART" and rec["machine"] == "darwin:this-mac" and rec["container"] is False
    assert instance.status(lease) == {"standby": False}


def test_a_lease_of_another_computer_or_without_the_field_is_still_waited_out(lease, monkeypatch):
    monkeypatch.setenv("STRATA_INSTANCE_MACHINE", "darwin:this-mac")
    _plant(lease, 86400, True, machine="darwin:another-mac")
    assert _seconds_to_open(lease) >= 4.0, "another computer's lease is a claim that must go unanswered first"
    from strata.core import instance
    instance.forget()
    _plant(lease, 86400, True, machine=None)  # written before V13: today's behaviour
    assert _seconds_to_open(lease) >= 4.0


def test_a_container_s_lease_is_never_taken_as_this_computer_s(lease, monkeypatch):
    from strata.core import instance
    monkeypatch.setenv("STRATA_INSTANCE_MACHINE", "darwin:this-mac")
    _plant(lease, 120, False, machine="darwin:this-mac", container=True)
    with pytest.raises(instance.Busy):
        instance.ensure(lease, wait=0.0)


def test_no_machine_identity_when_a_test_names_its_kernel_or_inside_a_container(monkeypatch):
    from strata.core import instance
    monkeypatch.delenv("STRATA_INSTANCE_MACHINE", raising=False)
    monkeypatch.setenv("STRATA_INSTANCE_KERNEL", "k1")
    assert instance.machine_id() == ""
    monkeypatch.delenv("STRATA_INSTANCE_KERNEL")
    monkeypatch.setattr(instance, "in_container", lambda: True)
    assert instance.machine_id() == ""
