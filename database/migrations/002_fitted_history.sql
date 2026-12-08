CREATE TABLE IF NOT EXISTS ml_fitted_history (
    model_version_id BIGINT UNSIGNED NOT NULL,
    level VARBINARY(64) NOT NULL,
    lookup_key VARBINARY(512) NOT NULL,
    available BIGINT NOT NULL,
    ordinal BIGINT NOT NULL,
    observation_count BIGINT NOT NULL,
    severity_total BIGINT NOT NULL,
    high_count BIGINT NOT NULL,
    PRIMARY KEY (model_version_id, level, lookup_key, available DESC, ordinal DESC),
    FOREIGN KEY (model_version_id) REFERENCES ml_model_versions(id)
) ENGINE=InnoDB;
