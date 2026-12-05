"""Simple Flask web app for the Campus FAQ agent."""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, render_template, request

from rag import CampusFAQRetriever

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_QUESTIONS = [
    "What is the intake and duration of the M.Tech in Artificial Intelligence program?",
    "Who is eligible for the M.Tech in Artificial Intelligence program?",
    "What is the dress code for students on campus?",
    "Where can I drop an anonymous complaint in the Grievance Cell?",
    "What is the Public Sector career cell and what is its acronym?",
    "What are the names of the college sports, cultural, and technical festivals?",
]


def create_app(documents_dir: str | Path | None = None) -> Flask:
    app = Flask(__name__)
    docs_path = Path(documents_dir) if documents_dir else BASE_DIR / "documents"
    retriever = CampusFAQRetriever(docs_path)
    indexed_pdfs = tuple(dict.fromkeys(chunk.filename for chunk in retriever.chunks))

    @app.route("/", methods=["GET"])
    def index():
        query = request.args.get("q", "").strip()
        response = retriever.answer(query) if query else None
        return render_template(
            "index.html",
            query=query,
            response=response,
            indexed_pdfs=indexed_pdfs,
            sample_questions=SAMPLE_QUESTIONS,
            total_chunks=len(retriever.chunks),
        )

    @app.errorhandler(500)
    def internal_server_error(_error):
        return (
            render_template(
                "index.html",
                query="",
                response=None,
                indexed_pdfs=indexed_pdfs,
                sample_questions=SAMPLE_QUESTIONS,
                total_chunks=len(retriever.chunks),
                error_message="The search could not be completed. Please try again.",
            ),
            500,
        )

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=False)
