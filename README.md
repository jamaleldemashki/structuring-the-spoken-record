# Structuring the Spoken Record

Graph-based exploration of podcast transcripts, with *History of Philosophy without any gaps*
as the case study. MA thesis, Leibniz Universität Hannover (L3S).

The pipeline turns the transcripts of a podcast or lecture series into a linked archive: the
people, concepts, works and schools that are discussed, how they relate, what is claimed and by
whom, and the passage behind every connection. The web app lets you search it, explore it as a
map and listen to the passages.

This repository holds the code only. Transcripts, builds, documentation and research notes are
kept locally.

```
src/spoken_record/   the pipeline
config/              corpus settings of each podcast and the settings of every step
tests/               tests on invented sentences, with offline stand-ins for the models
scripts/             corpus preparation, task checks and evaluation scripts
web/                 the web app (Svelte, TypeScript)
schema/              JSON schema of the source records
```

## Setup

Python 3.11:

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
.venv/bin/python -m pip install -r requirements-model.lock
.venv/bin/python -m pip install -r requirements-coreference.lock
.venv/bin/python -m pip install seqeval==1.2.2 --use-pep517
.venv/bin/python -m pip install -r requirements-relations.lock
.venv/bin/python -m pip install rdflib==7.6.0 pyshacl==0.40.2 pyoxigraph==0.5.13 "pyyaml>=6,<7"
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
```

## Run

```sh
# process the episodes and build the archive and the app data
spoken-record update --corpus config/hop.json --episodes "HoP 230-254" --build-id hop-230-254

# check a build
spoken-record validate --build data/builds/hop-230-254

# RDF, SHACL and Open Knowledge Format export, with the competency questions
spoken-record semantic --build data/builds/hop-230-254 --settings config/semantic.hop-v1.json --check

# tests
.venv/bin/python -m pytest
```

The web app reads the app data of a build:

```sh
cd web
npm install
npm run data -- ../export/hop-230-254-web                           # the main archive
npm run data -- ../export/<other-build>-web open-yale-philosophy    # optional second archive
npm run dev
```
