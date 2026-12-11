-- Seed rows. The reference rows the site starts with.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

INSERT INTO dim_article_type (id, code, label, sort_order, is_active, legacy_table, legacy_id) VALUES
  (1, 'latest_update', 'Latest Updates', 1, 1, NULL, NULL),
  (2, 'media', 'Media', 2, 1, NULL, NULL);

INSERT INTO dim_attribute_key (id, code, value_type, is_filterable, description, is_active) VALUES
  (1, 'is_art_form', 'boolean', 1, 'The programme is an art form', 1),
  (2, 'album_type', 'string', 1, 'Legacy album type code', 1),
  (3, 'individual_purchase', 'boolean', 1, 'Album can be bought on its own', 1),
  (4, 'subscription_eligible', 'boolean', 1, 'Album is included in a subscription', 1),
  (5, 'event_id', 'number', 0, 'Legacy gallery event id', 1),
  (6, 'gallery_from', 'date', 0, 'Gallery start date', 1),
  (7, 'gallery_to', 'date', 0, 'Gallery end date', 1);

INSERT INTO dim_class_area (id, code, label, short_label, category_domain, category_label, item_noun, item_noun_plural, audio_download_after_days, sort_order, is_active) VALUES
  (1, 'dance', 'Dance classes', 'Dance', 'dance', 'Art form', 'class', 'classes', 14, 1, 1),
  (2, 'music', 'Music classes', 'Music', 'music', 'Music category', 'class', 'classes', 14, 2, 0),
  (3, 'culture', 'Beyond Dance', 'Beyond Dance', 'culture', 'Topic', 'series', 'series', 14, 3, 1);

INSERT INTO dim_contributor_role (id, code, label, sort_order, is_active) VALUES
  (1, 'primary', 'Primary guru', 1, 1),
  (2, 'co_teacher', 'Co-teacher', 2, 1),
  (3, 'artist', 'Artist', 3, 1),
  (4, 'producer', 'Producer', 4, 1),
  (5, 'credit', 'Credit', 5, 1);

INSERT INTO dim_conversion_trigger (id, code, name, description, is_active) VALUES
  (1, 'free_trial', 'Free trial', 'Responds to low-commitment entry points', 1),
  (2, 'guru_trust', 'Guru trust', 'Focused on a specific guru''s credibility', 1),
  (3, 'discount', 'Discount', 'Price-sensitive, responds to offers', 1),
  (4, 'urgency', 'Urgency', 'Responds to scarcity or time-limited signals', 1),
  (5, 'peer_review', 'Peer review', 'Needs social proof before deciding', 1),
  (6, 'price_drop', 'Price drop', 'Viewed pricing and left, so a lower price may bring them back', 1);

INSERT INTO dim_experience (id, code, name, user_intent, primary_signals, is_active) VALUES
  (1, 'explore-dance', 'Explore Dance', 'I am discovering Indian classical dance', 'New visitor, broad interest, social media source', 1),
  (2, 'discover-gurus', 'Discover Gurus', 'I want to find a teacher', 'Viewed several guru profiles, searched by style', 1),
  (3, 'find-classes', 'Find Classes', 'I want to see what classes are available', 'Clicked the class grid, viewed pricing', 1),
  (4, 'start-learning', 'Start Learning', 'I want to begin my learning journey', 'Beginner signals, viewed enrolment pages', 1),
  (5, 'continue-learning', 'Continue Learning', 'I am already a student', 'Has purchase history, returns directly', 1),
  (6, 'attend-events', 'Attend Events', 'I want to attend a performance or workshop', 'Viewed events, seasonal campaign traffic', 1);

INSERT INTO dim_intent_dimension (id, code, name, allows_multiple, example_values, is_active) VALUES
  (1, 'experience', 'Experience', 1, 'explore-dance, find-classes', 1),
  (2, 'dance_form', 'Dance form', 1, 'mohiniyattam, bharatanatyam', 1),
  (3, 'content_focus', 'Content focus', 1, 'programme, video, article', 1),
  (4, 'target_content', 'Target content', 1, 'programme_id\:442', 1),
  (5, 'purchase_readiness', 'Purchase readiness', 0, 'browsing, evaluating, high', 1),
  (6, 'budget_range', 'Budget range', 0, 'low, mid, high', 1),
  (7, 'conversion_trigger', 'Conversion trigger', 1, 'free_trial, guru_trust, discount', 1),
  (8, 'for_self_or_child', 'For self or child', 0, 'for_self, for_child', 1),
  (9, 'visit_goal', 'Visit goal', 0, 'browse, compare, evaluate, purchase', 1),
  (10, 'journey_step', 'Journey step', 1, 'first-lesson, class-recommendation', 1);

