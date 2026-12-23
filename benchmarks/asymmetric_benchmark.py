"""Окремий експеримент, не виклик з HTTP. Дані створює студент."""

import statistics
from time import perf_counter_ns

SERIES = 5
OPERATIONS = 20
WARMUP = 10
KEYGEN_RUNS = 5
CSV_COLUMNS = (
    "group",
    "profile",
    "operation",
    "payload_bytes",
    "series_index",
    "operations",
    "elapsed_ns",
    "ns_per_operation",
    "ciphertext_bytes",
)


def measure_batch(operation, count: int = OPERATIONS) -> tuple[int, float]:
    if count < 1:
        raise ValueError("count must be positive")
    started = perf_counter_ns()
    for _ in range(count):
        operation()
    elapsed = perf_counter_ns() - started
    return elapsed, elapsed / count


def summarize(samples: list[float]) -> tuple[float, float]:
    if len(samples) != SERIES:
        raise ValueError("five series required")
    q1, _, q3 = statistics.quantiles(samples, n=4, method="inclusive")
    return float(statistics.median(samples)), float(q3 - q1)


from app.security.asymmetric.adapters import (
    generate_keypair,
    encrypt,
    decrypt,
    DecryptionError,
)
from app.security.asymmetric.profiles import KEY_PROFILES, PROFILES, oaep_max_bytes
from app.schemas.asymmetric_report import validate_complete_report
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.hazmat.backends.openssl.backend import backend
from pathlib import Path
import csv, platform, subprocess, os, datetime


def run_experiment():
    rows, keys, checks, results = [], [], [], []
    pairs = {}
    for k in KEY_PROFILES:
        samples = []
        for i in range(5):
            start = perf_counter_ns()
            pair = generate_keypair(k)
            elapsed = perf_counter_ns() - start
            samples.append(elapsed)
            rows.append(
                ("key_generation", k, "keygen", 0, i + 1, 1, elapsed, elapsed, 0)
            )
        pairs[k] = pair
        m, q = summarize(samples)
        keys.append(
            dict(
                key_profile=k,
                runs=5,
                median_ns=m,
                iqr_ns=q,
                public_key_der_bytes=len(
                    pair[1].public_bytes(
                        Encoding.DER, PublicFormat.SubjectPublicKeyInfo
                    )
                ),
            )
        )
    jobs = []
    for p, s in PROFILES.items():
        a, b = pairs[s.key_profile]
        msg = os.urandom(64)
        ct = encrypt(p, b, msg)

        def check(name, passed):
            checks.append(dict(profile=p, name=name, passed=passed))

        check("roundtrip", decrypt(p, a, ct) == msg)
        for name, key, c, kw in [
            ("wrong_key", generate_keypair(s.key_profile)[0], ct, {}),
            ("tamper", a, ct[:-1] + bytes([ct[-1] ^ 1]), {}),
            ("wrong_context", a, ct, dict(context=b"other")),
        ]:
            try:
                decrypt(p, key, c, **kw)
            except DecryptionError:
                check(name, True)
            else:
                check(name, False)
        if s.group == "direct":
            data = os.urandom(oaep_max_bytes(b.key_size))
            ok = decrypt(p, a, encrypt(p, b, data)) == data
            try:
                encrypt(p, b, data + b"x")
            except ValueError:
                check("oaep_boundary", ok)
            else:
                check("oaep_boundary", False)
        for n in s.sizes:
            data = os.urandom(n)
            envelope = encrypt(p, b, data)
            if decrypt(p, a, envelope) != data:
                raise ValueError("roundtrip")
            for op, fn in [
                ("encrypt", lambda p=p, b=b, d=data: encrypt(p, b, d)),
                ("decrypt", lambda p=p, a=a, c=envelope: decrypt(p, a, c)),
            ]:
                measure_batch(fn, 10)
                jobs.append((p, s.group, op, n, len(envelope), fn, []))
    for i in range(5):
        for p, g, o, n, l, fn, samples in jobs:
            elapsed, v = measure_batch(fn)
            samples.append(v)
            rows.append((g, p, o, n, i + 1, 20, elapsed, v, l))
        jobs = jobs[5:] + jobs[:5]
    for p, g, o, n, l, fn, samples in jobs:
        m, q = summarize(samples)
        results.append(
            dict(
                profile=p,
                group=g,
                operation=o,
                payload_bytes=n,
                series=5,
                operations_per_series=20,
                median_ns=m,
                iqr_ns=q,
                ciphertext_bytes=l,
                throughput_mib_s=None if g == "direct" else n * 1e9 / 1048576 / m,
            )
        )
    report = validate_complete_report(
        dict(
            schema_version=1,
            results=results,
            checks=checks,
            key_generation=keys,
            experiment=dict(
                series=5,
                operations_per_series=20,
                warmup=10,
                keygen_runs=5,
                direct_payload_bytes=64,
                hybrid_sizes_bytes=[1024, 65536, 1048576],
                source_commit=subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], text=True
                ).strip(),
                created_at_utc=datetime.datetime.now(datetime.UTC).isoformat(),
            ),
            environment=dict(
                python=platform.python_version(),
                cryptography=__import__("cryptography").__version__,
                openssl=backend.openssl_version_text(),
                os=platform.platform(),
                cpu=os.environ.get("PROCESSOR_IDENTIFIER", platform.machine()),
            ),
        )
    )
    out = Path(__file__).resolve().parents[1] / "results/practice-03"
    out.mkdir(parents=True, exist_ok=True)
    with (out / "raw.csv").open("w", newline="") as f:
        csv.writer(f).writerows([CSV_COLUMNS, *rows])
    (out / "report.json").write_text(report.model_dump_json(indent=2), encoding="utf8")


if __name__ == "__main__":
    run_experiment()
