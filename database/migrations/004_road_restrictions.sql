CREATE TABLE IF NOT EXISTS road_restrictions (
    extract_id BIGINT UNSIGNED NOT NULL,
    osm_relation_id BIGINT UNSIGNED NOT NULL,
    members JSON NOT NULL,
    tags JSON NOT NULL,
    PRIMARY KEY (extract_id, osm_relation_id),
    FOREIGN KEY (extract_id) REFERENCES road_extracts(id)
) ENGINE=InnoDB;
