"""Audience-scoped confusing votes, offline sync, corrections and retries."""
from runtime.errors import BusinessError
from tests.workshop import WorkshopCase


class FeedbackVoteTests(WorkshopCase):
    def _mill_entry(self):
        return self.query("GEAR-MILL")["matches"][0]["entry"]

    def _confirmed_kit_with_confusing(self, code, audience, entry=None, reaction="confusing",
                                      note="Learners could not follow the tooth ratio",
                                      witness=None):
        entry = entry or self._mill_entry()
        receipt = self.query("GEAR-MILL")
        self.make_kit(receipt, code=code, audience=audience, entries=[entry])
        self.call("kit-confirm", {"kit": code, "teacher": "A Li",
                                  "witness": witness or f"WIT-{code}"})
        self.call("kit-observe", {"kit": code, "entry": entry, "reaction": reaction, "note": note})
        return entry

    def test_two_confusing_classes_same_audience_demote_version(self):
        entry = self._mill_entry()
        self.assertEqual([m["serial"] for m in self.query("spur")["matches"]],
                         ["GEAR-MILL", "GEAR-FAN"])
        self._confirmed_kit_with_confusing("KIT-A", "Repair seminar", entry)
        self._confirmed_kit_with_confusing("KIT-B", "Repair seminar", entry)

        ranked = self.query("spur", audience="Repair seminar")
        self.assertEqual([m["serial"] for m in ranked["matches"]], ["GEAR-FAN", "GEAR-MILL"])
        mill = ranked["matches"][1]
        self.assertEqual((mill["entry"], mill["version"]), (entry, 1))
        self.assertEqual(mill["confusing_votes"], 2)
        self.assertTrue(mill["demoted"])
        self.assertFalse(ranked["matches"][0]["demoted"])
        self.assertEqual(ranked["audience"], "Repair seminar")
        self.assertEqual(ranked["demotion_threshold"], 2)

        # No audience scope keeps the historical relevance order exactly.
        plain = self.query("spur")
        self.assertEqual([m["serial"] for m in plain["matches"]], ["GEAR-MILL", "GEAR-FAN"])
        self.assertEqual(plain["matches"][0]["confusing_votes"], 0)
        self.assertFalse(plain["matches"][0]["demoted"])

        # Another listener group has no two votes of its own.
        other = self.query("spur", audience="Children workshop")
        self.assertEqual([m["serial"] for m in other["matches"]], ["GEAR-MILL", "GEAR-FAN"])

        # Audience labels normalize across case and surrounding whitespace.
        folded = self.query("spur", audience="  repair SEMINAR ")
        self.assertEqual([m["serial"] for m in folded["matches"]], ["GEAR-FAN", "GEAR-MILL"])

        tally = self.call("feedback-tally", {"audience": "Repair seminar"})
        self.assertEqual(tally["entries"], [{
            "entry": entry, "notebook": "NOTE-MILL", "version": 1,
            "audience": "repair seminar", "confusing_classes": 2,
            "kits": ["KIT-A", "KIT-B"], "demoted": True,
        }])

    def test_single_class_or_split_audiences_do_not_demote(self):
        entry = self._mill_entry()
        self._confirmed_kit_with_confusing("KIT-A", "Repair seminar", entry)
        one = self.query("spur", audience="Repair seminar")
        self.assertEqual([m["serial"] for m in one["matches"]], ["GEAR-MILL", "GEAR-FAN"])
        self.assertEqual(one["matches"][0]["confusing_votes"], 1)
        self.assertFalse(one["matches"][0]["demoted"])

        # A second class for a different audience does not add a vote here.
        self._confirmed_kit_with_confusing("KIT-C", "Youth club", entry)
        for audience, expected in (("Repair seminar", ["GEAR-MILL", "GEAR-FAN"]),
                                   ("Youth club", ["GEAR-MILL", "GEAR-FAN"])):
            result = self.query("spur", audience=audience)
            self.assertEqual([m["serial"] for m in result["matches"]], expected)
            self.assertEqual(result["matches"][0]["confusing_votes"], 1)

    def test_each_class_counts_once_even_with_repeated_records(self):
        entry = self._mill_entry()
        self._confirmed_kit_with_confusing("KIT-A", "Repair seminar", entry)
        # Re-recording the same kit/entry corrects in place, never adds a class.
        self.call("kit-observe", {"kit": "KIT-A", "entry": entry, "reaction": "confusing",
                                  "note": "Still unclear on retry"})
        tally = self.call("feedback-tally", {"audience": "Repair seminar"})
        self.assertEqual(tally["entries"][0]["confusing_classes"], 1)
        self.assertEqual(tally["entries"][0]["kits"], ["KIT-A"])

    def test_old_evaluations_do_not_count_toward_revised_version(self):
        entry_v1 = self._mill_entry()
        self._confirmed_kit_with_confusing("KIT-A", "Repair seminar", entry_v1)
        self._confirmed_kit_with_confusing("KIT-B", "Repair seminar", entry_v1)
        self.assertEqual(
            [m["serial"] for m in self.query("spur", audience="Repair seminar")["matches"]],
            ["GEAR-FAN", "GEAR-MILL"])

        revised = self.rewrite()
        self.assertEqual(revised["version"], 2)
        self.review(revised["id"])
        self.draft_edition()
        self.grade()
        self.activate()

        current = self.query("GEAR-MILL", audience="Repair seminar")["matches"][0]
        self.assertEqual((current["entry"], current["version"], current["line"]),
                         (revised["id"], 2, 11))
        self.assertEqual(current["confusing_votes"], 0)
        self.assertFalse(current["demoted"])
        reordered = self.query("spur", audience="Repair seminar")
        self.assertEqual([m["serial"] for m in reordered["matches"]],
                         ["GEAR-MILL", "GEAR-FAN"])
        self.assertEqual(reordered["matches"][0]["entry"], revised["id"])

        tally = self.call("feedback-tally", {"audience": "Repair seminar"})
        self.assertEqual([row["entry"] for row in tally["entries"]], [entry_v1])
        self.assertEqual(tally["entries"][0]["confusing_classes"], 2)


