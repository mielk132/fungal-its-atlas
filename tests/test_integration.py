"""Offline scientific-integrity checks for a built public inventory.

Run with: python -m unittest discover -s tests -v
Optionally set FUNGAL_ITS_INVENTORY to another inventory.json snapshot.
These checks never contact the archives or download sequencing reads.
"""
from __future__ import annotations

import json
import gzip
import importlib.util
import math
import os
from datetime import datetime
from pathlib import Path
import re
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INVENTORY = PROJECT_ROOT / "web" / "data" / "inventory.json"
TARGET_COUNTRIES = {"Canada", "United States", "Mexico"}
RUN_ACCESSION = re.compile(r"^[SED]RR\d+$")


def _runs_from_json(value):
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("runs"), list):
        return value["runs"]
    raise ValueError("A run file must contain a list or an object with a runs list")


def validate_inventory(path: Path) -> list[str]:
    """Return semantic artifact errors; permit explicitly partial snapshots."""
    path = Path(path).resolve()
    web_root = path.parent.parent
    errors = []

    def require(condition, message):
        if not condition:
            errors.append(message)

    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"Cannot read inventory: {exc}"]

    require(isinstance(snapshot, dict), "Inventory must be a JSON object")
    if not isinstance(snapshot, dict):
        return errors
    for field in ("schema_version", "generated_at", "status", "coverage", "queries", "studies", "counts"):
        require(field in snapshot, f"Missing top-level {field}")
    try:
        generated_at = datetime.fromisoformat(str(snapshot.get("generated_at", "")).replace("Z", "+00:00"))
        require(generated_at.tzinfo is not None, "generated_at must include a timezone")
    except ValueError:
        errors.append("generated_at must be an ISO timestamp")

    status = snapshot.get("status", {})
    require(isinstance(status, dict), "Status must distinguish separate workflow stages")
    if isinstance(status, dict):
        for stage in ("extraction", "screening", "deduplication"):
            require(bool(status.get(stage)), f"Missing {stage} status")

    queries = snapshot.get("queries", [])
    coverage = snapshot.get("coverage", {})
    if isinstance(queries, list) and isinstance(coverage, dict):
        if "queries_total" in coverage:
            require(coverage["queries_total"] == len(queries), "Query coverage total disagrees with query manifest")
        if "queries_completed" in coverage:
            require(coverage["queries_completed"] == sum(q.get("status") == "complete" for q in queries),
                    "Completed query count disagrees with query receipts")
        if status.get("extraction") == "complete":
            require(bool(queries), "A complete extraction needs query execution evidence")
            require(coverage.get("configured_queries_complete") is True,
                    "Complete extraction disagrees with configured-query coverage")
            for query in queries:
                require(query.get("status") == "complete", "Complete extraction contains a noncomplete query")
                require(query.get("requested_limit") == 0, "Complete extraction contains a capped query")
                require(query.get("received_count") == query.get("expected_count"),
                        "Complete query count disagrees with the archive count")

    studies = snapshot.get("studies", [])
    require(isinstance(studies, list), "studies must be a list")
    if not isinstance(studies, list):
        return errors

    ids = set()
    all_runs = set()
    all_bioprojects = set()
    all_dois = set()
    run_total = 0
    raw_total = 0
    included = 0

    for study in studies:
        if not isinstance(study, dict):
            errors.append("Study record must be an object")
            continue
        sid = study.get("id")
        prefix = f"Study {sid!r}: "
        require(isinstance(sid, str) and bool(sid), prefix + "missing ID")
        require(sid not in ids, prefix + "duplicate study ID")
        ids.add(sid)

        for field in ("countries", "bioprojects", "sra_studies", "markers", "habitats", "publications", "coordinates"):
            require(isinstance(study.get(field), list), prefix + f"{field} must be a list")
        countries = study.get("countries", [])
        if isinstance(countries, list):
            require(bool(countries), prefix + "no target collection country")
            require(set(countries).issubset(TARGET_COUNTRIES), prefix + "out-of-scope collection country")
            require(len(countries) == len(set(countries)), prefix + "duplicate country membership")
        all_bioprojects.update(study.get("bioprojects", []))

        for number in ("run_count", "sample_count", "raw_available_runs"):
            require(type(study.get(number)) is int and study[number] >= 0, prefix + f"{number} must be a nonnegative integer")
        run_count = study.get("run_count", 0)
        raw_count = study.get("raw_available_runs", 0)
        if type(run_count) is int and type(raw_count) is int:
            require(raw_count <= run_count, prefix + "raw-available runs exceed all runs")
            require(study.get("sample_count", 0) <= run_count, prefix + "sample count exceeds run count")
            run_total += run_count
            raw_total += raw_count

        screen = study.get("screening", {})
        require(isinstance(screen, dict), prefix + "missing screening object")
        if isinstance(screen, dict):
            require(screen.get("decision") in {"include", "exclude", "review"}, prefix + "invalid screening decision")
            if screen.get("decision") in {"include", "exclude"}:
                require(bool(screen.get("reasons")), prefix + "resolved eligibility lacks a reason")
            included += int(screen.get("decision") == "include")

        pub_status = str(study.get("publication_status", "")).lower()
        # Neither no-hit accession searches nor empty DOI fields establish this.
        if pub_status == "unpublished":
            require(bool(study.get("publication_status_evidence")), prefix + "unpublished claim has no explicit evidence")
        for publication in study.get("publications", []):
            if not isinstance(publication, dict):
                errors.append(prefix + "publication is not an object")
                continue
            doi = publication.get("doi")
            if doi:
                require(isinstance(doi, str) and re.match(r"^10\.\d{4,9}/\S+$", doi) is not None,
                        prefix + f"malformed DOI {doi!r}")
                if isinstance(doi, str):
                    all_dois.add(doi.lower())
            require(bool(publication.get("source")), prefix + "publication link lacks source provenance")
            require(bool(publication.get("status")), prefix + "publication link lacks verification status")

        for coordinate in study.get("coordinates", []):
            if not isinstance(coordinate, dict):
                errors.append(prefix + "coordinate is not an object")
                continue
            for key, lo, hi in (("lat", -90, 90), ("lon", -180, 180)):
                value = coordinate.get(key)
                require(type(value) in (int, float) and math.isfinite(value) and lo <= value <= hi,
                        prefix + f"invalid {key}")
            require(bool(coordinate.get("sample_accession")), prefix + "coordinate lacks sample provenance")
            if coordinate.get("country"):
                require(coordinate["country"] in countries, prefix + "coordinate country not in study countries")

        run_path = study.get("runs_file")
        require(isinstance(run_path, str) and bool(run_path), prefix + "no run file")
        if not isinstance(run_path, str) or not run_path:
            continue
        resolved = (web_root / run_path).resolve()
        if not resolved.is_relative_to(web_root):
            errors.append(prefix + "run-file path escapes web root")
            continue
        try:
            if resolved.suffix == ".gz":
                with gzip.open(resolved, "rt", encoding="utf-8") as stream:
                    runs = _runs_from_json(json.load(stream))
            else:
                runs = _runs_from_json(json.loads(resolved.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            errors.append(prefix + f"cannot load run file: {exc}")
            continue
        require(len(runs) == run_count, prefix + "run-file rows disagree with run_count")
        local_runs = set()
        local_samples = set()
        local_raw = 0
        for run in runs:
            if not isinstance(run, dict):
                errors.append(prefix + "run is not an object")
                continue
            accession = run.get("run_accession")
            require(isinstance(accession, str) and RUN_ACCESSION.match(accession) is not None,
                    prefix + f"invalid run accession {accession!r}")
            require(accession not in local_runs, prefix + "duplicate run within study")
            require(accession not in all_runs, prefix + "run double-counted between studies")
            local_runs.add(accession)
            all_runs.add(accession)
            local_samples.add(run.get("sample_accession"))
            local_raw += bool(run.get("raw_available"))
            require(run.get("country") in countries, prefix + "run country missing from study country memberships")
            require(run.get("screening", {}).get("decision") != "exclude",
                    prefix + "automatically excluded run retained in candidate run file")
        require(len(local_samples) == study.get("sample_count"), prefix + "sample count disagrees with run metadata")
        require(local_raw == raw_count, prefix + "raw availability count disagrees with run metadata")

    counts = snapshot.get("counts", {})
    require(isinstance(counts, dict), "counts must be an object")
    if isinstance(counts, dict):
        expected = {
            "candidate_runs": run_total,
            "sequencing_studies": len(studies),
            "bioprojects": len(all_bioprojects - {"", None}),
            "linked_publications": len(all_dois),
            "raw_available_runs": raw_total,
            "multi_country_studies": sum(len(s.get("countries", [])) > 1 for s in studies),
        }
        for key, value in expected.items():
            if key in counts:
                require(counts[key] == value, f"counts.{key}={counts[key]!r} does not reconcile with records ({value})")
        if "reviewed_included_studies" in counts:
            require(0 <= counts["reviewed_included_studies"] <= included,
                    "Reviewed included total exceeds included records")
        if "discovered_runs" in counts and "excluded_runs" in counts:
            require(counts["discovered_runs"] == run_total + counts["excluded_runs"],
                    "Discovered run count does not reconcile with candidate plus excluded runs")
        if isinstance(counts.get("countries"), dict):
            for country in TARGET_COUNTRIES:
                require(counts["countries"].get(country, 0) == sum(country in s.get("countries", []) for s in studies),
                        f"Country membership count does not reconcile for {country}")
    return errors


class InventoryIntegrationTests(unittest.TestCase):
    def test_built_inventory_has_consistent_evidence_and_counts(self):
        path = Path(os.environ.get("FUNGAL_ITS_INVENTORY", str(DEFAULT_INVENTORY)))
        if not path.exists():
            self.skipTest("No built inventory yet; extraction must run before artifact validation")
        errors = validate_inventory(path)
        self.assertEqual(errors, [], "\n".join(errors[:60]))


class SnapshotPromotionTests(unittest.TestCase):
    """Regression checks for the last-good-data and review-preservation gates."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("atlas_promotion", PROJECT_ROOT / "scripts/promote_snapshot.py")
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    @staticmethod
    def snapshot(reviewed=False, verified=False):
        return {
            "status": {"extraction": "complete"},
            "coverage": {"configured_queries_complete": True},
            "queries": [{"id": "example", "status": "complete", "requested_limit": 0,
                         "expected_count": 1, "received_count": 1}],
            "studies": [{"id": "TEST_STUDY", "screening": {"reviewed": reviewed},
                         "publications": [{"doi": "10.1234/example", "verified": verified}]}],
        }

    def test_incomplete_receipt_keeps_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, live = root / "staging/data", root / "web/data"
            source.mkdir(parents=True)
            live.mkdir(parents=True)
            (live / "sentinel.txt").write_text("previous data")
            candidate = self.snapshot()
            candidate["queries"][0]["received_count"] = 0
            (source / "inventory.json").write_text(json.dumps(candidate))
            with self.assertRaisesRegex(ValueError, "incomplete query"):
                self.module.promote(source, live)
            self.assertEqual((live / "sentinel.txt").read_text(), "previous data")
            self.assertTrue(source.is_dir())

    def test_refresh_cannot_erase_reviewed_inclusions(self):
        with self.assertRaisesRegex(ValueError, "discard review decisions"):
            self.module.preserve_reviews(self.snapshot(reviewed=True), self.snapshot(), {})

    def test_reasoned_include_is_not_permission_to_drop_verified_paper(self):
        explicit = {"TEST_STUDY": {"decision": "include", "reason": "Eligibility remains confirmed"}}
        with self.assertRaisesRegex(ValueError, "discard review decisions"):
            self.module.preserve_reviews(self.snapshot(True, True), self.snapshot(True, False), explicit)
        explicit["TEST_STUDY"]["publication_verified"] = False
        self.module.preserve_reviews(self.snapshot(True, True), self.snapshot(True, False), explicit)


if __name__ == "__main__":
    unittest.main()
