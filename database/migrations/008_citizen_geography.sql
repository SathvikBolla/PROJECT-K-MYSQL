CREATE TABLE IF NOT EXISTS citizen_geography_states (
    code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS citizen_geographies (
    id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    state_code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    name VARCHAR(150) NOT NULL,
    official_name VARCHAR(180) NOT NULL,
    context VARCHAR(150) NOT NULL,
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL,
    source VARCHAR(80) NOT NULL,
    KEY ix_geography_scope (state_code, name, id),
    UNIQUE KEY uq_geography_state (id, state_code),
    FOREIGN KEY (state_code) REFERENCES citizen_geography_states(code),
    CHECK (latitude BETWEEN -85 AND 85 AND longitude BETWEEN -180 AND 180)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS citizen_geography_links (
    city_id BIGINT UNSIGNED PRIMARY KEY,
    state_code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    geography_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    KEY ix_geography_links (geography_id),
    FOREIGN KEY (city_id, state_code) REFERENCES cities(id, state_code),
    FOREIGN KEY (geography_id, state_code) REFERENCES citizen_geographies(id, state_code)
) ENGINE=InnoDB;
