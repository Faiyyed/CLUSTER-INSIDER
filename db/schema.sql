-- One row per Form 4 filing we've downloaded (stops us downloading it twice)
CREATE TABLE filings (
    accession_no   TEXT PRIMARY KEY,
    issuer_cik     TEXT NOT NULL,
    filed_at       TIMESTAMP NOT NULL,
    xml_url        TEXT
);

-- One row per individual trade inside a filing
CREATE TABLE transactions (
    id             SERIAL PRIMARY KEY,
    accession_no   TEXT REFERENCES filings(accession_no),
    issuer_cik     TEXT NOT NULL,
    ticker         TEXT,
    company_name   TEXT,
    insider_cik    TEXT NOT NULL,
    insider_name   TEXT,
    is_officer     BOOLEAN,
    is_director    BOOLEAN,
    officer_title  TEXT,
    trans_date     DATE NOT NULL,
    trans_code     CHAR(1),
    shares         NUMERIC,
    price          NUMERIC,
    value          NUMERIC GENERATED ALWAYS AS (shares * price) STORED,
    shares_after   NUMERIC,
    is_10b5_1      BOOLEAN,
    UNIQUE (accession_no, insider_cik, trans_date, shares, price)
);
CREATE INDEX ON transactions (issuer_cik, trans_date) WHERE trans_code = 'P';

-- One row per detected cluster buy
CREATE TABLE clusters (
    id             SERIAL PRIMARY KEY,
    issuer_cik     TEXT,
    ticker         TEXT,
    window_start   DATE,
    window_end     DATE,
    n_insiders     INT,
    total_value    NUMERIC,
    score          NUMERIC,
    alerted        BOOLEAN DEFAULT FALSE,
    flag           TEXT,
    UNIQUE (issuer_cik, window_start)
);

CREATE TABLE IF NOT EXISTS cluster_returns (
    issuer_cik    TEXT,
    window_start  DATE,
    symbol        TEXT,
    last_filed    DATE,
    entry_date    DATE,
    entry_price   NUMERIC,
    ret_30  NUMERIC, spy_30  NUMERIC,
    ret_90  NUMERIC, spy_90  NUMERIC,
    ret_180 NUMERIC, spy_180 NUMERIC,
    iwm_30  NUMERIC, iwm_90  NUMERIC, iwm_180 NUMERIC,
    computed_at   TIMESTAMP,
    PRIMARY KEY (issuer_cik, window_start)
);
EOF

