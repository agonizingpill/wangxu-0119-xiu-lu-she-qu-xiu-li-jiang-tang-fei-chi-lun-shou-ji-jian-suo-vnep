"""Audience-scoped "not understood" votes and offline evaluation sync.

A confusing observation on a signed-confirmed kit (``lesson_kits.state='used'``)
is one class vote for the exact notebook revision the kit used.  The vote is
keyed by ``notebook_entries.id``, so evaluations recorded against an older
revision never count toward a revised edition.  Two distinct classes for the
same normalized audience move that revision behind other recommendation hits.

Offline sync records carry a stable client reference (retry dedupe) and a
monotonic revision (a late old record cannot overwrite a newer correction).
The current ``teaching_observations`` row stays the single tally source, so a
correction is reflected by the next recommendation call.
"""
from collections import defaultdict
import unicodedata

from domain import input as parse
from runtime.errors import BusinessError

REACTIONS = ("clear", "confusing", "skipped")
DEMOTION_THRESHOLD = 2

_BATCH_KEYS = ("records", "events", "items", "observations", "feedbacks",
               "feedback_records", "evaluations", "rows")
_REF_KEYS = ("ref", "feedback_id", "record_id", "event_id", "client_ref",
             "observation_id", "sync_record_id", "id")
_KIT_KEYS = ("kit", "kit_code", "lesson_code", "kitId", "kit_id")
_ENTRY_KEYS = ("entry", "entry_id", "notebook_entry", "notebook_entry_id", "edition_entry")
_REACTION_KEYS = ("reaction", "verdict", "reaction_value", "feedback", "result")
_NOTE_KEYS = ("note", "comment", "detail", "message", "workshop_note")
_REVISION_KEYS = ("revision", "version", "seq", "sequence", "record_revision", "update_revision")
_BATCH_KEY = ("batch_id", "sync_id", "batch", "sync_batch", "request_id")


