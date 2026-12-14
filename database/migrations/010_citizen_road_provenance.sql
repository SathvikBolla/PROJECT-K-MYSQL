ALTER TABLE citizen_road_points
    ADD COLUMN source_name VARCHAR(80) NOT NULL DEFAULT 'US Census Bureau 2025 TIGER/Line roads',
    ALGORITHM=INSTANT;
