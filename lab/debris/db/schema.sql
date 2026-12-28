-- Space debris predictions, the orbits that check them, and the space weather around them.
-- Safe to run again: nothing here drops or changes data.

CREATE TABLE IF NOT EXISTS object (
    norad      integer PRIMARY KEY,           -- public catalogue number
    name       text NOT NULL,
    cloud      text,                          -- which breakup it came from
    decayed_on date                           -- the day it burned up, if it has
);

CREATE TABLE IF NOT EXISTS orbit (
    norad       integer NOT NULL REFERENCES object,
    epoch       timestamptz NOT NULL,         -- the moment the orbit describes
    seen_at     timestamptz NOT NULL,         -- when we first downloaded it
    mean_motion double precision NOT NULL CHECK (mean_motion > 0),   -- turns per day
    eccentricity double precision NOT NULL CHECK (eccentricity >= 0 AND eccentricity < 1),
    inclination double precision NOT NULL,
    bstar       double precision NOT NULL,    -- drag term
    perigee_km  double precision NOT NULL,    -- lowest height above the ground
    PRIMARY KEY (norad, epoch)
);

CREATE TABLE IF NOT EXISTS run (
    run_id   integer PRIMARY KEY,
    made_at  timestamptz NOT NULL UNIQUE,
    file     text NOT NULL UNIQUE,
    sha256   char(64) NOT NULL,
    model    text NOT NULL,
    promised integer NOT NULL                 -- rows the signed ledger says the file holds
);

CREATE TABLE IF NOT EXISTS prediction (
    run_id         integer NOT NULL REFERENCES run,
    norad          integer NOT NULL REFERENCES object,
    days_ahead     smallint NOT NULL CHECK (days_ahead IN (1, 2, 3, 7)),
    orbit_epoch    timestamptz NOT NULL,      -- the orbit the prediction started from
    target_at      timestamptz NOT NULL,
    sgp4_range_km  double precision NOT NULL CHECK (sgp4_range_km > 0),   -- meant to hold 90% of the time
    ai_range_km    double precision NOT NULL CHECK (ai_range_km > 0),
    PRIMARY KEY (run_id, norad, days_ahead),
    FOREIGN KEY (norad, orbit_epoch) REFERENCES orbit
);

CREATE TABLE IF NOT EXISTS score (
    run_id     integer NOT NULL,
    norad      integer NOT NULL,
    days_ahead smallint NOT NULL,
    truth_epoch timestamptz NOT NULL,         -- the later orbit used as the answer
    sgp4_km    double precision NOT NULL CHECK (sgp4_km >= 0),
    ai_km      double precision NOT NULL CHECK (ai_km >= 0),
    PRIMARY KEY (run_id, norad, days_ahead),
    FOREIGN KEY (run_id, norad, days_ahead) REFERENCES prediction,
    FOREIGN KEY (norad, truth_epoch) REFERENCES orbit
);

CREATE TABLE IF NOT EXISTS space_weather (
    day  date PRIMARY KEY,
    f107 double precision NOT NULL,           -- radio brightness of the Sun
    ap   double precision                     -- how disturbed Earth's magnetic field was
);

-- The model's exam: past predictions replayed on pieces it had never seen.
CREATE TABLE IF NOT EXISTS past_case (
    norad      integer NOT NULL REFERENCES object,
    epoch      timestamptz NOT NULL,
    days_ahead double precision NOT NULL,
    perigee_km double precision NOT NULL,
    sgp4_km    double precision NOT NULL,
    ai_km      double precision NOT NULL,
    PRIMARY KEY (norad, epoch, days_ahead)
);

CREATE OR REPLACE VIEW checked AS
SELECT p.run_id, r.made_at, p.norad, p.days_ahead, p.target_at,
       s.sgp4_km, s.ai_km, p.sgp4_range_km, p.ai_range_km,
       s.sgp4_km <= p.sgp4_range_km AS sgp4_held,
       s.ai_km <= p.ai_range_km AS ai_held,
       o.perigee_km, o.bstar
FROM score s
JOIN prediction p USING (run_id, norad, days_ahead)
JOIN run r USING (run_id)
JOIN orbit o ON (o.norad, o.epoch) = (p.norad, p.orbit_epoch);
