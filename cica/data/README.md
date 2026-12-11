# Data provenance

Four inputs/*.npz files are byte-identical copies of the planning inputs in NC-REB v0.1.0.
Source: Yu ruotao, DOI 10.6084/m9.figshare.32917595.v1, version 1, CC BY 4.0.
Hashes are verified before loading.

Each input contains demand, observed baseline capacity, grid keys, station coordinates and hourly timestamps.
Design dates: first 23 of 33 observed dates, split on 2026-02-21.
Service radius: 800 m; demand/candidate grid: 500 m; access groups: 2 km square cells.
Engineering menus and access quotas are standardized scenarios.

figure_tables/ contains the final source package's table data. Engineering composition, prices and
exceedance counts include recovery from archived vector figures. They are not newly optimized plans
or new holdout results. Growth rows retain batch_hash and counts_match_batch.

code_provenance.json records original and portable source hashes. Portability changes affect imports,
filesystem paths, output locations and reference-objective lookup, not the numerical kernels.
recorded/ preserves unmodified historical results. Embedded absolute paths identify the old environment.
Current execution uses project-relative paths.
baseline/frozen/ contains engineering plans, seeds and boundary records needed by management routines.

Historical engineering arrays are distributed as checksum-verified data-only release assets.
Run python cica/fetch_data.py before verification or management replay. The four compact planning inputs remain in Git.
