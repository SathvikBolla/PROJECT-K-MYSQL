CREATE TABLE IF NOT EXISTS road_node_barriers (
    extract_id BIGINT UNSIGNED NOT NULL,
    osm_node_id BIGINT UNSIGNED NOT NULL,
    tags JSON NOT NULL,
    PRIMARY KEY (extract_id, osm_node_id),
    FOREIGN KEY (extract_id, osm_node_id) REFERENCES road_nodes(extract_id, osm_node_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS road_barrier_imports (
    extract_id BIGINT UNSIGNED PRIMARY KEY,
    source_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    barrier_count INT UNSIGNED NOT NULL,
    FOREIGN KEY (extract_id) REFERENCES road_extracts(id)
) ENGINE=InnoDB;
