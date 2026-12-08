INSERT INTO severity_categories (code, label, display_order)
VALUES ('S1', 'Low', 1), ('S2', 'Moderate', 2), ('S3', 'High', 3), ('Unknown', 'Unknown', 4)
AS incoming ON DUPLICATE KEY UPDATE label=incoming.label, display_order=incoming.display_order;

INSERT INTO government_roles (code, label)
VALUES ('viewer', 'Government Viewer'), ('editor', 'Government Editor'), ('administrator', 'Government Administrator')
AS incoming ON DUPLICATE KEY UPDATE label=incoming.label;
