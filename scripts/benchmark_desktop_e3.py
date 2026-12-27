"""Repeat the offline timing experiment on the two locally delivered Win64 ZIPs.

Only the two known local archives are accepted. Plain system PATH, no attached
equipment, no SDK access. One warmup each, followed by E2/E3/E3/E2. The app's
internal three-item clock excludes calibration, launch and replay overhead.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import sys, json, hashlib, zipfile, subprocess, time, os
from statistics import mean

W = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(W / "src"))
from opto3d.utils.atomic import write_json

E2 = "45205cf980fe4a2dbfc0bc897e69ba044e27ff0a98c368be0f129906202bcc50"
E3 = "96021a88d7d4cf39da9a8882f095a765c7cf7af90c5d13ca18dc5c4cf107f15b"


def read(p):
    return json.loads(p.read_text("utf8"))


def call(exe, mode, path, env, base):
    start = time.perf_counter()
    child = subprocess.run(
        [str(exe), mode, "--workspace", str(path)],
        env=env,
        timeout=1000,
        cwd=base,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    elapsed = time.perf_counter() - start
    if child.returncode != 0:
        raise RuntimeError(f"app error {mode}")
    r = (
        read(path / "self_test.json")
        if mode == "--self-test"
        else read(next(path.glob("*/check.json")))
    )
    assert r["ok"] and r["report"]["synthetic"] and not r.get("hardware", False)
    return r, elapsed


def clean():
    env = dict(os.environ)
    for key in list(env):
        if key.upper().startswith(
            ("PYTHON", "CONDA", "QT_", "MVSDK", "MVCAM", "MVS_", "VIRTUAL_ENV", "_PYI_", "OPTO3D_")
        ):
            env.pop(key)
    env["PATH"] = os.pathsep.join(
        [str(Path(os.environ["SystemRoot"]) / "System32"), os.environ["SystemRoot"]]
    )
    return env


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="New JSON file in a local folder")
    args = p.parse_args()
    if args.out.exists() or args.out.suffix.lower() != ".json":
        p.error("Choose a new .json report")
    if os.name != "nt":
        p.error("This comparison uses the two Windows releases")
    if not __debug__:
        raise RuntimeError("Assertions disabled")
    runs = []
    results = dict(
        offline=True,
        physical_io=False,
        method="ABBA; unzipped Win64 builds, one warmup each, fresh folders on local system disk, PATH restricted to Windows",
        hashes=dict(E2=E2, E3=E3),
        runs=runs,
    )
    with TemporaryDirectory(prefix="opto3d_pair_") as td:
        d = Path(td)
        env = clean()
        programs = {}
        for version, ref in results["hashes"].items():
            archive = W / f"dist/Opto3D_{version}_Win64.zip"
            if hashlib.sha256(archive.read_bytes()).hexdigest() != ref:
                raise ValueError("Archive does not match the published Windows build")
            with zipfile.ZipFile(archive) as z:
                z.extractall(d / version)
            exe = d / version / "Opto3D/Opto3D.exe"
            call(exe, "--self-test", d / ("warm_" + version), env, d)
            programs[version] = exe
        for idx, ver in enumerate(("E2", "E3", "E3", "E2")):
            print("begin", idx + 1, ver, time.strftime("%H:%M:%S"), flush=True)
            with TemporaryDirectory(dir=d, prefix="pair_") as folder:
                data, elapsed = call(programs[ver], "--contest-test", Path(folder), env, d)
                cc = data["competition"]
                assert data["mode"] == "contest" and cc["status"] == "complete" and cc["synthetic"]
                assert cc["settings"]["step"] == 0.5 and cc["settings"]["exposure"] == 2000
                assert cc["settings"]["format"] == "npz"
                assert all(
                    s["replay_identical"] and s["acquisition"]["completed"] == 720
                    for s in data["scans"]
                )
                assert tuple(v["case"] for v in data["scans"]) == (
                    "A_cylinder",
                    "B_pockets",
                    "C_freeform",
                )
                row = dict(
                    version=ver,
                    trial=idx + 1,
                    seconds=cc["elapsed_s"],
                    process_s=elapsed,
                    frames=6480,
                    job_s=[x["duration_s"] for x in cc["items"]],
                    primary_cm3=[x["raw_cm3"] for x in cc["items"]],
                    errors_pct=[p["errors_pct"] for p in data["scans"]],
                    frame_time_s=[p["acquisition"]["frame_time_s"] for p in data["scans"]],
                    processing_plus_write_s=[
                        p["acquisition"]["write_and_queue_s"] for p in data["scans"]
                    ],
                    replay_s=[p["replay_s"] for p in data["scans"]],
                    replay_identical=True,
                )
                runs.append(row)
                print("completed", ver, round(cc["elapsed_s"], 3), row["primary_cm3"], flush=True)
                write_json(args.out, results)
    results["mean_s"] = {
        v: mean(r["seconds"] for r in runs if r["version"] == v) for v in ("E2", "E3")
    }
    results["gain_pct"] = 100 * (1 - results["mean_s"]["E3"] / results["mean_s"]["E2"])
    write_json(args.out, results)
    print(results["mean_s"], results["gain_pct"], flush=True)


if __name__ == "__main__":
    main()
