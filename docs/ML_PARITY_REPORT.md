# Phase 4 parity report

## Reference provenance

The exact archived `Final_Reference_Predictions.npz` with SHA-256 `321ae20eb5058bdc6e7cec02357f431d6822937d364d71295f5f04f0e278e95a` remains unavailable. The Git-history backup in reference commit `2cecd1307e4d9177016f4e0eb4b419b614cde76a` had SHA-256 `9617064b53368356b08db896b08b598fcf4bdd41d3f2eb021574de744c5d9a73` and was excluded. The authorized reference repository lists zero Releases and Actions artifacts. The project downloads and relevant local refs were also checked.

The same historical commit yielded the exact canonical `Project_K_Test_Raw.csv` with pinned SHA-256 `e4337f3bb81c94324c164559c6a109c3acc88ab2152b006bc736e70d7a89344a`. The verifier checks every ID against the original 200,000-row CSV and the pinned SQLite historical snapshot. The test CSV stores internal labels 1–3 and the snapshot stores original labels 2–4. All 30,000 transformed labels and split memberships reconcile. The pinned CSV bytes establish row order.

An isolated process ran the unmodified V12 inference from `7da20300084abb81b534f6ff55b0c63057f9603f` with the original read-only SQLite fitted lookup. The approved dependency versions were identical between that process and MySQL inference. The original startup example reproduced cluster 5 and all three probabilities with zero delta. The independent replay was written and made read-only before MySQL comparison. Its SHA-256 is `b976f29c1e4bc85c83a047bb3250d0fc7f734150008d8125becc302e257e5228`. Only aggregate evidence and verification code are versioned.

## Startup and held-out comparison

The exact startup input comes from the `rfReference` contract example. MySQL inference returned cluster **5** and raw probabilities **0.2873926553857999, 0.1967802205079917, 0.5158271241062082** in class order **1, 2, 3**. It returned **S3**, original severity **4**, with maximum raw probability difference **0** at the original absolute tolerance of `1e-12`.

| Canonical comparison | Result |
| --- | ---: |
| IDs matched in order | 30,000 / 30,000 |
| Missing, duplicate or label mismatches | 0 |
| Feature columns and compared scalar values | 159 and 4,770,000 |
| Bitwise feature-value mismatches | 0 |
| Cluster and weighted class mismatches | 0 |
| Raw probability values compared | 90,000 |
| Maximum and mean absolute raw probability difference | 0 / 0 |
| Probabilities outside original tolerance | 0 |

The reproduced held-out confusion matrix is `[[18035, 2095, 1420], [1715, 2413, 564], [1159, 683, 1916]]` with original label order 2, 3, 4. It matches the published reference aggregate. The frozen weighting changes 2,058 decisions relative to plain argmax on the same raw probabilities. Accuracy **74.5467%**, balanced accuracy and macro recall **62.0339%**, macro precision **60.6224%**, macro F1 **61.2743%**, and S3 recall **50.9846%** are verification measurements for the approved frozen release. [Machine-readable report](PHASE_4_VERIFICATION.json)