INSERT INTO dim_learning_state (id, state_no, code, name, user_goal, platform_goal, is_active) VALUES
  (1, 1, 'curious_visitor', 'Curious Visitor', 'Discover what this is', 'Inspire. Create wonder.', 1),
  (2, 2, 'explorer', 'Explorer', 'Find what interests me', 'Guide discovery. Build interest.', 1),
  (3, 3, 'beginner_student', 'Beginner Student', 'Start learning', 'Reduce hesitation. Enable the first step.', 1),
  (4, 4, 'active_learner', 'Active Learner', 'Continue learning', 'Deepen engagement. Build the habit.', 1),
  (5, 5, 'serious_practitioner', 'Serious Practitioner', 'Advance my practice', 'Offer depth, challenge and community.', 1),
  (6, 6, 'community_member', 'Community Member', 'Belong to something', 'Celebrate. Connect. Involve.', 1);

INSERT INTO dim_referral_source (id, code, name, initial_experience_id, initial_confidence, initial_note, is_active) VALUES
  (1, 'instagram_ad', 'Instagram ad (dance form)', 1, 0.35, NULL, 1),
  (2, 'google_search', 'Google search for classes', 3, 0.55, NULL, 1),
  (3, 'direct_returning', 'Direct, returning visitor with a profile', NULL, 0.65, 'profile-driven', 1),
  (4, 'email_campaign', 'Email campaign for beginners', 4, 0.40, NULL, 1),
  (5, 'direct_new', 'Direct, no profile', NULL, 0.05, 'none', 1);

INSERT INTO dim_section_type (id, code, label, sort_order, is_active) VALUES
  (1, 'what_you_learn', 'What you will learn', 1, 1),
  (2, 'requirements', 'Requirements', 2, 1),
  (3, 'includes', 'What is included', 3, 1),
  (4, 'description', 'Description', 4, 1),
  (5, 'extra', 'More information', 5, 1);

INSERT INTO dim_track_type (id, code, label, sort_order, is_active, legacy_table, legacy_id) VALUES
  (1, 'explanation', 'Explanation', 1, 1, 'tb_video_track_type', 1),
  (2, 'teach', 'Teach', 2, 1, 'tb_video_track_type', 2),
  (3, 'performance', 'Performance', 3, 1, 'tb_video_track_type', 3),
  (4, 'poem_in_action', 'Poem in action', 4, 1, 'tb_video_track_type', 4);

INSERT INTO cfg_setting (code, int_value, updated_by) VALUES
  ('checkout_close_hours', 24, NULL),
  ('one_device_sign_in', 1, NULL);

INSERT INTO usr_permissions (id, code, resource, action, is_sensitive, description) VALUES
  (1, 'programme.view', 'programme', 'view', 0, 'See classes, music, galleries, products, articles and media'),
  (2, 'programme.update', 'programme', 'update', 0, 'Edit catalogue content'),
  (3, 'programme.publish', 'programme', 'publish', 0, 'Make catalogue content live'),
  (4, 'price.view', 'price', 'view', 0, 'See prices'),
  (5, 'price.update', 'price', 'update', 1, 'Change prices'),
  (6, 'payout.view', 'payout', 'view', 0, 'See payouts'),
  (7, 'payout.approve', 'payout', 'approve', 1, 'Approve and pay a payout. Not your own'),
  (8, 'refund.create', 'refund', 'create', 1, 'Create a refund'),
  (9, 'transaction.view', 'transaction', 'view', 0, 'See transactions and orders'),
  (10, 'report.export', 'report', 'export', 0, 'Export reports'),
  (11, 'bank_details.reveal', 'bank_details', 'reveal', 1, 'See a full bank account number'),
  (12, 'customer.view', 'customer', 'view', 0, 'See customer accounts'),
  (13, 'purchase.view', 'purchase', 'view', 0, 'See what a customer bought'),
  (15, 'feedback.view', 'feedback', 'view', 0, 'Read reviews and feedback'),
  (16, 'feedback.respond', 'feedback', 'respond', 0, 'Approve reviews and reply to feedback'),
  (17, 'feedback.hide', 'feedback', 'hide', 0, 'Reject or hide a review, close feedback'),
  (18, 'policy.manage', 'policy', 'manage', 1, 'Grant and revoke policies. Superadmin by default'),
  (19, 'contributor.update', 'contributor', 'update', 0, 'Add and edit gurus and artists'),
  (20, 'customer.update', 'customer', 'update', 0, 'Edit customer details and account status'),
  (21, 'bank_details.update', 'bank_details', 'update', 1, 'Add and change bank details'),
  (22, 'order.update', 'order', 'update', 0, 'Record paid offline sales, cancel orders, ship products'),
  (23, 'entitlement.update', 'entitlement', 'update', 1, 'Give, extend and take away access'),
  (24, 'coupon.manage', 'coupon', 'manage', 0, 'Create and change discounts and their codes'),
  (25, 'payout.request', 'payout', 'request', 0, 'Request a payout'),
  (26, 'revenue.manage', 'revenue', 'manage', 1, 'Change deduction heads, revenue rates, shares and class exceptions'),
  (27, 'report.view', 'report', 'view', 0, 'See reports'),
  (28, 'composer.manage', 'composer', 'manage', 0, 'Change page blocks and zones'),
  (29, 'settings.manage', 'settings', 'manage', 0, 'Change reference lists'),
  (30, 'audit.view', 'audit', 'view', 0, 'See the activity and sign-in logs'),
  (31, 'customer.email', 'customer', 'email', 1, 'Change a customer''s email, or mark it verified by hand'),
  (32, 'order.mark_paid', 'order', 'mark_paid', 1, 'Mark an order paid, or record a sale given free');

