-- The site visitors may break from the public page (see demo.py). At most one.
ALTER TABLE sites ADD COLUMN is_demo boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX one_demo_site ON sites (is_demo) WHERE is_demo;
