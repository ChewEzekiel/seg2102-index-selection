# Integrity and access control (method notes)

Notes as points for the Methodology and Results; not finished text. Every number is in
`results/raw/security/`. Code: `security/`.

## 1. Schema validation

- One `$jsonSchema` validator per collection: S2 `customer`, `orders`, `lineitem`; S3 `customer`,
  `orders-lineitem` (array `o_lineitems`: 1 to 7 items, each item checked against the line-item rules).
- Settings: `validationLevel: "strict"` (all inserts and updates), `validationAction: "error"`
  (a failing write is refused, not only logged). Set with `collMod` on existing collections.
- Applied to all six measured databases (SF 0.1, 0.3, 1; both designs). Validators act on writes
  only; reads and the stored data are not touched.
- Rule kinds (definitions: `security/schemas.py`):

| Rule | Keyword | Examples |
|---|---|---|
| required fields, no others | `required`, `additionalProperties: false` | all TPC-H columns of the table; `_id` holds the key |
| BSON type | `bsonType` | keys `int`/`long`; DECIMAL columns `double`; dates `date`; text `string` |
| numeric range | `minimum`, `maximum` | `l_quantity` 1-50, `l_discount` 0-0.10, `l_tax` 0-0.08, `c_acctbal` -999.99-9999.99, `c_nationkey` 0-24, `l_linenumber` 1-7, `o_shippriority` 0, keys >= 1, prices >= 0 |
| code list | `enum` | `o_orderstatus` F/O/P; `o_orderpriority` 5 values; `l_returnflag` R/A/N; `l_linestatus` O/F; `l_shipmode` 7 values; `l_shipinstruct` 4 values; `c_mktsegment` 5 values |
| text length, format | `maxLength`, `pattern` | comment and name columns at their TPC-H length; `c_phone` as `NN-NNN-NNN-NNNN` |
| array size | `minItems`, `maxItems` | `o_lineitems` 1-7 |

- Types follow the loaded data (`docs/tpch_layout.md`), not the SQL names: a DECIMAL column is a
  double, so an integer or a string in its place is refused.
- Ranges and code lists: TPC-H column definitions, each confirmed against the data before use.

### Conformance of the stored data

- Per collection: count of stored documents that fail the schema,
  `{$nor: [{$jsonSchema: <schema>}]}`. The validator is set only when the count is 0.
- Result: 15 collections in 6 databases, 0 failing documents (`conformance.csv`).
- Control (`conformance_control.txt`): the same count with one rule tightened on purpose is
  non-zero and equals the number of documents beyond the tightened limit, so a 0 is a real 0.

### Integrity test (SF 0.1, per design)

- 100 invalid + 100 valid documents, each inserted on its own (`insertOne`), outcome and error code
  logged (`integrity_s2.csv`, `integrity_s3.csv`; totals `integrity_totals.csv`).
- Valid: the first stored documents of each collection (S2: 20 customer, 30 orders, 50 lineitem;
  S3: 20 customer, 80 orders-lineitem), key moved up by 1,000,000,000 so nothing clashes.
- Invalid: a valid document with exactly one change, picked by a fixed rule (cases spread evenly
  over the fields in schema order; no randomness), 25 per category:

| Category | Change | Expected error |
|---|---|---|
| wrong type | one field gets a value of another BSON type | 121 DocumentValidationFailure |
| missing field | one required field removed (nested fields included) | 121 |
| out of range | one field breaks one range, code-list, length, format or array-size rule | 121 |
| duplicate key | a stored document inserted again, unchanged | 11000 DuplicateKey |

- Second check per case: the rule the server names in its error (`errInfo`) is the rule that was
  broken (`server_reason`, `reason_as_expected`).
- Clean-up: everything inserted is deleted; document counts before = after (`integrity_counts.csv`).
- Metrics: % of invalid writes rejected with the expected code (per category and in total), % of
  valid writes accepted.
- Unit test of the generator (`security/test_integrity_check.py`): each invalid case differs from
  its valid base in exactly the stated field and breaks exactly the stated rule.

## 2. Access control