INSERT INTO usr_policies (id, code, name, actor_role, max_scope, is_system, description) VALUES
  (1, 'catalogue_manager', 'Catalogue manager', 'admin', 'all', 1, 'Classes, videos and prices. No payouts or refunds.'),
  (2, 'content_editor', 'Content editor', 'admin', 'all', 1, 'Edit class and article content. No pricing or money.'),
  (3, 'finance', 'Finance', 'admin', 'filtered', 1, 'Payouts, refunds, transactions and reports. No catalogue edits or account deletion.'),
  (4, 'support', 'Support', 'admin', 'filtered', 1, 'Look up and help customers: their details, orders and access. No bank details or refunds.'),
  (5, 'moderator', 'Moderator', 'admin', 'all', 1, 'Reviews and feedback: read, reply and hide. No pricing or money.'),
  (6, 'contributor_own', 'Contributor (own work)', 'contributor', 'filtered', 1, 'Own classes and their videos, replies to own feedback, own earnings. No other contributor data.');

INSERT INTO usr_policy_permissions (policy_id, permission_id) VALUES
  (1, 1),
  (2, 1),
  (3, 1),
  (4, 1),
  (5, 1),
  (6, 1),
  (1, 2),
  (2, 2),
  (6, 2),
  (1, 3),
  (1, 4),
  (3, 4),
  (1, 5),
  (3, 6),
  (6, 6),
  (3, 7),
  (3, 8),
  (3, 9),
  (4, 9),
  (3, 10),
  (3, 11),
  (3, 12),
  (4, 12),
  (5, 12),
  (3, 13),
  (4, 13),
  (5, 15),
  (5, 16),
  (6, 16),
  (5, 17),
  (1, 19),
  (2, 19),
  (4, 20),
  (3, 21),
  (4, 22),
  (4, 23),
  (3, 25),
  (3, 26),
  (1, 27),
  (3, 27),
  (1, 28),
  (1, 29),
  (4, 31),
  (4, 32);

INSERT INTO cnt_site_page (id, path, name, meta_title, meta_description, share_image_key, sort_order, updated_by) VALUES
  (1, '/', 'Home', NULL, NULL, NULL, 1, NULL),
  (2, '/dance-classes', 'Dance classes', NULL, NULL, NULL, 2, NULL),
  (3, '/beyond-dance', 'Beyond Dance', NULL, NULL, NULL, 3, NULL),
  (4, '/workshops', 'Workshops', NULL, NULL, NULL, 4, NULL),
  (5, '/free', 'Free', NULL, NULL, NULL, 5, NULL),
  (6, '/music', 'Music', NULL, NULL, NULL, 6, NULL),
  (7, '/gurus', 'Gurus', NULL, NULL, NULL, 7, NULL),
  (8, '/shop', 'Shop', NULL, NULL, NULL, 8, NULL),
  (9, '/latest', 'Latest', NULL, NULL, NULL, 9, NULL),
  (10, '/about', 'About us', NULL, NULL, NULL, 10, NULL),
  (11, '/contact', 'Contact us', NULL, NULL, NULL, 11, NULL),
  (12, '/photo-gallery', 'Photo gallery', NULL, NULL, NULL, 12, NULL),
  (13, '/video-gallery', 'Video gallery', NULL, NULL, NULL, 13, NULL);

