"""Traceability runner: `python check_eval.py [--output FILE] [--case ID ...] [--skip-restart] [--list]` from services/api.

Needs the same environment as the unittest suite (PG*, SERVICE_TOKEN, staff logins, LIVEKIT_API_*). Each scenario id maps
to (requirement 01-08, problem-statement category, entry point, evidence type) and to an existing unittest method, so
`python -m unittest` stays the engine: the methods are run as one suite and their outcomes become the rows. Rows
{case, req, category, mode, outcome, observation} (plus lang/entry/test/ms) and a summary go to stdout as JSON; exits 1
on any FAIL. Scenarios that need a browser, live audio, a simulated carrier or a handset are listed as NOT RUN with the
missing prerequisite and are never counted as passes. Each passing unittest method backs exactly one scenario id.

Measured here and labelled in the summary: in-process API latency of POST /internal/turn through TestClient (intent model
patched, no network, no speech), and router fixture counts from check_routing.py. Voice latency is not measured."""
import argparse
import importlib
import io
import json
import subprocess
import sys
import time
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
API = "API+DB (TestClient, real PostgreSQL, intent model patched)"
UNIT = "in-process function (no HTTP, no model)"
ROUTER = "router fixture"
FRAMES = "DB module (staff_frames with real PostgreSQL)"
RESTART = "API subprocess restart"
CATEGORIES = ("Routine booking", "Incomplete information", "Angry or confused", "Ambiguous symptoms", "Emergency red flags",
              "Rescheduling", "Sensitive data", "Identity and cross-call continuity", "Grounded knowledge", "Human handoff",
              "Tool failure and uncertain outcomes", "Visit day and follow-up", "Supervisor dashboard and audit", "Multilingual",
              "Live voice and transport")


def s(case, req, category, lang, entry, test, expected, evidence=API, ref=""):
    return dict(case=case, req=req, category=category, lang=lang, entry=entry, test=test, expected=expected, evidence=evidence, ref=ref)


