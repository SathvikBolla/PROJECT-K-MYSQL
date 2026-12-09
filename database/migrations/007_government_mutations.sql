SET @upgrade_accidents = IF(EXISTS(
  SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='accidents' AND COLUMN_NAME='change_actor'
), 'SELECT 1', 'ALTER TABLE accidents
  ADD COLUMN change_actor ENUM(''anonymous_local_demo'',''anonymous_private_network'',''system'') NULL,
  ADD COLUMN source_reference VARCHAR(160) NULL,
  ADD COLUMN request_key CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL,
  ADD COLUMN request_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
  ADD UNIQUE KEY uq_accident_request (request_key),
  ADD KEY ix_accidents_active_id (deleted_at,id),
  ADD KEY ix_accidents_active_date (deleted_at,occurred_at,id),
  DROP CHECK accidents_chk_6,
  ADD CONSTRAINT chk_government_attribution CHECK (origin <> ''government'' OR created_by IS NOT NULL OR change_actor IS NOT NULL)');
PREPARE upgrade_accidents_stmt FROM @upgrade_accidents;
EXECUTE upgrade_accidents_stmt;
DEALLOCATE PREPARE upgrade_accidents_stmt;

SET @upgrade_locations = IF(EXISTS(
  SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='locations' AND COLUMN_NAME='version'
), 'SELECT 1', 'ALTER TABLE locations
  ADD COLUMN version BIGINT UNSIGNED NOT NULL DEFAULT 1,
  ADD COLUMN deactivated_at DATETIME(6) NULL,
  ADD COLUMN revision_id BIGINT UNSIGNED NULL,
  ADD COLUMN change_actor ENUM(''anonymous_local_demo'',''anonymous_private_network'',''system'') NULL,
  ADD COLUMN request_key CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL,
  ADD COLUMN request_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
  ADD UNIQUE KEY uq_location_request (request_key),
  ADD KEY ix_locations_active_id (active,id),
  ADD CONSTRAINT fk_location_revision FOREIGN KEY (revision_id) REFERENCES dataset_revisions(id)');
PREPARE upgrade_locations_stmt FROM @upgrade_locations;
EXECUTE upgrade_locations_stmt;
DEALLOCATE PREPARE upgrade_locations_stmt;

CREATE TABLE IF NOT EXISTS dataset_write_lock (
    id TINYINT UNSIGNED PRIMARY KEY,
    CHECK (id=1)
) ENGINE=InnoDB;
INSERT IGNORE INTO dataset_write_lock VALUES (1);