class OfflineSyncTests(WorkshopCase):
    def _confirmed_kit(self, code="KIT-SYNC", audience="Field workshop", entry=None):
        entry = entry or self.query("GEAR-MILL")["matches"][0]["entry"]
        self.make_kit(self.query("GEAR-MILL"), code=code, audience=audience, entries=[entry])
        self.call("kit-confirm", {"kit": code, "teacher": "Field teacher", "witness": f"WIT-{code}"})
        return entry

    def _sync(self, records, **extra):
        body = {"batch_id": "BATCH-1", "records": records, **extra}
        return self.call("feedback-sync", body)

    def test_sync_backfills_original_kit_and_retry_does_not_double_count(self):
        entry = self._confirmed_kit()
        record = {"ref": "FB-1", "kit": "KIT-SYNC", "entry": entry,
                  "reaction": "confusing", "note": "Synced from offline tablet", "revision": 1}
        first = self._sync([record])
        self.assertEqual((first["received"], first["applied"], first["replayed"], first["stale"]),
                         (1, 1, 0, 0))
        self.assertEqual(first["records"][0]["status"], "applied")
        self.assertEqual(first["records"][0]["confusing_votes"], 1)

        log = self.call("kit-observations", {"kit": "KIT-SYNC"})
        self.assertEqual(len(log["observations"]), 1)
        self.assertEqual(log["observations"][0],
                         {"entry": entry, "reaction": "confusing",
                          "note": "Synced from offline tablet"})

        # Identical retry without a transport key dedupes on the stable reference.
        retry = self._sync([record])
        self.assertEqual((retry["applied"], retry["replayed"], retry["stale"]), (0, 1, 0))
        self.assertEqual(self.call("kit-observations", {"kit": "KIT-SYNC"})["observations"],
                         log["observations"])
        tally = self.call("feedback-tally", {"audience": "Field workshop"})
        self.assertEqual(tally["entries"][0]["confusing_classes"], 1)

        # A reused transport idempotency key returns the stored outcome verbatim.
        keyed_entry = self.query("GEAR-MILL")["matches"][0]["entry"]
        self.make_kit(self.query("GEAR-MILL"), code="KIT-KEY",
                      audience="Keyed workshop", entries=[keyed_entry])
        self.call("kit-confirm", {"kit": "KIT-KEY", "teacher": "T", "witness": "WIT-KEY"})
        keyed_body = {"batch_id": "BATCH-KEY", "records": [
            {"ref": "FB-KEY", "kit": "KIT-KEY", "entry": keyed_entry,
             "reaction": "confusing", "note": "keyed retry", "revision": 1}]}
        first_keyed = self.call("feedback-sync", keyed_body, "operator", "sync-key-1")
        self.assertEqual(first_keyed["applied"], 1)
        second_keyed = self.call("feedback-sync", keyed_body, "operator", "sync-key-1")
        self.assertEqual(second_keyed, first_keyed)
        ledger = self.call("feedback-list", {"kit": "KIT-KEY"})
        self.assertEqual([row["ref"] for row in ledger["records"]], ["FB-KEY"])

    def test_synced_votes_drive_next_recommendation(self):
        entry = self._confirmed_kit("KIT-S1", "Field workshop")
        self._confirmed_kit("KIT-S2", "Field workshop")
        self._sync([{"ref": "FB-S1", "kit": "KIT-S1", "entry": entry,
                     "reaction": "confusing", "note": "offline one", "revision": 1}])
        self._sync([{"ref": "FB-S2", "kit": "KIT-S2", "entry": entry,
                     "reaction": "confusing", "note": "offline two", "revision": 1}])
        ranked = self.query("spur", audience="Field workshop")
        self.assertEqual([m["serial"] for m in ranked["matches"]], ["GEAR-FAN", "GEAR-MILL"])
        self.assertEqual(ranked["matches"][1]["confusing_votes"], 2)

    def test_correction_updates_votes_and_stale_old_record_cannot_cover_it(self):
        entry = self._confirmed_kit("KIT-C1", "Repair seminar")
        self._confirmed_kit("KIT-C2", "Repair seminar")
        self._sync([{"ref": "FB-C1-OLD", "kit": "KIT-C1", "entry": entry,
                     "reaction": "confusing", "note": "First reading", "revision": 1}])
        self._sync([{"ref": "FB-C2", "kit": "KIT-C2", "entry": entry,
                     "reaction": "confusing", "note": "Second class", "revision": 1}])
        self.assertEqual(
            [m["serial"] for m in self.query("spur", audience="Repair seminar")["matches"]],
            ["GEAR-FAN", "GEAR-MILL"])

        # The KIT-C1 evaluation is corrected to clear with a newer revision.
        corrected = self._sync([{"ref": "FB-C1-NEW", "kit": "KIT-C1", "entry": entry,
                                 "reaction": "clear", "note": "Reworked example clarified it",
                                 "revision": 2}])
        self.assertEqual(corrected["records"][0]["status"], "applied")
        self.assertEqual(corrected["records"][0]["confusing_votes"], 1)
        log = self.call("kit-observations", {"kit": "KIT-C1"})
        self.assertEqual(log["observations"][0]["reaction"], "clear")
        self.assertEqual(log["observations"][0]["note"], "Reworked example clarified it")

        ranked = self.query("spur", audience="Repair seminar")
        self.assertEqual([m["serial"] for m in ranked["matches"]], ["GEAR-MILL", "GEAR-FAN"])
        mill = ranked["matches"][0]
        self.assertEqual(mill["confusing_votes"], 1)
        self.assertFalse(mill["demoted"])

        # A late copy of the old confusing record (new reference, older revision) is refused.
        stale = self._sync([{"ref": "FB-C1-LATE-OLD", "kit": "KIT-C1", "entry": entry,
                             "reaction": "confusing", "note": "Late offline old copy",
                             "revision": 1}])
        self.assertEqual(stale["records"][0]["status"], "stale")
        self.assertEqual(stale["records"][0]["reaction"], "clear")
        self.assertEqual(self.call("kit-observations", {"kit": "KIT-C1"})["observations"][0][
                             "reaction"], "clear")
        self.assertEqual(
            [m["serial"] for m in self.query("spur", audience="Repair seminar")["matches"]],
            ["GEAR-MILL", "GEAR-FAN"])

        # Retrying the original reference only replays; it never restores the old verdict.
        replay = self._sync([{"ref": "FB-C1-OLD", "kit": "KIT-C1", "entry": entry,
                             "reaction": "confusing", "note": "First reading", "revision": 1}])
        self.assertEqual(replay["records"][0]["status"], "replayed")
        self.assertEqual(self.call("kit-observations", {"kit": "KIT-C1"})["observations"][0][
                             "reaction"], "clear")

        ledger = self.call("feedback-list", {"kit": "KIT-C1"})
        statuses = {row["ref"]: row["status"] for row in ledger["records"]}
        self.assertEqual(statuses, {"FB-C1-OLD": "applied", "FB-C1-NEW": "applied",
                                     "FB-C1-LATE-OLD": "stale"})

    def test_dedicated_correct_command_then_stale_sync_is_rejected(self):
        entry = self._confirmed_kit("KIT-D", "Workshop group")
        self._sync([{"ref": "FB-D1", "kit": "KIT-D", "entry": entry,
                     "reaction": "confusing", "note": "Hard", "revision": 1}])
        fixed = self.call("feedback-correct",
                          {"kit": "KIT-D", "entry": entry, "reaction": "clear",
                           "note": "Teacher re-explained"})
        self.assertEqual(fixed["status"], "applied")
        self.assertEqual(fixed["revision"], 2)
        stale = self.call("feedback-sync",
                          {"records": [{"ref": "FB-D-OLD", "kit": "KIT-D", "entry": entry,
                                        "reaction": "confusing", "revision": 1}]})
        self.assertEqual(stale["records"][0]["status"], "stale")
        self.assertEqual(self.call("kit-observations", {"kit": "KIT-D"})["observations"][0][
                             "reaction"], "clear")

    def test_sync_validation_requires_confirmed_kit_and_its_entry(self):
        entry = self.query("GEAR-MILL")["matches"][0]["entry"]
        self.make_kit(self.query("GEAR-MILL"), code="KIT-OPEN", audience="Demo audience")
        with self.assertRaisesRegex(BusinessError, "signed-confirmed"):
            self._sync([{"ref": "FB-X1", "kit": "KIT-OPEN", "entry": entry,
                         "reaction": "confusing"}])
        with self.assertRaisesRegex(BusinessError, "Unknown teaching kit"):
            self._sync([{"ref": "FB-X2", "kit": "KIT-NOPE", "entry": entry,
                         "reaction": "confusing"}])
        self.call("kit-confirm", {"kit": "KIT-OPEN", "teacher": "T", "witness": "WIT-OPEN"})
        with self.assertRaisesRegex(BusinessError, "not part of the confirmed kit"):
            self._sync([{"ref": "FB-X3", "kit": "KIT-OPEN", "entry": 999999,
                         "reaction": "confusing"}])
        with self.assertRaisesRegex(BusinessError, "Unknown workshop reaction"):
            self._sync([{"ref": "FB-X4", "kit": "KIT-OPEN", "entry": entry,
                         "reaction": "maybe"}])
        # The failed batches rolled back; no ledger rows or observations leaked.
        self.assertEqual(self.call("feedback-list", {"kit": "KIT-OPEN"})["records"], [])
        self.assertEqual(self.call("kit-observations", {"kit": "KIT-OPEN"})["observations"], [])

    def test_batch_retry_counts_each_class_once_and_same_batch_correction_wins(self):
        entry = self._confirmed_kit("KIT-B1", "Batch audience")
        self._confirmed_kit("KIT-B2", "Batch audience")
        batch = {"batch_id": "BATCH-DUP", "records": [
            {"ref": "FB-B1", "kit": "KIT-B1", "entry": entry,
             "reaction": "confusing", "note": "b1", "revision": 1},
            {"ref": "FB-B2", "kit": "KIT-B2", "entry": entry,
             "reaction": "confusing", "note": "b2", "revision": 1}]}
        first = self.call("feedback-sync", batch)
        self.assertEqual(first["applied"], 2)
        retry = self.call("feedback-sync", batch)
        self.assertEqual(retry["replayed"], 2)
        tally = self.call("feedback-tally", {"audience": "Batch audience"})
        self.assertEqual(tally["entries"][0]["confusing_classes"], 2)
        self.assertEqual([m["serial"] for m in
                          self.query("spur", audience="Batch audience")["matches"]],
                         ["GEAR-FAN", "GEAR-MILL"])

        # A batch carrying the original and its correction in order ends clear.
        corrected = self.call("feedback-sync", {"records": [
            {"ref": "FB-B1-OLD2", "kit": "KIT-B1", "entry": entry,
             "reaction": "confusing", "note": "again", "revision": 1},
            {"ref": "FB-B1-NEW2", "kit": "KIT-B1", "entry": entry,
             "reaction": "clear", "note": "fixed in same batch", "revision": 2}]})
        statuses = [row["status"] for row in corrected["records"]]
        self.assertEqual(statuses, ["stale", "applied"])
        self.assertEqual(self.call("kit-observations", {"kit": "KIT-B1"})["observations"][0][
                             "reaction"], "clear")

    def test_alias_commands_share_the_sync_and_tally_behavior(self):
        entry = self._confirmed_kit("KIT-ALIAS", "Alias audience")
        result = self.call("kit-feedback-sync",
                           {"records": [{"id": "FB-ALIAS", "kit_code": "KIT-ALIAS",
                                         "entry_id": entry, "verdict": "confusing",
                                         "comment": "alias payload", "version": 1}]})
        self.assertEqual(result["applied"], 1)
        tally = self.call("observation-tally", {"audience": "Alias audience"})
        self.assertEqual(tally["entries"][0]["confusing_classes"], 1)
        recommend = self.call("lesson-recommend",
                              {"query": "spur", "audience": "Alias audience"}, "viewer")
        self.assertEqual(recommend["matches"][0]["entry"], entry)
        # Generic router aliases answer tally and ledger shapes too.
        routed_tally = self.call("kit-feedback", {"audience": "Alias audience"})
        self.assertEqual(routed_tally["entries"][0]["kits"], ["KIT-ALIAS"])
        routed_list = self.call("kit-feedback", {"kit": "KIT-ALIAS"})
        self.assertEqual([r["ref"] for r in routed_list["records"]], ["FB-ALIAS"])