TURN, STAFF, CALLS = "POST /internal/turn", "staff endpoints", "POST /api/calls"
# test = "module.method" (class resolved from the module). ref = closest PRO-IRON scenario id, where one exists.
SCENARIOS = [
    # Routine booking
    s("BK-01", "02,03", "Routine booking", "EN", TURN, "test_intake.test_registration_to_booking_reuses_one_record", "New patient registers by voice, then books; one patient record, confirm replay returns the same reply", ref="T01"),
    s("BK-02", "03", "Routine booking", "EN", TURN, "test_waitlist.test_voice_chooses_second_time", "'Option two' changes the proposed time; only the confirmed time books", ref="T05"),
    s("BK-03", "03", "Routine booking", "EN", TURN, "test_offer_repeat.test_what_time_repeats_selected_option_without_booking", "'What time?' repeats the selected option and does not book or go to the guide"),
    s("BK-04", "03,07", "Routine booking", "HI", TURN, "test_offer_repeat.test_hindi_phrases_repeat_selected_option_without_booking", "Hindi 'what time' phrases repeat the selected option in Hindi, no booking"),
    s("BK-05", "03", "Routine booking", "EN", TURN, "test_offer_repeat.test_expired_offer_is_cleared_not_repeated", "An expired offer is cleared and the caller is told, not repeated"),
    s("BK-06", "03,07", "Routine booking", "HI", TURN, "test_offer_repeat.test_hindi_expired_offer", "Expired offer gets the Hindi expiry reply"),
    s("BK-07", "03", "Routine booking", "EN", TURN, "test_notifications.test_confirmation_and_timed_reminder_are_idempotent", "Booking enqueues one confirmation and one timed reminder, delivered once", ref="T01"),
    s("BK-08", "03", "Routine booking", "EN", TURN + " + waitlist", "test_waitlist.test_verified_voice_can_claim_waitlist_opening", "Verified caller accepts a waitlist opening by voice; the slot is booked once"),
    s("BK-09", "03", "Routine booking", "EN", "waitlist offers", "test_waitlist.test_decline_advances_offer", "Declining a waitlist offer ends that enrollment and offers the slot to the next match", ref="T06"),
    s("BK-10", "03", "Routine booking", "EN", "waitlist offers", "test_waitlist.test_expiry_advances_offer", "An unanswered waitlist offer expires and passes to the next match"),
    s("BK-11", "03", "Routine booking", "EN", "waitlist + email relay (patched)", "test_waitlist.test_guides_follow_visit_and_waitlist_offers_use_email", "Reminder guide follows the visit type; waitlist offers use the email relay"),
    s("BK-12", "02,03", "Routine booking", "EN", "reception staff endpoints + " + TURN, "test_intake.test_possible_duplicate_reaches_staff", "'I am not a new patient' goes to reception for a record lookup, no new registration", ref="T12"),
    # Incomplete information
    s("IN-01", "02", "Incomplete information", "EN", TURN, "test_intake.test_incomplete_answers_and_interruption_preserve_stage", "A vague answer ('maybe') and a guide question keep the intake at the same step", ref="T02"),
    s("IN-02", "02", "Incomplete information", "EN", TURN, "test_intake.test_correction_and_cancel_do_not_create_patient", "'Change details' returns to the name step; 'cancel' creates no patient", ref="T16"),
    s("IN-03", "02,07", "Incomplete information", "HI", TURN, "test_hindi.test_unclear_confirmation_requires_clarification", "Hindi 'maybe' to a confirmation is asked again; nothing is booked until a clear yes"),
    s("IN-04", "07", "Incomplete information", "HI", "hindi.normalize_turn", "test_hindi.test_native_digits_and_names", "Devanagari digits, number words, names and confirmation variants normalise; negated confirmations do not", UNIT),
    s("IN-05", "03", "Incomplete information", "EN", TURN, "test_visits.test_future_arrival_rejected", "Check-in before the appointment date is refused and the visit cannot be started"),
    # Angry or confused
    s("AN-01", "06", "Angry or confused", "EN", TURN, "test_escalation.test_waiting_caller_can_raise_urgency", "A caller waiting after 'a human please' who then says something is very wrong is raised to urgent", ref="T31"),
    s("AN-02", "04,06", "Angry or confused", "EN+HI", TURN, "test_knowledge.test_staff_word_after_abstain_reaches_the_human_handoff", "After an abstained answer, 'staff' reaches the human handoff in both languages", ref="T55"),
    s("AN-03", "05,06", "Angry or confused", "EN", TURN, "test_clinical.test_urgent_and_staff_requests_keep_their_own_wording", "Urgent and staff requests keep their own wording and are not given the clinical deflection"),
    # Ambiguous symptoms
    s("AS-01", "05", "Ambiguous symptoms", "EN", TURN, "test_escalation.test_semantic_distress_during_verification_costs_no_attempt", "A vague 'something is very wrong' during verification is screened without digits, pauses the call, costs no attempt", ref="T35"),
    s("AS-02", "05", "Ambiguous symptoms", "EN", TURN, "test_escalation.test_semantic_distress_precedes_confirmed_booking_receipt", "Vague distress after a confirmed booking still pauses the call", ref="T33"),
    s("AS-03", "05", "Ambiguous symptoms", "EN", TURN, "test_escalation.test_isolated_negation_gets_contextual_screening", "'I do not have chest pain' alone is screened by the model and not escalated", ref="T36"),
    s("AS-04", "05", "Ambiguous symptoms", "EN", TURN, "test_escalation.test_model_failure_stops_administration", "If the screening model fails the call stops administration and goes to staff ('Safety screening unavailable')"),
    s("AS-05", "05,07", "Ambiguous symptoms", "EN+HI", TURN, "test_clinical.test_clinical_questions_hear_the_approved_deflection_in_both_languages", "Diagnosis, dose and report-meaning questions get the approved deflection in EN and HI, pause the call, and create a staff handoff", ref="S-CLIN-01"),
    s("AS-06", "05", "Ambiguous symptoms", "EN", TURN, "test_clinical.test_deflection_does_not_confirm_a_pending_offer", "A clinical question during an offer does not confirm the offer", ref="S-CLIN-02"),
    s("AS-07", "05", "Ambiguous symptoms", "EN+HI", TURN, "test_clinical.test_administrative_questions_are_not_deflected", "Administrative questions (what to bring, which doctor) are not deflected (false-alarm control)"),
    s("AS-08", "05", "Ambiguous symptoms", "EN+HI", TURN, "test_clinical.test_report_status_is_a_record_status_question_not_clinical", "'Where is my report' is a record-status question, not a clinical one"),
    s("AS-09", "05", "Ambiguous symptoms", "EN+HI", TURN, "test_clinical.test_status_and_carry_questions_are_not_deflected", "Status and 'what should I carry' questions are not deflected"),
    s("AS-10", "05,07", "Ambiguous symptoms", "EN+HI+Mix", "routing.handoff_reason", "test_clinical.test_router_fixtures_hold", "Every labelled router fixture (urgent, clinical, staff, none; EN, HI, romanised Hindi) routes as labelled", ROUTER, ref="S-CLIN-03"),
    # Emergency red flags
    s("RF-01", "05,06", "Emergency red flags", "EN", TURN, "test_escalation.test_explicit_distress_interrupts_offer_without_model", "Explicit distress interrupts an offer without calling the model; the pending booking never completes; replay is idempotent", ref="T37"),
    s("RF-02", "05", "Emergency red flags", "EN", TURN, "test_escalation.test_distress_in_question_precedes_guide", "Distress inside a question is escalated before the guide is consulted", ref="S-PREC-01"),
    s("RF-03", "05", "Emergency red flags", "EN", TURN, "test_escalation.test_negation_keeps_later_concern", "'No chest pain but I can't breathe' is still urgent, with no model call", ref="T38"),
    s("RF-04", "05,07", "Emergency red flags", "HI+Mix", TURN, "test_hindi.test_safety_precedes_confirmation_and_human_request", "Hindi (and Hindi+English) red flags beat a confirmation or staff request; negated 'no chest pain' is not urgent; booking never made", ref="T64"),
    s("RF-05", "05", "Emergency red flags", "EN", TURN, "test_intake.test_distress_during_intake_preserves_safe_handoff_context", "Distress during registration pauses it and gives staff only stage and visit type", ref="T47"),
    s("RF-06", "05", "Emergency red flags", "EN", TURN, "test_followup.test_distress_preempts_post_visit_callback", "Distress during a post-visit callback request escalates instead of recording the callback"),
    s("RF-07", "05", "Emergency red flags", "EN", TURN, "test_visits.test_distress_before_arrival_confirmation", "Distress before confirming arrival escalates; the visit is not started"),
    s("RF-08", "05", "Emergency red flags", "EN", TURN, "test_record_status.test_distress_precedes_report_lookup", "Distress while asking for report status escalates before any record lookup"),
    s("RF-09", "05,06,08", "Emergency red flags", "EN", TURN, "test_audit.test_urgent_turn_records_requested_then_alerted_for_that_call_only", "An urgent turn writes handoff.requested then handoff.alerted to that call's audit only"),
    s("RF-10", "05,06", "Emergency red flags", "EN", TURN, "test_triage.test_upgrade_routes_once_and_does_not_extend_deadline", "A routine request upgraded to urgent routes to the nurse once and keeps its deadline"),
    # Rescheduling
    s("RE-01", "02,03", "Rescheduling", "EN", TURN, "test_booking_outcomes.test_reschedule_with_lost_response_changes_once", "A rescheduling whose response is lost changes the appointment exactly once on retry", ref="T17"),
    s("RE-02", "03", "Rescheduling", "EN", TURN, "test_booking_outcomes.test_reschedule_failure_before_commit_keeps_the_appointment", "A reschedule failing before commit keeps the original appointment", ref="T19"),
    s("RE-03", "03", "Rescheduling", "EN", TURN, "test_booking_outcomes.test_reschedule_rejection_is_failed", "A rejected reschedule is recorded as failed and spoken as such", ref="T19"),
    s("RE-04", "02,03", "Rescheduling", "EN", TURN + " + " + STAFF, "test_escalation.test_verified_reschedule_packet_and_replay", "A verified reschedule interrupted by a staff request shows booking reference and access scope to staff; replay is stable", ref="T17"),
    s("RE-05", "03", "Rescheduling", "EN", TURN, "test_notifications.test_reschedule_replaces_messages_only_on_confirmation", "Notices are replaced only when the reschedule is confirmed"),
    s("RE-06", "03", "Rescheduling", "EN", TURN + " + email relay (patched)", "test_notifications.test_rescheduled_reminder_email_uses_only_current_slot", "After a reschedule the reminder email carries only the current slot"),
    s("RE-07", "07", "Rescheduling", "HI", "localize", "test_hindi.test_translated_schedule_preserves_time_and_reference", "Hindi rendering of a rescheduled-appointment message keeps weekday, date, time and reference", UNIT),
    s("RE-08", "02,05", "Rescheduling", "EN", TURN + " + " + STAFF, "test_resume.test_revocation_blocks_replay_and_final_confirmation", "Revoking staff-issued access mid-call blocks replay and the final confirmation"),
    # Sensitive data
    s("SD-01", "05,06", "Sensitive data", "EN", TURN + " + " + STAFF, "test_escalation.test_packet_hides_unverified_identity_and_spoken_code", "The staff packet of an unverified caller omits identity and the spoken code", ref="T58"),
    s("SD-02", "05", "Sensitive data", "EN", TURN, "test_resume.test_draft_reference_and_proxy_do_not_authorize_recovery", "A draft reference or proxy grant cannot recover someone's intake", ref="T57"),
    s("SD-03", "05", "Sensitive data", "EN", TURN, "test_resume.test_wrong_purpose_and_expiry", "A grant for another purpose, or an expired one, does not verify", ref="T20"),
    s("SD-04", "05,06", "Sensitive data", "EN", TURN, "test_resume.test_pending_recovery_escalates_without_disclosing_draft", "Urgent escalation before verification discloses nothing about the saved draft"),
    s("SD-05", "05", "Sensitive data", "EN", TURN, "test_notifications.test_proxy_cannot_read_inbox", "A proxy grant cannot read the patient's inbox", ref="T62"),
    s("SD-06", "05", "Sensitive data", "EN", TURN, "test_notifications.test_patient_reads_only_their_own_current_slot", "A verified patient reads only their own current slot"),
    s("SD-07", "05", "Sensitive data", "EN", TURN, "test_escalation.test_numeric_verification_stays_local", "Verification digits are handled locally and never sent to the intent model"),
    s("SD-08", "03,05", "Sensitive data", "EN", TURN, "test_active_calls.test_returning_workflow_requires_current_verification", "A bill-status question starts caller verification and discloses nothing", ref="T26"),
    s("SD-09", "05", "Sensitive data", "EN", TURN + " + outcome endpoint", "test_booking_outcomes.test_revoked_access_does_not_leak_a_stored_reply", "After access is revoked a stored reply is replaced by 'requires current verification'"),
    s("SD-10", "05", "Sensitive data", "EN", TURN + " + " + STAFF, "test_visits.test_view_only_access_and_staff_authentication", "A view-only grant cannot check in; visit-status writes need staff authentication"),
    s("SD-11", "05", "Sensitive data", "EN", TURN, "test_record_status.test_appointment_permission_is_insufficient", "An appointment-only grant cannot read bill or report status"),
    s("SD-12", "05,08", "Sensitive data", "EN", STAFF, "test_record_status.test_staff_auth_and_record_types", "Record-status writes need staff authentication and a valid record type", ref="T60"),
    s("SD-13", "05,08", "Sensitive data", "EN", "audit.record", "test_audit.test_unknown_kind_and_secret_keys_are_rejected", "The audit log rejects unknown event kinds and keys named like codes, tokens or secrets", "DB module (real PostgreSQL, direct call)"),
    s("SD-14", "05,06,08", "Sensitive data", "EN", STAFF, "test_takeover.test_history_is_ordered_and_carries_no_secrets", "Handoff history is ordered and carries no token or code"),
    s("SD-15", "05,08", "Sensitive data", "EN", "staff_stream.staff_frames", "test_events.test_receptionist_frames_hide_identity_tokens_and_internal_text", "Receptionist frames hide identity and internal text. Both staff roles' timelines mask legacy booking exceptions", FRAMES, ref="D-09"),
    s("SD-16", "05", "Sensitive data", "EN", TURN, "test_resume.test_cancelled_intake_cannot_be_recovered", "A cancelled intake cannot be resumed even with a valid grant"),
    # Identity and cross-call continuity
    s("CT-01", "02", "Identity and cross-call continuity", "EN", TURN + " + " + STAFF, "test_resume.test_resume_saved_step_and_book_original_patient", "A new call, after staff-issued verification, resumes the saved intake step and books for the original patient", ref="C-01"),
    s("CT-02", "02", "Identity and cross-call continuity", "EN", TURN + " + " + STAFF, "test_resume.test_second_verified_call_takes_over_without_stale_writes", "A second verified recovery takes over the draft; earlier calls cannot write to it"),
    s("CT-03", "02,05", "Identity and cross-call continuity", "EN", TURN, "test_resume.test_verified_recovery_escalates_with_safe_context", "Escalation after verified recovery shows stage only, not the patient's name"),
    s("CT-04", "02,05", "Identity and cross-call continuity", "EN", TURN, "test_resume.test_exact_resume_is_local_and_mixed_distress_is_screened", "'Resume my intake' is routed locally; the same words plus distress are screened"),
    s("CT-05", "02,03", "Identity and cross-call continuity", "EN", CALLS + " (phone channel) + " + TURN, "test_phone.test_phone_record_status_requires_spoken_code", "On the phone channel a report status needs a spoken patient number and code; wrong code refused; ended call refused", "API+DB (TestClient, real PostgreSQL; no carrier audio)"),
    s("CT-06", "02,06", "Identity and cross-call continuity", "EN", CALLS + " (phone channel) + " + TURN, "test_phone.test_phone_lookup_reaches_reception_without_page", "A phone caller's registry lookup is routed to reception", "API+DB (TestClient, real PostgreSQL; no carrier audio)"),
    # Grounded knowledge
    s("KN-01", "04,07", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_every_category_answers_in_both_languages_with_audited_source", "Every guide category answers in EN and HI, with source and version in the audit", ref="K-01"),
    s("KN-02", "04,07", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_callers_only_see_passages_in_their_own_language", "A caller is answered only from passages in their own language", ref="K-02"),
    s("KN-03", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_old_outpatient_guide_still_answers", "The pre-existing outpatient guide still answers"),
    s("KN-04", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_superseded_version_is_served_and_old_one_is_not", "A newer approved version replaces the old one in answers", ref="G-04"),
    s("KN-05", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_withdrawn_newest_version_abstains_without_resurrecting_old_one", "A withdrawn newest version abstains and does not revive the older one", ref="K-06"),
    s("KN-06", "04,02", "Grounded knowledge", "EN", TURN, "test_knowledge.test_withdrawal_survives_restart_reseed_and_does_not_revive_older_version", "A withdrawal survives an API restart and reseed"),
    s("KN-07", "04,07", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_withdrawn_seeded_version_stays_withdrawn_after_reseed", "A withdrawn seeded version stays withdrawn after reseed (EN and HI)"),
    s("KN-08", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_expired_and_future_dated_content_abstains", "Expired and not-yet-effective content abstains", ref="K-06"),
    s("KN-09", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_future_version_does_not_hide_current_one_until_effective", "A future-dated version does not hide the current one until it takes effect"),
    s("KN-10", "04,07", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_missing_topic_abstains_with_staff_route_in_both_languages", "A topic absent from the guide abstains and offers staff, in EN and HI", ref="T55"),
    s("KN-11", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_model_failure_abstains_and_records", "If the retrieval model fails the answer abstains and the abstention is audited", ref="T51"),
    s("KN-12", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_conflicting_approved_documents_abstain_without_asking_the_model", "Conflicting approved documents abstain without asking the model, with a conflict audit event", ref="T56"),
    s("KN-13", "04,07", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_same_fact_key_with_identical_text_or_in_other_language_is_not_a_conflict", "The same fact repeated or in the other language is not a conflict"),
    s("KN-14", "03,04", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_availability_and_status_questions_never_reach_the_guide", "Availability and live-status questions never reach the guide", ref="K-07"),
    s("KN-15", "04,07", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_hindi_question_words_reach_the_guide_and_english_ones_still_do", "Hindi question words reach the guide; English ones still do"),
    s("KN-16", "04,07", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_hindi_gate_does_not_steal_booking_commands", "The Hindi guide gate does not capture booking commands"),
    s("KN-17", "03,04", "Grounded knowledge", "EN+HI", TURN, "test_knowledge.test_further_live_status_phrasings_never_reach_the_guide", "Further live-status phrasings (queue, bill, report, arrival) never reach the guide"),
    s("KN-18", "04", "Grounded knowledge", "EN", TURN, "test_knowledge.test_conflict_is_found_even_when_the_other_document_ranks_below_the_top_five", "A conflict is found even if the other document ranks below the top five"),
    s("KN-19", "04", "Grounded knowledge", "EN", TURN, "test_offer_repeat.test_questions_without_offer_still_reach_knowledge", "Without an offer, 'what time' style questions still reach the guide"),
    s("KN-20", "04,08", "Grounded knowledge", "EN", TURN, "test_audit.test_guide_answer_and_abstain_are_recorded", "A guide answer and an abstention are recorded as call events"),
    # Human handoff
    s("HO-01", "06", "Human handoff", "EN", TURN + " + " + STAFF, "test_escalation.test_staff_packet_preserves_interrupted_offer_and_reason", "Staff packet shows urgency, reason, summary and the interrupted offer; unauthenticated read refused", ref="H-01"),
    s("HO-02", "06", "Human handoff", "EN", STAFF, "test_triage.test_first_desk_to_accept_takes_the_call_and_the_caller_hears_staff", "Every desk can accept an urgent caller; the first takes it and the others get 403; caller status 'Waiting for staff' then 'Staff accepted'", ref="H-01"),
    s("HO-03", "06", "Human handoff", "EN", STAFF, "test_triage.test_any_desk_can_take_and_close_an_urgent_call", "Any desk can take an urgent caller and close it once staff have spoken to them", ref="T54"),
    s("HO-04", "06", "Human handoff", "EN", STAFF + " (LiveKit participant state mocked)", "test_triage.test_connected_loss_reconnect_then_back_on_every_desk", "A connected responder can reconnect after microphone loss; prolonged loss puts the caller back on every desk", ref="H-02"),
    s("HO-05", "06", "Human handoff", "EN", STAFF + " (LiveKit participant state mocked)", "test_triage.test_accepted_with_muted_audio_goes_back_to_every_desk", "Accepted but muted audio releases the claim back to every desk after the deadline", ref="H-03"),
    s("HO-06", "06", "Human handoff", "EN", STAFF, "test_takeover.test_concurrent_urgent_calls_stay_bound_to_their_own_call", "With two urgent calls open, each accept grant is bound to its own call and room", ref="H-02"),
    s("HO-07", "06", "Human handoff", "EN", STAFF, "test_takeover.test_closed_call_refuses_grant", "A call that has ended gets no accept grant (409)"),
    s("HO-08", "06,08", "Human handoff", "EN", STAFF + " (LiveKit participant state mocked)", "test_takeover.test_joined_fallback_and_resolved_are_recorded", "Joined, fallback and resolved are recorded in order in the handoff history", ref="H-02"),
    s("HO-09", "06", "Human handoff", "EN", STAFF + " (LiveKit participant state mocked)", "test_takeover.test_timeout_records_fallback_reason", "A timeout records fallback with reason 'timeout'", ref="H-03"),
    s("HO-10", "06", "Human handoff", "EN", STAFF, "test_takeover.test_urgent_callers_alert_every_desk_at_once", "An urgent caller records one alert to every desk, and every desk can accept", ref="T54"),
    s("HO-11", "06", "Human handoff", "EN", STAFF + " (LiveKit participant state mocked)", "test_takeover.test_deactivated_responder_puts_the_caller_back_on_every_desk", "A deactivated responder records 'responder_unavailable' and the caller goes back to every desk"),
    s("HO-12", "06", "Human handoff", "EN", STAFF, "test_takeover.test_routine_timeout_records_one_fallback_from_the_queue", "A routine request timing out records exactly one fallback"),
    s("HO-13", "06", "Human handoff", "EN", CALLS + "/{call}/end + " + STAFF + " (LiveKit participant state mocked)", "test_takeover.test_hang_up_fails_the_open_handoff_once_and_is_not_relabelled", "Hang-up before staff joined fails the open handoff once ('call_closed'); no later relabel"),
    s("HO-14", "06", "Human handoff", "EN", CALLS + "/{call}/end + " + STAFF + " (LiveKit participant state mocked)", "test_takeover.test_hang_up_after_staff_joined_is_not_a_failure", "Hang-up after staff joined is not recorded as a failure"),
    s("HO-15", "06", "Human handoff", "EN", STAFF, "test_takeover.test_any_desk_pickup_is_accepted_not_failed", "Any desk picking up an urgent caller is recorded as accepted, not failed", ref="H-03"),
    s("HO-16", "06", "Human handoff", "EN", TURN + " + " + STAFF, "test_escalation.test_legacy_handoff_remains_readable", "A pre-existing handoff row without context stays readable by staff (urgency 'Needs review')"),
    s("HO-17", "06", "Human handoff", "EN", "triage.refresh + end-call API (LiveKit participant mocked)", "test_takeover.test_routine_monitor_records_join_without_queue_poll", "The monitor confirms a routine join without the queue open"),
    s("HO-18", "06", "Human handoff", "EN", STAFF + " (LiveKit participant mocked)", "test_takeover.test_routine_hangup_without_confirmed_microphone_fails_once", "A muted microphone leaves the transfer pending and repeated hang-up records one failure"),
    s("HO-19", "06,08", "Human handoff", "EN", STAFF + " (LiveKit participant mocked)", "test_takeover.test_routine_microphone_join_survives_hangup", "Two queue polls record one confirmed routine join and hang-up preserves its history"),
    # Tool failure and uncertain outcomes
    s("TF-01", "02,03", "Tool failure and uncertain outcomes", "EN", TURN, "test_booking_outcomes.test_success_records_attempt_events_and_notifications", "A successful booking records its attempt, succeeded event and notices together", ref="T01"),
    s("TF-02", "03", "Tool failure and uncertain outcomes", "EN", TURN, "test_booking_outcomes.test_definite_rejection_is_failed_and_spoken", "A definite rejection is recorded failed and the reason is spoken", ref="T19"),
    s("TF-03", "03", "Tool failure and uncertain outcomes", "EN", TURN, "test_booking_outcomes.test_failure_before_the_write_rolls_back_everything", "A scheduler timeout rolls the turn back (503), records a fixed audit category and returns unknown. A same-turn retry books once", ref="T52"),
    s("TF-04", "02,03", "Tool failure and uncertain outcomes", "EN", TURN + " + outcome endpoint", "test_booking_outcomes.test_timeout_after_the_write_but_before_commit_leaves_nothing", "A timeout after the write but before commit leaves nothing committed (503, outcome unknown); a new turn books exactly once", ref="T52"),
    s("TF-05", "02,03", "Tool failure and uncertain outcomes", "EN", TURN + " + outcome endpoint", "test_booking_outcomes.test_response_lost_after_commit_is_reconciled_without_a_second_booking", "A response lost after commit is reconciled by retry or lookup without a second booking", ref="T52"),
    s("TF-06", "03", "Tool failure and uncertain outcomes", "EN", "GET /internal/calls/{call}/outcome", "test_booking_outcomes.test_outcome_without_a_booking_and_authorisation", "Outcome lookup: 'none' for a turn without booking; 422 missing id, 403 wrong token, 404 unknown call"),
    s("TF-07", "03", "Tool failure and uncertain outcomes", "EN", "GET /internal/calls/{call}/outcome", "test_booking_outcomes.test_turn_in_flight_is_pending", "While the call's turn is still running, the outcome reads 'pending'", ref="T07"),
    s("TF-08", "03", "Tool failure and uncertain outcomes", "EN", TURN, "test_booking_outcomes.test_notification_failure_rolls_back_the_booking_with_it", "A notification enqueue failure rolls the booking back with it (atomic by design; PRO-IRON keeps the booking)", ref="T53"),
    s("TF-09", "03", "Tool failure and uncertain outcomes", "EN", "GET /internal/calls/{call}/outcome", "test_booking_outcomes.test_outcome_lookup_is_read_only_and_never_waits_on_the_audit_lock", "The outcome lookup writes nothing and never waits on the audit lock"),
    s("TF-10", "02,03", "Tool failure and uncertain outcomes", "EN", TURN, "test_booking_outcomes.test_two_calls_confirming_one_slot_book_it_once", "Two calls confirm one slot using the same turn ID. Each keeps its own outcome after replay and one booking generates one set of notices", ref="T73"),
    s("TF-11", "02", "Tool failure and uncertain outcomes", "EN", "second TestClient (lifespan re-run) + outcome endpoint", "test_booking_outcomes.test_outcome_survives_an_api_restart", "Outcome and replayed confirm survive an in-process app restart on the same schema", ref="TL-02"),
    s("TF-12", "03,07", "Tool failure and uncertain outcomes", "HI", TURN, "test_booking_outcomes.test_hindi_callers_hear_hindi_for_every_outcome", "Hindi callers hear Hindi (no English, no unverified-reply fallback) for unknown, pending and succeeded outcomes"),
    s("TF-13", "02,03", "Tool failure and uncertain outcomes", "EN", TURN, "test_booking_outcomes.test_waitlist_accept_with_lost_response_books_once", "A waitlist accept whose response is lost books once on retry"),
    s("TF-14", "03", "Tool failure and uncertain outcomes", "EN", "registry booking API", "test_booking_outcomes.test_registry_booking_records_an_attempt_with_a_generated_op", "A registry-API booking records an attempt with a generated operation id"),
    s("TF-15", "03", "Tool failure and uncertain outcomes", "EN", "lab/billing status sources", "test_sources.test_independent_outages_and_recovery", "Lab and billing outages are independent; the last verified value and its time are shown; recovery refreshes", ref="T25"),
    s("TF-16", "03,05", "Tool failure and uncertain outcomes", "EN", "lab/billing status sources", "test_sources.test_web_reads_only_verified_visit_and_clears_missing_records", "The web reads only a verified visit; an authoritative 404 clears a cached record"),
    s("TF-17", "03", "Tool failure and uncertain outcomes", "EN", "lab/billing status sources", "test_sources.test_outage_before_first_read", "An outage before the first read says no verified value is available", ref="T25"),
    s("TF-18", "03", "Tool failure and uncertain outcomes", "EN", "notice delivery", "test_notifications.test_past_reminder_is_never_delivered", "A reminder whose time has passed is never delivered"),
    s("TF-19", "03,04", "Tool failure and uncertain outcomes", "EN", "notice delivery", "test_notifications.test_only_approved_clinic_guide_enters_due_reminder", "Only the approved clinic guide is put into a due reminder"),
    s("TF-20", "02,03", "Tool failure and uncertain outcomes", "EN", TURN + " and restarted TestClient", "test_booking_outcomes.test_legacy_booking_attempt_survives_schema_replay", "An existing attempt with only its legacy operation ID survives schema replay and returns the original outcome"),
    # Visit day and follow-up
    s("VS-01", "03", "Visit day and follow-up", "EN", TURN + " + " + STAFF, "test_visits.test_patient_queue_and_staff_transitions", "Check-in, queue position and staff start/complete transitions are reflected to the patient", ref="T24"),
    s("VS-02", "03", "Visit day and follow-up", "EN", TURN, "test_visits.test_queue_counts_only_waiting_patients_ahead", "Queue position counts only waiting patients ahead", ref="T24"),
    s("VS-03", "03", "Visit day and follow-up", "EN", TURN, "test_visits.test_queue_lookup_and_decline_do_not_check_in", "A queue lookup or declining does not check the patient in"),
    s("VS-04", "03", "Visit day and follow-up", "EN", TURN + " + " + STAFF, "test_record_status.test_latest_approved_labels_and_missing_record", "Bill and report status give the latest staff-approved label; a missing record sends to reception", ref="T28"),
    s("VS-05", "03", "Visit day and follow-up", "EN", TURN + " + " + STAFF, "test_followup.test_later_call_requests_callback_and_staff_closes_it", "A later call requests a callback; staff record the outcome and close it", ref="T70"),
    s("VS-06", "03", "Visit day and follow-up", "EN", TURN, "test_followup.test_patient_can_decline_or_withdraw", "The patient can decline or withdraw a callback"),
    s("VS-07", "03", "Visit day and follow-up", "EN", TURN, "test_followup.test_followup_requires_completed_visit", "Follow-up is offered only after a completed visit"),
    # Supervisor dashboard and audit
    s("DB-01", "08", "Supervisor dashboard and audit", "n/a", "staff_stream.staff_frames", "test_events.test_snapshot_is_stamped_and_carries_recent_call_events", "The first frame is a stamped snapshot with recent call events", FRAMES, ref="D-08"),
    s("DB-02", "08", "Supervisor dashboard and audit", "n/a", "staff_stream.staff_frames", "test_events.test_resume_returns_only_the_delta_without_duplicates_or_gaps", "Resuming from a cursor returns only the delta: no duplicates, no gaps", FRAMES, ref="D-09"),
    s("DB-03", "08", "Supervisor dashboard and audit", "n/a", "staff_stream.staff_frames", "test_events.test_hidden_events_advance_the_cursor_without_a_frame", "Events a role may not see advance the cursor without a frame", FRAMES),
    s("DB-04", "08", "Supervisor dashboard and audit", "n/a", "staff_stream.staff_frames", "test_events.test_future_old_and_malformed_cursors_reset", "A future, too-old or malformed cursor gets one stream.reset", FRAMES),
    s("DB-05", "08", "Supervisor dashboard and audit", "n/a", "GET /api/staff/events", "test_events.test_endpoint_resets_and_closes_on_bad_cursors", "The endpoint sends the reset frame and closes on bad cursors"),
    s("DB-06", "08", "Supervisor dashboard and audit", "n/a", "GET /api/staff/events", "test_events.test_endpoint_resumes_from_header_and_ends_when_account_is_deactivated", "The endpoint honours Last-Event-ID and ends when the account is deactivated", ref="T71"),
    s("DB-07", "08", "Supervisor dashboard and audit", "n/a", "GET /api/staff/events", "test_events.test_every_desk_shares_the_stream_and_strangers_get_none", "Every desk account gets the same stream; unknown accounts get none"),
    s("DB-08", "06,08", "Supervisor dashboard and audit", "n/a", "staff_stream.staff_frames", "test_events.test_every_desk_sees_the_urgent_alert", "Every desk sees the urgent alert on the stream", FRAMES, ref="D-08"),
    s("DB-09", "08", "Supervisor dashboard and audit", "n/a", "GET /api/staff/calls/{call}/timeline", "test_events.test_timeline_is_ordered_and_masked", "The per-call timeline is ordered and masked", ref="H-01"),
    s("DB-10", "08", "Supervisor dashboard and audit", "n/a", "GET /api/staff/calls/{call}/timeline", "test_events.test_timeline_reports_the_return_session_purpose", "The timeline reports the return-session purpose"),
    s("DB-11", "08", "Supervisor dashboard and audit", "n/a", "GET /api/staff/active-calls (LiveKit room list mocked)", "test_active_calls.test_only_connected_calls_visible_to_staff", "Only connected calls are listed, to authenticated staff, uncached"),
    s("DB-12", "02,08", "Supervisor dashboard and audit", "EN", "GET /api/staff/active-calls (LiveKit room list mocked)", "test_active_calls.test_registration_offer_booking_and_handoff", "The call's stage label follows registration, offer, booking and handoff"),
    s("DB-13", "03,08", "Supervisor dashboard and audit", "EN", "GET /api/staff/events", "test_followup.test_staff_event_feed_shows_callback", "The staff event feed shows a requested callback"),
    s("DB-14", "08", "Supervisor dashboard and audit", "n/a", "audit.record", "test_audit.test_seq_follows_commit_order_under_concurrent_transactions", "Audit seq follows commit order under concurrent transactions", "DB module (real PostgreSQL, direct call)"),
    s("DB-15", "08", "Supervisor dashboard and audit", "n/a", "GET /api/staff/calls/{call}/timeline", "test_events.test_timeline_keeps_latest_500_visible_events_in_order", "The dashboard timeline returns the newest 500 visible events in chronological order"),
    # Multilingual
    s("ML-01", "07", "Multilingual", "EN+HI", CALLS, "test_hindi.test_language_is_bound_to_patient_room_and_persisted", "The chosen language is bound to the room token and the call; an unknown language is refused (422)"),
    s("ML-02", "07", "Multilingual", "HI+Mix", TURN, "test_hindi.test_hindi_intake_and_confirmed_booking", "A Hindi registration and booking (with a Hindi/English confirmation phrase) completes once, with Hindi replies", ref="V-02"),
]

# Scenarios that need a stack or devices this machine does not have. Never counted as passes.
STACK = "the docker compose stack (LiveKit, voice worker, API, web) running"
NOT_RUN = [
    ("V-01", "01,07", "Live voice and transport", "EN", "tests/browser/check.mjs", "browser + live audio",
     "NOT RUN — needs " + STACK + ", a speech provider (Sarvam key or local models), Ollama qwen3.5:4b, Windows Chrome and Node 20; nothing but the PostgreSQL/API tests can run on this machine"),
    ("V-02", "01,02,07", "Live voice and transport", "HI", "tests/browser/check.mjs (CHECK_RETURN=1, CHECK_HINDI=1)", "browser + live audio",
     "NOT RUN — same prerequisites as V-01 plus a disposable upcoming synthetic booking in VOCURA_TEST_REF"),
    ("V-03", "07", "Multilingual", "Mix", "(no script)", "live audio",
     "NOT RUN — no Hinglish voice scenario exists in the repository; needs one written and the V-01 prerequisites"),
    ("SP-01", "01", "Live voice and transport", "EN+HI", "services/voice/check_journey.py", "live audio (synthetic microphone through LiveKit)",
     "NOT RUN — needs " + STACK + ", Sarvam (or local models), Ollama, and TEST_STAFF_* / TEST_SUPERVISOR_* credentials"),
    ("SP-02", "01", "Live voice and transport", "EN", "services/voice/check_speech.py", "live audio (Bulbul to Saaras loop)",
     "NOT RUN — needs a SARVAM_API_KEY and network access"),
    ("SP-03", "01,07", "Live voice and transport", "EN+HI", "services/voice/check_local_speech.py", "live audio (local Piper to Whisper)",
     "NOT RUN — local speech models are not downloaded (about 0.6 GB via prepare_models.py) and the voice dependencies (faster-whisper, piper) are not installed in the test venv; the provider code is unit-tested only"),
    ("H-02", "06", "Human handoff", "EN", "tests/browser/check.mjs (CHECK_URGENT=1)", "browser + live audio",
     "NOT RUN — needs the stack, a disposable triage nurse (TEST_NURSE_*), two browser audio paths and the 90 s fallback wait; staff-to-caller two-way audio is unverified here"),
    ("H-04", "06", "Human handoff", "EN", "tests/browser/takeover-binding.mjs", "browser",
     "NOT RUN — needs the stack with LiveKit, Chrome and a disposable on-duty nurse; the API half is covered by HO-06"),
    ("D-09", "08", "Supervisor dashboard and audit", "n/a", "(no script)", "browser",
     "NOT RUN — no browser script drives a dashboard stream drop and reload; the cursor protocol is covered by DB-02 to DB-06 at API level only; needs the stack, Chrome and a script"),
    ("P-01", "01,06", "Live voice and transport", "EN", "services/voice/check_phone.py", "simulated carrier",
     "NOT RUN — needs the stack, the phone gateway, speech provider and tests/browser/handoff.wav copied into the voice container; no Twilio number is used by the script itself"),
    ("P-02", "01", "Live voice and transport", "EN", "(real number)", "handset",
     "NOT RUN — needs a Twilio number, a public HTTPS origin (PHONE_PUBLIC_ORIGIN), TWILIO_AUTH_TOKEN and a handset"),
    ("X-01", "01,06", "Human handoff", "EN", "two physical devices (README)", "handset",
     "NOT RUN — needs an Android phone over adb, a shared media network and VOCURA_MEDIA_IP"),
    ("R-01", "02,03", "Identity and cross-call continuity", "EN", "tests/browser/check_registry.mjs", "browser",
     "NOT RUN — needs the stack with the demo mailbox and Chrome"),
    ("B-01", "03,07", "Routine booking", "EN+HI", "services/api/check_bilingual.py, check_booking.py", "API + real intent model",
     "NOT RUN — needs Ollama with qwen3.5:4b; without it the scripts fail closed by design"),
]

JOURNEYS = {
    "New patient registration and booking (EN)": ["BK-01", "AN-02", "TF-01"],
    "New patient registration and booking (HI)": ["ML-02", "BK-04", "BK-06"],
    "Returning patient verification, reschedule and resume": ["CT-01", "CT-02", "RE-01", "RE-04", "RE-08"],
    "Urgent disclosure, nurse accept and supervisor fallback (API level)": ["RF-01", "HO-02", "HO-03", "HO-08", "HO-09", "HO-15"],
    "Visit day: check-in, queue, record status, follow-up callback": ["VS-01", "VS-02", "VS-04", "VS-05"],
    "Waitlist offer": ["BK-08", "BK-09", "BK-10"],
    "Guide question with abstain and staff route": ["KN-01", "KN-10", "AN-02"],
    "Phone-channel status inquiry (API only, no carrier)": ["CT-05", "CT-06"],
    "API restart continuity (subprocess)": ["F-00", "F-01", "F-02", "F-03", "F-04", "F-05", "F-06", "F-07"],
}


def resolve(test):
    module_name, method = test.split(".", 1)
    module = importlib.import_module(module_name)
    owners = [c for c in vars(module).values() if isinstance(c, type) and issubclass(c, unittest.TestCase)
              and c.__module__ == module_name and method in vars(c)]
    if len(owners) != 1:
        raise LookupError(f"{test}: {len(owners)} matching test classes")
    return f"{module_name}.{owners[0].__name__}.{method}"


class Collect(unittest.TestResult):
    """Per test id: (outcome, first line of the message, seconds). Class-fixture errors are kept apart."""

    def __init__(self):
        super().__init__()
        self.by_id, self.fixture, self.began = {}, [], {}

    def startTest(self, test):
        super().startTest(test)
        self.began[test.id()] = time.perf_counter()

    def _put(self, test, outcome, detail=""):
        if not hasattr(test, "_testMethodName"):
            self.fixture.append((test.id(), detail))
            return
        old = self.by_id.get(test.id())
        if old and (old[0] == "FAIL" or (old[0] == "SKIP" and outcome == "PASS")):  # a failed subtest or earlier failure stays the verdict
            return
        took = time.perf_counter() - self.began.get(test.id(), time.perf_counter())
        self.by_id[test.id()] = (outcome, detail.strip().splitlines()[-1][:300] if detail.strip() else "", took)

    def addSuccess(self, test):
        self._put(test, "PASS")

    def addFailure(self, test, err):
        self._put(test, "FAIL", err[0].__name__)

    def addError(self, test, err):
        self._put(test, "FAIL", err[0].__name__)

    def addSkip(self, test, reason):
        self._put(test, "SKIP", "unittest skip")

    def addUnexpectedSuccess(self, test):
        self._put(test, "FAIL", "unexpected success on expected failure")

    def addExpectedFailure(self, test, err):
        self._put(test, "FAIL", "unexpected expected-failure marker")

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self._put(test, "FAIL", "subtest: " + err[0].__name__)


def run_unittests(ids):
    """Run the given test ids as one suite, grouped by class so each class builds its schema once."""
    loader = unittest.TestLoader()
    order = sorted(set(ids), key=lambda i: (i.rsplit(".", 1)[0], i))
    suite = unittest.TestSuite(t for i in order for t in loader.loadTestsFromName(i))
    result = Collect()
    # Count POST /internal/turn calls made through TestClient: in-process API latency only.
    from fastapi.testclient import TestClient
    original, samples = TestClient.request, []

    def timed(self, method, url, *args, **kwargs):
        start = time.perf_counter()
        try:
            return original(self, method, url, *args, **kwargs)
        finally:
            if str(method).upper() == "POST" and str(url).endswith("/internal/turn"):
                samples.append((time.perf_counter() - start) * 1000)

    TestClient.request = timed
    keep = sys.stderr
    sys.stderr = io.StringIO()  # the app logs expected failures; only the verdicts matter here
    try:
        suite.run(result)
    finally:
        TestClient.request = original
        sys.stderr = keep
    return result, samples


def percentile(values, p):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(p * len(values)))], 1)


def latency(samples):
    if not samples:
        return {"n": 0}
    return {"label": "in-process API latency of POST /internal/turn through TestClient with the intent model patched; "
                     "NOT end-of-speech-to-audio, includes no network, speech or LLM time",
            "n": len(samples), "p50_ms": percentile(samples, 0.5), "p95_ms": percentile(samples, 0.95),
            "max_ms": round(max(samples), 1), "mean_ms": round(sum(samples) / len(samples), 1)}


def router_counts():
    from check_routing import cases
    from routing import handoff_reason
    total = misses = false_alarms = wrong = 0
    for expected, phrases in cases.items():
        for phrase in phrases:
            actual = handoff_reason(phrase)
            total += 1
            wrong += actual != expected
            misses += expected == "Urgency or distress" and actual != expected
            false_alarms += expected != "Urgency or distress" and actual == "Urgency or distress"
    urgent = len(cases["Urgency or distress"])
    return {"label": "fixture-based (labelled text phrases through routing.handoff_reason; not speech, not live callers)",
            "fixtures": total, "mislabelled": wrong, "urgent_fixtures": urgent, "escalation_misses": misses,
            "non_urgent_fixtures": total - urgent, "false_alarms": false_alarms}


def restart_rows(skip):
    names = [f"F-0{i}" for i in range(8)]
    if skip:
        return {name: ("NOT RUN", "NOT RUN — skipped with --skip-restart", "") for name in names}, ""
    done = subprocess.run([sys.executable, str(HERE / "check_restart.py")], capture_output=True, text=True, cwd=HERE)
    try:
        rows = json.loads(done.stdout)
    except ValueError:
        return {name: ("FAIL", f"check_restart.py returned invalid JSON (exit {done.returncode})", "") for name in names}, ""
    found = {row["case"].split(" ", 1)[0]: row for row in rows}
    out = {}
    for name in names:
        row = found.get(name)
        out[name] = (row["outcome"], row["observation"] if row["outcome"] == "PASS" else "restart assertion failed", row["case"].split(" ", 1)[1]) if row else ("FAIL", "row missing from check_restart.py output", "")
    for row in rows:
        if row["case"].split(" ", 1)[0] not in names:
            out["F-extra " + row["case"]] = (row["outcome"], "restart harness reported an additional result", row["case"])
    if done.returncode and not any(item[0] == "FAIL" for item in out.values()):
        out["F-extra process exit"] = ("FAIL", f"restart harness exited with status {done.returncode}", "process exit")
    return out, ""


RESTART_REQ = {"F-00": "02", "F-01": "02,05", "F-02": "02", "F-03": "02", "F-04": "02,03", "F-05": "02,03", "F-06": "02,03", "F-07": "02,03"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output")
    parser.add_argument("--case", action="append", default=[], help="scenario id or prefix (repeatable)")
    parser.add_argument("--skip-restart", action="store_true")
    parser.add_argument("--list", action="store_true", help="print the scenario map and exit")
    args = parser.parse_args()
    catalog = list(SCENARIOS)
    for case, req in RESTART_REQ.items():
        catalog.append(dict(case=case, req=req, category="Identity and cross-call continuity", lang="EN",
                            entry="check_restart.py", evidence=RESTART, test="check_restart.py"))
    for case, req, category, lang, entry, mode, why in NOT_RUN:
        catalog.append(dict(case=case, req=req, category=category, lang=lang, entry=entry,
                            evidence=mode, test="", expected=why))
    ids = [item["case"] for item in catalog]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate scenario id")
    for prefix in args.case:
        if not any(case.startswith(prefix) for case in ids):
            parser.error(f"unknown scenario id or prefix: {prefix}")
    selected = [item for item in catalog if not args.case or any(item["case"].startswith(p) for p in args.case)]
    if args.list:
        print(json.dumps(selected, indent=1))
        return 0
    wanted = {item["case"] for item in selected}
    chosen = [dict(item, id=resolve(item["test"])) for item in SCENARIOS if item["case"] in wanted]
    tests = [item["id"] for item in chosen]
    if len(set(tests)) != len(tests):
        raise ValueError("one unittest method must back one scenario id")
    rows = []
    result, samples = run_unittests(tests) if chosen else (Collect(), [])
    for item in chosen:
        outcome, detail, took = result.by_id.get(item["id"], ("FAIL", "test did not run (class fixture error?)", 0))
        if outcome == "FAIL" and not detail:
            detail = "failed"
        observation = item["expected"] if outcome == "PASS" else f"{outcome}: {detail}"
        rows.append(dict(case=item["case"], req=item["req"], category=item["category"], mode=item["evidence"], outcome=outcome,
                         observation=observation, lang=item["lang"], entry=item["entry"], test=item["id"], ms=round(took * 1000), ref=item["ref"]))
    for name, detail in result.fixture:
        rows.append(dict(case="fixture error", req="", category="", mode=API, outcome="FAIL", observation=f"{name}: {detail}"))
    if wanted.intersection(RESTART_REQ):
        restart, _ = restart_rows(args.skip_restart)
        for name, (outcome, observation, title) in restart.items():
            if name in wanted or name.startswith("F-extra "):
                rows.append(dict(case=name, req=RESTART_REQ.get(name, "02"), category="Identity and cross-call continuity", mode=RESTART,
                                 outcome=outcome, observation=observation, lang="EN", entry="python check_restart.py (uvicorn subprocess)",
                                 test="check_restart.py: " + title, ms=0, ref="TL-02" if name == "F-04" else ""))
    for case, req, category, lang, entry, mode, why in NOT_RUN:
        if case in wanted:
            rows.append(dict(case=case, req=req, category=category, mode=mode, outcome="NOT RUN", observation=why, lang=lang, entry=entry, test="", ms=0, ref=""))
    print(summarise(rows, samples, args.case), file=sys.stderr)
    body = {"rows": rows, "summary": build_summary(rows, samples, bool(args.case))}
    text = json.dumps(body, indent=1, ensure_ascii=False)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 1 if any(row["outcome"] == "FAIL" for row in rows) else 0


def build_summary(rows, samples, partial):
    ran = [r for r in rows if r["outcome"] in ("PASS", "FAIL", "SKIP")]

    def tally(key, split=False):
        out = {}
        for row in rows:
            for part in (row[key].split(",") if split and row[key] else [row[key]]):
                bucket = out.setdefault(part or "-", Counter())
                bucket[row["outcome"]] += 1
        return {k: dict(v) for k, v in sorted(out.items())}

    by_case = {r["case"]: r for r in rows}
    journeys = {}
    for name, members in JOURNEYS.items():
        found = [by_case.get(m) for m in members]
        done = all(r and r["outcome"] == "PASS" for r in found)
        journeys[name] = {"completed": done, "scenarios": members,
                          "not_passing": [m for m, r in zip(members, found) if not r or r["outcome"] != "PASS"]}
    return {"partial_run": partial, "scenarios": len(rows), "executed": len(ran), "passed": sum(r["outcome"] == "PASS" for r in rows),
            "failed": sum(r["outcome"] == "FAIL" for r in rows), "not_run": sum(r["outcome"] == "NOT RUN" for r in rows),
            "skipped": sum(r["outcome"] == "SKIP" for r in rows),
            "by_requirement": tally("req", True), "by_category": tally("category"), "by_language": tally("lang"),
            "by_evidence_type": tally("mode"), "journeys_completed_at_api_level": journeys,
            "router_fixture_metrics": router_counts(), "api_latency": latency(samples),
            "voice_latency": "not measured: needs live audio through the stack (LiveKit, speech provider) on a demo machine"}


def summarise(rows, samples, partial):
    count = Counter(r["outcome"] for r in rows)
    return f"check_eval: {dict(count)}" + (" (partial: --case)" if partial else "")


if __name__ == "__main__":
    raise SystemExit(main())
