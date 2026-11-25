"""Frozen seed 17, modulus 64 selectors used by the POD and scheduler streams."""

MASK = (1 << 64) - 1


def _mix(value):
    value = ((value ^ (value >> 30)) * 0xbf58476d1ce4e5b9) & MASK
    value = ((value ^ (value >> 27)) * 0x94d049bb133111eb) & MASK
    return value ^ (value >> 31)


def mix(value):
    """Mix an unsigned 64-bit scheduler value."""
    return _mix(value & MASK)


def selected_seed17_mod64(phase, arrival):
    arrival_key = (arrival + 0x9e3779b97f4a7c15) & MASK
    return _mix(17 ^ _mix(phase) ^ _mix(arrival_key)) % 64 == 0


def selected_scheduler_phase(phase, arrival):
    if phase not in (1, 2):
        raise ValueError('only warm1 and measure2 phases')
    return selected_seed17_mod64(phase, arrival)
