CREATE TABLE IF NOT EXISTS routing_location_checks (
    location_id BIGINT UNSIGNED PRIMARY KEY,
    input_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    graph_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    anchor_location_id BIGINT UNSIGNED NOT NULL,
    road_context VARCHAR(255),
    checked_departure DATETIME NOT NULL,
    FOREIGN KEY (location_id) REFERENCES locations(id),
    FOREIGN KEY (anchor_location_id) REFERENCES locations(id)
) ENGINE=InnoDB;
