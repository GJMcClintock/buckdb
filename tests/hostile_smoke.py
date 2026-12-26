"""Hostile smoke (bounded subset of robustness.py): malformed SQL + mutated
parquet/CSV fixtures must refuse cleanly (exit < 100, no blood trap/SIGSEGV).
Reuses robustness.py's own fixtures/mutations/seed so it stays deterministic."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import robustness as R  # noqa: E402

BIN = os.environ.get("BLOODDUCK_BIN") or os.path.join(os.path.dirname(HERE), "bloodduck-bin")


def main():
    traps = 0
    total = 0
    with tempfile.TemporaryDirectory() as td:
        # 1) malformed SQL smoke (full deterministic list)
        for sql in R.MALFORMED_SQL:
            total += 1
            try:
                p = R.run_bin(BIN, sql)
            except subprocess.TimeoutExpired:
                print(f"TRAP timeout: {sql[:40]!r}")
                traps += 1
                continue
            why = R.trap_reason(p)
            if why:
                traps += 1
                print(f"TRAP {why}: {sql[:60]!r}")
        # 2) mutated-file smoke: every mutation over the parquet + CSV fixture lists
        import random
        rng = random.Random(R.MUT_SEED)
        fixtures = os.path.join(HERE, "fixtures")
        muts = []
        for fn in R.PARQUET_FIXTURES + R.CSV_FIXTURES:
            src = os.path.join(fixtures, fn)
            if os.path.exists(src):
                muts.append((src, fn))
        for src, fname in muts:
            for tag in R.MUTATIONS:
                data = R.mutate(open(src, "rb").read(), tag, rng)
                total += 1
                tfn = "read_parquet" if fname.endswith(".parquet") else "read_csv"
                path = os.path.join(td, f"{fname}.{tag}")
                with open(path, "wb") as fh:
                    fh.write(data)
                sql = f"SELECT count(*) FROM {tfn}('{path}')"
                try:
                    p = R.run_bin(BIN, sql)
                except subprocess.TimeoutExpired:
                    print(f"TRAP timeout: {path}")
                    traps += 1
                    continue
                why = R.trap_reason(p)
                if why:
                    traps += 1
                    print(f"TRAP {why}: {path}")
    print(f"hostile smoke: {total} checks, {traps} traps")
    sys.exit(1 if traps else 0)


if __name__ == "__main__":
    main()