INSERT INTO cms_layout (id, code, name, structure, grid_spec, responsive_spec, spacing_tokens, is_active) VALUES
  (1, 'hero', 'Hero', 'Full width. Large image or video with overlaid text.', NULL, NULL, NULL, 1),
  (2, 'story', 'Story', 'Two columns: image left, text right, or the reverse.', NULL, NULL, NULL, 1),
  (3, 'card_grid', 'Card grid', 'Three or four columns, then two, then one.', '{"card": ["image", "title", "subtitle", "meta", "cta"], "columns": {"mobile": 1, "tablet": 2, "desktop": [3, 4]}}', '{"mobile": "1 column", "tablet": "2 columns", "desktop": "3 or 4 columns"}', NULL, 1),
  (4, 'carousel', 'Carousel', 'Horizontally scrollable cards.', NULL, NULL, NULL, 1),
  (5, 'video_feature', 'Video feature', 'Large video player with supporting text alongside.', NULL, NULL, NULL, 1),
  (6, 'comparison', 'Comparison', 'Side-by-side comparison, as a table or cards.', NULL, NULL, NULL, 1),
  (7, 'testimonial', 'Testimonial', 'Quote-forward design with the student photo and text.', NULL, NULL, NULL, 1),
  (8, 'cta', 'Call to action', 'High contrast and centred, with a single focal point.', NULL, NULL, NULL, 1);

INSERT INTO cms_block (id, slug, name, purpose, layout_id, suited_zones, suited_learning_states, confidence_min, confidence_max, conversion_weight, cta_config, is_active) VALUES
  (1, 'dance_form_explorer', 'Dance form explorer', 'Discovery of dance traditions.', 3, '["exploration"]', NULL, NULL, NULL, 0.20, NULL, 1),
  (2, 'class_grid', 'Class grid', 'Browse and compare classes.', 3, '["exploration"]', NULL, NULL, NULL, 0.50, NULL, 1),
  (3, 'recommendation', 'Recommendation', 'Personalised suggestions from the intent engine.', 4, '["guidance", "continuation"]', NULL, NULL, NULL, 0.70, NULL, 1),
  (4, 'cta_banner', 'CTA banner', 'Convert interest into action.', 8, '["decision"]', NULL, NULL, NULL, 0.90, NULL, 1),
  (5, 'conversation_prompt', 'Conversation prompt', 'Guide unsure visitors. A UI container the agent fills at runtime.', 8, '["guidance"]', NULL, NULL, NULL, 0.50, NULL, 1),
  (6, 'hero', 'Hero', 'First impression. Orient and inspire.', 1, '["orientation"]', NULL, NULL, NULL, 0.30, NULL, 1),
  (7, 'event_feature', 'Event feature', 'Promote events and workshops.', 1, '["continuation"]', NULL, NULL, NULL, 0.50, NULL, 1),
  (8, 'story', 'Story', 'Emotional narrative. Human connection.', 2, '["context"]', NULL, NULL, NULL, 0.20, NULL, 1),
  (9, 'guru_profile', 'Guru profile', 'Build trust in a specific teacher.', 2, '["exploration", "proof"]', NULL, NULL, NULL, 0.50, NULL, 1),
  (10, 'student_story', 'Student story', 'Narrative social proof.', 2, '["proof"]', NULL, NULL, NULL, 0.50, NULL, 1),
  (11, 'testimonial', 'Testimonial', 'Social proof. Trust building.', 7, '["proof"]', NULL, NULL, NULL, 0.50, NULL, 1),
  (12, 'video_feature', 'Video feature', 'Sample content. Remove hesitation.', 5, NULL, NULL, NULL, NULL, 0.50, NULL, 0);

