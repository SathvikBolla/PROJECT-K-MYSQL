CREATE TABLE IF NOT EXISTS citizen_road_points (
    id BINARY(16) PRIMARY KEY,
    state_code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL,
    road_name VARCHAR(160) NOT NULL,
    source_file VARCHAR(80) CHARACTER SET ascii NOT NULL,
    source_feature VARCHAR(64) CHARACTER SET ascii NOT NULL,
    KEY ix_road_points_nearby (state_code, latitude, longitude),
    FOREIGN KEY (state_code) REFERENCES citizen_geography_states(code),
    CHECK (latitude BETWEEN -85 AND 85 AND longitude BETWEEN -180 AND 180)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS citizen_road_choices (
    geography_id VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    position SMALLINT UNSIGNED NOT NULL,
    point_id BINARY(16) NOT NULL,
    nearby BOOLEAN NOT NULL,
    PRIMARY KEY (geography_id, position),
    UNIQUE KEY uq_road_choice_point (geography_id, point_id),
    KEY ix_road_choice_point (point_id),
    FOREIGN KEY (point_id) REFERENCES citizen_road_points(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS citizen_road_imports (
    state_code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    source_digests JSON NOT NULL,
    FOREIGN KEY (state_code) REFERENCES citizen_geography_states(code)
) ENGINE=InnoDB;
