# Campus FAQ Assistant

A local Flask application that answers campus questions from three indexed PDF documents. It retrieves relevant passages, presents concise answers with PDF page citations, and abstains when the documents do not support an answer. It uses local PDF processing and does not require an LLM service or API key.

## Project Demo

[![Campus FAQ Assistant demo](static/demo-thumbnail.png)](https://youtu.be/6vcgUT_VJ_w)

[Watch the two-minute demo](https://youtu.be/6vcgUT_VJ_w)

## Indexed documents

The app indexes the PDFs in `documents/`:

- `02+Programs+and+Departments.pdf`
- `03+Academic+Processes.pdf`
- `09+Student+Welfare+policies.pdf`

These are the three approved documents currently included in the project. The Examination Policy PDF is not included or indexed.

## Answers and citations

The Flask app uses `pypdf` to read the documents and BM25-style retrieval with extractive answer selection. Supported answer facts display citations to the source PDF and page. Supporting excerpts are secondary to the main answer.

When the indexed documents do not support an answer, the app abstains rather than inventing one. When retrieved sources disagree, it displays a conflict notice instead of selecting a current value. The app also warns that the source PDFs may be outdated.

## Requirements

- Python 3.10 or later
- Dependencies listed in `requirements.txt`

## Setup and run

From the project directory, create and activate a virtual environment, install dependencies, and start Flask:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000/> in a browser. The app binds to localhost. To use another port in PowerShell, set `PORT` before starting it:

```powershell
$env:PORT = "5001"
python app.py
```

On macOS or Linux, use the platform's Python executable and activation command:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

## Automated tests

Run the existing test suite from the project directory:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

After activating the virtual environment on macOS or Linux, run:

```sh
python -m unittest discover -s tests -q
```

## 25-question evaluation

The evaluation questions and recorded results are in [`evaluation/faq_test_set.csv`](evaluation/faq_test_set.csv); the methodology and summary are in [`evaluation/test_report.md`](evaluation/test_report.md).

Read the [project overview](PROJECT_OVERVIEW.md) for the problem, approach, lessons, and evaluation summary. See [responsible use](RESPONSIBLE_USE.md) for source-age, privacy, abstention, and human-review guidance.

There is no standalone evaluation-runner script in this project. To repeat the evaluation:

1. Start the app using the instructions above.
2. Open the CSV and submit each `question` in the app.
3. Compare the **main answer** and its citation with `expected_answer_or_outcome`. Do not count a fact that appears only under supporting sources.
4. Confirm unsupported questions abstain and conflicting-source cases display a conflict notice without choosing a current value.
5. Record the observed answer, citation, and outcome in the CSV, then update the report totals and findings.

The most recently recorded evaluation tested all 25 questions against the running app and reports 25 passes and 0 failures. That is a finite evaluation, not a guarantee of correctness for other questions.

## Limitations

- The source PDFs appear to date from around 2022. Policies, procedures, and program information may have changed; verify important or current details with the institute.
- Answers are limited to the indexed PDFs. An abstention means the documents did not support an answer, not that the underlying fact is false.
- PDF text extraction may preserve source typos or create awkward line breaks.
- The 25-question evaluation covers a small set of examples and is not exhaustive.
