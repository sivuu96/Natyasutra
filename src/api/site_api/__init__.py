"""The public site's read API: GET /api/compose builds a page for the website (studio/docs/page-composer.md).

It reads the same database as the admin and shares its ORM models and fill rules (``app.models``,
``app.fill_rules``), so src/admin must be on the import path (see src/api/README.md).
"""
