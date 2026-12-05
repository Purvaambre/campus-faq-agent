"""Unit and Flask integration tests for Campus FAQ Agent v1."""

import unittest
from pathlib import Path

from flask import abort

from app import create_app
from rag import APPROVED_PDFS, CampusFAQRetriever

DOCS_DIR = Path(__file__).resolve().parent.parent / "documents"


class TestCampusFAQRetriever(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.retriever = CampusFAQRetriever(DOCS_DIR)

    def test_only_approved_pdfs_are_indexed(self) -> None:
        indexed_files = {c.filename for c in self.retriever.chunks}
        document_files = {path.name for path in DOCS_DIR.glob("*.pdf")}
        self.assertEqual(document_files, set(APPROVED_PDFS))
        self.assertEqual(indexed_files, document_files)

    def test_toc_and_cover_pages_are_skipped(self) -> None:
        pages_by_file = {}
        for chunk in self.retriever.chunks:
            pages_by_file.setdefault(chunk.filename, set()).add(chunk.pdf_page)

        self.assertTrue({1, 2, 3}.isdisjoint(pages_by_file["02+Programs+and+Departments.pdf"]))
        self.assertTrue({1, 2}.isdisjoint(pages_by_file["03+Academic+Processes.pdf"]))
        self.assertTrue({1, 2}.isdisjoint(pages_by_file["09+Student+Welfare+policies.pdf"]))

    def test_dress_code_citation_and_outdated_warning(self) -> None:
        res = self.retriever.answer("What is the dress code for students?")
        self.assertTrue(res.found)
        self.assertIsNotNone(res.outdated_warning)
        self.assertIn("2022", res.outdated_warning)

        top = res.matches[0]
        self.assertEqual(top.chunk.filename, "03+Academic+Processes.pdf")
        self.assertEqual(top.chunk.pdf_page, 13)
        self.assertIn("Three-fourth pants", top.chunk.text)

    def test_mtech_ai_eligibility_and_intake_citation(self) -> None:
        res = self.retriever.answer(
            "What is the eligibility and intake for M.Tech Artificial Intelligence?"
        )
        self.assertTrue(res.found)
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("18 Seats", answer)
        self.assertIn("Eligibility", answer)
        self.assertIn("50% marks", answer)
        self.assertIn("GATE Score", answer)
        self.assertIn("OR Full-time Work Experience of 2 Years", answer)
        self.assertIn("Sponsorship Certificate from the Employer", answer)
        self.assertTrue(
            {12, 13} <= {point.pdf_page for point in res.answer_points}
        )
        top = res.matches[0]
        self.assertEqual(top.chunk.filename, "02+Programs+and+Departments.pdf")
        self.assertEqual(top.chunk.pdf_page, 12)
        self.assertIn("18 Seats", top.chunk.text)

    def test_mtech_ai_eligibility_answer_includes_criteria_from_pages_12_and_13(self) -> None:
        res = self.retriever.answer(
            "Who is eligible for the M.Tech in Artificial Intelligence program?"
        )
        self.assertTrue(res.found)
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("Bachelor Degree in Computer Engineering", answer)
        self.assertIn("50% marks", answer)
        self.assertIn("GATE Score", answer)
        self.assertTrue(
            {("02+Programs+and+Departments.pdf", 12), ("02+Programs+and+Departments.pdf", 13)}
            <= {(point.filename, point.pdf_page) for point in res.answer_points}
        )

    def test_btech_ai_data_science_start_and_seats_answer_is_focused(self) -> None:
        res = self.retriever.answer(
            "When did the AI and Data Science B.Tech course start, and how many seats does it have?"
        )
        self.assertTrue(res.found)
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("July 2020", answer)
        self.assertIn("60 seats", answer)
        self.assertNotIn("Data Science plays important role", answer)
        self.assertNotIn("M.Tech", answer)
        self.assertTrue(all(point.pdf_page == 11 for point in res.answer_points))
        self.assertEqual(
            {(match.chunk.filename, match.chunk.pdf_page) for match in res.matches},
            {("02+Programs+and+Departments.pdf", 11)},
        )

    def test_mtech_ai_courses_question_answers_the_requested_list(self) -> None:
        for query in (
            "What courses are offered in the M.Tech Artificial Intelligence program?",
            "List the courses in the M.Tech Artificial Intelligence program.",
        ):
            with self.subTest(query=query):
                res = self.retriever.answer(query)
                self.assertTrue(res.found)
                answer = "\n".join(point.text for point in res.answer_points)
                for course in (
                    "Machine Learning and Pattern Recognition",
                    "Mathematical Foundations of Data Science",
                    "Deep and Reinforcement Learning",
                    "Natural Language Processing",
                    "Mixed Reality",
                ):
                    self.assertIn(course, answer)
                self.assertNotIn("Artificial Intelligence indicated as Emerging Areas", answer)
                self.assertNotIn("digital libraries", answer)
                self.assertTrue(
                    all(
                        point.filename == "02+Programs+and+Departments.pdf"
                        and point.pdf_page == 14
                        for point in res.answer_points
                    )
                )
                self.assertEqual(
                    {(match.chunk.filename, match.chunk.pdf_page) for match in res.matches},
                    {("02+Programs+and+Departments.pdf", 14)},
                )

    def test_mtech_ai_duration_question_answers_duration_only(self) -> None:
        res = self.retriever.answer("How long is the M.Tech Artificial Intelligence program?")
        self.assertTrue(res.found)
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("2 Years", answer)
        self.assertNotIn("Artificial Intelligence indicated as Emerging Areas", answer)
        self.assertEqual(
            {(match.chunk.filename, match.chunk.pdf_page) for match in res.matches},
            {("02+Programs+and+Departments.pdf", 12)},
        )

    def test_mtech_ai_intake_and_duration_answer_has_both_fields(self) -> None:
        res = self.retriever.answer(
            "What is the intake and duration of the M.Tech in Artificial Intelligence program?"
        )
        self.assertTrue(res.found)
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("18 Seats", answer)
        self.assertIn("2 Years", answer)
        self.assertTrue(all(point.pdf_page == 12 for point in res.answer_points))

    def test_grievance_box_citation(self) -> None:
        res = self.retriever.answer(
            "Where can I drop an anonymous complaint in the Grievance Cell?"
        )
        self.assertTrue(res.found)
        answer = "\n".join(point.text for point in res.answer_points)
        for location in ("Administrative Blocks", "Entrance", "Canteen"):
            self.assertIn(location, answer)
        self.assertNotIn("Procedure for Redressal", answer)
        self.assertNotIn("Objective:", answer)
        self.assertTrue(all(point.pdf_page == 17 for point in res.answer_points))
        excerpts = " ".join(
            " ".join(match.chunk.text.split()) for match in res.matches
        )
        self.assertIn("Administrative Blocks", excerpts)
        self.assertNotIn("Procedure for Redressal", excerpts)
        citations = [(m.chunk.filename, m.chunk.pdf_page) for m in res.matches]
        self.assertIn(("09+Student+Welfare+policies.pdf", 17), citations)

    def test_not_found_for_unsupported_topic(self) -> None:
        for query in (
            "What are the hostel fees?",
            "What are the hostel fees and mess charges?",
        ):
            res = self.retriever.answer(query)
            self.assertFalse(res.found)
            self.assertEqual(res.matches, ())
            self.assertIn("Not found in the provided documents.", res.message)
            self.assertIsNone(res.outdated_warning)

    def test_not_found_for_missing_comp_it_intake(self) -> None:
        res = self.retriever.answer(
            "What is the seat intake for the Computer Engineering and Information Technology B.Tech programs?"
        )
        self.assertFalse(res.found)
        self.assertEqual(res.matches, ())
        self.assertIn("Not found in the provided documents.", res.message)
        self.assertIsNone(res.outdated_warning)

    def test_not_found_for_student_plagiarism_penalty(self) -> None:
        res = self.retriever.answer(
            "What is the penalty if a student plagiarizes a final-year project or assignment?"
        )
        self.assertFalse(res.found)
        self.assertEqual(res.matches, ())
        self.assertIn("Not found in the provided documents.", res.message)
        self.assertIn("faculty", res.message.lower())

    def test_festivals_includes_sports_cultural_and_technical(self) -> None:
        res = self.retriever.answer(
            "What are the names of the college sports, cultural, and technical festivals?"
        )
        self.assertTrue(res.found)
        pages = {(m.chunk.filename, m.chunk.pdf_page) for m in res.matches}
        self.assertIn(("09+Student+Welfare+policies.pdf", 5), pages)
        self.assertIn(("09+Student+Welfare+policies.pdf", 12), pages)
        combined = "\n".join(m.chunk.text for m in res.matches)
        self.assertIn("SCORE", combined)
        self.assertIn("SURGE", combined)
        self.assertIn("RENAISSANCE", combined)
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("SCORE", answer)
        self.assertIn("SURGE", answer)
        self.assertIn("RENAISSANCE", answer)
        self.assertEqual(
            [point.text for point in res.answer_points],
            [
                "Sports festival: SCORE",
                "Cultural festival: SURGE",
                "Technical festival: RENAISSANCE",
            ],
        )
        self.assertEqual(
            [point.pdf_page for point in res.answer_points],
            [5, 5, 12],
        )
        self.assertNotIn("committee", answer.lower())
        self.assertNotIn("professional bodies", answer.lower())

    def test_student_discipline_answer_summarizes_conduct_rules_only(self) -> None:
        res = self.retriever.answer("What are the rules of student discipline?")
        self.assertTrue(res.found)
        answer = "\n".join(point.text for point in res.answer_points)
        for expected in (
            "Attend scheduled lectures, practicals, and tutorials",
            "Do not engage in ragging",
            "Wear clean, decent dress",
            "Do not disturb others",
            "Do not display notices",
            "do not smoke on campus",
        ):
            self.assertIn(expected.lower(), answer.lower())
        self.assertNotIn("warning", answer.lower())
        self.assertNotIn("lose their terms", answer.lower())
        self.assertEqual(
            [point.pdf_page for point in res.answer_points],
            [13, 13, 13, 14, 14, 14],
        )
        self.assertEqual(
            {match.chunk.pdf_page for match in res.matches},
            {13, 14},
        )

    def test_astronomy_and_satellite_clubs_include_continuation(self) -> None:
        res = self.retriever.answer("Which club works on student satellites or astronomy?")
        self.assertTrue(res.found)
        pages = {(m.chunk.filename, m.chunk.pdf_page) for m in res.matches}
        self.assertIn(("09+Student+Welfare+policies.pdf", 15), pages)
        self.assertIn(("09+Student+Welfare+policies.pdf", 16), pages)
        combined = "\n".join(m.chunk.text for m in res.matches)
        self.assertIn("Vyom", combined)
        self.assertIn("New Leap Initiative", combined)
        self.assertIn("BhulochanSat", combined)
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("Vyom", answer)
        self.assertIn("New Leap Initiative", answer)
        self.assertIn("BhulochanSat", answer)

    def test_unsupported_exam_queries_abstain_without_exclusion_notice(self) -> None:
        for query in (
            "How is SGPA calculated?",
            "How is CGPA calculated?",
            "What is the ATKT passing criteria?",
            "What are the exam rules?",
            "What is the examination policy?",
            "What are the revaluation rules?",
        ):
            res = self.retriever.answer(query)
            self.assertFalse(res.found)
            self.assertIn("Not found in the provided documents.", res.message)
            self.assertEqual(res.matches, ())
            self.assertIsNone(res.outdated_warning)

    def test_clear_conflict_shows_both_citations_for_public_sector_cell(self) -> None:
        res = self.retriever.answer("What is the Public Sector career cell?")
        self.assertTrue(res.found)
        pages = {m.chunk.pdf_page for m in res.matches if m.chunk.filename == "09+Student+Welfare+policies.pdf"}
        self.assertIn(8, pages)
        self.assertIn(21, pages)
        self.assertTrue(any("conflict" in note.lower() for note in res.conflict_notes))
        conflict = "\n".join(res.conflict_notes)
        self.assertIn("COEPS", conflict)
        self.assertIn("COEP/COESP", conflict)

    def test_acs_chapter_descriptions_are_not_misclassified_as_a_conflict(self) -> None:
        res = self.retriever.answer("Tell me about the American Chemical Society student chapter")
        self.assertTrue(res.found)
        pages = {m.chunk.pdf_page for m in res.matches if m.chunk.filename == "09+Student+Welfare+policies.pdf"}
        self.assertIn(23, pages)
        self.assertIn(25, pages)
        self.assertEqual(res.conflict_notes, ())
        answer = "\n".join(point.text for point in res.answer_points)
        self.assertIn("student-driven activities", answer)
        self.assertIn("programs and activities", answer)


class TestFlaskWebApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        app = create_app(DOCS_DIR)
        app.config["TESTING"] = True
        cls.client = app.test_client()

    def test_home_page_renders(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Campus FAQ Assistant", html)
        self.assertIn('<label class="sr-only" for="question-input">', html)
        self.assertIn('<textarea', html)
        self.assertIn("What would you like to know?", html)
        self.assertIn('data-search-form', html)
        self.assertIn('href="#ask"', html)
        self.assertIn('href="#library"', html)
        self.assertIn('href="#help"', html)
        self.assertIn("Suggested questions", html)
        self.assertIn("How to use this assistant", html)
        self.assertIn("02 Programs and Departments", html)
        self.assertIn("3 indexed PDFs", html)
        self.assertEqual(html.count('class="document-status">Indexed'), 3)
        self.assertIn('href="/static/campus-faq.css"', html)

    def test_query_renders_citation_and_outdated_warning(self) -> None:
        resp = self.client.get("/?q=What+is+the+dress+code+for+students%3F")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        search_panel_end = html.index("</section>", html.index('class="search-panel"'))
        result_start = html.index('id="answer-result"')
        answer_start = html.index('id="answer-card"')
        suggestions_start = html.index('class="suggestions"')
        self.assertLess(search_panel_end, result_start)
        self.assertLess(result_start, answer_start)
        self.assertLess(answer_start, suggestions_start)
        self.assertIn("scrollIntoView", html)
        self.assertIn("03+Academic+Processes.pdf, Page 13 (printed 3-13)", html)
        self.assertIn("2022", html)

    def test_grievance_answer_is_focused_and_sources_are_collapsed(self) -> None:
        resp = self.client.get(
            "/",
            query_string={
                "q": "Where can I drop an anonymous complaint in the Grievance Cell?"
            },
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        for location in ("Administrative Blocks", "Entrance", "Canteen"):
            self.assertIn(location, html)
        self.assertIn(
            "09+Student+Welfare+policies.pdf, Page 17 (printed 9-17)", html
        )
        self.assertIn('<details class="sources-details">', html)
        self.assertEqual(html.count("In case the person is unwilling"), 1)
        self.assertNotIn("Procedure for Redressal", html)

    def test_public_sector_conflict_notice_names_both_acronyms(self) -> None:
        resp = self.client.get(
            "/", query_string={"q": "What is the Public Sector career cell?"}
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Conflicting sources.", html)
        self.assertIn("COEPS", html)
        self.assertIn("COEP/COESP", html)
        self.assertIn("without choosing one as current", html)

    def test_internal_error_uses_recoverable_app_state(self) -> None:
        app = create_app(DOCS_DIR)

        @app.get("/test-internal-error")
        def trigger_internal_error():
            abort(500)

        app.config["TESTING"] = True
        resp = app.test_client().get("/test-internal-error")
        self.assertEqual(resp.status_code, 500)
        html = resp.get_data(as_text=True)
        self.assertIn("Search unavailable", html)
        self.assertIn("Please try again.", html)
        self.assertIn("Return to search", html)

    def test_unsupported_query_renders_not_found(self) -> None:
        resp = self.client.get("/?q=How+is+SGPA+calculated%3F")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("The three approved PDFs do not contain enough evidence to answer this question.", html)


if __name__ == "__main__":
    unittest.main()