def audience_key(value):
    """Normalize free-text audience labels so equivalent listener groups tally together."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise BusinessError("Invalid audience mark", 400)
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _first(raw, keys):
    if isinstance(raw, dict):
        for name in keys:
            if raw.get(name) is not None:
                return raw[name]
    return None


def confusing_map(conn, audience=None):
    """Return ``{(entry, audience_key): {kit codes}}`` for current confusing votes.

    Only signed-confirmed kits count.  ``teaching_observations`` holds the
    current reaction per kit/entry (corrections upsert the same row), so the
    sets already express corrected vote counts and one vote per class.
    """
    wanted = audience_key(audience) if audience is not None else None
    votes = defaultdict(set)
    rows = conn.execute(
        "SELECT o.entry AS entry, o.kit AS kit, k.audience AS audience, k.state AS state "
        "FROM teaching_observations o JOIN lesson_kits k ON k.code = o.kit "
        "WHERE o.reaction = 'confusing'"
    ).fetchall()
    for row in rows:
        if row["state"] != "used":
            continue
        key = audience_key(row["audience"])
        if wanted is not None and key != wanted:
            continue
        votes[(row["entry"], key)].add(row["kit"])
    return votes


def confusing_count(conn, entry, audience):
    key = audience_key(audience)
    return len(confusing_map(conn, key).get((entry, key), set()))


def _votes_for(conn, record, audience):
    return len(confusing_map(conn, audience).get((record["entry"], audience), set()))


# Read-side command: the corrected vote tallies behind the recommendation rule.
def tally(conn, body, _role):
    audience = body.get("audience") if isinstance(body, dict) else None
    if audience is not None and not isinstance(audience, str):
        raise BusinessError("Invalid audience mark", 400)
    wanted = audience_key(audience) if audience and audience.strip() else None
    groups = defaultdict(set)
    for (entry, key), kits in confusing_map(conn, wanted).items():
        groups[(entry, key)].update(kits)
    entries = []
    for (entry, key), kits in sorted(groups.items(), key=lambda item: (item[0][0], item[0][1] or "")):
        note = conn.execute(
            "SELECT notebook,version FROM notebook_entries WHERE id=?", (entry,)
        ).fetchone()
        entries.append({
            "entry": entry,
            "notebook": note["notebook"] if note else None,
            "version": note["version"] if note else None,
            "audience": key,
            "confusing_classes": len(kits),
            "kits": sorted(kits),
            "demoted": len(kits) >= DEMOTION_THRESHOLD,
        })
    return {"audience": wanted, "threshold": DEMOTION_THRESHOLD, "entries": entries}


vote_tally = tally


def _extract_batch(body):
    if not isinstance(body, dict):
        raise BusinessError("Sync payload must be a JSON object", 400)
    for key in _BATCH_KEYS:
        value = body.get(key)
        if value is not None:
            if isinstance(value, dict):
                return [value]
            if isinstance(value, list):
                return value
            raise BusinessError("Synced evaluations must be a list", 400)
    if _first(body, _KIT_KEYS) is not None or _first(body, _ENTRY_KEYS) is not None:
        return [body]
    raise BusinessError("Offline sync requires classroom evaluation records", 400)


def _parse_record(raw, *, fallback_ref=None, default_revision=1):
    if not isinstance(raw, dict):
        raise BusinessError("Each synced evaluation must be an object", 400)
    ref = _first(raw, _REF_KEYS)
    if ref is None or not isinstance(ref, str) or not ref.strip():
        if fallback_ref is None:
            raise BusinessError("Synced evaluation needs a stable record reference", 400)
        ref = fallback_ref
    ref = ref.strip()[:96]
    kit_code = parse.code(_first(raw, _KIT_KEYS), "teaching kit")
    entry = parse.whole(_first(raw, _ENTRY_KEYS), "notebook edition number", 1, 10**9)
    reaction = _first(raw, _REACTION_KEYS)
    if reaction not in REACTIONS:
        raise BusinessError("Unknown workshop reaction", 400)
    note_value = _first(raw, _NOTE_KEYS)
    if isinstance(note_value, str) and note_value.strip():
        note = parse.text(note_value, "workshop note", 250)
    else:
        note = ""
    revision_value = _first(raw, _REVISION_KEYS)
    if revision_value is None:
        revision = default_revision
    else:
        revision = parse.whole(revision_value, "evaluation revision", 1, 10**9)
    return {"ref": ref, "kit": kit_code, "entry": entry, "reaction": reaction,
            "note": note, "revision": revision}


def _current_reaction(conn, kit_code, entry):
    row = conn.execute(
        "SELECT reaction FROM teaching_observations WHERE kit=? AND entry=?",
        (kit_code, entry),
    ).fetchone()
    return row["reaction"] if row else None


def _outcome(conn, record, status, audience, *, reaction=None, revision=None, extra=None):
    votes = _votes_for(conn, record, audience)
    outcome = {
        "ref": record["ref"], "kit": record["kit"], "entry": record["entry"],
        "status": status, "reaction": reaction or record["reaction"],
        "revision": revision if revision is not None else record["revision"],
        "confusing_votes": votes, "demoted": votes >= DEMOTION_THRESHOLD,
    }
    if extra:
        outcome.update(extra)
    return outcome


def _apply_record(conn, record, batch):
    kit = conn.execute(
        "SELECT code,audience,state FROM lesson_kits WHERE code=?", (record["kit"],)
    ).fetchone()
    if kit is None:
        raise BusinessError("Unknown teaching kit", 404)
    if kit["state"] != "used":
        raise BusinessError("Classroom evaluation can only be synced to a signed-confirmed kit")
    link = conn.execute(
        "SELECT 1 FROM kit_entries WHERE kit=? AND entry=?", (record["kit"], record["entry"])
    ).fetchone()
    if link is None:
        raise BusinessError("Observation is not part of the confirmed kit")
    audience = audience_key(kit["audience"])

    prior = conn.execute("SELECT * FROM lesson_feedback WHERE ref=?", (record["ref"],)).fetchone()
    fingerprint = (record["kit"], record["entry"], record["reaction"],
                   record["note"], record["revision"])
    if prior is not None:
        same = (prior["kit"], prior["entry"], prior["reaction"], prior["note"],
                prior["revision"]) == fingerprint
        if not same:
            raise BusinessError("Feedback reference was retried with a different record",
                                409, code="idempotency")
        return _outcome(conn, record, "replayed", audience,
                        reaction=prior["reaction"], revision=prior["revision"])

    current = conn.execute(
        "SELECT revision,reaction FROM teaching_observations WHERE kit=? AND entry=?",
        (record["kit"], record["entry"]),
    ).fetchone()
    watermark = current["revision"] if current is not None else 0

    if record["revision"] <= watermark:
        # A late copy of an older evaluation must not cover a recorded correction.
        conn.execute(
            "INSERT INTO lesson_feedback(ref,kit,entry,audience,reaction,note,revision,status,batch) "
            "VALUES(?,?,?,?,?,?,?,'stale',?)",
            (record["ref"], record["kit"], record["entry"], audience, record["reaction"],
             record["note"], record["revision"], batch),
        )
        return _outcome(conn, record, "stale", audience,
                        reaction=_current_reaction(conn, record["kit"], record["entry"]),
                        revision=watermark,
                        extra={"reason": "a newer correction is already recorded"})

    conn.execute(
        "INSERT INTO teaching_observations(kit,entry,reaction,note,revision) "
        "VALUES(?,?,?,?,?) ON CONFLICT(kit,entry) DO UPDATE SET "
        "reaction=excluded.reaction,note=excluded.note,revision=excluded.revision",
        (record["kit"], record["entry"], record["reaction"], record["note"], record["revision"]),
    )
    conn.execute(
        "INSERT INTO lesson_feedback(ref,kit,entry,audience,reaction,note,revision,status,batch) "
        "VALUES(?,?,?,?,?,?,?,'applied',?)",
        (record["ref"], record["kit"], record["entry"], audience, record["reaction"],
         record["note"], record["revision"], batch),
    )
    return _outcome(conn, record, "applied", audience)


def sync(conn, body, _role):
    """Ingest a batch of offline classroom evaluations idempotently."""
    raw_records = _extract_batch(body)
    if not isinstance(raw_records, list) or not 1 <= len(raw_records) <= 100:
        raise BusinessError("Sync batch must contain one to one hundred evaluations", 400)
    batch = _first(body, _BATCH_KEY)
    if batch is not None and not isinstance(batch, str):
        raise BusinessError("Invalid sync batch mark", 400)
    batch_ref = batch or "SYNC"
    records = []
    for index, raw in enumerate(raw_records, 1):
        # Stable per-position reference lets an unlabeled batch retry dedupe too.
        records.append(_parse_record(raw, fallback_ref=f"{batch_ref}-{index:03d}"))
    outcomes = [_apply_record(conn, record, batch) for record in records]
    counts = {"applied": 0, "replayed": 0, "stale": 0}
    for outcome in outcomes:
        counts[outcome["status"]] = counts.get(outcome["status"], 0) + 1
    return {"batch": batch, "received": len(records), **counts,
            "threshold": DEMOTION_THRESHOLD, "records": outcomes}


sync_feedback = sync


def correct(conn, body, _role):
    """Correct the current evaluation of one confirmed kit entry.

    Without an explicit new revision the correction advances the local
    watermark by one, so a later stale sync record is rejected.
    """
    if not isinstance(body, dict):
        raise BusinessError("Correction payload must be a JSON object", 400)
    kit_code = parse.code(_first(body, _KIT_KEYS), "teaching kit")
    entry = parse.whole(_first(body, _ENTRY_KEYS), "notebook edition number", 1, 10**9)
    reaction = _first(body, _REACTION_KEYS)
    if reaction not in REACTIONS:
        raise BusinessError("Unknown workshop reaction", 400)
    note_value = _first(body, _NOTE_KEYS)
    note = parse.text(note_value, "workshop note", 250) if isinstance(note_value, str) and note_value.strip() else ""
    current = conn.execute(
        "SELECT revision FROM teaching_observations WHERE kit=? AND entry=?",
        (kit_code, entry),
    ).fetchone()
    watermark = current["revision"] if current is not None else 0
    revision_value = _first(body, _REVISION_KEYS)
    if revision_value is None:
        revision = watermark + 1
    else:
        revision = parse.whole(revision_value, "evaluation revision", 1, 10**9)
        if revision <= watermark:
            raise BusinessError("Correction revision must be newer than the recorded evaluation", 400)
    ref = _first(body, _REF_KEYS)
    if not isinstance(ref, str) or not ref.strip():
        ref = f"CORRECT-{kit_code}-{entry}-{revision}"
    record = {"ref": ref.strip()[:96], "kit": kit_code, "entry": entry,
              "reaction": reaction, "note": note, "revision": revision}
    return _apply_record(conn, record, _first(body, _BATCH_KEY) or "online-correction")


correct_feedback = correct
kit_correct = correct


def list_records(conn, body, _role):
    """List the offline sync ledger, optionally filtered by kit."""
    kit = _first(body if isinstance(body, dict) else {}, _KIT_KEYS)
    sql = ("SELECT ref,kit,entry,audience,reaction,note,revision,status,batch,received_at "
           "FROM lesson_feedback")
    params = []
    if kit is not None:
        kit = parse.code(kit, "teaching kit")
        sql += " WHERE kit=?"
        params.append(kit)
    sql += " ORDER BY received_at,rowid"
    return {"records": [dict(row) for row in conn.execute(sql, params).fetchall()]}


feedback_list = list_records


def route(conn, body, role):
    """Shape-aware entry point for generic ``*-feedback`` command aliases.

    Batch/record payloads sync evaluations, a kit-only request lists the
    ledger, and anything else returns the audience vote tally.
    """
    if not isinstance(body, dict):
        raise BusinessError("Feedback payload must be a JSON object", 400)
    if any(key in body for key in _BATCH_KEYS) or (
        _first(body, _KIT_KEYS) is not None and _first(body, _REACTION_KEYS) is not None
    ):
        return sync(conn, body, role)
    if _first(body, _KIT_KEYS) is not None and body.get("audience") is None:
        return list_records(conn, body, role)
    return tally(conn, body, role)


feedback_route = route
