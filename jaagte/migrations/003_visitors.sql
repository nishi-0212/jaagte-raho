-- Sites added from the home page. `owner` is a hash of the visitor's cookie; the site is
-- shown only to them, and removed some days after their last visit.
ALTER TABLE sites ADD COLUMN owner text;
ALTER TABLE sites ADD COLUMN expires_at timestamptz;
CREATE INDEX sites_by_owner ON sites (owner) WHERE owner IS NOT NULL;
