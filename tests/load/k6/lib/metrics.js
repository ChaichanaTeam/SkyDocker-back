import { Counter, Trend } from 'k6/metrics';

export const pilotsRegistered = new Counter('pilots_registered');
export const pilotsLeftAfterRegister = new Counter('pilots_left_after_register');
export const pilotsLeftAfterSubmit = new Counter('pilots_left_after_submit');

export const verificationSubmitted = new Counter('verification_submitted');
export const verificationResubmitted = new Counter('verification_resubmitted');
export const verificationApprovedSeen = new Counter('verification_approved_seen');
export const verificationRejectedSeen = new Counter('verification_rejected_seen');
export const verificationWait = new Trend('verification_wait_s');

export const checkinsStarted = new Counter('checkins_started');
export const checkinsEndedEarly = new Counter('checkins_ended_early');
export const checkinsEndedIntime = new Counter('checkins_ended_intime');
export const checkinsEndedLate = new Counter('checkins_ended_late');
export const checkinStart = new Trend('checkin_start_ms', true);
export const mapSessions = new Counter('map_sessions');

export const moderatorDecisions = new Counter('moderator_decisions');
export const moderatorRejections = new Counter('moderator_rejections');
export const reviewLockConflicts = new Counter('review_lock_conflicts');
export const alreadyDecided = new Counter('review_already_decided');

export const flowFailures = new Counter('flow_failures');

// flights test
export const seedReady = new Counter('seed_ready');
// a Trend, not a Gauge: thresholds on a Gauge see only its last value, the test needs the max
export const activeCheckinsSeen = new Trend('active_checkins_seen');
export const mapFeatures = new Trend('map_features');
export const mapKb = new Trend('map_kb');
export const mapSteps = new Counter('map_steps');

// v2 map: packages downloaded from the storage, tagged layer (geometry/activity) and status (full/diff)
export const packageDownloads = new Counter('package_downloads');
