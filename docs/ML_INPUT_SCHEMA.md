# Phase 4 model input schema

`POST /api/v1/ml/predict` accepts exactly one of `{"accident_id": 123}` and `{"features": {...}}`. It is available through the same loopback or exact-Origin trusted-network boundary as Government writes. The prediction itself is read-only. Request bodies are limited to 8 KiB.

A record ID must identify an active imported observation. The server uses the original source payload for time, geography, weather and road features, even when the record has been edited. The response identifies the input source and separately provides the saved recorded severity. Government-entered rows can be predicted with explicitly supplied source fields.

| Requirement | Source column names and semantics |
| --- | --- |
| Required | `Start_Time` uses a local ISO date/time, optionally to six fractional digits, with no UTC offset. `Start_Lat` and `Start_Lng` are finite WGS84 coordinates. `State` is a two-letter upper-case code. |
| Optional place and category strings | `City`, `County`, `Street`, `Wind_Direction`, `Weather_Condition`, `Sunrise_Sunset`. The frozen vocabulary handles missing and unseen categories. |
| Optional weather numbers | `Temperature(F)`, `Humidity(%)`, `Pressure(in)`, `Visibility(mi)`, `Wind_Speed(mph)`. Finite values outside the fitted validity ranges follow the original missing-value path. |
| Optional Boolean road features | `Amenity`, `Bump`, `Crossing`, `Give_Way`, `Junction`, `No_Exit`, `Railway`, `Roundabout`, `Station`, `Stop`, `Traffic_Calming`, `Traffic_Signal`, `Turning_Loop`. Missing features use the fitted modes internally. |

A missing required field returns HTTP 422 with “Prediction unavailable — insufficient model inputs.” Invalid coordinates, non-finite values, ambiguous timestamps, extra fields or simultaneous record and feature inputs also return 422. The target `Severity` is excluded from inference input. The app does not populate missing weather, dates or road conditions in accident records.

The original transform strips text, checks weather ranges, clips and imputes numerical values, applies the fitted Boolean modes and category vocabulary, constructs cyclical time fields, scales the K-Means inputs and uses the original road types and missingness flags. Frozen historical keys and smoothing produce the trained temporal features. The original cluster one-hot and exact final forest feature order are preserved.

Raw probabilities are returned in internal class order 1, 2, 3. The separately named adjusted scores apply the frozen decision multipliers and are used for the predicted class. [Parity report](ML_PARITY_REPORT.md)
