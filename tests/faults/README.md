# When the hospital's system fails in the middle of a booking

`proxy.py` sits between Vocura and the hospital's API and breaks the connection on demand. `run.py` books visits
through it, as the voice line does, then compares both databases.

| Scenario | What breaks |
|---|---|
| `lost`, `lost_then_asks`, `lost_then_hangs_up` | The hospital makes the booking, but its answer never arrives. |
| `slow` | The answer is slow but does arrive. |
| `late`, `late_then_asks` | The booking is made a few seconds after Vocura stopped waiting. |
| `error`, `error_then_asks`, `error_then_hangs_up` | The hospital answers with an error and books nothing. |
| `down_at_the_yes`, `down_and_stays_down`, `down_from_the_start` | The hospital cannot be reached: for a moment, for the rest of the call, or from the beginning. |
| `taken_meanwhile` | Someone at the hospital's own desk takes the time first. |

A run fails if there are ever two visits, a "confirmed" without a visit, a visit nobody told the caller about, or two
records that disagree.

Both files need only the API image and a throwaway hospital (never a live one). Start the proxy on the test network,
start the API with `HOSPITAL_API_URL=http://<proxy>:8100` and its own empty database, then inside the API container:

```sh
python run.py                       # every scenario
python run.py lost_then_asks --out result.json
```

`services/api/test_booking_check.py` covers the same rules without containers and runs with the normal tests.
