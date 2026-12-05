# Campus FAQ evaluation report

## Summary

- Questions evaluated against the running Flask app: 25
- Main-answer pass: 25
- Main-answer fail: 0
- Questions not tested: 0
- Live HTTP responses: 25/25 returned status 200
- Automated tests: 25 passed, 0 failed

The evaluation covers the three indexed PDFs: `02+Programs+and+Departments.pdf`, `03+Academic+Processes.pdf`, and `09+Student+Welfare+policies.pdf`.

## Method

Each question in [faq_test_set.csv](./faq_test_set.csv) was submitted to the running app at `http://127.0.0.1:5014/`. The evaluator recorded only the visible main answer or abstention, its citation chips, and any conflict notice. Facts present only in collapsed supporting sources did not count as answered.

A factual question passed when its requested facts appeared in the main answer and the visible citation pointed to the relevant PDF page. Unsupported questions passed only when the app abstained. The Public Sector conflict case required a visible notice that presented both acronyms without choosing a current one. The ACS question was evaluated as a description request with no conflict expected after checking the source pages. Result placement was checked in every rendered response: the answer or abstention card followed the search panel and preceded suggested questions. The rendered page was also checked for the outdated-source notice, the removed PDF/notice, and the indexed-document count.

The automated test suite was run from the project root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

Result: **25 tests passed, 0 failed**.

## Fixes and evaluation expectation updates

1. **M.Tech AI eligibility and intake:** The main answer now includes all qualifying degree fields, the 50%/45% marks thresholds, and the page 13 route of a non-zero positive GATE score in the listed streams **or** two years of full-time work experience with an employer sponsorship certificate. Page 12 and 13 citations were present in the live result.
2. **Student discipline rules:** The question wording was retained because pages 13-14 contain an explicit numbered conduct-rules list. The expected answer was refined to name those supported areas: attendance and term work, ragging, dress and ID, disturbance/loitering/mobile-phone restrictions, permission for notices/outsiders/events, property care, and smoking. The answer summarizes these rules and excludes the separate disciplinary consequences.
3. **Festival names:** The main answer now lists only `SCORE`, `SURGE`, and `RENAISSANCE`, citing pages 5 and 12; committee rosters, duties, and professional-body details are no longer in the answer.
4. **American Chemical Society entry:** The earlier conflict expectation was incorrect. Page 23's entry describes student-driven activities and chemistry-related goals; page 25 describes the same student chapter's programs and career preparation. These claims are complementary, not contradictory. The false conflict detector was removed, and row 15 now expects a chapter description without a conflict notice. The Public Sector acronym disagreement remains a genuine conflict and is still surfaced without selecting one acronym.

## Results

- The 15 factual-answer questions had their requested facts in the main answer and relevant PDF page citations.
- The 10 unsupported questions were refused rather than answered with unsupported facts. The student-plagiarism refusal correctly distinguishes the faculty policy cited on pages 14-15 from student penalties; no citation chip is expected for refusals.
- The Public Sector acronym question displayed its conflict notice with source pages 8 and 21 and did not choose a current acronym.
- The ACS answer displayed no conflict notice after the source review.
- For all 25 responses, the answer/abstention card appeared after the search panel and before suggested questions.
- The outdated-source notice appeared on supported-answer results. Unsupported abstentions did not show an irrelevant source-age notice.
- Every rendered question page showed three indexed PDFs; the excluded Examination Policy PDF and its “Not indexed” notice were absent. The PDF is also absent from the `documents` folder.

## Remaining issues and limitations

There are no failing cases in this 25-question set. The satellite/astronomy answer still has an awkward mid-sentence wrap before the `BhulochanSat` name, and the ACS answer is verbose and preserves a source spelling error (“Scociety”) from PDF extraction. These are readability limitations, not missing expected facts or citations.

This is a finite test set, not proof that every question will be answered correctly. It covers only the three indexed PDFs. An abstention means the available documents did not support an answer, not that the underlying fact is false. The source PDFs may be outdated; confirm consequential or current information with the institute. Source conflicts remain unresolved by design.
