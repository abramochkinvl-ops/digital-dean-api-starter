"""Структура базового звіту; допишіть семантичний валідатор."""

from typing import Annotated, Literal
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _exact_integer(value: object) -> int:
    # Numeric Literal comparisons alone can accept True or 5.0 as integers.
    if type(value) is not int:
        raise ValueError("an exact integer is required")
    return value


One = Annotated[Literal[1], BeforeValidator(_exact_integer)]
Five = Annotated[Literal[5], BeforeValidator(_exact_integer)]
Ten = Annotated[Literal[10], BeforeValidator(_exact_integer)]
Twenty = Annotated[Literal[20], BeforeValidator(_exact_integer)]
SixtyFour = Annotated[Literal[64], BeforeValidator(_exact_integer)]

ProfileId = Literal[
    "rsa2048-oaep",
    "rsa3072-oaep",
    "rsa3072-oaep-aes256gcm",
    "hpke-x25519-aes256gcm",
    "hpke-p256-aes256gcm",
]
KeyId = Literal["rsa-2048", "rsa-3072", "x25519", "p256"]
PositiveFloat = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegativeFloat = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Experiment(StrictModel):
    series: Five
    operations_per_series: Twenty
    warmup: Ten
    keygen_runs: Five
    direct_payload_bytes: SixtyFour
    hybrid_sizes_bytes: list[int]
    source_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    created_at_utc: str = Field(min_length=20, max_length=40)


class Environment(StrictModel):
    python: str = Field(min_length=1, max_length=100)
    cryptography: Literal["48.0.1"]
    openssl: str = Field(min_length=1, max_length=150)
    os: str = Field(min_length=1, max_length=150)
    cpu: str = Field(min_length=1, max_length=200)


class KeyGeneration(StrictModel):
    key_profile: KeyId
    runs: Five
    median_ns: PositiveFloat
    iqr_ns: NonNegativeFloat
    public_key_der_bytes: int = Field(gt=0, le=4096)


class Result(StrictModel):
    profile: ProfileId
    group: Literal["direct", "hybrid"]
    operation: Literal["encrypt", "decrypt"]
    payload_bytes: int = Field(gt=0, le=1048576)
    series: Five
    operations_per_series: Twenty
    median_ns: PositiveFloat
    iqr_ns: NonNegativeFloat
    ciphertext_bytes: int = Field(gt=0, le=1048988)
    throughput_mib_s: PositiveFloat | None


class Check(StrictModel):
    profile: ProfileId
    name: Literal["roundtrip", "wrong_key", "tamper", "wrong_context", "oaep_boundary"]
    passed: bool


class BenchmarkReport(StrictModel):
    schema_version: One
    experiment: Experiment
    environment: Environment
    key_generation: list[KeyGeneration] = Field(min_length=4, max_length=4)
    results: list[Result] = Field(min_length=22, max_length=22)
    checks: list[Check] = Field(min_length=22, max_length=22)


class BenchmarkResponse(BenchmarkReport):
    # First validate the complete saved report, then filter only results.
    # Keep key_generation and checks complete. An empty filtered list is valid.
    results: list[Result] = Field(max_length=22)


def validate_complete_report(data: object) -> BenchmarkReport:
    report = BenchmarkReport.model_validate(data)
    from app.security.asymmetric.profiles import (
        PROFILES,
        KEY_PROFILES,
        HYBRID_SIZES,
        expected_ciphertext_bytes,
    )
    from datetime import datetime, timedelta
    from math import isclose

    def require(ok):
        if not ok:
            raise ValueError("inconsistent benchmark")

    e = report.experiment
    require(datetime.fromisoformat(e.created_at_utc).utcoffset() == timedelta(0))
    require(tuple(e.hybrid_sizes_bytes) == HYBRID_SIZES)
    require({k.key_profile for k in report.key_generation} == set(KEY_PROFILES))
    require(
        {(r.profile, r.operation, r.payload_bytes) for r in report.results}
        == {
            (p, o, n)
            for p, s in PROFILES.items()
            for o in ("encrypt", "decrypt")
            for n in s.sizes
        }
    )
    require(
        {(c.profile, c.name) for c in report.checks}
        == {
            (p, c)
            for p, s in PROFILES.items()
            for c in (
                "roundtrip",
                "tamper",
                "wrong_key",
                "wrong_context",
                "oaep_boundary",
            )
            if c != "oaep_boundary" or s.group == "direct"
        }
    )
    for r in report.results:
        require(r.group == PROFILES[r.profile].group)
        require(
            r.ciphertext_bytes == expected_ciphertext_bytes(r.profile, r.payload_bytes)
        )
        if r.group == "direct":
            require(r.throughput_mib_s is None)
        else:
            require(
                isclose(
                    r.throughput_mib_s or 0,
                    r.payload_bytes * 1e9 / 1048576 / r.median_ns,
                    rel_tol=1e-5,
                )
            )
    return report