INSERT INTO cms_block_slot (id, block_id, slug, label, slot_type, content_type, ranking_signal, max_length, fallback_value, is_required, sort_order) VALUES
  (1, 2, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 1, 1),
  (2, 2, 'items', 'Classes', 'content_array', 'programme', 'relevance', 12, NULL, 1, 2),
  (3, 5, 'agent_message', 'What the agent says or asks', 'text', NULL, NULL, 400, NULL, 1, 1),
  (4, 5, 'input_area', 'Where the visitor replies', 'text', NULL, NULL, NULL, NULL, 1, 2),
  (5, 4, 'headline', 'Headline', 'text', NULL, NULL, 80, NULL, 1, 1),
  (6, 4, 'subheadline', 'Subheadline', 'text', NULL, NULL, 120, NULL, 0, 2),
  (7, 4, 'cta', 'Button (label and link)', 'cta', NULL, NULL, NULL, NULL, 1, 3),
  (8, 4, 'background_image', 'Background image', 'media', NULL, NULL, NULL, NULL, 0, 4),
  (9, 9, 'photo', 'Photo', 'media', NULL, NULL, NULL, NULL, 1, 1),
  (10, 9, 'name', 'Name', 'text', NULL, NULL, 80, NULL, 1, 2),
  (11, 9, 'dance_form', 'Dance form', 'text', NULL, NULL, 60, NULL, 1, 3),
  (12, 9, 'bio_short', 'Short biography', 'text', NULL, NULL, 300, NULL, 1, 4),
  (13, 9, 'classes_link', 'Link to their classes', 'cta', NULL, NULL, NULL, NULL, 1, 5),
  (14, 6, 'headline', 'Headline', 'text', NULL, NULL, 80, NULL, 1, 1),
  (15, 6, 'subheadline', 'Subheadline', 'text', NULL, NULL, 120, NULL, 1, 2),
  (16, 6, 'media', 'Image or video', 'media', NULL, NULL, NULL, NULL, 1, 3),
  (17, 6, 'cta_primary', 'Main button', 'cta', NULL, NULL, NULL, NULL, 1, 4),
  (18, 6, 'cta_secondary', 'Second link', 'cta', NULL, NULL, NULL, NULL, 0, 5),
  (19, 8, 'headline', 'Headline', 'text', NULL, NULL, 80, NULL, 1, 1),
  (20, 8, 'body_text', 'Story text', 'text', NULL, NULL, 1200, NULL, 1, 2),
  (21, 8, 'media', 'Image or video', 'media', NULL, NULL, NULL, NULL, 0, 3),
  (22, 8, 'optional_quote', 'Quote', 'text', NULL, NULL, 240, NULL, 0, 4),
  (23, 11, 'items', 'Testimonials', 'content_array', 'testimonial', 'relevance', 6, NULL, 1, 1),
  (24, 12, 'video_url', 'Video', 'media', NULL, NULL, NULL, NULL, 1, 1),
  (25, 12, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 1, 2),
  (26, 12, 'description', 'Description', 'text', NULL, NULL, 300, NULL, 0, 3),
  (27, 12, 'cta', 'Button', 'cta', NULL, NULL, NULL, NULL, 0, 4);

INSERT INTO cms_block_variant (id, block_id, slug, label, suited_learning_states, confidence_min, confidence_max, priority, config, is_active) VALUES
  (1, 6, 'hero_image_overlay', 'Hero with image overlay', NULL, NULL, NULL, 100, NULL, 1),
  (2, 2, 'class_grid_3col', 'Class grid, three columns', NULL, NULL, NULL, 100, NULL, 1);

INSERT INTO cms_cta_style (id, code, label, aggressiveness, confidence_band, confidence_min, confidence_max, example_text) VALUES
  (1, 'ghost', 'Ghost', 1, 'low', 0.00, 0.40, 'Learn more'),
  (2, 'inline', 'Inline', 2, 'low_medium', 0.20, 0.60, 'Explore Mohiniyattam classes'),
  (3, 'primary', 'Primary', 3, 'medium', 0.40, 0.65, 'Try your first class'),
  (4, 'sticky', 'Sticky', 4, 'high', 0.65, 0.85, 'Sticky bottom bar: Enrol now'),
  (5, 'floating', 'Floating', 5, 'very_high', 0.85, 1.00, 'Floating button that follows the scroll');

INSERT INTO cms_zone (id, code, name, purpose, sort_order, can_skip, can_promote, promote_confidence) VALUES
  (1, 'orientation', 'Orientation', 'Tell the visitor where they are', 1, 0, 0, NULL),
  (2, 'context', 'Context and story', 'Create emotional connection and meaning', 2, 1, 0, NULL),
  (3, 'exploration', 'Exploration', 'Let the visitor discover options', 3, 1, 0, NULL),
  (4, 'guidance', 'Guidance', 'Help the visitor choose', 4, 1, 0, NULL),
  (5, 'proof', 'Proof and trust', 'Remove hesitation', 5, 1, 0, NULL),
  (6, 'decision', 'Decision', 'Convert interest into action', 6, 0, 1, 0.65),
  (7, 'continuation', 'Continuation', 'Keep the journey going', 7, 1, 0, NULL);
