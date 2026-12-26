"""Strict read-only audit of resolved references and feature codes in the released files."""

from collections import Counter
import json
from pathlib import Path
import sys
import numpy as np
from assembly import module, raw, SolidWorksSession, sw_get, asm_path, npart
from layout import R, spec, items


def feature_report(doc):
    count = 0
    warnings = []
    f = sw_get(doc, "FirstFeature")
    while f is not None:
        typed = module().IFeature(raw(f))
        result = typed.GetErrorCode2()
        if isinstance(result, tuple):
            code, warning = result
        else:
            code, warning = int(result), False
        if code:
            note = [str(sw_get(f, "Name")), int(code)]
            if not warning:
                raise ValueError(("SW rebuild error", sw_get(doc, "GetTitle"), note))
            warnings.append(note)
        count += 1
        f = sw_get(f, "GetNextFeature")
    assert count > 0
    return dict(features=count, warnings=warnings)


def part_report(doc, key):
    rec = feature_report(doc)
    bodies = doc.GetBodies2(0, False)
    assert bodies and len(bodies) == 1, (key, bodies)
    body = module().IBody2(raw(bodies[0]))
    # Unit density; index 3 of GetMassProperties is volume in m^3.
    props = body.GetMassProperties(1.0)
    volume = float(props[3]) * 1.0e9
    saved = json.loads((R / "evidence" / (key + ".json")).read_text("utf8"))
    if not np.isclose(volume, saved["volume_mm3"], rtol=1.0e-5, atol=0.001):
        raise ValueError((key, volume, saved["volume_mm3"]))
    rec.update(bodies=1, volume_mm3=round(volume, 6))
    return rec


def inspect():
    with SolidWorksSession() as sw:
        if sw_get(sw.app, "GetDocumentCount"):
            raise RuntimeError("Use a clean SolidWorks session")
        parts = {}
        asms = {}
        info = sw.get_info()
        for key in ("check_R", "full", "internal", "ROTOR_R"):
            model = sw.open_assembly(asm_path(key))
            try:
                model.ForceRebuild3(False)
                asms[key] = feature_report(model)
                expected = Counter(
                    i["k"]
                    for i in items
                    if (
                        i["g"] == "spin"
                        if key == "ROTOR_R"
                        else (i["g"] != "cover" or key != "internal")
                        and (i["g"] != "envelope" or key == "check_R")
                    )
                )
                if key != "ROTOR_R":
                    expected["ROTOR_R"] = 1
                actual = Counter()
                for comp in model.GetComponents(False):
                    path = Path(sw_get(comp, "GetPathName"))
                    name = path.stem.removeprefix("FX35_")
                    target = asm_path(name) if name == "ROTOR_R" else npart(name)
                    if path.resolve() != target.resolve() or sw_get(comp, "IsSuppressed"):
                        raise ValueError(("Unresolved reference", path, target))
                    actual[name] += 1
                    if name not in parts and name != "ROTOR_R":
                        part = sw_get(comp, "GetModelDoc2")
                        if part is None:
                            raise ValueError(("Lightweight reference", path))
                        parts[name] = part_report(part, name)
                        if len(parts) % 20 == 0:
                            print("Verified in-session parts:", len(parts), flush=True)
                if actual != expected:
                    raise ValueError((actual - expected, expected - actual))
                asms[key].update(resolved_instances=sum(actual.values()))
                print(key, asms[key], flush=True)
            finally:
                sw.close_document(model)
        for k in sorted(set(spec) - set(parts)):
            doc = sw.open_part(npart(k))
            try:
                parts[k] = part_report(doc, k)
            finally:
                sw.close_document(doc)
        assert set(parts) == set(spec)
        result = dict(
            revision=info.revision_number,
            assemblies=asms,
            parts=dict(sorted(parts.items())),
            unresolved=0,
            errors=0,
            warning_count=sum(len(q["warnings"]) for q in [*parts.values(), *asms.values()]),
        )
        (R / "evidence" / "native_audit.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8"
        )
        print("Verified", len(parts), "part files. Warnings:", result["warning_count"])


if __name__ == "__main__":
    inspect()
