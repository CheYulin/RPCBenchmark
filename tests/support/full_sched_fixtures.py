"""Synthetic owner/clock inputs and independent scheduler wire encoding."""
import struct

RECORD = struct.Struct('<QQIIHHI')
WAKE, WAKE_NEW, IN, OUT, ENTRY, RETURN = range(1, 7)


def fixture(events, *, pending=None):
    raw = bytearray(); counts = []
    for owner in range(8):
        population = [e for e in events if e[0] == owner]
        counts.append(len(population))
        for sequence, (_, stamp, kind, value, flags, cpu) in enumerate(population, 1):
            raw += RECORD.pack(stamp, sequence, owner, cpu, kind, flags, value)
    meta = dict(schema='owner8-full-sched-snapshot-v1', record_bytes=32,
        byte_order='little', layout='owner-major-stored-prefixes', owner_capacity=65536,
        owner_tids=list(range(101, 109)), owner_attempted_counts=counts,
        owner_stored_counts=counts.copy(), bad=[0, 0, 0, 0],
        get_next=[max([e[3] for e in events if e[0] == owner and e[2] == ENTRY] or [0]) for owner in range(8)],
        get_pending=pending or [0]*8, enabled_begin_ns=99, enabled_end_ns=100,
        data_deadline_ns=200, disabled_begin_ns=201, disabled_end_ns=204,
        seal_begin_ns=202, seal_end_ns=203, gate_closed_drained=True,
        detach_errors=[], clock_alignment_verified=True,
        owner_cookies=[dict(slot=i, tid=101+i, tgid=50, task_start_boottime_ns=1000+i,
                           leader_start_boottime_ns=900) for i in range(8)])
    return meta, bytes(raw)


def e(t, kind, value=0, flags=0, cpu=1, owner=0):
    return owner, t, kind, value, flags, cpu


def row(arrival=0, *, caller=0, scheduled=105, begin=135, end=155, observer=165, state='returned'):
    attempted = state == 'returned'
    return dict(phase_id=1, arrival_id=arrival, caller=caller, tid=101+caller,
        scheduled_ns=scheduled, dispatch_checked_ns=begin,
        api_begin_ns=begin if attempted else None, api_end_ns=end if attempted else None,
        validation_end_ns=end+1 if attempted else None, observer_end_ns=observer if attempted else None,
        state=state, attempted=attempted, status=0 if attempted else None,
        selected=True, mismatch=False, required_methods=2)


def selected(report, arrival=0, caller=0):
    return next(r for r in report['rows'] if r['key'] == [1, arrival, caller])


def interval(report, name, arrival=0, caller=0):
    return selected(report, arrival, caller).get('intervals', {}).get(name, {})


def issue(report, word):
    return any(word in str(v) for v in report['integrity']['issues'])
