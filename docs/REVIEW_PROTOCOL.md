# Scientific review protocol

The screening queue is a working list of candidate deposits. Review its supporting evidence before marking a record included or using it in a final published-study count.

## 1. Check the sample and assay

Open the run and experiment records, then the corresponding BioSample and project. Confirm that the collection country is Canada, the United States or Mexico. Alaska and Hawaii belong in the United States category. A North American institution or sequencing center is not sufficient evidence of collection location.

Record the marker or primer pair and where it was found. Check whether the project also contains 16S, 18S, LSU, shotgun or transcriptome data. Identify the runs belonging to the fungal ITS assay; the existence of a fungal ITS experiment does not validate all runs in the project.

Confirm that the material is a fungal community metabarcoding sample. Single-isolate, voucher-identification or plant-ITS records can match broad searches but need exclusion or a separately documented scope decision. Retain ambiguous records as “Needs review”.

## 2. Record a decision with evidence

Use one of these decisions:

| Decision | Appropriate use |
| --- | --- |
| Include | All eligibility criteria have supporting evidence, and the associated run subset is understood. |
| Exclude | A stated criterion fails; record a specific reason and the supporting source. |
| Needs review | Evidence is missing, conflicting or insufficient to assign the correct run subset. |

Useful exclusion reasons include: outside geographic scope; collection country unestablished; plant/nonfungal ITS; no fungal ITS assay; whole-genome/shotgun; RNA/metatranscriptome; isolate barcoding rather than community metabarcoding; processed outputs only; or wrong raw-run association. Avoid a generic “irrelevant” label.

A good review note is concrete: “Experiment SRX… lists 16S V4; the paper's ITS samples use SRX… instead.” Keep the accession, DOI or source URL and relevant evidence in the note. Do not use an invented accession in real reviews.

## 3. Verify publication relationships

Read the candidate paper's data-availability statement and methods. Check:

- whether it is a peer-reviewed research article, preprint, data paper, correction or other record;
- whether it generated the deposited data or reused them;
- which countries, samples and assays correspond to each accession;
- whether multiple BioProjects represent one investigation or separate studies;
- whether the project supports multiple original articles.

“No publication found” is a search outcome. Keep it separate from an explicit statement that a dataset has not yet been published. A failed search stays failed or unsearched, even if no DOI appears in the interface.

## 4. Reconcile duplicates conservatively

Normalize DOI formatting and group identical DOI records. Count one article once even when it lists several BioProjects. Keep a many-to-many project/publication table for reuse and follow-up papers. Shared sample sites, authors, titles, project names or overlapping reference lists are clues for review, not automatic equivalence rules.

Do not merge a whole connected network merely because projects share some DOI links. Confirm the common underlying investigation and retain the evidence for any manual grouping. If two papers report different analyses of the same sampling campaign, state whether the final analysis counts articles or underlying investigations; these answer different questions.

## 5. Verify the spatial and ecological summaries

Check coordinates against the described locality, preserving their recorded precision. Do not move points to the nearest plausible site. Leave absent coordinates absent. Record habitat from sample metadata or the paper and distinguish multiple habitats within one project. Separate collection, release and publication years.

## 6. Preserve work and audit the final number

Export browser decisions regularly. Local notes are not a shared database and are not automatically published to GitHub. To apply them to future public snapshots, save the export in the repository at `reviews/decisions.json`; the extraction workflow uses that file when it refreshes metadata. Keep all prior decisions in the export, not only the most recent record. Promotion stops if an update would silently erase already published review decisions. Importing a review file should preserve stable study IDs and timestamps and reject invalid decision structures.

Before reporting a final count, retain an explicit inclusion table, excluded records with reasons, unresolved queue, list of publications, and project-to-investigation mapping. State the extraction date, completed query passes, coverage gaps and the denominator used in every chart. A useful headline is “N verified investigations, with M candidate projects awaiting review” when review remains incomplete.

For a systematic review, independently check a sample of included and excluded decisions and adjudicate disagreements before accepting bulk classifications. Choose the double-screening fraction and agreement criterion in the review plan; the application does not impose a universal threshold.
