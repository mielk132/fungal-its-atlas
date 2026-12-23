# Fungal ITS Atlas

[Open the web application](https://mielk132.github.io/fungal-its-atlas/) · [Run or inspect extraction](https://github.com/mielk132/fungal-its-atlas/actions/workflows/atlas.yml)

A transparent evidence inventory of public fungal ITS sequencing records collected in **Canada, the United States (including Alaska and Hawaii), and Mexico**. It combines a public repository extraction pipeline with an interactive review and publication-linking workspace.

**Candidate records are not a verified count of published metabarcoding studies.** The application reports repository retrieval, scientific screening and publication deduplication as separate stages. No publication match is reported as “no link found,” not as proof that the data are unpublished. Mixed-marker studies and single-isolate barcodes require particular care.

## What the application does

- Browse and filter studies by country, ITS marker, habitat, collection or release year, raw-file metadata, and review status.
- Inspect BioProject, SRA study, experiment, run and BioSample accessions, original marker evidence, sample locations and source links.
- Compare repository-project counts with DOI-level publication counts, with multi-country membership shown explicitly.
- Review uncertain studies, record reasons and publication links, and export or import review decisions.
- Download evidence tables and inspect query coverage, timestamps and classification rules.

Review decisions made in the browser are stored on that browser/device. Export them to preserve or share them. They are not silently written to the public repository. To publish reviewed decisions, place an exported review file under `reviews/`, rerun the pipeline with `--reviews`, and commit the validated snapshot.

## Refresh the public data

Open **Actions → Extract, validate and publish Atlas → Run workflow**. Check **refresh**, select **broad** or **exhaustive**, and leave the publication limit at **-1** to attempt links for every candidate study.

- **Broad:** marker and fungal-context discovery across library strategies. Appropriate for a practical first inventory; metadata omissions can still cause undercoverage.
- **Exhaustive:** additionally screens all records labeled AMPLICON in the target countries. This can retrieve millions of nonfungal runs and take considerably longer. It cannot recover absent locality or marker metadata by itself.

The application is served by GitHub Pages. Metadata extraction runs in GitHub Actions or Python, not in a continuously running web server. Failed extraction or validation stops deployment and preserves the previous published site. GitHub repository write access is required to start a workflow; visitors can browse, download and review locally without credentials.

## Run locally

Python 3.12 or later is recommended. The pipeline uses the Python standard library; no pip packages or API keys are required.

```bash
python pipeline/build_inventory.py --scope broad --publications -1 --out web/data --cache .cache/inventory --workers 3
python -m unittest discover -s tests -v
python scripts/validate_site.py
python -m http.server 8000 --directory web
```

Open <http://localhost:8000>. Serve the directory over HTTP because browser security rules can block JSON requests from `file://` URLs.

For a limited diagnostic run, add `--smoke`; its snapshot remains explicitly partial. Use a separate output directory for diagnostics. To apply review decisions, add `--reviews reviews/decisions.json`.

## Methods and limitations

Read [Methods](docs/METHODS.md), [Data dictionary](docs/DATA_DICTIONARY.md), and [Review protocol](docs/REVIEW_PROTOCOL.md). These describe geographic scope, run-level screening, primer ambiguity, publication linkage, deduplication and the remaining checks needed before a scientific headline count can be quoted.

The initial source was developed from the earlier `fungal_its_inventory_pipeline.zip` discovery script. This application corrects its country alias handling and separates fungal evidence, marker evidence, repository grouping and publication-level review.

## Sources

- [ENA Portal API](https://www.ebi.ac.uk/ena/portal/api/) and [advanced-search documentation](https://ena-docs.readthedocs.io/en/latest/retrieval/programmatic-access/advanced-search.html)
- [NCBI SRA metadata model](https://www.ncbi.nlm.nih.gov/sra/docs/submitmeta/)
- [Europe PMC REST service](https://europepmc.org/RestfulWebService)
- [GitHub Pages custom workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

Public archive metadata and scientific articles retain their respective source terms. No raw sequencing reads are bundled; downloads link to repository-provided files.
