"""Відтворюваний локальний експеримент із хешування."""

import csv
import os
import platform
import ssl
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median, quantiles
from time import perf_counter_ns

from app.schemas.hash_report import validate_report
from app.security.hashing.adapters import hamming_bits, hash_bytes, prepare_operation
from app.security.hashing.profiles import (
    AVALANCHE_BYTES,
    AVALANCHE_TRIALS,
    CHUNK_BYTES,
    PAYLOAD_SIZES,
    PROFILES,
    SERIES,
    WARMUP,
    make_hasher,
    probe_profiles,
    repeat_count,
    synthetic_payload,
)

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "results" / "practice-04"

# Контрольні дайджести для b"abc" і порожнього повідомлення.
VECTORS = {
    "sha256": (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    ),
    "sha512": (
        "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a219"
        "2992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f",
        "cf83e1357eefb8bdf1542850d66d8007d620e4050b5715dc83f4a921d36ce9ce"
        "47d0d13c5d85f2b0ff8318d2877eec2f63b931bd47417a81a538327af927da3e",
    ),
    "sha3-256": (
        "3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532",
        "a7ffc6f8bf1ed76651c14756a061d662f580ff4de43b49fa82d80a4b80f8434a",
    ),
    "blake2b-256": (
        "bddd813c634239723171ef3fee98579b94964e3bb1cb3e427262c8c068d52319",
        "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8",
    ),
    "blake2s-256": (
        "508c5e8c327c14e2e1a72ba34eeb452f37458b209ed63a294d999b4c86675982",
        "69217a3079908094e11121d042354a7c1f55b6482ca1a51e1b250dfd1ed0eef9",
    ),
    "md5": (
        "900150983cd24fb0d6963f7d28e17f72",
        "d41d8cd98f00b204e9800998ecf8427e",
    ),
    "sha1": (
        "a9993e364706816aba3e25717850c26c9cd0d89d",
        "da39a3ee5e6b4b0d3255bfef95601890afd80709",
    ),
}


def git_output(*args: str) -> str:
    return subprocess.check_output(
        ("git", *args), cwd=ROOT, text=True
    ).strip()


def measure_batch(operation, repeats: int) -> tuple[int, float]:
    start = perf_counter_ns()
    for _ in range(repeats):
        operation()
    elapsed_ns = perf_counter_ns() - start
    return elapsed_ns, elapsed_ns / repeats


def summarize(samples: list[float]) -> tuple[float, float]:
    q1, _, q3 = quantiles(samples, n=4, method="inclusive")
    return median(samples), q3 - q1


def correctness_checks(algorithm: str) -> list[dict]:
    expected_abc, expected_empty = VECTORS[algorithm]
    unicode_data = "Синтетична відомість".encode("utf-8")
    reference = make_hasher(algorithm)
    reference.update(unicode_data)

    payload = synthetic_payload(CHUNK_BYTES + 1)
    whole = hash_bytes(algorithm, payload)
    checks = {
        "known-abc": hash_bytes(algorithm, b"abc").hex() == expected_abc,
        "known-empty": hash_bytes(algorithm, b"").hex() == expected_empty,
        "unicode-utf8": hash_bytes(algorithm, unicode_data) == reference.digest(),
        "determinism": whole == hash_bytes(algorithm, payload),
        "digest-length": len(whole) == PROFILES[algorithm].digest_bytes,
        "stream-equivalence": whole == hash_bytes(algorithm, payload, "chunked"),
    }
    return [
        dict(algorithm=algorithm, name=name, passed=passed)
        for name, passed in checks.items()
    ]


