# Moving to the unified version, and back

The local demo site runs this version since 25 December 2026. Its images from before are kept with the tag `before-hardening`. Nothing is on a public server.

## What changes in the database

`schema.sql` runs by itself when the API starts, as before. It only adds:

| New | For |
|---|---|
| `call_control` | One row per call: the setting, the state and the refusals in a row |
| `control_events` | The events of a call, in order |
| `control_checks` | What the gate refused, or would have refused, and faults |
| `call_events.pos`, and functions `call_live`, `call_with_staff`, `call_seconds_left` | Order of events without waiting, and the length of a call |

`open_writes` holds a note of each booking, move or cancellation while it is being sent. `sign_in_failures` gets `address`. The hospital's database gets `phone_failures`.

The day waiting list gets `from_slot`, `to_slot` and `tries`. The hospital's own database gets `sign_in_failures`, `desk_key` and an index on messages.

Staff have to sign in to the hospital's screens (:8100) once more after the update. They no longer show one-time codes there, so a demonstration needs `DEMO_SHOW_CODES=1`.

No table or column is removed. Each event in `call_events` gets its position filled in once. Two triggers get new names, so that the old code can start again: old, new, old and new were started one after the other on the same database, and `test_holds_up.py` keeps it so.

## Before you start

Make a backup. The backup service writes one every day to `backups/`. To make one now:

```powershell
docker compose exec backup sh /setup/backup.sh once
```

## Update

Update the hospital service first (the API now asks it `POST /patients/identify`; without that, callers go to staff), then the API, then the voice worker, and go back in the opposite order. An older worker on the new API sends no receipts and is taken at its word, as before. A newer worker on an older API can talk and book, but words it could not deliver in time would be handled as if they had just been said.

```powershell
docker compose up -d --build hospital
```

```powershell
docker compose up -d --build api
```

```powershell
docker compose up -d --build voice
```

Calls that are under way when the API restarts keep their transcript. The first turn after the restart opens their control record.

To watch without any effect first, put `VOCURA_CONTROL=shadow` in `.env` before the update. Later, look at what would have been refused:

```powershell
docker compose exec api python -m control.gate
```

If `differs` is empty, every replay matched the stored state. When the reasons under `checks` make sense, set `VOCURA_CONTROL=on` and run `docker compose up -d api`.

## Back, in three steps

1. **Switch the gate off.** Set `VOCURA_CONTROL=off` in `.env` and run `docker compose up -d api`. New calls no longer use it. Calls already under way keep their setting until they end. This takes seconds and needs no old code.
2. **Return to the old code.** Commit the new code first, or it is lost. Then check out `52a375a` and rebuild `voice` and `api`, in that order. The new tables stay and are not used.
3. **Remove the new tables.** Only if you want them gone. This deletes the control history and cannot be undone:

```sql
DROP TABLE control_checks, control_events, call_control;
```

Restoring the backup is not needed for any of these. It would also throw away every booking made since.

## What rolling back gives up

With the gate off, a yes can book again when the voice worker crashed while reading the offer, or when the stored time or patient changed since. An offer that the caller spoke over is still read again, as in the old version.
