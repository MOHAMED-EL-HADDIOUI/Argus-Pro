# ARGUS — scripted scenario verdicts

| scenario | events | obs | verified | escalated | rejected | verdict |
| --- | ---: | ---: | ---: | ---: | ---: | :---: |
| `earthquake` | 12 | 8 | 2 | 0 | 0 | ✅ |
| `hoax_flood` | 5 | 5 | 0 | 1 | 0 | ✅ |
| `lone_signal` | 1 | 1 | 0 | 0 | 0 | ✅ |


=== scenario: earthquake ===
events ingested: 12 · observations: 8
  • 0c0b31bf5826 [earthquake] verified  score=0.95 modalities=news,official,social obs=4
  • 683a7306255f [earthquake] pending   score=0.90 modalities=seismic obs=2
  • 8eb0db2dfceb [earthquake] verified  score=0.86 modalities=official,seismic obs=2

trust after:
  NewsAgent-v1                     earthquake  w=0.717
  OfficialAgent-v1                 earthquake  w=0.685
  SeismicAgent-v1                  earthquake  w=0.685
  SocialSignalAgent-v1             earthquake  w=0.626

✓ verdict: PASS
   - 2 verified claim(s) (>= 1)
   - verified claims backed by >= 2 modalities

=== scenario: hoax_flood ===
events ingested: 5 · observations: 5
  • da2099b2a67c [flood] escalated score=0.58 modalities=news,official,social obs=5
      ⚑ negation_evidence: observation asserts absence: Civil defense: no flooding recorded in Al Haouz val

trust after:
  NewsAgent-v1                     flood       w=0.685
  OfficialAgent-v1                 flood       w=0.650
  SocialSignalAgent-v1             flood       w=0.745

✓ verdict: PASS
   - 1 escalated claim(s) — critic correctly held for review
   - all claim statuses within expected set ['escalated']

=== scenario: lone_signal ===
events ingested: 1 · observations: 1
  • b7c77446c875 [earthquake] pending   score=0.29 modalities=social obs=1

trust after:
  SocialSignalAgent-v1             earthquake  w=0.650

✓ verdict: PASS
   - all claim statuses within expected set ['pending']
   - no forbidden statuses leaked (['verified'])