class RegressionSurfaceTests(WorkshopCase):
    def test_specimen_number_lookup_and_edition_benchmark_still_work_with_votes(self):
        entry = self.query("GEAR-MILL")["matches"][0]["entry"]
        for code, witness in (("KIT-R1", "WIT-R1"), ("KIT-R2", "WIT-R2")):
            self.make_kit(self.query("GEAR-MILL"), code=code, audience="Seminar", entries=[entry])
            self.call("kit-confirm", {"kit": code, "teacher": "T", "witness": witness})
            self.call("kit-observe", {"kit": code, "entry": entry,
                                      "reaction": "confusing", "note": "unclear"})

        exact = self.query("gear-fan", audience="Seminar")
        self.assertEqual([m["serial"] for m in exact["matches"]], ["GEAR-FAN"])
        mill = self.query("GEAR-MILL", audience="Seminar")
        self.assertEqual([m["serial"] for m in mill["matches"]], ["GEAR-MILL"])
        self.assertEqual(mill["matches"][0]["confusing_votes"], 2)

        # Release benchmark grading is audience-free and unchanged.
        self.draft_edition("ED-REG")
        evaluation = self.grade("ED-REG")
        self.assertEqual(evaluation["edition"]["mean_rr"], 1)
        self.assertEqual(len(evaluation["benchmark"]), 4)
        self.assertEqual(self.activate("ED-REG")["state"], "active")
        self.assertEqual(self.query()["edition"], "ED-REG")
