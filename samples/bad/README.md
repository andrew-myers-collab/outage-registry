# Planted defects

This folder holds no database files on purpose. The tests build each defective database in a temporary folder and delete it after the run:

- an e-mail value in a cell: `tests/test_scan.py`
- a phone number in a cell: `tests/test_scan.py`
- a broken audit chain: `tests/test_audit.py`
- a zone of 3 rows: `tests/test_outage.py`
- a future consent date: `tests/test_schema_add.py`

All planted values are obviously fake.
