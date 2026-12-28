# Connect a hospital's own database

Vocura talks to `services/hospital`, never to the hospital's database directly. With a mapping file, that service reads
and writes the hospital's own database (PostgreSQL, MySQL/MariaDB, SQL Server or Oracle) instead of the demo one.

1. Copy `services/hospital/sources/template.toml` to a new file there (`sunrise.toml` is a finished example). `[read]` holds one SELECT per kind of record,
   using our column names; `[values]` says which of the hospital's codes mean our words; `[write]` holds the statements
   that register, book, move and cancel. Leave a write out and staff handle it. `python check_source.py --look` lists
   the hospital's tables and columns.
2. Use a database login that can do only those things. Put its address in `HOSPITAL_SOURCE_URL` in `.env`, never in the
   mapping, and set `HOSPITAL_SOURCE=sources/<your file>.toml`.
3. In `services/hospital`, run `python check_source.py` (reads only). On a test copy only, run it again with `--write`:
   it also books, moves, cancels and lets six callers try for one time.
4. Set `HOSPITAL_NAME` and `HOSPITAL_NAME_HI`. Put the hospital's own hours, fees and rules in a folder of guides
   (`services/api/knowledge/<hospital>/*.json`, same shape as `tests/connect/guides`) and set
   `HOSPITAL_GUIDES=knowledge/<hospital>`. Without it Vocura says it cannot confirm such questions; it never reads out
   Nivara's. Staff can also publish guides from the desk.
5. Start with an empty Vocura database (a new compose project). A demo database is refused, so the two never mix.

Vocura learns the departments by itself (`services/api/specialties.py`): "Dept. of Orthopedics" is the bone department it
already knows, "Cardiology" or "Pain Clinic" become new ones, and one the hospital does not have is said plainly.

To see all of it working on the second, invented hospital, use the command at the top of
`tests/connect/sunrise.compose.yaml`.

The hospital's table needs a unique rule on doctor, date and time of live visits, or a `book` statement that checks the
time is free. Bookings go to the hospital first, then to our copy. If its database stops answering, times stop being
offered and booking requests are not reported as done.

## Tested, and not

- Tested: PostgreSQL copy with a SQLite hospital (24 tests, `test_source.py`) and a MariaDB hospital of 3,000 invented
  patients (`tests/connect`, `check_source.py --write`).
- Not tested: a PostgreSQL, SQL Server or Oracle hospital database, or any real hospital.
- Tested: the whole of Vocura on that MariaDB hospital, through typed calls (departments, doctors, registering, booking).
- Not learned by itself: which body part or complaint belongs to a new department. Teeth are; for the rest callers name
  the department, or are offered General Medicine. Heart and chest complaints go through the urgent check first, always.
- Doctors' and departments' Hindi names come from the hospital (`name_hi`). Without them Hindi callers hear English names.
