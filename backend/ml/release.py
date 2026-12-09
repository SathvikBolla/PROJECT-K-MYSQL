"""Identity of the frozen V12 release. No model deserialization or inference."""
NAME = "Hybrid_RF_KMeans_S20_W2_Adjusted"
VERSION = "rf-s20-w2-adjusted-7d1e7c9fa0bd"
MANIFEST_NAME = "optimized-model.manifest.json"
MANIFEST_SHA = "543050ab42f5809cdb61b464dd18e8aacc3addd50c82efd1a70d543f3d61b837"
FEATURE_COUNT = 159
DECISION_MULTIPLIERS = (1.0, 1.25, 1.25)
DATASET_LABELS = (2, 3, 4)

MODEL_ID = "rf-kmeans"
CLASS_ORDER = (1, 2, 3)
REFERENCE_COMMIT = "7da20300084abb81b534f6ff55b0c63057f9603f"
BUNDLE_SHA = "7d1e7c9fa0bd0ec2dea2b1c2ac89ced2e30ca032e6753d6c2ef2390ea8f3ad3d"
TEST_SHA = "e4337f3bb81c94324c164559c6a109c3acc88ab2152b006bc736e70d7a89344a"
ARCHIVED_REFERENCE_SHA = "321ae20eb5058bdc6e7cec02357f431d6822937d364d71295f5f04f0e278e95a"
LOOKUP_LEVELS = {"City": 139980, "County": 139987, "Location": 139987,
                 "Location_Fine": 139987, "Street": 139977}
DEPENDENCIES = {"numpy": "2.3.5", "pandas": "2.3.3", "scipy": "1.16.3",
                "scikit-learn": "1.7.2", "joblib": "1.5.2"}
