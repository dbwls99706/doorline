"""Closed schema. All commissioning choices must be supplied externally."""
from dataclasses import dataclass, fields
import json
from pathlib import Path

def read_json(text):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError(f"duplicate key: {key}")
            out[key] = value
        return out
    def invalid_constant(name):
        raise ValueError(f"non-JSON value: {name}")
    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid_constant)

def uint(value, *, positive=False):
    # Protocol representation limit, not a control-policy threshold.
    return type(value) is int and (1 if positive else 0) <= value <= 2**63 - 1

@dataclass(frozen=True)
class Profile:
    max_sensor_age_ms: int
    lease_ms: int
    recovery_samples: int
    max_start_age_ms: int

    def __post_init__(self):
        for f in fields(self):
            if not uint(getattr(self, f.name), positive=True):
                raise ValueError(f"{f.name} must be a positive 63-bit integer")
        if self.lease_ms > self.max_sensor_age_ms:
            raise ValueError("lease_ms cannot exceed max_sensor_age_ms")

    @classmethod
    def load(cls, path):
        obj = read_json(Path(path).read_text(encoding="utf-8"))
        if type(obj) is not dict or set(obj) != {f.name for f in fields(cls)}:
            raise ValueError("profile requires exactly: " + ", ".join(f.name for f in fields(cls)))
        return cls(**obj)
