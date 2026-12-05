# Campus FAQ Assistant: Project Overview

## The problem

Campus information is spread across long policy and programme PDFs. Students may not know which document or page contains an answer, and a search result can look confident even when the available documents do not support it.

## What I built

This project is a local Flask web app that answers campus questions using three indexed KJSIT PDFs. It retrieves relevant passages, extracts answer facts, and shows the source PDF and page next to the answer. It declines unsupported questions and displays a conflict notice when source passages disagree. The interface places the answer directly below the question form and keeps supporting excerpts available separately.

The app uses local PDF text extraction and retrieval; it does not call a hosted language-model API. Its scope is limited to the documents in `documents/`.

## What I learned and changed

Early checks exposed cases where a relevant passage appeared in supporting excerpts but the main answer omitted a requested detail. The evaluation was tightened so a question passes only when the main answer includes the requested facts and cites the expected page. This caught omissions in the M.Tech AI eligibility route, overlong festival answers, and an incorrect conflict expectation for complementary American Chemical Society entries. Those answer-selection and evaluation expectations were revised. A genuine disagreement about the Public Sector cell acronym remains visible as a conflict rather than being resolved by the app.

The app also abstains when the PDFs do not establish a requested fact, including unsupported seat-intake, fee, grading, and examination questions. An abstention means the indexed documents did not establish the answer; it does not prove the fact is false.

## How it was measured

The recorded evaluation contains 25 questions in [`evaluation/faq_test_set.csv`](evaluation/faq_test_set.csv) and the method and results in [`evaluation/test_report.md`](evaluation/test_report.md). The report records 25 of 25 main-answer passes, 25 of 25 successful HTTP responses, and 25 passing automated tests. The evaluation checks answer content, citations, abstentions, conflict handling, and result placement. It is a small, finite test set, not a guarantee for other questions.

## Limitations

The PDFs appear to be from around 2022, so current rules and programme details must be confirmed with the institute. PDF extraction can introduce awkward text. The system does not verify whether source documents have since changed and cannot answer outside its indexed evidence.