def write_csv(filename: str, rows: list[dict]) -> None:
    with (OUTPUT / filename).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run_experiment() -> None:
    if git_output("status", "--porcelain"):
        raise SystemExit("Working tree must be clean before the experiment.")

    source_commit = git_output("rev-parse", "HEAD")
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    statuses = probe_profiles()
    available = [row["algorithm"] for row in statuses if row["available"]]
    payloads = {size: synthetic_payload(size) for size in PAYLOAD_SIZES}
    avalanche_input = synthetic_payload(AVALANCHE_BYTES)
    raw_rows, avalanche_rows, results, avalanche, checks = [], [], [], [], []

    for algorithm in available:
        print(f"Measuring {algorithm}...", flush=True)
        digest_bytes = PROFILES[algorithm].digest_bytes
        for size, payload in payloads.items():
            repeats = repeat_count(size)
            for mode in ("whole", "chunked"):
                operation = prepare_operation(algorithm, payload, mode)
                for _ in range(WARMUP):
                    operation()

                samples = []
                for series in range(1, SERIES + 1):
                    elapsed_ns, ns_per_op = measure_batch(operation, repeats)
                    samples.append(ns_per_op)
                    raw_rows.append(dict(
                        algorithm=algorithm, mode=mode, payload_bytes=size,
                        series=series, repeats=repeats, elapsed_ns=elapsed_ns,
                        ns_per_op=ns_per_op,
                    ))

                median_ns, iqr_ns = summarize(samples)
                results.append(dict(
                    algorithm=algorithm, mode=mode, payload_bytes=size,
                    digest_bytes=digest_bytes, repeats=repeats,
                    median_ns=median_ns, iqr_ns=iqr_ns,
                    throughput_mib_s=size / 1048576 * 1e9 / median_ns,
                ))

        checks.extend(correctness_checks(algorithm))
        original_digest = hash_bytes(algorithm, avalanche_input)
        digest_bits = 8 * digest_bytes
        distances = []
        for bit_index in range(AVALANCHE_TRIALS):
            modified = bytearray(avalanche_input)
            modified[bit_index // 8] ^= 1 << (bit_index % 8)
            modified_digest = hash_bytes(algorithm, bytes(modified))
            flipped = hamming_bits(original_digest, modified_digest)
            distances.append(flipped)
            avalanche_rows.append(dict(
                algorithm=algorithm, trial=bit_index, bit_index=bit_index,
                digest_bits=digest_bits, flipped_bits=flipped,
                fraction=flipped / digest_bits,
            ))

        average = mean(distances)
        avalanche.append(dict(
            algorithm=algorithm, input_bytes=AVALANCHE_BYTES,
            trials=AVALANCHE_TRIALS, digest_bits=digest_bits,
            min_flipped_bits=min(distances), max_flipped_bits=max(distances),
            mean_flipped_bits=average, mean_fraction=average / digest_bits,
        ))

    report = validate_report(dict(
        schema_version=1,
        created_at=created_at,
        source_commit=source_commit,
        parameters=dict(
            sizes=list(PAYLOAD_SIZES), chunk_bytes=CHUNK_BYTES,
            warmup=WARMUP, series=SERIES, repeats_small=repeat_count(64),
            repeats_large=repeat_count(1048576),
            avalanche_trials=AVALANCHE_TRIALS, avalanche_bytes=AVALANCHE_BYTES,
        ),
        environment=dict(
            python=platform.python_version(), openssl_ssl=ssl.OPENSSL_VERSION,
            os=platform.platform(),
            cpu=platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER")
            or platform.machine() or "unknown",
            architecture=platform.machine() or "unknown",
        ),
        algorithms=statuses, results=results, avalanche=avalanche, checks=checks,
    ))

    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_csv("raw.csv", raw_rows)
    write_csv("avalanche.csv", avalanche_rows)
    (OUTPUT / "report.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )

    print(f"Source commit: {source_commit}")
    print(f"Available profiles: {len(available)}/{len(PROFILES)}")
    print(f"raw.csv: {len(raw_rows)} data rows")
    print(f"avalanche.csv: {len(avalanche_rows)} data rows")
    print(f"report.json: {len(results)} results, {len(checks)} checks")
    passed = sum(check["passed"] for check in checks)
    print(f"Checks passed: {passed}/{len(checks)}")
    if passed != len(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    run_experiment()