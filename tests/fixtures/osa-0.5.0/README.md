# OSA 0.5.0 schemas

The JSON Schemas of OSA, the Open Standard for Analysts, copied unmodified from
`schemas/` of https://github.com/open-geolocation/osa at tag `v0.5.0`
(commit `2743e26562f2c76fb33bc5f4e54aadb1bf57bea8`). `tests/test_osa_export.py`
validates every Azimut export against them, offline, so a mapping that drifts from
the format fails the suite.

They are © the OSA authors under the Apache License 2.0, a copy of which is
`LICENSE` beside them. Replace them only with another tag's schemas, and change the
version the export writes (`engine/osa.py`) in the same change.
