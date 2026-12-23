# Scope and methods

Fungal ITS Atlas is a reproducible discovery and review workspace for public fungal ITS amplicon data collected in **Canada, the United States (including Alaska and Hawaii), and Mexico**. Its automated output is an evidence inventory. A completed API extraction is not evidence that every eligible investigation has been found or manually verified.

## Units of analysis

Keep these quantities separate throughout analysis:

| Unit | Meaning in this inventory |
| --- | --- |
| Run | One accessioned raw-read manifest, such as `SRR…`, `ERR…`, or `DRR…`. A paired-end run can have two FASTQ files. |
| Experiment | A sequencing library and technical configuration linked to a sample. |
| Sample | An archive sample record; neither a unique sampling site nor necessarily a unique biological replicate. |
| Repository study / project | The archive grouping under an SRA/ENA/DDBJ study and/or BioProject accession. |
| Publication | A literature record, normally identified by a normalized DOI. |
| Research investigation | The scientific study that the user ultimately wants to count. Its relationship to projects and publications requires review. |

NCBI documents the distinct study, sample, experiment and run objects and notes that a study can span submissions and a sample can be shared between studies. Consequently, neither accessioned runs nor repository projects can be relabeled as published investigations. [NCBI SRA metadata overview](https://www.ncbi.nlm.nih.gov/sra/docs/submitmeta/)

## Repository discovery

The primary extraction uses the ENA Portal API `read_run` result. Search and return fields are checked against the current API schema. Each query's text, result size, limit and completion state are retained in the inventory manifest. ENA documents `limit=0` for all rows matching a query; that addresses the service's default result limit, not search-term recall. [ENA advanced search](https://ena-docs.readthedocs.io/en/latest/retrieval/programmatic-access/advanced-search.html)

Discovery combines marker-related annotations with broader candidate searches. It must consider alternate or incomplete library annotations and use experiment-level evidence to assess a run. The saved query manifest is authoritative for which passes actually ran; a smoke run, failed request or limited query must remain visibly partial. A cached response is not evidence that the entire live archive was rechecked on a later date.

This app does not add together separate totals from mirrored INSDC repositories. It deduplicates the retrieved records by accession. See the [INSDC overview](https://www.insdc.org/about/).

## Screening rules

Eligibility requires evidence for all of the following:

1. Sample collection in a target country.
2. Fungal community amplicon sequencing targeting ITS1, ITS2 or an amplicon spanning those regions.
3. Public raw-read records, with the availability category stated explicitly.

Whole-genome, shotgun metagenomic, metatranscriptomic, RNA-seq, assembled-sequence-only and clearly non-ITS amplicon records are out of scope. Conflicting annotations need review: a wrong library-strategy label does not establish the assay's true method.

**A project title is discovery evidence, not permission to classify every associated run as fungal ITS.** A study can contain bacterial 16S, fungal ITS, plant markers and other assays. Prefer target-gene fields, experiment metadata and primer pairs. If these disagree or are missing, keep the run uncertain.

ITS alone does not establish a fungal target; plants and other eukaryotes also have ITS. Likewise, `soil metagenome`, `microbiome` or `rhizosphere` is not positive evidence that a run amplified fungi. Single-isolate fungal barcodes and voucher-identification datasets also need to be separated from community metabarcoding.

Primer names are not interchangeable with the amplified region. In particular, a primer named ITS2 cannot by itself establish an ITS2-region amplicon. Preserve the actual primer pair and its source, and retain an unspecified or review category when necessary.

## Geography, dates and habitats

Country is taken from **sample collection metadata**, not the submitting institution, sequencing center or author's address. Report missing or conflicting geography rather than filling it from those fields. Multi-country projects are counted once in the combined project total and once in each relevant country; country totals therefore need not sum to the combined total.

Coordinates retain deposited values and provenance. The application does not invent coordinates from a country, locality or habitat centroid. Valid numeric ranges are necessary but do not prove geographic accuracy. Reversed signs, swapped latitude/longitude, coarse locations and sample-locality disagreements need review. An apparent point in a country is not a substitute for checking sample provenance.

Collection year, first public release year and publication year answer different questions and remain separate. Multiple years can belong to a single study. Habitat labels are metadata-derived working categories, can overlap, and require review before ecological interpretation. A habitat missing from an annotation stays unknown.

## Publication discovery and deduplication

Repository cross-references and accession-based literature searches provide **candidate publication links**. ENA's XML records can supply additional cross-references beyond indexed search fields. [ENA Browser API](https://ena-docs.readthedocs.io/en/latest/retrieval/programmatic-access/browser-api.html)

Europe PMC is a discovery source, not a complete publication-status authority. It exposes literature metadata through a REST API and accession annotations through its annotation services. [Europe PMC services](https://europepmc.org/RestfulWebService)

An accession mentioned in a paper may describe original data, reused data, comparison data or a review. Check the data-availability statement and methods. A DOI can represent a preprint, dataset or correction as well as a research article. **No link found means “publication link not found”, never “unpublished”.** A failed literature request is a different state from a successful request with no match.

The publication view groups the same normalized DOI as one literature record. It does not automatically merge every project in an overlapping DOI network into one scientific study. For example, projects A and B sharing article X, and projects B and C sharing article Y, do not establish that A, B and C are one investigation. Multiple projects under one confirmed primary article may be combined after review; a project supporting several original articles can support several distinct investigations.

## Raw-read availability

Availability distinguishes a run accession, a listed raw-file location, and a successfully downloaded file. The extractor retrieves metadata, not the sequencing reads. A listed FASTQ, submitted-file or archive-file URL is **metadata evidence of availability**; unless separately checked, it does not establish current download success, complete paired files, file integrity or suitability for reanalysis. ENA file reports expose file-location metadata for study, sample and run accessions. [ENA file reports](https://ena-docs.readthedocs.io/en/latest/retrieval/programmatic-access/file-reports.html)

## When a result may be called complete

Keep three independent statuses: repository extraction, scientific screening and publication-level deduplication. A query pass can complete while the latter two remain pending. A defensible final investigation count requires:

- all intended query passes to complete without unreported truncation;
- positive run-level eligibility evidence or an explicit reviewer decision;
- adjudication of conflicting markers, geography and community-versus-isolate data;
- verification of publication type, original-data relationship and overlapping accessions;
- documented unresolved records, exclusions and search limitations.

The inventory should remain updateable. Records can appear after publication, metadata can change, and a later paper can add a publication link to an existing deposit.

## Reproducibility

Retain the generated manifest, exact query text, raw metadata caches where supplied, screening decisions with reasons, software revision and export date alongside reported counts. Browser review notes are local until explicitly exported. The review export is the portable record; another browser or an app refresh does not automatically share those decisions with the public dataset.
