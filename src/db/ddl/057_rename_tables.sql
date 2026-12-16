-- 057_rename_tables.sql: five tables get names that say what they hold. No column, key or row changes.
-- RENAME TABLE keeps each table's data, indexes and foreign keys, and the foreign keys of other tables that
-- point at it follow the new name. The constraint names (fk_*) stay as they are, so they stay unique.
--
--   usr_contributor_links   -> usr_account_contributor      joins a login to an artist or guru; it is not a list of web links
--   usr_profiles            -> usr_customer_profile         a customer's personal details
--   usr_learner_profile     -> usr_learner_model            what the system works out about a learner
--   usr_profile_interest    -> usr_learner_interest_score   a worked-out score, not a stated interest
--   usr_account_interests   -> usr_customer_interest        interests and topics a customer chose
--
-- One statement, so MySQL renames all five together or none.

RENAME TABLE
  usr_contributor_links TO usr_account_contributor,
  usr_profiles TO usr_customer_profile,
  usr_learner_profile TO usr_learner_model,
  usr_profile_interest TO usr_learner_interest_score,
  usr_account_interests TO usr_customer_interest;
