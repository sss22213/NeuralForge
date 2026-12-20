CREATE TABLE IF NOT EXISTS accounts(name text primary key, password text not null, created timestamptz default now());
CREATE TABLE IF NOT EXISTS preferences(who text primary key references accounts on delete cascade, locale text not null, theme text not null);
CREATE TABLE IF NOT EXISTS sessions(token text primary key,who text references accounts,expires timestamptz);
CREATE TABLE IF NOT EXISTS repos(id text primary key,owner text references accounts,name text,place text,created timestamptz default now(),unique(owner,name));
CREATE TABLE IF NOT EXISTS versions(id text primary key, repo text references repos, tag text, card jsonb, files jsonb, scan jsonb, behavior jsonb default '{"state":"未測"}', runtime jsonb, published boolean default false, created timestamptz default clock_timestamp(), unique(repo,tag));
CREATE INDEX IF NOT EXISTS v_repo ON versions(repo,created desc);
CREATE TABLE IF NOT EXISTS drafts(id text primary key,repo text references repos,tag text,card jsonb,plan jsonb,stage text default 'upload',error text default '',created timestamptz default now(), unique(repo,tag));
CREATE TABLE IF NOT EXISTS parts(draft text references drafts on delete cascade,idx int,part int,sha text,primary key(draft,idx,part));
CREATE TABLE IF NOT EXISTS marks(who text,kind text,target text,created timestamptz default now(),primary key(who,kind,target));
CREATE INDEX IF NOT EXISTS marks_by_target ON marks(target,kind);
CREATE TABLE IF NOT EXISTS downloads(vid text,visitor text,created timestamptz default now(),primary key(vid,visitor));
CREATE TABLE IF NOT EXISTS collections(id text primary key,owner text,title text,shared boolean);
CREATE TABLE IF NOT EXISTS items(collection text references collections on delete cascade,repo text,note text,position int,primary key(collection,repo));
CREATE TABLE IF NOT EXISTS comments(id text primary key,vid text,who text,body text,parent text,created timestamptz default clock_timestamp(),hidden boolean default false);
CREATE TABLE IF NOT EXISTS notices(id text primary key,who text,vid text,body text,seen boolean default false,created timestamptz default clock_timestamp());
CREATE TABLE IF NOT EXISTS datasets(id text primary key,owner text,title text,nrows int,origin text,created timestamptz default clock_timestamp());
CREATE TABLE IF NOT EXISTS jobs(id text primary key,owner text,kind text,params jsonb,vid text,phase text,upstream text,result jsonb default '{}',log text default '',offset_bytes int default 0,attempt int default 1,error text default '',dedupe text unique,cancel boolean default false,created timestamptz default clock_timestamp(),updated timestamptz default clock_timestamp());
CREATE INDEX IF NOT EXISTS jobs_phase ON jobs(phase,created);
CREATE TABLE IF NOT EXISTS locations (
  id text PRIMARY KEY,
  kind text NOT NULL,
  label text NOT NULL,
  path text NOT NULL,
  revision text NOT NULL DEFAULT '',
  created timestamptz DEFAULT clock_timestamp(),
  UNIQUE(kind,path,revision)
);
CREATE TABLE IF NOT EXISTS site_options (
  key text PRIMARY KEY,
  value text NOT NULL
);

-- Source metadata stays separate from public cards, file manifests and user uploads.
CREATE TABLE IF NOT EXISTS source_sync(
 location text primary key references locations on delete cascade,
 state text not null default 'pending', checked timestamptz, error text default ''
);
CREATE TABLE IF NOT EXISTS source_index(
 vid text primary key references versions on delete cascade,
 location text not null references locations,
 slot text not null, signature text not null,
 item jsonb not null, blocks jsonb, current_entry boolean not null default true,
 online boolean not null default true, state text not null default 'pending',
 error text default '', priority boolean default false, updated timestamptz default now()
);
CREATE UNIQUE INDEX IF NOT EXISTS current_source_slot ON source_index(slot) WHERE current_entry;
CREATE INDEX IF NOT EXISTS source_queue ON source_index(state,updated) WHERE current_entry;
CREATE TABLE IF NOT EXISTS source_links(
 location text references locations on delete cascade,
 slot text, folder text not null, primary key(location,slot)
);

-- Retained originals must not reappear as duplicates after the next discovery.
CREATE TABLE IF NOT EXISTS source_redirects(
 slot text primary key, signature text not null, origin text not null,
 vid text not null references versions on delete cascade
);
CREATE UNIQUE INDEX IF NOT EXISTS one_relocation_per_version ON jobs(vid)
 WHERE kind='relocate' and phase not in ('done','failed','cancelled');

-- Untagged datasets retain the original messages JSONL contract.
CREATE TABLE IF NOT EXISTS dataset_formats (
 id text primary key references datasets(id) on delete cascade,
 format text not null, text_field text not null
);