- Model: role-based access control; authentication SCRAM (MongoDB default), `mongod --auth`.
- Two custom roles in `admin`, limited to the two SF 0.1 databases (all their collections); one user
  per role; one administrator (built-in `root`) who sets things up and cleans up.

| Privilege action | indexTuner | appWriter |
|---|---|---|
| `find` (read) | yes | yes |
| `collStats`, `indexStats`, `listIndexes` | yes | no |
| `createIndex`, `dropIndex` | yes | no |
| `insert`, `update`, `remove` | no | yes |
| `collMod` (change validator, hide index) | no | no |
| anything on other databases | no | no |

- Why indexTuner has no `collMod`: it would allow changing or switching off a validator. The
  measurement harness hides indexes with `collMod`; that step belongs to the administrator.
- Test (`security/access_check.py`, result `access_control.csv`, totals `access_totals.csv`):
  - indexTuner: 7 allowed operations (find on both designs, `collStats`, `$indexStats`, `listIndexes`,
    `createIndex`, `dropIndex`), 6 forbidden (insert, update, delete, `collMod` validator, `collMod`
    hide index, find on the SF 0.3 database).
  - appWriter: 6 allowed (find, insert, update, delete on S2; insert, delete on S3), 5 forbidden
    (`createIndex`, `dropIndex`, `collMod` validator, `collMod` hide index, find on SF 0.3).
  - 1 extra: a connection without credentials cannot read (shows authorization is really on).
  - Expected: allowed = completes; forbidden = `Unauthorized`, error code 13.
  - Forbidden operations are built to be harmless if they ever got through (update and delete match
    no document; the validator `collMod` sets the value it already has; index operations aim at a
    test index).
  - Afterwards the administrator removes the test document and test indexes; counts, indexes and
    validators before = after (`access_state.csv`). Roles as stored by the server: `access_roles.csv`.
- Metrics: % of unauthorised operations denied with code 13, % of allowed operations completed.
- After the test mongod runs again without authorization (the measurement configuration); a plain
  connection reads all six databases (`plain_connection_after_test.txt`).

## 3. How to reproduce

```
# validators (mongod running without authorization, as for the measurements)
python security/apply_validators.py --design s2 --sf 0.1     # repeat for s3 and for --sf 0.3, 1
python security/integrity_check.py --design s2               # and s3
pytest security

# access control: stop mongod, start it with authorization, test, then go back
mongosh --quiet --eval "db.getSiblingDB('admin').shutdownServer()"
mongod --config D:\sunway\bachelor\dbms\mongo\mongod.conf --auth
python security/access_check.py
python security/access_check.py --shutdown
mongod --config D:\sunway\bachelor\dbms\mongo\mongod.conf
```

- Test accounts: `security/users.local.yaml`, generated on first run, git-ignored; layout in
  `security/users.example.yaml`. The accounts and roles stay in the `admin` database; without
  `--auth` they have no effect.
- If `users.local.yaml` is lost while the accounts exist: start without `--auth`, drop the three users
  in `admin`, run again.

## 4. Limitations

- Timings (O1-O3) were taken with authorization off, and the write-cost timings before the
  validators were set; neither overhead is measured.
- No referential integrity: MongoDB has no foreign keys, so `o_custkey` or a line item's order key
  may point at nothing.
- No date ranges and no cross-field rules (for example receipt date after ship date) in the schemas.
- Test accounts on a local single node (127.0.0.1); no TLS, no replica set, no key file, no auditing.
- Roles cover the SF 0.1 databases only; the administrator uses the built-in `root` role.
- Operation counts are small (about 10 per role): a check that the roles behave as defined, not a
  security audit.

## 5. Sources (MongoDB documentation only; check the page title before citing)

- Schema validation, `$jsonSchema`, `collMod`: MongoDB Manual, "Schema Validation"; "$jsonSchema";
  "collMod".
- Roles and privileges: MongoDB Manual, "Role-Based Access Control"; "User-Defined Roles";
  "Privilege Actions"; "Localhost Exception".
- Error codes 13 (Unauthorized), 121 (DocumentValidationFailure), 11000 (DuplicateKey): as returned
  by the server in the result files.
