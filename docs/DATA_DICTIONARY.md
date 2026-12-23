# Data dictionary

The canonical browser input is `web/data/inventory.json`. It is metadata, not raw sequence data. The generated snapshot is authoritative for which optional fields and query passes are present.

## Inventory object

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | string | Version of the inventory interface. |
| `generated_at` | ISO timestamp | Time the snapshot was generated; query/cached retrieval times may differ. |
| `status.extraction` | string | Whether the configured retrieval finished or remains partial/pending. This is not a declaration of exhaustive scientific coverage. |
| `status.screening` | string | Scientific eligibility-review state. |
| `status.deduplication` | string | Publication/investigation reconciliation state. |
| `coverage` | object | Scope, limits, completed passes and known gaps. |
| `queries` | array | Query definitions and execution evidence, including limits or errors when applicable. |
| `studies` | array | Repository-study records and their associated candidate runs. |
| `counts` | object | Snapshot-wide summary metrics, not necessarily affected by browser-only reviews. |

## Study record

| Field | Type | Meaning and counting caveat |
| --- | --- | --- |
| `id` | string | Stable inventory key for this repository-study record. |
| `title` | string | Deposited study title; unverified annotation. |
| `bioprojects` | string array | Linked BioProject accessions. Several can belong to one investigation. |
| `sra_studies` | string array | SRA/ENA/DDBJ study accessions. |
| `countries` | string array | Target countries represented by associated sample records. Country memberships overlap for multinational studies. |
| `markers` | string array | Evidence-derived ITS region labels, including uncertainty where unresolved. |
| `habitats` | string array | Provisional metadata-derived habitat categories; not mutually exclusive. |
| `collection_years` | integer/string array | Known collection years; missing data must not be inferred from publication year. |
| `release_years` | integer/string array | First public release years of associated records. |
| `publications` | object array | Candidate or verified literature relationships; inspect each link's status. |
| `publication_status` | string | Search/link state, such as not checked, candidate match, or no match found. No match is not proof of nonpublication. |
| `run_count` | integer | Distinct candidate run accessions associated with this record. Not a count of FASTQ files. |
| `sample_count` | integer | Distinct sample accessions in this record. Samples can occur in more than one project. |
| `raw_available_runs` | integer | Runs with raw-file availability evidence under the extractor's declared rule. Unless stated otherwise, URLs have not been downloaded or integrity-checked. |
| `coordinates` | object array | Deposited coordinate records for samples, with `lat`, `lon`, country and sample accession. No imputed country centroids. |
| `screening.decision` | string | `review`, `include` or `exclude` for eligibility; inspect evidence and reasons. |
| `screening.reviewed` | boolean | Whether eligibility has an explicit reviewer decision. Run-level automatic `include` labels are still candidates, not reviewed census inclusions. |
| `screening.reasons` | string array | Human-readable screening rationale. |
| `screening.evidence` | array | Recorded supporting metadata or evidence references. |
| `dedup.group_id` | string/null | Reconciliation group, if assigned. A provisional group is not automatically one investigation. |
| `dedup.basis` | string/null | Why records have been linked or left separate. |
| `dedup.status` | string | Provisional, ambiguous or reviewed linkage state. |
| `runs_file` | relative path | Path from the web root to the associated run-level JSON; `.json.gz` files are gzip-compressed. |

## Publication record

| Field | Meaning |
| --- | --- |
| `doi` | Normalized identifier; an absent DOI does not imply an absent publication. |
| `title` | Retrieved article or record title. |
| `year` | Publication year supplied by the literature source. |
| `source` | Provenance for the candidate relationship, such as repository cross-reference or Europe PMC accession search. |
| `status` | Candidate or reviewed relationship status. |

Keep multiple linked publications. Do not choose an arbitrary DOI as the sole investigation identifier when several articles genuinely use the project.

## Run-level files and exports

Run-level records preserve archive accession links and deposited attributes needed for audit: run, experiment, sample and project identifiers; original country/locality; collection/release dates; assay/library annotations; fungal/marker evidence; habitat fields; coordinates; listed raw-file locations; and screening rationale. Missing fields remain empty or null.

Use run accessions to deduplicate the same record returned by multiple queries. Preserve both original and normalized geography and classification fields where supplied. Do not treat a sample with multiple sequencing runs as multiple independent field samples without checking the experimental design.

## Review exchange

Review files carry a `decisions` array. Each decision identifies a `study_id`, an eligibility `decision`, a nonblank `reason`, and a `reviewed_at` timestamp; a `reviewer` name may be supplied. The current review form stores a normalized `doi`, a boolean `publication_verified`, and an optional `group_id` for deliberate investigation grouping. Preserve the file when transferring work between browsers or rerunning the pipeline. Reviewer-supplied publication links still need to distinguish original data from reused data. A study-level review is appropriate only after checking the mixed-assay risk within its runs.

For refreshed public snapshots, save the review export in the repository at `reviews/decisions.json`. The workflow applies this file to refreshed metadata. It blocks promotion if refreshed data would silently discard previously reviewed decisions or verified publication relationships. Explicit reasoned reversals in the review export are different from accidentally losing curation.

## Which totals can be added?

Distinct run counts can be summed across disjoint repository-study assignments only after accession deduplication. Country, habitat, marker and year memberships can overlap. Distinct BioProjects, repository studies, DOI records and confirmed investigations are separate totals and must never be added together.
