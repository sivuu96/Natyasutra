-- 014_context_seed.sql: the reference values named in the architecture PDF (sections 4 and 5).
-- Learning states, experiences, intent dimensions and conversion triggers are listed there in full.
-- Referral sources are the five examples from "Intent Initialization at Visit Start"; the marketing
-- team will add the real list. Safe to re-run (INSERT IGNORE).

INSERT IGNORE INTO dim_learning_state (state_no, code, name, user_goal, platform_goal) VALUES
  (1, 'curious_visitor',      'Curious Visitor',      'Discover what this is',         'Inspire. Create wonder.'),
  (2, 'explorer',             'Explorer',             'Find what interests me',        'Guide discovery. Build interest.'),
  (3, 'beginner_student',     'Beginner Student',     'Start learning',                'Reduce hesitation. Enable the first step.'),
  (4, 'active_learner',       'Active Learner',       'Continue learning',             'Deepen engagement. Build the habit.'),
  (5, 'serious_practitioner', 'Serious Practitioner', 'Advance my practice',           'Offer depth, challenge and community.'),
  (6, 'community_member',     'Community Member',     'Belong to something',           'Celebrate. Connect. Involve.');

INSERT IGNORE INTO dim_experience (code, name, user_intent, primary_signals) VALUES
  ('explore-dance',     'Explore Dance',     'I am discovering Indian classical dance',  'New visitor, broad interest, social media source'),
  ('discover-gurus',    'Discover Gurus',    'I want to find a teacher',                 'Viewed several guru profiles, searched by style'),
  ('find-classes',      'Find Classes',      'I want to see what classes are available', 'Clicked the class grid, viewed pricing'),
  ('start-learning',    'Start Learning',    'I want to begin my learning journey',      'Beginner signals, viewed enrolment pages'),
  ('continue-learning', 'Continue Learning', 'I am already a student',                   'Has purchase history, returns directly'),
  ('attend-events',     'Attend Events',     'I want to attend a performance or workshop','Viewed events, seasonal campaign traffic');

INSERT IGNORE INTO dim_intent_dimension (code, name, allows_multiple, example_values) VALUES
  ('experience',         'Experience',         1, 'explore-dance, find-classes'),
  ('dance_form',         'Dance form',         1, 'mohiniyattam, bharatanatyam'),
  ('content_focus',      'Content focus',      1, 'programme, video, article'),
  ('target_content',     'Target content',     1, 'programme_id:442'),
  ('purchase_readiness', 'Purchase readiness', 0, 'browsing, evaluating, high'),
  ('budget_range',       'Budget range',       0, 'low, mid, high'),
  ('conversion_trigger', 'Conversion trigger', 1, 'free_trial, guru_trust, discount'),
  ('for_self_or_child',  'For self or child',  0, 'for_self, for_child'),
  ('visit_goal',         'Visit goal',         0, 'browse, compare, evaluate, purchase'),
  ('journey_step',       'Journey step',       1, 'first-lesson, class-recommendation');

INSERT IGNORE INTO dim_conversion_trigger (code, name, description) VALUES
  ('free_trial',  'Free trial',  'Responds to low-commitment entry points'),
  ('guru_trust',  'Guru trust',  'Focused on a specific guru''s credibility'),
  ('discount',    'Discount',    'Price-sensitive, responds to offers'),
  ('urgency',     'Urgency',     'Responds to scarcity or time-limited signals'),
  ('peer_review', 'Peer review', 'Needs social proof before deciding'),
  ('price_drop',  'Price drop',  'Viewed pricing and left, so a lower price may bring them back');

INSERT IGNORE INTO dim_referral_source (code, name, initial_experience_id, initial_confidence, initial_note)
SELECT r.code, r.name, e.id, r.confidence, r.note
FROM (
  SELECT 'instagram_ad' AS code, 'Instagram ad (dance form)' AS name, 'explore-dance' AS experience, 0.35 AS confidence, NULL AS note
  UNION ALL SELECT 'google_search', 'Google search for classes', 'find-classes', 0.55, NULL
  UNION ALL SELECT 'direct_returning', 'Direct, returning visitor with a profile', NULL, 0.65, 'profile-driven'
  UNION ALL SELECT 'email_campaign', 'Email campaign for beginners', 'start-learning', 0.40, NULL
  UNION ALL SELECT 'direct_new', 'Direct, no profile', NULL, 0.05, 'none'
) r
LEFT JOIN dim_experience e ON e.code = r.experience;
