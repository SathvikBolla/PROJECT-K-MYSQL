CREATE TABLE IF NOT EXISTS states (
    code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS cities (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    state_code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    name VARCHAR(150) COLLATE utf8mb4_0900_bin NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_state_city (state_code, name),
    UNIQUE KEY uq_city_state (id, state_code),
    FOREIGN KEY (state_code) REFERENCES states(code)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS severity_categories (
    code VARCHAR(7) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    label VARCHAR(40) NOT NULL,
    display_order TINYINT UNSIGNED NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS government_roles (
    code VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    label VARCHAR(60) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS government_users (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role_code VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    FOREIGN KEY (role_code) REFERENCES government_roles(code)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS government_sessions (
    token_hash BINARY(32) PRIMARY KEY,
    user_id BIGINT UNSIGNED NOT NULL,
    expires_at DATETIME(6) NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    KEY ix_sessions_expiry (expires_at),
    FOREIGN KEY (user_id) REFERENCES government_users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS dataset_revisions (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    actor_id BIGINT UNSIGNED,
    operation VARCHAR(40) NOT NULL,
    source_name VARCHAR(96),
    source_version VARCHAR(96),
    source_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_release (source_name, source_version),
    FOREIGN KEY (actor_id) REFERENCES government_users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS accidents (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    state_code CHAR(2) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    city_id BIGINT UNSIGNED,
    severity_code VARCHAR(7) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    original_severity SMALLINT,
    origin ENUM('historical', 'government') NOT NULL,
    source_id VARCHAR(128) COLLATE utf8mb4_0900_bin,
    source_name VARCHAR(96),
    revision_id BIGINT UNSIGNED NOT NULL,
    created_by BIGINT UNSIGNED,
    updated_by BIGINT UNSIGNED,
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL,
    end_latitude DOUBLE,
    end_longitude DOUBLE,
    occurred_at DATETIME(6),
    ended_at DATETIME(6),
    source_timezone VARCHAR(96),
    description TEXT,
    street VARCHAR(255),
    county VARCHAR(150),
    postal_code VARCHAR(32),
    weather_condition VARCHAR(150),
    road_condition VARCHAR(150),
    source_payload JSON,
    version BIGINT UNSIGNED NOT NULL DEFAULT 1,
    deleted_at DATETIME(6),
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_accident_source (source_name, source_id),
    KEY ix_accidents_geo (latitude, longitude),
    KEY ix_accidents_scope (state_code, city_id, deleted_at, occurred_at),
    KEY ix_accidents_severity (severity_code, deleted_at),
    CHECK (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180),
    CHECK (end_latitude BETWEEN -90 AND 90 AND end_longitude BETWEEN -180 AND 180),
    CHECK ((end_latitude IS NULL) = (end_longitude IS NULL)),
    CHECK (version > 0),
    CHECK (origin <> 'historical' OR (source_name IS NOT NULL AND source_id IS NOT NULL AND source_payload IS NOT NULL)),
    CHECK (origin <> 'government' OR created_by IS NOT NULL),
    FOREIGN KEY (state_code) REFERENCES states(code),
    FOREIGN KEY (city_id, state_code) REFERENCES cities(id, state_code),
    FOREIGN KEY (severity_code) REFERENCES severity_categories(code),
    FOREIGN KEY (revision_id) REFERENCES dataset_revisions(id),
    FOREIGN KEY (created_by) REFERENCES government_users(id),
    FOREIGN KEY (updated_by) REFERENCES government_users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS road_extracts (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    city_id BIGINT UNSIGNED NOT NULL UNIQUE,
    source_version VARCHAR(80) NOT NULL,
    source_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    bounds JSON NOT NULL,
    verified_at DATETIME(6) NOT NULL,
    FOREIGN KEY (city_id) REFERENCES cities(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS road_nodes (
    extract_id BIGINT UNSIGNED NOT NULL,
    osm_node_id BIGINT UNSIGNED NOT NULL,
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL,
    PRIMARY KEY (extract_id, osm_node_id),
    KEY ix_road_node_geo (extract_id, latitude, longitude),
    CHECK (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180),
    FOREIGN KEY (extract_id) REFERENCES road_extracts(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS road_edges (
    extract_id BIGINT UNSIGNED NOT NULL,
    osm_way_id BIGINT UNSIGNED NOT NULL,
    segment_number INT UNSIGNED NOT NULL,
    direction TINYINT NOT NULL,
    from_node BIGINT UNSIGNED NOT NULL,
    to_node BIGINT UNSIGNED NOT NULL,
    distance_m DOUBLE NOT NULL,
    road_name VARCHAR(255),
    speed_kph DOUBLE,
    direction_restriction VARCHAR(32) NOT NULL,
    tags JSON NOT NULL,
    geometry LINESTRING NOT NULL,
    PRIMARY KEY (extract_id, osm_way_id, segment_number, direction),
    KEY ix_edge_from (extract_id, from_node),
    KEY ix_edge_to (extract_id, to_node),
    CHECK (direction IN (-1, 1) AND from_node <> to_node AND distance_m > 0),
    CHECK (speed_kph > 0),
    FOREIGN KEY (extract_id, from_node) REFERENCES road_nodes(extract_id, osm_node_id),
    FOREIGN KEY (extract_id, to_node) REFERENCES road_nodes(extract_id, osm_node_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS locations (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    city_id BIGINT UNSIGNED NOT NULL,
    name VARCHAR(255) NOT NULL,
    latitude DOUBLE NOT NULL,
    longitude DOUBLE NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    source_name VARCHAR(40) NOT NULL,
    source_id VARCHAR(96) NOT NULL,
    extract_id BIGINT UNSIGNED,
    road_node BIGINT UNSIGNED,
    snap_distance_m DOUBLE,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_location_source (city_id, source_name, source_id),
    KEY ix_active_location (city_id, active, name),
    CHECK (latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180),
    CHECK ((extract_id IS NULL) = (road_node IS NULL)),
    CHECK (snap_distance_m >= 0),
    FOREIGN KEY (city_id) REFERENCES cities(id),
    FOREIGN KEY (extract_id, road_node) REFERENCES road_nodes(extract_id, osm_node_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    actor_id BIGINT UNSIGNED,
    revision_id BIGINT UNSIGNED,
    action VARCHAR(64) NOT NULL,
    entity VARCHAR(64) NOT NULL,
    entity_id VARCHAR(128),
    details JSON NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    KEY ix_audit_entity (entity, entity_id, created_at),
    FOREIGN KEY (actor_id) REFERENCES government_users(id),
    FOREIGN KEY (revision_id) REFERENCES dataset_revisions(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS ml_model_versions (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    model_key VARCHAR(96) NOT NULL,
    release_version VARCHAR(96) NOT NULL,
    manifest_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY uq_model_version (model_key, release_version)
) ENGINE=InnoDB;
