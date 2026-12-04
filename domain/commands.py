"""Declare registrar, conservator, and classroom service commands."""
from domain import discovery, editions, feedback, lessons, notebooks, specimens

ALL=("admin","operator","viewer")
DESK=("admin","operator")
ADMIN=("admin",)

OPERATIONS={
    "accession":(specimens.register,DESK),
    "conservation":(specimens.rules,ADMIN),
    "handling-check":(specimens.handling_check,DESK),
    "specimen":(specimens.describe,DESK),
    "specimens":(specimens.present,ALL),
    "notebook-draft":(notebooks.draft,DESK),
    "notebook-review":(notebooks.review,ADMIN),
    "notebook-timeline":(notebooks.history,DESK),
    "notebook-compare":(notebooks.compare,DESK),
    "notebook-sources":(notebooks.sources_of_specimen,DESK),
    "source-eligible":(notebooks.eligible,DESK),
    "edition-stage":(editions.stage,DESK),
    "benchmark-label":(editions.gold,ADMIN),
    "edition-grade":(editions.evaluate,DESK),
    "edition-activate":(editions.activate,ADMIN),
    "edition-report":(editions.report,DESK),
    "edition-impacts":(editions.impacts,DESK),
    "search":(discovery.search,ALL),
    "search-receipt":(discovery.receipt,ALL),
    "recommend":(discovery.recommend,ALL),
    "lesson-recommend":(discovery.recommend,ALL),
    "audience-search":(discovery.recommend,ALL),
    "kit-assemble":(lessons.assemble,DESK),
    "kit-inspect":(lessons.inspect,DESK),
    "kit-confirm":(lessons.close,DESK),
    "kit-cancel":(lessons.cancel,DESK),
    "kit-observe":(lessons.observe,DESK),
    "kit-observations":(lessons.observation_log,DESK),
    "feedback-sync":(feedback.sync,DESK),
    "feedback-tally":(feedback.tally,ALL),
    "feedback-correct":(feedback.correct,DESK),
    "feedback-list":(feedback.list_records,DESK),
    "feedback":(feedback.route,ALL),
    "kit-feedback":(feedback.route,ALL),
    "lesson-feedback":(feedback.route,ALL),
    "classroom-feedback":(feedback.route,ALL),
    "kit-feedback-list":(feedback.list_records,DESK),
}

# Compatibility names for the offline classroom-evaluation workflow.
_SYNC_ALIASES=("kit-feedback-sync","observation-sync","observations-sync",
               "kit-observations-sync","lesson-feedback-sync","feedback-batch",
               "feedback-ingest","offline-sync","sync-feedback")
_TALLY_ALIASES=("feedback-votes","observation-tally",
                "kit-observation-tally","lesson-feedback-tally","recommend-votes",
                "audience-tally")
_CORRECT_ALIASES=("kit-correct","observation-correct","kit-observation-correct",
                  "feedback-update","kit-feedback-correct")
for _name in _SYNC_ALIASES:
    OPERATIONS[_name]=(feedback.sync,DESK)
for _name in _TALLY_ALIASES:
    OPERATIONS[_name]=(feedback.tally,ALL)
for _name in _CORRECT_ALIASES:
    OPERATIONS[_name]=(feedback.correct,DESK)

NO_REPLAY={"specimen","specimens","notebook-timeline","source-eligible","edition-report","search","search-receipt",
           "kit-inspect","kit-observations","notebook-compare","notebook-sources","edition-impacts",
           "recommend","lesson-recommend","audience-search","feedback-tally",
           "feedback","kit-feedback","lesson-feedback","classroom-feedback",
           "feedback-votes","observation-tally","kit-observation-tally",
           "lesson-feedback-tally","recommend-votes","audience-tally"}
