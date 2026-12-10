# MARTIAL experimental skill artifacts

This directory contains the effective initial (S1/S2) and validation-selected (S3/S4/S6) Markdown skills from the MARTIAL study. There are 18 initial and 27 selected artifacts, comprising 38 distinct texts. 7 selected artifacts retain their initial skill; these are intentionally preserved as separate condition records.

`initial/` contains the unoptimized skills (with bounded construction correction where applicable). `selected/` contains the exact frozen texts selected on the validation set. S0 and S5 have no generated skill. `manifest.csv` maps each artifact to its condition, optimizer, repetition, parent and selected candidate; SHA-256 identifies the exact archived UTF-8 text. No intermediate revisions, answers, raw API journals, credentials or human ratings are included. The S6 artifacts are the validation-selected texts from the mandatory-consultation condition.

The skills are experimental research artifacts, not independently validated doctrine, instructions approved for operational use, or a demonstration of safe military decision-making. Source attribution and dataset terms are documented in the repository's `NOTICE` and `docs/SOURCES.md`. Review organisational public-release requirements before publishing. The benchmark and experiment code are available at https://github.com/GianMan89/MARTIAL.
